"""Isolated wiki drafts. Serialize just the final read, merge and replace."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
from secrets import token_hex
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory

from . import jobs, pilot, settings
from .changes import _git
from .core import MAX_PAGE, _DEVICE, _doc_roots, is_doc, is_local, local_page, source_file
from .locking import project_lock
from .migration import _generated
from .safety import _digest, _safe, _target, commit_locked


_PREFIX = ".quilt/local/drafts/"
_ID = re.compile(r"[a-f0-9]{16}")


def _path(root, name):
    """Only allow normal Markdown pages in this checkout's own wiki roots."""
    if is_local(root):
        if not local_page(name):
            raise ValueError("Use a local wiki page such as .quilt/wiki/intro.md")
    elif not isinstance(name, str) or not is_doc(name) or any(
            x.startswith(".") or _DEVICE.fullmatch(x) or any(c in x for c in '*?"<>|') for x in name.split("/")):
        raise ValueError("Use a repository-relative page such as docs/intro.md")
    path = _target(root, name)
    if not any(path.is_relative_to(folder) for folder in _doc_roots(root)):
        raise ValueError("Page is outside the visible wiki")
    for parent in path.parents:
        if parent == root:
            break
        if (parent / ".git").exists():
            raise ValueError("Run Quilt in the page's own checkout")
    if not local_page(name):
        if any(root / guide == path for guide in settings.load(root)["guide"]):
            raise ValueError("Project guides are read-only")
        names = {name: None}
        if not source_file(root, name, missing=True) or not pilot._exclude_ignored(root, names) or not names:
            raise ValueError("Ignored or unavailable wiki page")
        if (root / ".git").exists() and _git(root, "ls-files", "-u", "-z", "--", name):
            raise ValueError("Zuerst den Git-Konflikt dieser Seite auflösen." if settings.load(root)["language"] == "de"
                             else "Resolve the Git conflict on this page first.")
    return path


def _bytes(path):
    if not path.is_file() or path.stat().st_size > MAX_PAGE or path.stat().st_nlink != 1:
        raise ValueError("Expected a single regular wiki file of at most 2 MB")
    with path.open("rb") as stream:
        data = stream.read(MAX_PAGE + 1)
    if len(data) > MAX_PAGE or b"\0" in data:
        raise ValueError("Invalid wiki file")
    data.decode("utf-8-sig")
    return data


def _draft(root, key, file):
    if not isinstance(key, str) or not _ID.fullmatch(key):
        raise ValueError("Use the draft ID returned by quilt edit")
    return _safe(root, _PREFIX + key + "/" + file)


def _resolution(root, key, target, work):
    previous = json.loads(_bytes(_draft(root, key, "meta.json")))
    if (not isinstance(previous, dict) or previous.get("path") != target or previous.get("work") != work
            or not _draft(root, key, "conflict").is_file() or _draft(root, key, "resolved").exists()):
        raise ValueError("Use an open conflict for this page and assignment")


def proposal(root: Path, resolve: str, path: str, work=None) -> str:
    """Recover a conflicting proposal after restart, never an arbitrary draft."""
    root = root.resolve(strict=True)
    path = path.replace("\\", "/").removeprefix("./")
    with project_lock(root):
        _path(root, path)
        _resolution(root, resolve, path, work)
        return _bytes(_draft(root, resolve, "page.md")).decode("utf-8-sig")


