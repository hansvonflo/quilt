"""Import selected documentation without inspecting project sources or asking a model."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import stat
from unicodedata import normalize
from urllib.parse import quote, unquote, urlsplit
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
import zlib

from . import core, editor, settings
from .changes import _SENSITIVE
from .locking import project_lock
from .safety import commit_locked
from .session import local_folder

MAX_FILES = 100
MAX_FILE = 2 * 1024**2
MAX_TOTAL = 8 * 1024**2
MAX_ARCHIVE = 12 * 1024**2
_MAX_ENTRIES = 4096
_HTML = {".html", ".htm"}
_DOC = _HTML | {".md", ".markdown"}
_PRIVATE = re.compile(r"(?:^|[ ./_-])(?:personal|confidential|cookies|auth|passwd|secret|token|password)s?(?:[ ./_-]|$)", re.I)
_KEY = re.compile(r"""\b(?:[\w-]{0,64}[_-])?(?:secret|token|password|passwd|api[_-]?key|private[_-]?key)["']?\s*[:=]\s*["']\S""", re.I)
_STRUCTURE = {"attachments", "__macosx", "images"}
# core._metadata derives covers from a '## Files' table. Closing hashes render the same heading.
_OWNER = re.compile(r"( {0,3}##[ \t]+(?:files|dateien))[ \t]*", re.I)


class _Documents(list):
    """Selected pages. Skipped names travel with them to the preview warnings."""
    skipped = ()


def _label(name):
    # An error may reach an agent's context. Never echo a name that looks like a credential.
    return "A document" if _SENSITIVE.search(name) or _KEY.search(name) else name


def _skip(skipped, name):
    """Report private-looking or excluded documents and folders, not hidden files or export structure."""
    parts = name.removesuffix("/").split("/")
    if (not any(p.startswith((".", "~")) for p in parts) and not _STRUCTURE.intersection(p.casefold() for p in parts[:-1])
            and (name.endswith("/") or PurePosixPath(name).suffix.lower() in _DOC)):
        skipped.append(name)


def _path(name):
    if (not isinstance(name, str) or not name or len(name) > 512 or not name.isprintable()
            or any(c in name for c in '\\:*?"<>|') or any(
                p in ("", ".", "..") or p.endswith((" ", ".")) or core._DEVICE.fullmatch(p)
                for p in name.split("/"))):
        raise ValueError("Unsafe export path. Use plain relative file names.")
    return PurePosixPath(name).suffix.lower()


def _eligible(name):
    return (core.visible_source(name) and not _PRIVATE.search(name)
            and not _STRUCTURE.intersection(name.casefold().split("/")[:-1]))


def _limit(count, name, size, total):
    if count >= MAX_FILES:
        raise ValueError("Use up to 100 documents. Select fewer pages or split the export.")
    if size > MAX_FILE:
        raise ValueError(f"{_label(name)}: Use documents up to 2 MiB each.")
    if total + size > MAX_TOTAL:
        raise ValueError("Use up to 8 MiB of documents in total. Select fewer pages.")


def _append(docs, name, data, total):
    _limit(len(docs), name, len(data), total)
    try:
        docs.append({"name": name, "text": data.decode("utf-8-sig")})
    except UnicodeError as exc:
        raise ValueError(f"{_label(name)}: Export documents as UTF-8.") from exc
    return total + len(data)


def decode_archive(data: bytes) -> list[dict]:
    """Read page data in memory only. Never extract paths or load linked resources."""
    if not isinstance(data, bytes) or len(data) > MAX_ARCHIVE:
        raise ValueError("Select an HTML export ZIP of up to 12 MiB.")
    docs, total = _Documents(), 0
    docs.skipped = []
    try:
        with ZipFile(BytesIO(data)) as archive:
            if len(archive.infolist()) > _MAX_ENTRIES:
                raise ValueError("Too many entries in the export archive.")
            for info in archive.infolist():
                if info.orig_filename != info.filename:
                    raise ValueError("Invalid archive entry.")
                name = info.filename.removesuffix("/")
                ext = _path(name)
                mode = info.external_attr >> 16
                if stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR):
                    raise ValueError(f"{_label(name)}: Links and special files are not allowed in an export.")
                if info.is_dir() or ext not in _DOC:
                    continue
                if not _eligible(name):
                    _skip(docs.skipped, name)
                    continue
                if info.flag_bits & 1 or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                    raise ValueError(f"{_label(name)}: Export the archive without encryption or special compression.")
                _limit(len(docs), name, info.file_size, total)
                with archive.open(info) as stream:
                    total = _append(docs, name, stream.read(MAX_FILE + 1), total)
    except (BadZipFile, RuntimeError, NotImplementedError, zlib.error, EOFError) as exc:
        raise ValueError("Invalid or unsupported HTML export ZIP.") from exc
    if not docs:
        raise ValueError("No eligible HTML or Markdown pages in this archive.")
    return docs


