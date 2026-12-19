"""Codex preflight for direct wiki writes. No shell inspection or patch logging."""

import os
from pathlib import Path, PureWindowsPath
import re

from .core import is_doc, is_local
from .safety import _safe
from .settings import load


_HEADER = re.compile(r"\*\*\*[ \t]+(Add File|Update File|Delete File|Move to):[ \t]*(.+)")
_DRAFT = re.compile(r"\.quilt/local/drafts/[0-9a-f]{16}/page\.md")
_REASON = ("Quilt protects live wiki pages and local state. Run quilt edit docs/page.md "
           "with the intended wiki path. Use apply_patch only to update the returned "
           ".quilt/local/drafts/<id>/page.md, then run quilt save <id>. "
           "Submit code changes separately. If Quilt cannot edit this path, "
           "report it without retrying or bypassing the guard.")


def _headers(patch):
    """Ignore diff content, including context lines that look like headers."""
    indent = ""
    first = patch.partition("\n")[0]
    if first.strip() == "*** Begin Patch":
        indent = first[:len(first) - len(first.lstrip())]
    updating = False
    in_hunk = False
    for line in patch.split("\n"):
        line = line.removeprefix(indent)
        if updating and line.startswith(("@@", "+", "-")):
            in_hunk = True
        if in_hunk and line.startswith(" "):
            continue
        if line.strip() == "*** End of File":
            in_hunk = False
        if match := _HEADER.fullmatch(line.strip()):
            op, name = match.groups()
            updating = op in ("Update File", "Move to")
            in_hunk = False
            yield op, name.strip().replace("\\", "/")


def _join(base, name):
    name = name.replace("\\", "/").removeprefix("//?/")
    # A foreign drive must not become a relative folder on POSIX.
    if os.name != "nt" and PureWindowsPath(name).drive:
        return None
    if base is None:
        return Path(name) if Path(name).is_absolute() else None
    return base / name


def _blocked(root, path, op):
    # Check both spellings: a link can point into the wiki or out of it.
    if path is None or path.drive.lower() != root.drive.lower():
        return False
    lexical = Path(os.path.abspath(path))
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError, ValueError):
        resolved = None
    for candidate in {lexical, resolved}:
        if candidate is None or not candidate.is_relative_to(root):
            continue
        rel = candidate.relative_to(root)
        # Win32 also accepts trailing dots/spaces and alternate data streams.
        parts = [p.partition(":")[0].rstrip(" .").lower() for p in rel.parts]
        if is_doc("/".join(parts)) and not is_local(root):
            return True
        if ".quilt" in parts:
            if op != "Update File" or lexical != resolved or not _DRAFT.fullmatch(rel.as_posix()):
                return True
            try:
                page = _safe(root, rel.as_posix())
                return not page.is_file() or page.stat().st_nlink != 1
            except (OSError, RuntimeError, ValueError):
                return True
    return False


def guard_patch(root: Path, payload: dict) -> str | None:
    """Reject the entire patch when any source or destination is protected."""
    if (payload.get("tool_name") != "apply_patch"
            or payload.get("hook_event_name", "PreToolUse") != "PreToolUse"):
        return None
    data = payload.get("tool_input")
    patch = data.get("command") if isinstance(data, dict) else data
    if not isinstance(patch, str):
        return None
    root = root.resolve()
    sample = ".quilt/wiki/page.md" if is_local(root) else "docs/page.md"
    reason = (f"Quilt schützt veröffentlichte Seiten und lokale Daten. Starte quilt edit {sample} "
              "mit dem gewünschten Pfad. Bearbeite mit apply_patch nur den zurückgegebenen "
              "Entwurf .quilt/local/drafts/<id>/page.md und veröffentliche ihn mit quilt save <id>. "
              "Reiche Projektänderungen getrennt ein."
              if load(root)["language"] == "de" else _REASON.replace("docs/page.md", sample))
    cwd = payload.get("cwd") or "."
    base = _join(root, cwd) if isinstance(cwd, str) else root
    source = None
    for op, name in _headers(patch):
        if op == "Move to" and source is not None:
            # Even an otherwise editable draft cannot move. Check a bare new
            # filename against the original directory as well as the tool cwd.
            if _blocked(root, source, op):
                return reason
            if "/" not in name and _blocked(root, source.parent / name, op):
                return reason
        path = _join(base, name)
        if _blocked(root, path, op):
            return reason
        source = path if op == "Update File" else None
    return None
