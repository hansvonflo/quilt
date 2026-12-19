"""Checked writes and backups for Quilt setup, migration and wiki edits."""

from datetime import datetime, timezone
from hashlib import sha256
import errno
import json
import os
from pathlib import Path
import re
from secrets import token_hex
import shutil
from tempfile import NamedTemporaryFile

from .core import allowed_path, is_link, local_page
from .locking import project_lock

_TMP = ".quilt-write-", ".tmp"


def _safe(root, name):
    """Check every component, including links inside the backup directory."""
    path = root
    for part in name.split("/"):
        path /= part
        if is_link(path):
            raise ValueError(f"Refusing to write through a link at {name}")
    if not path.resolve().is_relative_to(root):
        raise ValueError(f"Outside the project: {name}")
    return path


def _target(root, name):
    if (not (allowed_path(name) or local_page(name)
             or name in (".quilt/project.toml", ".quilt/local/settings.json"))
            or any(p.endswith((" ", ".")) for p in name.split("/"))):
        raise ValueError(f"Invalid project file: {name}")
    path = _safe(root, name)
    if path.exists() and not path.is_file():
        raise ValueError(f"Expected a regular file: {name}")
    return path


def _read(path):
    return path.read_bytes() if path.exists() else None


def _digest(data):
    return sha256(data).hexdigest() if data is not None else None


def _check(root, name, expected):
    path = _target(root, name)
    if _read(path) != expected:
        raise ValueError(f"{name} changed. Nothing will overwrite the newer copy.")
    return path


def _writable(path, name):
    # Windows cannot replace a read-only file. Fail before any temporary file or backup.
    if path.exists() and not os.access(path, os.W_OK):
        raise PermissionError(f"{name} is read-only. Remove the write protection and try again.")


def _long(error, *paths):
    """Without long path support Windows reports a missing folder or WinError 206."""
    longest = max((len(str(p)) for p in paths), default=0)
    if os.name == "nt" and isinstance(error, FileNotFoundError) and longest >= 248:
        error = OSError(f"Project path is too long for Windows ({longest} characters needed, 259 allowed). "
                        "Move the project to a shorter folder or enable Windows long paths.")
        error.errno = errno.ENAMETOOLONG
        return error
    return None


def _discard(tmp):
    # Unlink first. On POSIX the temporary name can be a hard link to the new page,
    # and a chmod would change the page's permissions too.
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        if os.name == "nt":  # Windows refuses to delete a read-only file.
            try:
                tmp.chmod(0o600)
                tmp.unlink()
            except OSError:
                pass  # The next write in this folder removes it.


def _sweep(folder):
    """Writers hold the project lock, so older temporary files are crash remnants."""
    try:
        for tmp in folder.glob(_TMP[0] + "*" + _TMP[1]):
            if tmp.is_file() and not is_link(tmp):
                _discard(tmp)
    except OSError:
        pass


def _write(root, name, before, after, mode):
    path = _check(root, name, before)
    if after is None:
        path.unlink()
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        file = NamedTemporaryFile(dir=path.parent, prefix=_TMP[0], suffix=_TMP[1], delete=False)
    except OSError as error:
        raise _long(error, path.parent / (_TMP[0] + "12345678" + _TMP[1]), path) or error
    tmp = Path(file.name)
    try:
        with file:
            file.write(after)
        tmp.chmod(mode)
        _check(root, name, before)
        if before is None:
            # Both operations fail if a new file appeared after our last check.
            if os.name == "nt":
                os.rename(tmp, path)
            else:
                os.link(tmp, path)
        else:
            os.replace(tmp, path)
    finally:
        _discard(tmp)


