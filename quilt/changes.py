"""Read-only comparisons. Git tells us what changed, never which agent did it."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess

from . import settings
from .core import is_doc, is_link, source_file


_DIFF = ("--no-ext-diff", "--no-textconv", "--no-color", "--ignore-submodules=all")
_MAX_PATCH = 64 * 1024
_SENSITIVE = re.compile(
    r"-----BEGIN [^-]*PRIVATE KEY-----|"
    r"""\b(?:password|passwd|api[_-]?key|token|secret|authorization)["']?\s*[:=]\s*["']?\S{6,}|"""
    r"https?://[^/\s]+:[^/\s]+@|\b(?:gh[pousr]_|github_pat_|sk-|xox[baprs]-)[\w-]{16,}|"
    r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bbearer\s+[A-Za-z0-9._~+/-]{12,}|"
    r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}",
    re.I,
)


def _git(root: Path, *args: str) -> str:
    # Never accidentally inspect a parent repo or an inherited Git index.
    if is_link(root / ".git") or not (root / ".git").exists():
        raise ValueError(f"No Git checkout at {root.name}")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0",
               GIT_ALLOW_PROTOCOL="")
    try:
        result = subprocess.run(
            ["git", "--literal-pathspecs", "-c", "core.fsmonitor=false",
             "-c", "core.bigFileThreshold=1m", "-c", "core.quotePath=false",
             "-c", "log.showSignature=false", *args],
            cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=8, check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"Git {args[0]} failed in {root.name}") from exc
    return result.stdout.decode("utf-8", errors="replace")


def _safe(root: Path, path: str, config=None) -> bool:
    if not source_file(root, path, missing=True) or "\ufffd" in path:
        return False
    config = config or settings.load(root)
    return settings.accepts(config, path) or (config["storage"] == "classic" and is_doc(path))


def _raw(root: Path, data: str, config=None):
    """Parse Git's NUL-delimited raw diff, including the second name of a rename."""
    config = config or settings.load(root)
    fields = iter(data.removesuffix("\0").split("\0"))
    for metadata in fields:
        if not metadata:
            continue
        modes = metadata.lstrip(":").split()
        kind = modes[-1][0]
        old = next(fields, "") if kind in {"R", "C"} else None
        path = next(fields, "")
        # Reject symlinks, submodules and special files on either side of a diff.
        if not all(m in {"000000", "100644", "100755"} for m in modes[:2]):
            continue
        if not _safe(root, path, config) or (old and not _safe(root, old, config)):
            continue
        status = {"A": "added", "D": "deleted", "R": "renamed"}.get(kind, "modified")
        yield {"path": path, "status": status, **({"old_path": old} if old else {})}


def _unignored(root, names):
    from .pilot import _exclude_ignored
    files = dict.fromkeys(names)
    return files.keys() if _exclude_ignored(root, files) else set()


def _names(entries):
    return (row[k] for row in entries for k in ("path", "old_path") if k in row)


def _shown(entries, visible):
    return [row for row in entries if row["path"] in visible
            and ("old_path" not in row or row["old_path"] in visible)]


def _comparison(root: Path, base: str | None) -> tuple[str, list[dict]]:
    revision, entries = _diff(root, base)
    return revision, _shown(entries, _unignored(root, _names(entries)))


def _diff(root: Path, base: str | None) -> tuple[str, list[dict]]:
    revision = "HEAD"
    if base is not None:
        if not re.fullmatch(r"[\w][\w./~^-]*", base):
            raise ValueError("Invalid comparison ref")
        try:
            revision = _git(root, "merge-base", base, "HEAD").strip()
        except ValueError as exc:
            raise ValueError("Unknown ref or no common Git history") from exc
    flags = ("diff", *_DIFF, "--raw", "-z", "--find-renames", "-l200")
    try:
        raw = _git(root, *flags, revision, "--")
    except ValueError as exc:
        if base is not None or not isinstance(exc.__cause__, subprocess.CalledProcessError):
            raise
        # A new checkout has no HEAD. Derive its empty tree ID without writing objects.
        revision = _git(root, "hash-object", "-t", "tree", "--stdin").strip()
        raw = _git(root, *flags, revision, "--")
    return revision, list(_raw(root, raw))