def _hidden(info):
    return getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_HIDDEN


def _file(path, limit, name):
    info = path.lstat()
    label = _label(name)
    if core.is_link(path) or info.st_nlink != 1:
        raise ValueError(f"{label}: Linked files are not imported. Copy it to a plain file first.")
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"{label}: Choose a regular file.")
    if _hidden(info):
        raise ValueError(f"{label}: Hidden files are not imported. Unhide it first.")
    if info.st_size > limit:
        raise ValueError(f"{label}: Use files up to {limit // 1024**2} MiB.")
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError(f"{label}: The file changed while reading.")
        data = stream.read(limit + 1)
    if len(data) != info.st_size:
        raise ValueError(f"{label}: The file changed while reading.")
    return data


def read_documents(path: Path) -> list[dict]:
    """Explicit local source selection. A folder means only its document files."""
    path = Path(path).absolute()
    if os.name == "nt":
        import ctypes
        if not re.fullmatch(r"[a-zA-Z]:", path.drive) or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise ValueError("Select a local export.")
    if any(core.is_link(p) for p in [path, *path.parents]):
        raise ValueError("Select an export without links or junctions.")
    path = Path(os.path.abspath(path))
    if not path.name or not _eligible(path.name) or path.resolve(strict=True) != path:
        raise ValueError("Select a local, non-private export directly.")
    if not path.is_dir():
        ext = _path(path.name)
        if ext == ".zip":
            return decode_archive(_file(path, MAX_ARCHIVE, path.name))
        if ext not in _DOC:
            raise ValueError("Select a Markdown file, HTML page or HTML export ZIP.")
        docs = []
        _append(docs, path.name, _file(path, MAX_FILE, path.name), 0)
        return docs
    local_folder(path)
    folders, docs, total, visited = [path], _Documents(), 0, 0
    docs.skipped = []
    while folders:
        here = folders.pop()
        if core.is_link(here) or here.resolve() != here:
            raise ValueError("Export folder changed.")
        for item in here.iterdir():
            visited += 1
            if visited > _MAX_ENTRIES:
                raise ValueError("Select a smaller export folder.")
            name = item.relative_to(path).as_posix()
            if core.is_link(item):
                continue
            if not _eligible(name):
                _skip(docs.skipped, name + "/" if item.is_dir() else name)
            elif item.is_dir():
                if not core.nested_project(item) and item.name.lower() not in _STRUCTURE:
                    folders.append(item)
            elif _path(name) in _DOC:
                # A whole folder was selected, so a hidden page is reported rather than fatal.
                if _hidden(item.lstat()):
                    _skip(docs.skipped, name)
                    continue
                total = _append(docs, name, _file(item, MAX_FILE, name), total)
    if not docs:
        raise ValueError("No eligible HTML or Markdown pages in this folder.")
    docs.sort(key=lambda doc: doc["name"])
    docs.skipped.sort()
    return docs


