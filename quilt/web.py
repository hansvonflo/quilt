"""Loopback reader with conditional editing and restore for published wiki pages."""
from __future__ import annotations

from hashlib import blake2b
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import threading
import tomllib
from urllib.parse import parse_qs, urlsplit
import webbrowser

from . import dependencies, evidence, pilot, settings, status as dashboard
from .changes import changes_and_commits, file_diff
from .core import (LOCAL_WIKI, MAX_PAGE, _SKIP, _doc_roots, allowed_path, article_header,
                   article_info, is_link, is_local, local_page, pages, read_page, review, visible_lines)
from .quality import _read, _targets
from .hooks import recent_activity
from .local import get_theme, media_path, MEDIA, search
from .history import versions, restore
from .locking import project_lock
from .migration import _generated
from .safety import _digest, commit_locked

_STATIC = files("quilt").joinpath("static")
_ASSETS = {"": "text/html", "style.css": "text/css", "app.js": "text/javascript",
           "articles.js": "text/javascript", "articles.css": "text/css",
           "marked.js": "text/javascript", "logo.svg": "image/svg+xml", "logo.png": "image/png",
           "icon.png": "image/png"}
_LIBRARY_ASSETS = {"": "text/html", "library.css": "text/css", "library.js": "text/javascript",
                   "logo.png": "image/png", "icon.png": "image/png"}


def workspace(folders: list[Path]) -> dict[str, Path]:
    """Only explicit roots and a local, ignored workspace file can add checkouts."""
    roots = {}

    def add(alias: str, folder: Path):
        if not alias or any(c in alias for c in "/\\:#?") or not alias.isprintable():
            raise ValueError("Use simple repository aliases")
        if folder in roots.values():
            return
        if alias in roots:
            raise ValueError(f"Duplicate repository name {alias}. Use local aliases.")
        roots[alias] = folder

    for folder in folders:
        root = folder.expanduser().resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Pass a project folder")
        local = root / ".quilt.local.toml"
        if len(folders) != 1 or is_local(root) or not local.is_file():
            add(root.name, root)
            continue
        if is_link(local) or local.stat().st_nlink != 1 or local.stat().st_size > 256_000:
            raise ValueError("Invalid workspace link")
        if (root / ".git").exists():
            from .changes import _git
            if _git(root, "ls-files", "-z", "--", local.name):
                raise ValueError("Keep the workspace file private and untracked")
        with local.open("rb") as f:
            config = tomllib.load(f).get("repositories", {})
        if not isinstance(config, dict):
            raise ValueError("Expected a [repositories] table")
        if not config or (root / ".git").exists() or (root / "docs").exists():
            add(root.name, root)
        for alias, value in config.items():
            if not isinstance(value, str) or not value:
                raise ValueError(f"Invalid folder for {alias}")
            target = Path(os.path.abspath(root / value))
            if ((os.name == "nt" and not re.fullmatch(r"[a-zA-Z]:", target.drive))
                    or target == Path.home() or not target.name or is_link(target)
                    or target.resolve() != target):
                raise ValueError("Use direct local project folders")
            add(alias, target)
    return roots


def _index_order(root):
    """For larger wikis, follow the order and section names of the main index."""
    index = pages(root)
    local = is_local(root)
    hub = LOCAL_WIKI + "index.md" if local else "docs/index.md"
    if not index or (len(index) < 14 and not local) or index[0]["path"] != hub:
        return index
    try:
        text = _read(root, hub)
    except OSError:
        return index
    remaining = {page["path"]: page for page in index[1:]}
    groups, folders = {}, {}
    heading = ""
    for line in visible_lines((text or "").splitlines()):
        if not line:
            continue
        if re.match(r"^#\s", line):
            heading = ""
        elif match := re.match(r"^##\s+(.+)", line):
            heading = re.sub(r"\s+#+$", "", match[1])[:140]
        elif heading:
            for path in _targets(hub, line):
                if path in remaining:
                    groups.setdefault(heading, []).append(remaining.pop(path))
                    if path.endswith("/index.md"):
                        folders[PurePosixPath(path).parent] = heading
    if not groups:
        return index
    for path, page in remaining.items():
        group = next((folders[p] for p in PurePosixPath(path).parents if p in folders), "More pages")
        groups.setdefault(group, []).append(page)
    return [index[0], *(dict(page, group=group) for group, items in groups.items() for page in items)]