def _commit(root, plan, on_applied=None):
    applied = []
    try:
        for name, (old, new, mode) in plan.items():
            _write(root, name, old, new, mode)
            applied.append(name)
        if on_applied is not None:
            on_applied()  # A failed job journal update must also roll back the pages.
    except BaseException as error:
        conflicts = []
        for name in reversed(applied):
            old, new, mode = plan[name]
            try:
                _write(root, name, new, old, mode)
            except (OSError, ValueError):
                conflicts.append(name)
        if conflicts:
            raise ValueError("Rollback could not restore " + ", ".join(conflicts)) from error
        raise
    for folder in {(root / name).parent for name in plan}:
        _sweep(folder)  # Once per folder. A sweep per file is quadratic for large imports.


def _save(root, plan):
    key = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + token_hex(4)
    folder = _safe(root, ".quilt/local/backups/" + key)
    made = False
    try:
        folder.mkdir(mode=0o700, parents=True)
        made = True
        # Backups must stay ignored even if the project's original .gitignore is restored.
        (folder / ".gitignore").write_bytes(b"*\n")
        manifest = {}
        for name, (old, new, mode) in plan.items():
            if old is not None:
                dest = folder / "originals" / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(old)
            manifest[name] = {"before": _digest(old), "after": _digest(new), "mode": mode}
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    except BaseException as error:
        if made:  # Nothing was committed yet. A partial backup would only confuse the history.
            shutil.rmtree(folder, ignore_errors=True)
        raise _long(error, *(folder / "originals" / name for name in plan)) or error
    return key


def apply_changes(root: Path, changes: dict[str, tuple[bytes, bytes]], *,
                  backup: bool = False, existing: set[str] | None = None) -> str | None:
    """Empty bytes mean absent, except for old empty files listed in existing."""
    root = root.resolve(strict=True)
    plan = {}
    for name, (old, new) in changes.items():
        before = old if old or (existing and name in existing) else None
        path = _check(root, name, before)
        if before != (new or None):
            mode = (path.stat().st_mode & 0o777) if before is not None else 0o600
            plan[name] = (before, new or None, mode)
    if not plan:
        return None
    if backup:
        _safe(root, ".quilt/local/backups")
    with project_lock(root):
        return commit_locked(root, plan, backup=backup)


def commit_locked(root, plan, *, backup, on_applied=None):
    """Caller holds project_lock. Recheck after waiting for any other writer."""
    for name, (old, _, _) in plan.items():
        _writable(_check(root, name, old), name)
    key = _save(root, plan) if backup else None
    try:
        _commit(root, plan, on_applied)
    except BaseException:
        if key and _unchanged(root, plan):
            shutil.rmtree(_safe(root, ".quilt/local/backups/" + key), ignore_errors=True)
        raise
    return key


def _unchanged(root, plan):
    """A failed commit keeps its backup unless every file is provably back in its saved state."""
    try:
        return all(_read(_target(root, name)) == old for name, (old, _, _) in plan.items())
    except (OSError, ValueError):
        return False


def restore_backup(root: Path, name: str) -> list[str]:
    """Restore a complete local backup only while all saved versions still match."""
    root = root.resolve(strict=True)
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}", name):
        raise ValueError("Invalid backup ID")
    prefix = ".quilt/local/backups/" + name + "/"
    manifest = json.loads(_safe(root, prefix + "manifest.json").read_bytes())
    if not isinstance(manifest, dict):
        raise ValueError("Invalid backup manifest")
    plan = {}
    for rel, item in manifest.items():
        current = _read(_target(root, rel))
        if not isinstance(item, dict) or set(item) != {"before", "after", "mode"}:
            raise ValueError("Invalid backup entry")
        mode = item["mode"]
        if not isinstance(mode, int) or not 0 <= mode <= 0o777:
            raise ValueError("Invalid backup file permissions")
        if _digest(current) != item["after"]:
            raise ValueError(f"{rel} changed since that operation. Restore canceled.")
        original = None
        if item["before"] is not None:
            original = _safe(root, prefix + "originals/" + rel).read_bytes()
            if _digest(original) != item["before"]:
                raise ValueError(f"Damaged backup for {rel}")
        plan[rel] = (current, original, mode)
    with project_lock(root):
        commit_locked(root, plan, backup=False)
    return list(plan)