# An HTML export is inert data. Keep the main article, not the Confluence navigation.
_VOID = set("area base br col embed hr img input link meta param source track wbr".split())
_DROP = set("script style noscript iframe object svg template nav".split())


class _Tree(HTMLParser):
    def __init__(self, data):
        super().__init__()
        self.root = ("root", {}, [])
        self.stack = [self.root]
        self.ids, self.first = {}, {}
        self.count = 0
        self.feed(data)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.count += 1
        if self.count > 50000:
            raise ValueError("Too many HTML elements (over 50,000). Split this export into smaller pages.")
        if len(self.stack) > 80:
            raise ValueError("Too much nested HTML. Split this export into smaller pages.")
        attrs = {k: v or "" for k, v in attrs}
        if ("hidden" in attrs or attrs.get("aria-hidden") == "true"
                or re.search(r"(?:display:\s*none|visibility:\s*hidden)", attrs.get("style", ""), re.I)
                or attrs.get("id") in ("breadcrumbs", "footer", "comments-section")
                or "page-metadata" in attrs.get("class", "").split()):
            attrs["_skip"] = "1"
        node = (tag, attrs, [])
        self.stack[-1][2].append(node)
        self.first.setdefault(tag, node)
        if "id" in attrs:
            self.ids.setdefault(attrs["id"], node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1][2].append(data)


def _plain(node):
    if isinstance(node, str):
        return node
    if node[0] in _DROP or "_skip" in node[1]:
        return ""
    return "".join(_plain(c) for c in node[2])


def _inline(text):
    return re.sub(r"([\\\x60*_[\]<>~])", r"\\\1", " ".join(text.split()))


def _table(node, link, warn):
    rows = []
    for part in node[2]:
        if isinstance(part, str):
            continue
        for tr in (part[2] if part[0] in ("thead", "tbody", "tfoot") else [part]):
            if not isinstance(tr, str) and tr[0] == "tr":
                cells = [c for c in tr[2] if not isinstance(c, str) and c[0] in ("th", "td")]
                if cells:
                    if not rows and cells[0][0] != "th":
                        rows.append([])
                    if any({"rowspan", "colspan"} & cell[1].keys() for cell in cells):
                        warn.add("Check the alignment of merged table cells.")
                    rows.append([" ".join(_render(c, link, warn).split()).replace("|", r"\|") for c in cells])
    if not rows:
        return ""
    width = max(map(len, rows))
    if width * len(rows) > 20000:
        raise ValueError("Table too large or irregular.")
    rows.insert(1, ["---"] * width)
    return "\n\n" + "\n".join("| " + " | ".join(r + [""] * (width-len(r))) + " |" for r in rows) + "\n\n"


