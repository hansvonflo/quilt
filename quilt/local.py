"""Per-project preferences, imported media and a disposable SQLite search index."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile
import time
import unicodedata

from .core import LOCAL_WIKI, allowed_path, is_link, is_local, pages, owners, source_file, _DEVICE
from .locking import project_lock
from .quality import _read, fold, unfold
from .safety import _safe
from .settings import accepts, check_private, configured, load

MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".webp": "image/webp", ".gif": "image/gif", ".mp4": "video/mp4",
         ".webm": "video/webm", ".mp3": "audio/mpeg", ".wav": "audio/wav",
         ".ogg": "audio/ogg"}
_MAX_MEDIA = 512 * 1024 * 1024
_THEME = ".quilt/theme.json"


def _local_file(root: Path, rel: str) -> Path:
    if not configured(root):
        raise ValueError("This operation needs an initialized project")
    path = _safe(root, rel)
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("Expected a regular local file")
    return path


def media_path(root: Path, ref: str) -> Path:
    """Only serve imported files, never a path relative to the project itself."""
    if not isinstance(ref, str):
        raise ValueError("Invalid asset")
    ref = ref.removeprefix(".quilt/")
    name = ref.removeprefix("assets/")
    if (not ref.startswith("assets/") or "/" in name or not allowed_path(name)
            or name.startswith(".") or _DEVICE.fullmatch(name) or Path(name).suffix.lower() not in MEDIA):
        raise ValueError("Use assets/filename with a supported media extension")
    path = _local_file(root, ".quilt/" + ref)
    if not path.is_file() or not 0 < path.stat().st_size <= _MAX_MEDIA:
        raise ValueError("Asset unavailable")
    return path


def list_assets(root: Path) -> list[str]:
    folder = _safe(root, ".quilt/assets")
    if not configured(root) or not folder.is_dir():
        return []
    result = []
    for path in folder.iterdir():
        ref = "assets/" + path.name
        try:
            media_path(root, ref)
        except (ValueError, OSError):
            continue
        result.append(ref)
    return sorted(result)


def _looks_like_media(suffix, header):
    if suffix in (".webp", ".wav"):
        return header[:4] == b"RIFF" and header[8:12] == (b"WEBP" if suffix == ".webp" else b"WAVE")
    if suffix == ".mp4":
        return header[4:8] == b"ftyp"
    if suffix == ".mp3":
        return header[:3] == b"ID3" or (len(header) > 1 and header[0] == 255 and header[1] >= 224)
    return header.startswith({".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff",
                              ".jpeg": b"\xff\xd8\xff", ".gif": b"GIF8",
                              ".webm": b"\x1aE\xdf\xa3", ".ogg": b"OggS"}[suffix])


def add_asset(root: Path, source: str) -> str:
    """Copy an explicit project asset once. Content hashes keep old references stable."""
    if not isinstance(source, str):
        raise ValueError("Expected a project-relative media path")
    name = source.replace("\\", "/").removeprefix("./")
    suffix = Path(name).suffix.lower()
    if (not configured(root) or not allowed_path(name) or suffix not in MEDIA
            or any(p.startswith(".") or p.endswith((" ", ".")) or _DEVICE.fullmatch(p)
                   for p in name.split("/"))):
        raise ValueError("Use a non-hidden project image, audio file or video")
    from .pilot import _exclude_ignored
    files = {name: None}
    if (not accepts(load(root), name) or not source_file(root, name)
            or not _exclude_ignored(root, files) or not files):
        raise ValueError("Media outside the project scope")
    origin = _safe(root, name)
    if not origin.is_file() or origin.stat().st_nlink != 1 or origin.stat().st_size > _MAX_MEDIA:
        raise ValueError("Use a single regular media file up to 512 MiB")
    check_private(root)
    with project_lock(root):
        folder = _safe(root, ".quilt/assets")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    digest = hashlib.sha256()
    temp = None
    try:
        with origin.open("rb") as src, NamedTemporaryFile(dir=folder, delete=False) as out:
            temp = Path(out.name)
            if not _looks_like_media(suffix, src.read(32)):
                raise ValueError("File content does not match the media extension")
            src.seek(0)
            while chunk := src.read(1024 * 1024):
                if out.tell() + len(chunk) > _MAX_MEDIA:
                    raise ValueError("Media file exceeds 512 MiB")
                digest.update(chunk)
                out.write(chunk)
        filename = digest.hexdigest()[:24] + suffix
        with project_lock(root):
            dest = _local_file(root, ".quilt/assets/" + filename)
            if not dest.exists():
                temp.replace(dest)
        return "assets/" + filename
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def _validate_theme(root, settings):
    if not isinstance(settings, dict):
        raise ValueError("Expected a theme object")
    for key, value in settings.items():
        if not isinstance(value, str) or not value.isprintable():
            raise ValueError("Use plain text for theme values")
        if key in ("accent", "accentDark"):
            if not re.fullmatch(r"#[a-fA-F0-9]{6}", value):
                raise ValueError("Use #rrggbb for accent colors")
        elif key in ("name", "description"):
            if not value.strip() or len(value) > (60 if key == "name" else 240):
                raise ValueError("Use a short name (60 characters) and description (240)")
        elif key == "style":
            if value not in ("modern", "classic", "editorial"):
                raise ValueError("Choose modern, classic or editorial")
        elif key == "logo":
            if not value.startswith("assets/") or not MEDIA[media_path(root, value).suffix.lower()].startswith("image/"):
                raise ValueError("Use a local image returned by quilt_assets")
        else:
            raise ValueError("Unknown theme field")
    return settings


def get_theme(root: Path) -> dict:
    try:
        path = _local_file(root, _THEME)
        if path.is_file() and path.stat().st_size <= 8192:
            data = json.loads(path.read_bytes())
            if isinstance(data, dict) and "logo" in data:
                try:
                    media_path(root, data["logo"])
                except (ValueError, OSError):
                    data.pop("logo")
            return _validate_theme(root, data)
    except (ValueError, OSError, RuntimeError):
        pass
    return {}


def set_theme(root: Path, settings: dict) -> dict:
    if not configured(root) or not isinstance(settings, dict):
        raise ValueError("Expected theme settings in an initialized project")
    check_private(root)
    with project_lock(root):
        target = _local_file(root, _THEME)
        theme = get_theme(root)
        for key, value in settings.items():
            if value is None and key in ("name", "description", "style", "accent", "accentDark", "logo"):
                theme.pop(key, None)
            else:
                theme[key] = value
        _validate_theme(root, theme)
        data = (json.dumps(theme, ensure_ascii=False, indent=2) + "\n").encode()
        with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(data)
        try:
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
    return theme


def _search_text(root, name):
    text = _read(root, name) or ""
    # The reader hides every comment: mappings, sections, credits and source snapshots.
    # Only a block comment runs to the end unclosed. Inline `<!--` in code stays visible text.
    text = re.sub(r"^ {0,3}<!--(?:.*?-->|.*)|<!--.*?-->", " ", text, flags=re.S | re.M)
    return unicodedata.normalize("NFC", " ".join(text.split()))


def _stamp(path):
    """Stat data identify unchanged text. A write in the same clock tick may keep size and time."""
    info = path.lstat()
    if abs(time.time_ns() - info.st_mtime_ns) < 2_000_000_000:
        return None
    return f"2:{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}:{info.st_ino}:{info.st_nlink}"


def _changed(root, index, stamps):
    for page in index:
        name = page["path"]
        try:
            stamp = _stamp(root / name)
        except OSError:
            stamp = None
        if stamp is None or stamps.get(name) != stamp:
            yield name, stamp or "", _search_text(root, name)


_PRIVATE = {}
_MEMORY = {}
# Stat stamps miss an edit that keeps size and modification time. Reread every page at
# the first search of a process and then at least this often.
_VERIFY = 600
_VERIFIED = {}


def _due(root) -> bool:
    now = time.monotonic()
    if now - _VERIFIED.get(root, -_VERIFY) < _VERIFY:
        return False
    _VERIFIED[root] = now
    return True


def _check_private(root):
    # git ls-files costs a process per query. Its answer only changes with the Git index.
    try:
        git = root / ".git"
        key = git.is_dir() and not is_link(git) and (_stamp(git / "index"), _stamp(root / ".quilt/.gitignore"))
    except OSError:
        key = None
    if not key or None in key or _PRIVATE.get(root) != key:
        _PRIVATE.pop(root, None)
        check_private(root)
        if key and None not in key:
            _PRIVATE[root] = key


def _index(root, index):
    names = {page["path"] for page in index}
    if not is_local(root):
        # Keep Classic browsing free of cache writes, including multi-project searches.
        # Concurrent reader threads only ever see a complete, never mutated cache.
        old = {} if _due(root) else _MEMORY.get(root, {})
        cache = {name: old[name] for name in names if name in old}
        for name, stamp, body in _changed(root, index, {k: v[0] for k, v in cache.items()}):
            cache[name] = stamp, body
        _MEMORY[root] = cache
        return {name: cache[name][1] for name in names}
    _check_private(root)
    path = _local_file(root, ".quilt/local/quilt.db")
    for suffix in ("-journal", "-wal", "-shm"):
        _local_file(root, ".quilt/local/quilt.db" + suffix)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=1.5)) as db, db:
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("CREATE TABLE IF NOT EXISTS pages(path TEXT PRIMARY KEY, stamp TEXT, body TEXT)")
        stamps = dict(db.execute("SELECT path,stamp FROM pages"))
        known = {} if _due(root) else stamps
        db.executemany("INSERT OR REPLACE INTO pages VALUES (?,?,?)", _changed(root, index, known))
        db.executemany("DELETE FROM pages WHERE path=?", ((name,) for name in stamps.keys() - names))
        return dict(db.execute("SELECT path,body FROM pages"))


def _snippet(body, folded, words):
    pos = unfold(body, folded, min((folded.index(w) for w in words if w in folded), default=0))
    start = max(0, pos - 55)
    if start:
        start = body.find(" ", start, pos) + 1 or start
    end = min(len(body), start + 190)
    if end < len(body) and (space := body.rfind(" ", pos, end + 1)) > pos:
        end = space
    return ("…" if start else "") + body[start:end].strip() + ("…" if end < len(body) else "")


def search(root: Path, query: str = "") -> list[dict]:
    """Prefer source owners, then titles and sections. Match all words in any order."""
    if not isinstance(query, str) or len(query) > 512:
        raise ValueError("Use a short search query")
    index = pages(root)
    words = [w.strip(".,:;!?`'\"()") or w for w in fold(query).split()][:16]
    direct = owners(index, query.strip().replace("\\", "/").removeprefix("./"))
    try:
        bodies = _index(root, index)
    except (OSError, sqlite3.Error, ValueError):
        bodies = None
    results = []
    for p in index:
        name = p["path"]
        try:
            body = bodies[name] if bodies is not None else _search_text(root, name)
        except OSError:
            continue
        title = fold(p["title"])
        # Mappings and the sidebar group stay searchable through metadata, out of snippets.
        meta = fold(" ".join([title, name, p.get("section", ""), *p["covers"], *p.get("sections", [])]))
        folded = body.casefold()
        if p in direct:
            rank = 0
        elif all(w in title for w in words):
            rank = 1
        elif all(w in meta for w in words):
            rank = 2
        elif all(w in meta or w in folded for w in words):
            rank = 3
        else:
            continue
        # The generated overview repeats every lead. Prefer the article at the same rank.
        overview = name.casefold() in ("docs/index.md", LOCAL_WIKI + "index.md")
        results.append(((rank, overview), dict(p, snippet=_snippet(body, folded, words))))
    if not results and len(words) >= 2:
        # A task often includes words absent from the article, e.g. a consumer name.
        from .context import _clip, select
        by_name = {p["path"]: p for p in index}
        return [dict(by_name[item["path"]], snippet=_clip(item["excerpt"], 190))
                for item in select(root, query, limit=10, budget=4000, index=index)["pages"]
                if item["path"] in by_name]
    return [item for _, item in sorted(results, key=lambda pair: pair[0])]