def _navigation(root):
    """Keep the hub order, grouping explicitly classified pages under their own sections."""
    index = _index_order(root)
    if not any(page.get("section") and not page.get("guide") for page in index):
        return index
    result, groups = [], {}
    for page in index:
        if page["path"] in ("docs/index.md", LOCAL_WIKI + "index.md"):
            result.append(page)
            continue
        section = page.get("section") if not page.get("guide") else None
        group = section or page.get("group", "More pages")
        groups.setdefault(group, []).append(dict(page, group=group))
    return result + [page for group in groups.values() for page in group]


_SNAPSHOT = re.compile(r"(?:\n\n)?<!-- source snapshot [a-f0-9]{64} -->\n?\Z")
_IMPORT_STAMP = re.compile(r"<!-- Imported from [^<>]+ · SHA-256 [a-f0-9]{64} -->")


def _docs_only(root):
    config = settings.load(root)
    return is_local(root) and not config["agents"] and config["exclude"] == ["**"]


def _may_edit(root, name):
    # Standalone projects have no agent. A deliberately read-only policy still wins.
    return (local_page(name) and is_local(root) and settings.configured(root)
            and "edit" in settings.load(root)["allow"])


def _may_restore(root):
    # Restore also serves Classic pages, but the same read-only policy wins.
    return settings.configured(root) and "edit" in settings.load(root)["allow"]


def _failure(root, name, error):
    """Name write protection precisely. Other failures may succeed after a refresh."""
    if (isinstance(error, PermissionError) and root is not None and isinstance(name, str)
            and (allowed_path(name) or local_page(name))):
        path = root / name
        if not os.access(path, os.W_OK) or not os.access(path.parent, os.W_OK):
            return 403, {"error": "protected"}
    # A missing backup or a privacy problem stays wrong after a refresh.
    if isinstance(error, FileNotFoundError) or str(error).startswith(("Invalid version", "Cannot verify")):
        return 409, {"error": "unavailable"}
    if str(error).startswith(("Git already tracks private", "Redirected Git checkout")):
        return 409, {"error": str(error)}
    return 409, {"error": "changed"}


# These explain what to change. Other messages may name internal state.
_WATCH_ERRORS = ("Incomplete source scan", "Project overview is too large", "Set up a Local wiki",
                 "Git already tracks private", "Too many sources for automatic updates")


def _watch(root, args):
    from . import autowiki

    if not is_local(root) or _docs_only(root) or set(args) != {"repo", "action"}:
        return 400, {"error": "Select a Local project."}
    try:
        change = {"enable": autowiki.enable, "disable": autowiki.disable,
                  "poll": autowiki.poll}[args["action"]]
        return 200, change(root)
    except ValueError as exc:
        if str(exc).startswith(_WATCH_ERRORS):
            return 409, {"error": str(exc)}
    except (RuntimeError, OSError):
        pass
    return 409, {"error": "Check folder access and project settings."}


