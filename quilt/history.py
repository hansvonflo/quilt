"""Restore one published local article from its existing checked backups."""
from pathlib import Path
import json
import re

from .core import page_paths
from .settings import configured
from .editor import _path, _bytes
from .locking import project_lock
from .safety import _digest, _safe, commit_locked

_BACKUPS = ".quilt/local/backups/"
_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}")


def _article(root, name):
    if not configured(root) or name not in page_paths(root):
        raise ValueError("Only published wiki articles have restorable versions")
    return _path(root, name)


def _version(root, name, key):
    if not isinstance(key, str) or not _ID.fullmatch(key):
        raise ValueError("Invalid version")
    base = _BACKUPS + key + "/"
    original = _safe(root, base + "originals/" + name)
    data = _bytes(original)
    meta = json.loads(_bytes(_safe(root, base + "manifest.json")))
    if _digest(data) != meta[name]["before"] or not data.decode("utf-8-sig").strip():
        raise ValueError("Cannot verify this version")
    return data


def versions(root: Path, name: str) -> list:
    _article(root, name)
    folder = _safe(root, _BACKUPS.rstrip("/"))
    if not folder.is_dir():
        return []
    entries = []
    for path in folder.iterdir():
        if not _ID.fullmatch(path.name):
            continue
        try:
            original = _safe(root, _BACKUPS + path.name + "/originals/" + name)
            if original.is_file():
                entries.append((original.stat().st_mtime_ns, path.name))
        except (OSError, ValueError):
            continue
    result = []
    size = 0
    for stamp, key in sorted(entries, reverse=True):
        try:
            data = _version(root, name, key)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        # The reader translates by kind. The English label stays for older clients.
        result.append({"id": key, "time": stamp / 1e9, "kind": "backup", "agent": "Local backup",
                       "text": data.decode("utf-8-sig")})
        size += len(data)
        if len(result) >= 100 or size >= 8_000_000:
            break
    return result


def restore(root: Path, name: str, key: str, current: str) -> str:
    """Never replay an entire migration or overwrite edits made after the preview."""
    with project_lock(root):
        path = _article(root, name)
        before = _bytes(path)
        if before.decode("utf-8-sig") != current:
            raise ValueError("The page changed. Refresh and compare it again.")
        data = _version(root, name, key)
        if data != before:
            commit_locked(root, {name: (before, data, path.stat().st_mode & 0o777)}, backup=True)
        return data.decode("utf-8-sig")