def _render(node, link, warn):
    if isinstance(node, str):
        if not node.strip():
            return " " if node else ""
        return (" " if node[0].isspace() else "") + _inline(node) + (" " if node[-1].isspace() else "")
    tag, attrs, children = node
    if tag == "script" and attrs.get("type") == "syntaxhighlighter" and "_skip" not in attrs:
        # Older code macros hold plain source in a CDATA payload. Never execute it.
        raw = "".join(c for c in children if isinstance(c, str)).strip()
        return _render(("pre", {}, [raw.removeprefix("<![CDATA[").removesuffix("]]>")]), link, warn)
    if tag in _DROP or tag in ("head", "title") or "_skip" in attrs:
        return ""
    if tag in ("pre", "code", "tt"):
        raw = _plain(node)
        ticks = max((len(t) for t in re.findall(r"\x60+", raw)), default=0) + 1
        fence = chr(96) * max(3 if tag == "pre" else 1, ticks)
        if tag == "pre":
            return "\n\n" + fence + "\n" + raw + ("" if raw.endswith("\n") else "\n") + fence + "\n\n"
        return fence + raw + fence
    if tag in ("img", "video", "audio", "embed"):
        warn.add("Media were not copied. Check the original export for attachments.")
        return _inline(attrs.get("alt", ""))
    if tag == "table":
        return _table(node, link, warn)
    if tag in ("ul", "ol"):
        rows = []
        start = attrs.get("start", "1")
        number = int(start) if re.fullmatch(r"[0-9]{1,8}", start) else 1
        for li in children:
            if isinstance(li, str) or li[0] != "li":
                continue
            prefix = "- " if tag == "ul" else f"{number}. "
            lines = _render(li, link, warn).strip().splitlines()
            rows.append(prefix + ("\n" + " " * len(prefix)).join(line.rstrip() for line in lines if line.strip()))
            number += 1
        return "\n\n" + "\n".join(rows) + "\n\n"
    text = "".join(_render(c, link, warn) for c in children)
    clean = text.strip()
    if tag in ("strong", "b", "em", "i", "s", "del", "strike") and clean:
        mark = "**" if tag in ("strong", "b") else "*" if tag in ("em", "i") else "~~"
        return mark + clean + mark
    if tag == "a":
        return link(clean, attrs.get("href", ""))
    if tag == "br":
        return "  \n"
    if tag == "hr":
        return "\n\n---\n\n"
    if re.fullmatch("h[1-6]", tag):
        return "\n\n" + "#" * int(tag[1]) + " " + " ".join(clean.split()) + "\n\n"
    if tag == "blockquote":
        return "\n\n" + "\n".join("> " + line for line in clean.splitlines()) + "\n\n"
    if tag in ("p", "div", "section", "article", "aside", "dl", "dt", "dd"):
        return "\n\n" + clean + "\n\n" if clean else ""
    return text


_LINK = re.compile(r"(!?)\[([^]\n]{0,800})\]\(\s*(<[^>\n]*>|[^()\s]*(?:\([^()\s]*\)[^()\s]*)*)(?:\s+\"[^\n\"]*\")?\)")
_FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})")


def _link(label, ref, name, targets, warn):
    if not ref:
        return label
    try:
        parts = urlsplit(ref)
        dest = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(parts.path)))
        anchor = "#" + quote(unquote(parts.fragment), safe="-_") if parts.fragment else ""
        if (not parts.netloc and not parts.scheme and (not parts.path or dest.casefold() in targets)):
            path = PurePosixPath(targets[dest.casefold()]).name if parts.path else ""
            if path or anchor:
                return f"[{label}]({path}{anchor})"
        if parts.scheme in ("https", "http") and parts.hostname and not parts.username and not parts.query:
            # The reader displays remote labels as inert text. Never request the URL.
            target = quote(parts.scheme + "://" + parts.netloc + parts.path, safe="/:%_.-") + anchor
            return f"[{label}]({target})"
    except ValueError:
        pass
    warn.add("Some links have no safe destination in this import. Their labels were retained.")
    return label


def _format(text, html, link, warn):
    """Keep code examples verbatim, including blank lines and literal link syntax."""
    def replace(m):
        if m[1]:
            warn.add("Media were not copied. Check the original export for attachments.")
            return m[2]
        return link(m[2], m[3].strip("<>"))

    lines, fence = [], ""
    for line in text.split("\n"):
        if fence:
            if re.fullmatch(" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", line):
                fence = ""
        elif match := _FENCE.match(line):
            fence = match[1]
        elif html:
            if not line.strip():
                if not lines or not lines[-1]:
                    continue
                line = ""
        elif not line.startswith(("    ", "\t")):
            # A pasted document must not claim project ownership or prior verification.
            line = re.sub(r"<!--\s*(?:quilt(?:-[\w-]+)?\s*:|source snapshot).*?-->", "", line, flags=re.I)
            if re.search(r"<!--\s*(?:quilt(?:-[\w-]+)?\s*:|source snapshot)", line, re.I):
                raise ValueError("Remove embedded Quilt control markers from the export.")
            pieces = re.split(r"(\x60+[^\x60]*\x60+)", line)
            line = "".join(part if i % 2 else _LINK.sub(replace, part) for i, part in enumerate(pieces))
        if not fence and (match := _OWNER.fullmatch(line)):
            line = match[1] + " ##"
        lines.append(line)
    return "\n".join(lines)