def edit(root: Path, name: str, *, work=None, resolve=None, allow_work=True) -> str:
    root = root.resolve(strict=True)
    if work is not None and not allow_work:
        raise ValueError("Work assignments disabled")
    name = name.replace("\\", "/").removeprefix("./")
    with project_lock(root):
        settings.check_private(root)
        path = _path(root, name)
        base = _bytes(path) if path.exists() else None
        if base and _generated(base.decode("utf-8-sig")):
            raise ValueError("Generated page. Change the source and run the project's generator.")
        current = jobs.checkout(root)
        if resolve is not None:
            _resolution(root, resolve, name, work)
        if work is not None:
            jobs.claim(root, work, current, name)
    key = token_hex(8)
    folder = _draft(root, key, "page.md").parent
    folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with (folder.parent / ".gitignore").open("xb") as f:
            f.write(b"*\n")
    except FileExistsError:
        pass
    folder.mkdir(mode=0o700)
    (folder / "base").write_bytes(base or b"")
    meta = {"path": name, "base": _digest(base), "work": work, "checkout": current, "resolve": resolve}
    (folder / "meta.json").write_bytes(json.dumps(meta).encode())
    (folder / "page.md").write_bytes(base or b"")
    return key


def mark_drafts(root, cwd, names):
    """Attribute a published edit only if its draft matches a successful Codex patch."""
    for name in names:
        if not isinstance(name, str) or "drafts" not in name:
            continue
        try:
            path = (root / cwd / name).resolve()
            key = path.parent.name
            if _ID.fullmatch(key) and _draft(root, key, "page.md") == path:
                stamp = _draft(root, key, "codex")
                if not stamp.exists() or stamp.stat().st_nlink == 1:
                    stamp.write_bytes(_digest(_bytes(path)).encode())
        except (ValueError, RuntimeError, OSError):
            continue


def _merge(base, current, draft):
    # Git only sees temporary copies. Its conflict markers never enter the wiki.
    with TemporaryDirectory() as tmp:
        for name, data in [("base", base), ("current", current), ("draft", draft)]:
            (Path(tmp) / name).write_bytes(data)
        try:
            proc = subprocess.run(
                ["git", "merge-file", "-p", "current", "base", "draft"],
                env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
                cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, timeout=1.5)
            if (proc.returncode == 0 and 0 < len(proc.stdout) <= MAX_PAGE
                    and proc.stdout.decode("utf-8-sig").strip()):
                return proc.stdout
        except (OSError, subprocess.SubprocessError, UnicodeError):
            pass
    return None