def changes(root: Path, base: str | None = None) -> list[dict]:
    """Include local edits, comparing to HEAD or the supplied branch's merge base."""
    root = root.resolve()
    _, files = _comparison(root, base)
    return _untracked(root, files)


def _untracked(root, files):
    seen = {entry["path"] for entry in files}
    config = settings.load(root)
    untracked = _git(root, "ls-files", "--others", "--exclude-standard", "-z", "--")
    files.extend({"path": p, "status": "untracked"} for p in untracked.split("\0")
                 if p not in seen and _safe(root, p, config))
    return sorted(files, key=lambda entry: entry["path"])


def commits(root: Path, limit: int = 15) -> list[dict]:
    """Return first-parent history filtered against the current checkout's scope."""
    root = root.resolve()
    result = _log(root, limit)
    return _hide(result, _unignored(root, (p for row in result for p in row["paths"])))


def changes_and_commits(root: Path, limit: int = 15) -> tuple[list[dict] | None, list[dict]]:
    """Same results as changes() and commits(), with one Git ignore check for both."""
    root = root.resolve()
    try:
        _, entries = _diff(root, None)
    except ValueError:
        entries = None
    history = _log(root, limit)
    visible = _unignored(root, [*_names(entries or []), *(p for row in history for p in row["paths"])])
    try:
        files = None if entries is None else _untracked(root, _shown(entries, visible))
    except ValueError:
        files = None
    return files, _hide(history, visible)


def _log(root, limit):
    try:
        log = _git(root, "log", f"-{min(50, max(0, limit))}", *_DIFF, "--no-renames",
                   "--first-parent", "--diff-merges=first-parent", "--raw", "-z",
                   "--format=%x00%x00%H%x00%cI%x00%s", "--")
    except ValueError:
        return []
    result = []
    config = settings.load(root)
    # A Git filename cannot contain a NUL; a double NUL introduces our header.
    for block in re.split(r"\0\0(?=[a-f0-9]{40,64}\0)", log)[1:]:
        sha, when, subject, raw = block.split("\0", 3)
        paths = [entry["path"] for entry in _raw(root, raw.removeprefix("\n"), config)]
        title = "[redacted]" if _SENSITIVE.search(subject) or (raw.strip("\0\n") and not paths) else subject[:180]
        result.append({"id": sha, "time": when, "title": title, "paths": paths})
    return result


def _hide(result, visible):
    for row in result:
        paths = [p for p in row["paths"] if p in visible]
        if row["paths"] and not paths:
            row["title"] = "[redacted]"
        row["paths"] = paths
    return result


def file_diff(root: Path, path: str, base: str | None = None,
              commit: str | None = None) -> str:
    """Only show a named, tracked change. Never directly open a supplied path."""
    root = root.resolve()
    if not _safe(root, path):
        return ""
    try:
        if commit is not None:
            if not any(item["id"] == commit and path in item["paths"] for item in commits(root)):
                return ""
            args = ("show", "--format=", "--diff-merges=first-parent", "--no-renames", commit, "--", path)
        else:
            revision, entries = _comparison(root, base)
            entry = next((e for e in entries if e["path"] == path), None)
            if not entry:
                return ""
            paths = [entry["old_path"], path] if "old_path" in entry else [path]
            args = ("diff", "--find-renames", revision, "--", *paths)
        patch = _git(root, args[0], *_DIFF, *args[1:])
    except ValueError:
        return ""
    if ("\x00" in patch or "\nBinary files " in patch or _SENSITIVE.search(patch)
            or re.search(r"(?m)^(?:.* mode |index \S+ )120000$", patch)):
        return ""
    body = patch.encode("utf-8")
    if len(body) > _MAX_PATCH:
        return body[:_MAX_PATCH - 8].decode("utf-8", errors="ignore") + "\n…\n"
    return patch