def _convert(name, raw, targets):
    digest = sha256(raw.encode()).hexdigest()
    warn = set()

    def link(label, ref):
        return _link(label, ref, name, targets, warn)

    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    title = ""
    html = _path(name) in _HTML
    if html:
        tree = _Tree(text)
        main = tree.ids.get("main-content")
        doc = main or tree.first.get("body", tree.root)
        if main:
            heading = tree.ids.get("title-text") or tree.ids.get("title-heading") or tree.first.get("h1")
            if heading:
                title = " ".join(_plain(heading).split())
                # Confluence prefixes each page title with its space, the first breadcrumb.
                crumbs = [c for c in tree.ids.get("breadcrumbs", ("", {}, []))[2] if not isinstance(c, str)]
                space = " ".join(_plain(("li", {}, crumbs[0][2])).split()) if crumbs else ""
                if space and title.startswith(space + " : ") and title != space + " : ":
                    title = title[len(space) + 3:]
                title = _inline(title)
        text = _render(doc, link, warn)
    body = _format(text, html, link, warn).strip("\n")
    first = re.match(r"^ {0,3}# +([^\n]+)(?:\n|$)", body)
    if first and (not title or title == first[1].strip()):
        title, body = first[1].strip(), body[first.end():]
    elif not title and (match := re.match(r"^([^\n]+)\n={2,}\s*(?:\n|$)", body)):
        title, body = match[1].strip(), body[match.end():]
    if not body.strip() and not title:
        raise ValueError("No readable content. Check the export.")
    if not title and html and "title" in tree.first:
        title = _inline(_plain(tree.first["title"]))
    title = title or _inline(PurePosixPath(name).stem)
    if _SENSITIVE.search(title + "\n" + body) or _KEY.search(title + "\n" + body):
        raise ValueError("Remove potential credentials from this document first.")
    if not title or len(title) > 512 or "<!--" in title:
        raise ValueError("Use a short, plain title.")
    original = quote(name, safe="/._").replace("--", "%2D%2D")
    body = body.strip("\n")
    result = (f"# {title}\n<!-- quilt-section: Imported -->\n"
              f"<!-- Imported from {original} · SHA-256 {digest} -->\n\n{body}\n")
    if len(result.encode()) > core.MAX_PAGE:
        raise ValueError("The converted page exceeds the page limit of 2,000,000 bytes. "
                         "Split the document before importing.")
    if core._metadata(targets[name.casefold()], result)["covers"]:
        raise ValueError("Remove Quilt ownership mappings from the export.")
    return {"name": name, "title": title, "path": targets[name.casefold()], "text": result, "digest": digest}, warn


def _project(root):
    root = local_folder(root)
    if not core.is_local(root) or not settings.configured(root) or "edit" not in settings.load(root)["allow"]:
        raise ValueError("Choose a writable Local wiki for import.")
    return root