def save(root: Path, key: str, *, delete=False, move=None, text: str | None = None,
         allow_work=True) -> str:
    root = root.resolve(strict=True)
    with project_lock(root):
        settings.check_private(root)
        page = _draft(root, key, "page.md")
        meta = json.loads(_bytes(_draft(root, key, "meta.json")))
        if not isinstance(meta, dict) or set(meta) not in (
                {"path", "base"}, {"path", "base", "work", "checkout", "resolve"}):
            raise ValueError("Invalid draft metadata")
        target = meta["path"]
        path = _path(root, target)
        checkout = jobs.checkout(root)
        work, resolve = meta.get("work"), meta.get("resolve")
        if work is not None and not allow_work:
            raise ValueError("Work assignments disabled")
        de = settings.load(root)["language"] == "de"

        def conflict():
            marker = _draft(root, key, "conflict")
            if not marker.exists():
                marker.touch(exist_ok=False)
            options = f"--resolve {key}" + (f" --work {work}" if work else "")
            return ValueError(
                f"Konflikt in {target}. Wiki und Entwurf {key} bleiben erhalten. "
                f"Seite mit quilt edit und {options} neu lesen und Änderungen einmal abgleichen." if de else
                f"Conflict in {target}. The wiki and draft {key} are intact. "
                f"Run quilt edit on this page with {options} and reconcile once in the fresh draft.")

        if _draft(root, key, "resolved").exists():
            raise ValueError("Conflict resolved. Original draft retained for comparison only.")
        if _draft(root, key, "conflict").exists():
            raise conflict()
        if resolve is not None:
            _resolution(root, resolve, target, work)
        current = _bytes(path) if path.exists() else None
        base = _bytes(_draft(root, key, "base"))
        if meta["base"] is None and not base:
            base = None
        if _digest(base) != meta["base"]:
            raise ValueError("The original draft snapshot changed. Start a fresh draft.")
        draft = _bytes(page)
        if text is not None:
            if delete or not isinstance(text, str) or not text.strip() or "\0" in text:
                raise ValueError("Expected non-empty Markdown text")
            content = text.encode("utf-8")
            if len(content) > MAX_PAGE:
                raise ValueError("Page exceeds 2 MB")
            if draft != (base or b"") and draft != content:
                raise ValueError("The private draft has changed. Inspect it before saving.")
            if draft != content:
                with NamedTemporaryFile(dir=page.parent, delete=False) as stream:
                    tmp = Path(stream.name)
                    stream.write(content)
                try:
                    if _bytes(page) != draft:
                        raise ValueError("Draft changed while saving.")
                    tmp.replace(page)
                finally:
                    tmp.unlink(missing_ok=True)
                draft = content
        if current and _generated(current.decode("utf-8-sig")):
            raise ValueError("Generated page. Use its generator.")
        if delete and (move is not None or base is None or draft != base):
            raise ValueError("Delete requires an unchanged draft of an existing page.")
        if not delete and not draft.decode("utf-8-sig").strip():
            raise ValueError("Refusing to publish an empty page. Use --delete for an intentional removal.")
        if move is not None and base is None:
            raise ValueError("Only existing pages can move.")
        mode = (path.stat().st_mode & 0o777) if current is not None else 0o600
        if meta.get("checkout", checkout) != checkout:
            raise conflict()
        job = jobs.active(root, work, checkout) if work is not None else None
        result, action = draft, "Saved"
        if current != base:
            if current is None or base is None or move is not None or delete:
                raise conflict()
            if not current or not base:
                raise conflict()
            result = _merge(base, current, draft)
            if result is None:
                raise conflict()
            action = "Merged"
        if move is not None:
            move = move.replace("\\", "/").removeprefix("./")
            dest = _path(root, move)
            if dest.exists() or dest == path:
                raise ValueError("Move target exists. No files changed.")
            plan = {move: (None, draft, mode), target: (current, None, mode)}
            action = "Moved"
        elif delete:
            plan = {target: (current, None, mode)}
            action = "Deleted"
        elif current == result:
            plan, action = {}, "Unchanged"
        else:
            plan = {target: (current, result, mode)}
        if _bytes(page) != draft:
            raise ValueError("Draft changed while saving. Inspect it before saving again.")
        attributed = _draft(root, key, "codex")
        codex = not delete and attributed.is_file() and _bytes(attributed) == _digest(draft).encode()
        source = "codex-hook" if codex else "mcp" if text is not None else "cli"

        def on_applied():
            resolved = _draft(root, resolve, "resolved") if resolve is not None else None
            if resolved:
                resolved.touch(exist_ok=False)
            try:
                if job and plan:
                    jobs.published(root, job, checkout, action, list(plan), source)
            except BaseException:
                if resolved:
                    resolved.unlink()
                raise

        backup = commit_locked(root, plan, backup=bool(plan), on_applied=on_applied)
        if source != "cli" and plan:
            from .hooks import _record
            _record(root, "codex" if codex else "mcp", list(plan))
        # Never replay a completed draft. Only clean up Quilt's own files.
        try:
            _draft(root, key, "meta.json").unlink()
            for item in ("base", "codex"):
                _draft(root, key, item).unlink(missing_ok=True)
            if _bytes(page) == draft:
                page.unlink()
            page.parent.rmdir()
        except (OSError, ValueError):
            pass
    if de:
        action = {"Saved": "Gespeichert", "Merged": "Zusammengeführt", "Moved": "Verschoben",
                  "Deleted": "Gelöscht", "Unchanged": "Unverändert"}[action]
    undo = "Rückgängig mit" if de else "Undo with"
    return f"{action} {move or target}" + (f". {undo} quilt restore {backup}" if backup else "")
