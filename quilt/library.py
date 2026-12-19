"""User-local pointers to Quilt projects. The projects own all wiki content."""
from __future__ import annotations

from hashlib import blake2b, sha256
import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile
import time

from .core import _SKIP, _doc_roots, is_link, is_local, page_paths
from .local import get_theme
from .settings import configured

_KEY = re.compile(r"[0-9a-f]{64}")
_MAX_RECORD = 16_384
_EPOCH_LIMIT = 253_402_300_800  # First second beyond year 9999.
_RECOUNT = 60  # Seconds. Covers what listings cannot show, such as global Git excludes.
_counts: dict[Path, tuple[str, int, float]] = {}


def _absolute(path: Path) -> bool:
    # Never probe UNC paths or Windows device namespaces from a saved entry.
    return (path.is_absolute() and ".." not in path.parts
            and (os.name != "nt" or bool(re.fullmatch(r"[a-zA-Z]:", path.drive)))
            and not any(ord(c) < 32 for c in str(path)))


def windows_data() -> Path:
    """Keep the CLI and desktop on the same persistent per-user data path."""
    location = os.environ.get("LOCALAPPDATA")
    if location and not Path(location).name.casefold().startswith("#!sandbox."):
        return Path(location)
    return Path.home() / "AppData/Local"


def _directory() -> Path:
    if "QUILT_LIBRARY_DIR" in os.environ:
        path = Path(os.environ["QUILT_LIBRARY_DIR"])
    elif os.name == "nt":
        path = windows_data() / "Quilt/Projects"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", ""))
        path = (base if base.is_absolute() else Path.home() / ".local/share") / "quilt/projects"
    if not _absolute(path) or is_link(path):
        raise ValueError("Invalid or redirected Quilt library folder")
    # On Windows non-strict realpath can join a stale missing suffix to a
    # folder another process just created. Resolve only existing ancestors.
    for candidate in (path, *path.parents):
        try:
            resolved = candidate.resolve(strict=True)
        except FileNotFoundError:
            continue
        if resolved != candidate:
            raise ValueError("Invalid or redirected Quilt library folder")
        break
    return path


def _id(root: Path) -> str:
    return sha256(os.path.normcase(str(root)).encode()).hexdigest()


def _available(root: Path) -> bool:
    try:
        return (_absolute(root) and not is_link(root) and root.resolve(strict=True) == root
                and configured(root)
                and (not is_local(root) or (root / ".quilt/project.toml").stat().st_nlink == 1)
                and not is_link(root / ".quilt/wiki"))
    except (OSError, RuntimeError):
        return False


def _record_path(folder: Path, key: str) -> Path:
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ValueError("Invalid Quilt project ID")
    return folder / (key + ".json")


def _during_updates(operation, *args):
    """Windows can deny an open or replace while another process reads the pointer."""
    for attempt in range(5):
        try:
            return operation(*args)
        except PermissionError:
            if os.name != "nt" or attempt == 4:
                raise
            time.sleep(.005 * (2 ** attempt))


def _read(path: Path) -> tuple[Path, float]:
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_size > _MAX_RECORD or is_link(path)):
        raise ValueError("Invalid Quilt library file")
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or not isinstance(data.get("path"), str):
        raise ValueError("Invalid Quilt library entry")
    root, opened = Path(data["path"]), data.get("opened")
    if (str(root) != data["path"] or not _absolute(root) or _id(root) != path.stem
            or type(opened) not in (int, float) or not 0 <= opened < _EPOCH_LIMIT):
        raise ValueError("Invalid Quilt library entry")
    return root, opened


def register(root: Path) -> str:
    """Atomically refresh one project without rewriting concurrent registrations."""
    root = root.absolute()
    if not _available(root):
        raise ValueError("Choose an initialized Quilt project")
    key = _id(root)
    folder = _directory()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if is_link(folder) or folder.resolve(strict=True) != folder:
        raise ValueError("Invalid or redirected Quilt library folder")
    path = _record_path(folder, key)
    try:
        _during_updates(_read, path)
    except FileNotFoundError:
        pass
    data = json.dumps({"path": str(root), "opened": time.time()}, ensure_ascii=False).encode()
    if len(data) > _MAX_RECORD:
        raise ValueError("Project path too long")
    file = NamedTemporaryFile(dir=folder, delete=False)
    temp = Path(file.name)
    try:
        with file:
            file.write(data)
        _during_updates(temp.replace, path)
    finally:
        temp.unlink(missing_ok=True)
    return key


def forget(key: str) -> None:
    """Only remove a matching pointer, even when its project is offline."""
    path = _record_path(_directory(), key)
    try:
        _during_updates(_read, path)
        _during_updates(path.unlink)
    except FileNotFoundError:
        return


def lookup(key: str) -> Path:
    """Revalidate the selected project at the time it is opened."""
    try:
        root, _ = _during_updates(_read, _record_path(_directory(), key))
    except (OSError, ValueError, RuntimeError) as exc:
        raise ValueError("Unknown Quilt project") from exc
    if not _available(root):
        raise ValueError("Quilt project unavailable")
    return root


def _listing(root: Path) -> str:
    """Fingerprint page folders and ignore files from directory listings alone."""
    digest = blake2b(digest_size=16)
    folders = sorted(_doc_roots(root))
    rules = {root / ".git/info/exclude", root / ".git/config"}
    for folder in folders:
        rules.update(parent / ".gitignore" for parent in folder.parents if parent.is_relative_to(root))
    for path in sorted(rules) + folders:
        try:
            info = path.lstat()
            digest.update(repr((str(path), info.st_mode, info.st_size, info.st_mtime_ns,
                                getattr(info, "st_file_attributes", 0))).encode())
        except OSError:
            digest.update(repr((str(path), None)).encode())
    pending = folders[::-1]
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as entries:
                found = sorted(entries, key=lambda entry: entry.name)
        except OSError as exc:
            digest.update(repr((folder, type(exc).__name__)).encode())
            continue
        digest.update(repr(folder).encode())
        for entry in found:
            try:
                # Windows answers from the directory listing, without opening each page.
                info = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            flags = getattr(info, "st_file_attributes", 0)
            digest.update(repr((entry.name, info.st_mode, info.st_size, info.st_mtime_ns,
                                info.st_ctime_ns, info.st_nlink, flags)).encode())
            if (stat.S_ISDIR(info.st_mode) and not flags & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    and not entry.name.startswith(".") and entry.name.lower() not in _SKIP):
                pending.append(Path(entry.path))
    return digest.hexdigest()


def _pages(root: Path) -> int:
    """The library polls. Repeat the page checks and Git only after a listing changed."""
    stamp, now = _listing(root), time.monotonic()
    cached = _counts.get(root)
    if cached and cached[0] == stamp and now - cached[2] < _RECOUNT:
        return cached[1]
    count = sum(1 for _ in page_paths(root))
    _counts[root] = (stamp, count, now)
    return count


def projects() -> list[dict]:
    folder = _directory()
    result = []
    for path in folder.glob("*.json"):
        if not _KEY.fullmatch(path.stem):
            continue
        try:
            root, opened = _during_updates(_read, path)
        except (OSError, ValueError, RuntimeError):
            continue
        available = _available(root)
        theme = get_theme(root) if available else {}
        result.append({
            "id": path.stem, "path": str(root), "opened": opened, "available": available,
            "name": theme.get("name", root.name or str(root)),
            "description": theme.get("description", ""),
            "accent": theme.get("accent"), "logo": theme.get("logo"),
            "pages": _pages(root) if available else 0,
        })
    return sorted(result, key=lambda item: (-item["opened"], item["id"]))