def preview(root: Path, documents: list[dict]) -> dict:
    """Format from user-selected documents only. No workspace inventory, model or writes."""
    root = _project(root)
    if not isinstance(documents, list) or not 1 <= len(documents) <= MAX_FILES:
        raise ValueError("Select 1–100 HTML or Markdown files.")
    total, names, targets = 0, {}, {}
    for doc in documents:
        if not isinstance(doc, dict) or set(doc) != {"name", "text"} or not isinstance(doc["text"], str):
            raise ValueError("Expected name and text for each document.")
        name, raw = doc["name"], doc["text"].removeprefix("\ufeff")
        ext, label = _path(name), _label(name)
        if _SENSITIVE.search(name):
            raise ValueError("A file name looks like a credential. Rename the file first.")
        if ext not in _DOC:
            raise ValueError(f"{label}: Select HTML or Markdown pages.")
        if not _eligible(name):
            raise ValueError(f"{label}: The name looks private or excluded. Rename the file to import it.")
        if name.casefold() in names:
            raise ValueError(f"{label}: Selected twice. Use distinct file names.")
        size = len(raw.encode())
        _limit(0, name, size, total)
        total += size
        if "\0" in raw:
            raise ValueError(f"{label}: Export documents as UTF-8 text without NUL characters.")
        if not raw.strip():
            raise ValueError(f"{label}: The document is empty.")
        if _SENSITIVE.search(raw) or _KEY.search(raw):
            raise ValueError(f"{label}: Remove potential credentials from this document first.")
        stem = normalize("NFKD", PurePosixPath(name).stem).encode("ascii", "ignore").decode()
        names[name.casefold()] = re.sub("[^a-z0-9]+", "-", stem.casefold()).strip("-")[:80].rstrip("-") or "page"
    counts = Counter(names.values())
    for name, slug in names.items():
        key = "-" + sha256(name.encode()).hexdigest()[:10] if counts[slug] > 1 or slug == "page" else ""
        target = f"{core.LOCAL_WIKI}import-{slug}{key}.md"
        if target in targets.values() or editor._path(root, target).exists():
            raise ValueError(f"{target} already exists. Import stopped to protect the existing page.")
        targets[name] = target
    pages, warnings = [], set()
    for doc in documents:
        try:
            page, notes = _convert(doc["name"], doc["text"].removeprefix("\ufeff"), targets)
        except ValueError as exc:
            raise ValueError(f"{_label(doc['name'])}: {exc}") from exc
        pages.append(page)
        warnings.update(notes)
    if skipped := getattr(documents, "skipped", ()):
        shown = [_label(name) for name in skipped[:12]]
        more = f" and {len(skipped) - 12} more" if len(skipped) > 12 else ""
        warnings.add(f"Skipped {len(skipped)} files or folders that are hidden or whose names look private or "
                     "excluded: " + ", ".join(shown) + more + ". Rename or unhide them to include them.")
    return {"pages": pages, "warnings": sorted(warnings)}


def _catalog(root, pages, plan):
    """Keep the untouched documents-only starter useful without owning a user's index."""
    from .setup import _DOCS_INDEX

    config = settings.load(root)
    if config["agents"] or config["exclude"] != ["**"]:
        return
    name = core.LOCAL_WIKI + "index.md"
    path = editor._path(root, name)
    if not path.exists():
        return
    before = editor._bytes(path)
    if before == _DOCS_INDEX.encode():
        body = "# Documents\n\n## Imported\n\n"
    else:
        body, _, mark = before.decode("utf-8-sig").rpartition("\n<!-- import catalog ")
        if not body or mark != sha256(body.encode()).hexdigest() + " -->\n":
            return
    for page in pages:
        title = _inline(page["title"].replace("[", "(").replace("]", ")"))
        body += f"- [{title}]({PurePosixPath(page['path']).name})\n"
    after = (body + "\n<!-- import catalog " + sha256(body.encode()).hexdigest() + " -->\n").encode()
    if len(after) <= core.MAX_PAGE:
        plan[name] = before, after, path.stat().st_mode & 0o777


def apply(root: Path, documents: list[dict]) -> dict:
    """Commit new pages and an optional managed index with one rollback token."""
    root = _project(root)
    result = preview(root, documents)
    plan = {page["path"]: (None, page["text"].encode(), 0o600) for page in result["pages"]}
    with project_lock(root):
        _project(root)
        settings.check_private(root)
        _catalog(root, result["pages"], plan)
        backup = commit_locked(root, plan, backup=True)
    return dict(result, saved=[p["path"] for p in result["pages"]], backup=backup)