def _edit_body(text):
    """Separate authored Markdown from the source mapping and contributor metadata."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    snapshot = _SNAPSHOT.search(text)
    lines = text[:snapshot.start() if snapshot else None].split("\n")
    header = list(article_header(text))
    if header:
        line = header[-1][0] + 1
        if line < len(lines) and _IMPORT_STAMP.fullmatch(lines[line]):
            header.append((line, "import", lines[line]))
    hidden = {i for i, _, _ in header}
    body = "\n".join(line for i, line in enumerate(lines) if i not in hidden)
    return body, [lines[i] for i, key, _ in header if key != "credits"], snapshot[0] if snapshot else ""


def _save_edit(root, args):
    """Save only the exact revision the reader opened. Keep recoverable backups."""
    from . import editor
    from .history import _article

    name, text = args["path"], args["text"]
    if set(args) != {"repo", "path", "version", "text"} or not _may_edit(root, name):
        return 403, {"error": "readonly"}
    if (not isinstance(text, str) or not text.strip() or "\0" in text or "\r" in text
            or list(article_header(text)) or _SNAPSHOT.search(text)):
        return 400, {"error": "invalid"}
    with project_lock(root):
        settings.check_private(root)
        path = _article(root, name)
        before = editor._bytes(path)
        current = before.decode("utf-8-sig")
        if not _may_edit(root, name) or _generated(current):
            return 403, {"error": "readonly"}
        if _digest(current.encode()) != args["version"]:
            return 409, {"error": "changed"}
        body, annotations, snapshot = _edit_body(current)
        if body == text:
            return 200, {"ok": True}
        lines = text.split("\n")
        if body.startswith("# ") and not (text.startswith("# ") and lines[0][2:].strip()):
            return 400, {"error": "title"}
        if text.startswith("# ") or annotations:
            roles = article_info(current).get("credits", [])
            if "human" not in roles:
                roles.append("human")
            position = -1 if annotations and _IMPORT_STAMP.fullmatch(annotations[-1]) else len(annotations)
            annotations.insert(position, "<!-- quilt-credits: " + ", ".join(roles) + " -->")
            place = 1 if text.startswith("# ") else 0
            lines[place:place] = annotations
        updated = "\n".join(lines) + snapshot
        if "\r\n" in current and "\n" not in current.replace("\r\n", ""):
            updated = updated.replace("\n", "\r\n")
        after = updated.encode("utf-8-sig" if before.startswith(b"\xef\xbb\xbf") else "utf-8")
        if len(after) > MAX_PAGE:
            return 413, {"error": "size"}
        commit_locked(root, {name: (before, after, path.stat().st_mode & 0o777)}, backup=True)
    return 200, {"ok": True}


def _import_files(files):
    """Decode only the selected browser files. A client cannot supply a source path."""
    from base64 import b64decode
    from . import importer

    if not isinstance(files, list) or not 1 <= len(files) <= 100:
        raise ValueError("Choose up to 100 documents or one HTML export ZIP.")
    documents, total = [], 0
    for item in files:
        if (not isinstance(item, dict) or set(item) != {"name", "content"}
                or not isinstance(item["name"], str) or not isinstance(item["content"], str)
                or not re.fullmatch(r'[^/\\:\x00-\x1f]{1,255}', item["name"])):
            raise ValueError("Invalid input file.")
        name = item["name"]
        data = b64decode(item["content"], validate=True)
        if name.lower().endswith(".zip"):
            if len(files) != 1 or len(data) > 12 * 1024**2:
                raise ValueError("Choose one HTML export ZIP up to 12 MiB.")
            return importer.decode_archive(data)
        total += len(data)
        if len(data) > 2 * 1024**2 or total > 8 * 1024**2:
            raise ValueError("Choose files up to 2 MiB each and 8 MiB total.")
        documents.append({"name": name, "text": data.decode("utf-8-sig")})
    return documents


def _import_pages(root, args, preview_key):
    """Bind confirmation to the selected project, content, mode and review findings."""
    from . import importer

    if not _may_edit(root, pilot.INDEX):
        return 403, {"error": "readonly"}
    mode, action = args.get("mode"), args.get("action")
    fields = {"repo", "action", "mode", "files"} | ({"confirmation"} if action == "save" else set())
    if mode not in ("format", "check") or action not in ("preview", "save") or set(args) != fields:
        return 400, {"error": "invalid"}
    if mode == "check" and _docs_only(root):
        return 403, {"error": "docsOnly"}
    try:
        documents = _import_files(args["files"])
        preview = importer.preview(root, documents)
        if mode == "check":
            from . import factcheck
            preview["findings"] = factcheck.review(root, preview["pages"])
        payload = json.dumps([str(root), mode, preview], ensure_ascii=False, sort_keys=True).encode()
        confirmation = blake2b(payload, key=preview_key, digest_size=24).hexdigest()
        if action == "preview":
            return 200, {**preview, "confirmation": confirmation}
        if args["confirmation"] != confirmation:
            return 409, {"error": "changed"}
        return 200, {"saved": importer.apply(root, documents)["saved"]}
    except UnicodeError:
        return 400, {"error": "encoding"}
    except ValueError as exc:
        return 409, {"error": "invalid", "detail": str(exc)[:320]}
    except (OSError, RuntimeError):
        return 409, {"error": "unavailable"}


def _overview(roots):
    result = []
    for name, root in roots.items():
        index = _navigation(root) if root.is_dir() else []
        try:
            aliases = dependencies._load(root) if root.is_dir() else {}
        except (OSError, ValueError, RuntimeError):
            aliases = {}
        result.append({"name": name, "missing": not root.is_dir(),
                       "local": is_local(root), "configured": settings.configured(root),
                       "canImport": root.is_dir() and _may_edit(root, pilot.INDEX),
                       "language": settings.load(root)["language"], "theme": get_theme(root),
                       "areas": {dashboard.area(p["path"]): p["path"] for p in index},
                       "aliases": {dashboard.area(alias): alias for alias in aliases},
                       "pages": index})
    return result


def _revision(root):
    """Fingerprint visible filenames and stat data without reading Markdown or Git."""
    if not root.is_dir():
        return "missing"
    digest = blake2b(digest_size=16)

    def record(path):
        name = path.relative_to(root).as_posix()
        if (not (allowed_path(name) or local_page(name) or name == ".quilt/theme.json")
                or is_link(path) or not path.is_file()):
            return False
        info = path.stat()
        key = (name, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino)
        digest.update(repr(key).encode())
        return True

    found = False
    for folder in sorted(_doc_roots(root)):
        if is_link(folder) or not folder.is_dir() or (folder / ".git").exists():
            continue
        for directory, dirs, names in os.walk(folder):
            here = Path(directory)
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() not in _SKIP
                             and not is_link(here / d) and not (here / d / ".git").exists())
            for name in sorted(names):
                if not name.startswith(".") and name.lower().endswith(".md"):
                    found |= record(here / name)
    if settings.configured(root):
        record(root / ".quilt/theme.json")
        for guide in settings.guide_paths(root):
            record(root / guide)
    elif not found:
        for name in ("README.md", "Readme.md", "readme.md"):
            if record(root / name):
                break
    return digest.hexdigest()


def _activity(roots):
    data = []
    for name, root in roots.items():
        if _docs_only(root):
            data.append({"name": name, "edits": None, "agents": [], "review": [], "history": [], "pending": []})
            continue
        edits, history = changes_and_commits(root, 12)
        index = pages(root) if root.is_dir() else []
        for entry in history:
            entry["review"] = review(index, [{"path": p, "status": "modified"} for p in entry["paths"]])
        pending = edits or []
        # The Changes view only displays this state. Review tokens hash every source again.
        state = pilot.snapshot(root, display=True) if root.is_dir() else None
        if is_local(root):
            pending = pilot.changed(root, state)
        verified = {p["path"] for p in evidence.report(root, state)["pages"]
                    if p["state"] == "verified"} if root.is_dir() else set()
        item = {"name": name, "edits": edits, "agents": recent_activity(root),
                "review": [r for r in review(index, pending) if r["doc"] not in verified], "history": history}
        if is_local(root):
            item["pending"] = [entry["path"] for entry in pending]
        data.append(item)
    return data


def make_server(roots: dict[str, Path], port: int = 0, *, desktop=False):
    prefix = "/" + secrets.token_urlsafe(20) + "/"
    preview_key = secrets.token_bytes(32)
    supplied = roots

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Never persist local URLs, search terms or filenames.

        def send_data(self, status, data, mime="application/json"):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", mime if mime.startswith("image/") else mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-DNS-Prefetch-Control", "off")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'self'; style-src 'self'; "
                             "img-src 'self'; media-src 'self'; connect-src 'self'; base-uri 'none'; "
                             "frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(data)

        def send_media(self, path):
            # Support seeking without reading a video into memory.
            with path.open("rb") as stream:
                size = os.fstat(stream.fileno()).st_size
                start, end = 0, size - 1
                request = self.headers.get("Range")
                if request:
                    match = re.fullmatch(r"bytes=(\d*)-(\d*)", request)
                    if not match or not any(match.groups()):
                        return self.send_data(416, {})
                    if match[1]:
                        start = int(match[1])
                        if match[2]:
                            end = min(end, int(match[2]))
                    else:
                        start = max(0, size - int(match[2]))
                    if start > end:
                        return self.send_data(416, {})
                self.send_response(206 if request else 200)
                self.send_header("Content-Type", MEDIA[path.suffix.lower()])
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Accept-Ranges", "bytes")
                if request:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                remaining = end - start + 1
                self.send_header("Content-Length", str(remaining))
                self.end_headers()
                stream.seek(start)
                while remaining and (chunk := stream.read(min(remaining, 65536))):
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

        def route(self, key):
            """Library paths can resolve only registered projects, never arbitrary folders."""
            if not desktop:
                return supplied, key
            if not key.startswith("project/"):
                return None, key
            from .library import lookup
            _, project_id, rest = key.split("/", 2)
            root = lookup(project_id)
            return {root.name: root}, rest

        def do_POST(self):
            try:
                self.send_data(*self.post())
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass  # The reader closed the page. Nobody is left to answer.

        def post(self):
            host = f"127.0.0.1:{self.server.server_port}"
            if (not self.path.startswith(prefix) or self.headers.get("Host") != host
                    or self.headers.get("Origin") != "http://" + host
                    or self.headers.get_content_type() != "application/json"
                    or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"):
                return 403, {"error": "Only available from this window."}
            root = args = None
            try:
                roots, key = self.route(self.path[len(prefix):])
                operation = self.headers.get("X-Quilt-Action")
                allowed = ({"add", "configure", "open", "forget", "documents", "example"} if roots is None else
                           {"restore", "watch", "edit", "import"})
                if operation not in allowed or key != "api/" + operation:
                    return 403, {"error": "Unknown action."}
                size = int(self.headers.get("Content-Length", 0))
                maximum = 4096 if roots is None else 12_100_000
                if operation == "import":
                    maximum = 17 * 1024**2  # 12 MiB ZIP encoded in base64, plus JSON headers.
                if not 0 < size <= maximum:
                    return 413, {"error": "Invalid request size."}
                args = json.loads(self.rfile.read(size))
                if roots is None:
                    from .desktop import action
                    try:
                        return 200, action(operation, args)
                    except (OSError, ValueError, RuntimeError) as exc:
                        return 409, {"error": str(exc)}
                root = roots[args["repo"]]
                if operation == "import":
                    return _import_pages(root, args, preview_key)
                if operation == "edit":
                    return _save_edit(root, args)
                if operation == "watch":
                    return _watch(root, args)
                if not _may_restore(root):
                    return 403, {"error": "readonly"}
                settings.check_private(root)
                return 200, {"ok": True, "current": restore(root, args["path"], args["id"], args["current"])}
            except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
                return _failure(root, args.get("path") if isinstance(args, dict) else None, exc)

        def do_GET(self):
            try:
                url = urlsplit(self.path)
                if (self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
                        or not url.path.startswith(prefix)
                        or self.headers.get("Sec-Fetch-Site") == "cross-site"):
                    return self.send_data(404, {})
                roots, key = self.route(url.path[len(prefix):])
                if key == "api/alive":
                    # Open pages report in so `quilt app` knows when every window is gone.
                    return self.send_data(200, {})
                if roots is None:
                    if key == "api/setup-prompt":
                        from .bootstrap import prompt
                        return self.send_data(200, {"prompt": prompt()})
                    if key == "api/projects":
                        from .desktop import projects
                        return self.send_data(200, projects())
                    if key in _LIBRARY_ASSETS:
                        return self.send_data(200, (_STATIC / (key or "library.html")).read_bytes(),
                                              _LIBRARY_ASSETS[key])
                    return self.send_data(404, {})
                if key in _ASSETS:
                    return self.send_data(200, (_STATIC / (key or "index.html")).read_bytes(), _ASSETS[key])
                if key in {"api/revision", "api/index"}:
                    # Stamp before reading: edits during indexing trigger another pass.
                    revisions = [_revision(root) for root in roots.values()]
                    if key == "api/revision":
                        return self.send_data(200, revisions)
                    overview = _overview(roots)
                    for project, revision in zip(overview, revisions):
                        project["revision"] = revision
                        if project["local"]:
                            from . import autowiki
                            root = roots[project["name"]]
                            project["standalone"] = not settings.load(root)["agents"]
                            project["docsOnly"] = _docs_only(root)
                            if not project["docsOnly"]:
                                try:
                                    project["watch"] = autowiki.status(root)
                                except (OSError, RuntimeError, ValueError):
                                    project["watch"] = {"state": "paused", "enabled": False}
                        if desktop:
                            project["library"] = "../../"
                    return self.send_data(200, overview)
                if key == "api/activity":
                    return self.send_data(200, _activity(roots))
                args = {k: v[0] for k, v in parse_qs(url.query, max_num_fields=4).items()}
                root = roots[args["repo"]]
                if key == "api/status" and root.is_dir():
                    if _docs_only(root):
                        return self.send_data(403, {"error": "docsOnly"})
                    return self.send_data(200, dashboard.summary(root))
                if key == "api/search":
                    return self.send_data(200, {"results": search(root, args.get("q", ""))[:100]})
                if key == "api/asset":
                    return self.send_media(media_path(root, args["path"]))
                if key == "api/history":
                    return self.send_data(200, {"versions": versions(root, args["path"]),
                                                "restore": _may_restore(root)})
                if key == "api/page":
                    result = {"text": read_page(root, args["path"])}
                    text = result["text"]
                    result.update(article_info(text))
                    if _may_edit(root, args["path"]) and not _generated(text) and "\0" not in text:
                        result["edit"] = {"text": _edit_body(text)[0], "version": _digest(text.encode())}
                    if args["path"] == LOCAL_WIKI + "index.md" and is_local(root):
                        from .pilot import starter
                        from .autowiki import WAITING
                        result["starter"] = result["text"] in (WAITING, starter(settings.load(root)["language"]))
                    return self.send_data(200, result)
                if key == "api/diff":
                    return self.send_data(200, {"text": file_diff(root, args["path"], commit=args.get("commit"))})
                self.send_data(404, {})
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return
            except (ValueError, KeyError, OSError, RuntimeError):
                self.send_data(404, {"error": "Unavailable"})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return server, f"http://127.0.0.1:{server.server_port}{prefix}"


def serve(folders: list[Path], port=0, browser=True):
    roots = workspace(folders)
    server, url = make_server(roots, port)
    print("Quilt  " + url, flush=True)
    print(" · ".join(roots) + "   |   Ctrl+C to stop", flush=True)
    with server:
        if browser:
            threading.Timer(0.25, webbrowser.open, args=(url,)).start()
        server.serve_forever()
