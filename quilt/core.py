"""Shared file discovery and topic matching. Markdown remains the source of truth."""
from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path, PurePosixPath
import re
import stat

_SKIP = frozenset({
    ".git", ".hg", ".svn", ".quilt", ".venv", "venv", "__pycache__", "node_modules",
    "vendor", ".next", "build", "dist", "target", "coverage", ".cache", ".tox", ".gradle",
    ".aws", ".ssh", ".gnupg", ".idea", ".vscode", ".terraform", ".quilt.local.toml",
})
_PRIVATE = re.compile(
    r"(^|[._-])(env|credentials?|secrets?|tokens?|passwords?|passwd|id_rsa|id_ed25519|private[-_]?key)([._-]|$)"
    r"|\.(key|pem|pfx|p12|keystore|kdbx|sqlite3?|db|log|bak)$|^(\.netrc|\.pypirc|\.npmrc|\.git-credentials)$", re.I
)
# Source discovery is stricter than path validation. Previously saved exclusion
# rules must still load even if they name something we now skip by default.
_PRIVATE_SOURCE = re.compile(
    r"(?:^|[/._ -])(?:private|api[-_]?keys?|service[-_]?account|id_ecdsa|id_dsa|id_ed448)(?:[/._ -]|$)"
    r"|\.(?:local|ppk|jks|kdb|keychain|keychain-db)(?:[./]|$)", re.I
)
_EXTERNAL = {"vendors", "third_party", "third-party", "thirdparty", "bower_components",
             "site-packages", "pods", "external", "dependencies"}
_MARKER = re.compile(r"^[ \t]*<!--[ \t]*quilt:[ \t]*(.+?)[ \t]*-->[ \t]*$", re.M | re.I)
MAX_PAGE = 2_000_000
LOCAL_WIKI = ".quilt/wiki/"
_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?$", re.I)


def allowed_path(path: str) -> bool:
    """Filter relative paths used in the activity feed, wiki and Git comparisons."""
    if not isinstance(path, str) or not path or len(path) > 2048:
        return False
    if "\\" in path or ":" in path or any(ord(char) < 32 for char in path):
        return False
    return all(part not in ("", ".", "..") and part.lower() not in _SKIP
               and not _PRIVATE.search(part) for part in path.split("/"))


def visible_source(name: str) -> bool:
    """Apply the same source name policy to snapshots, hooks and Git history."""
    return (allowed_path(name) and len(name) <= 512 and name.isprintable()
            and name.lower() not in {"agents.md", "claude.md", "thumbs.db", "desktop.ini"}
            and not _PRIVATE_SOURCE.search(name)
            and not any(part.startswith((".", "~")) or part.lower() in _EXTERNAL for part in name.split("/")))


def nested_project(folder: Path) -> bool:
    """A separately configured project is a boundary even without Git."""
    return (folder / ".git").exists() or (folder / ".quilt").exists()


def source_file(root: Path, name: str, *, missing=False) -> bool:
    """Check each component of a named source, also for historical paths."""
    if not visible_source(name):
        return False
    target = root
    try:
        for part in name.split("/"):
            target /= part
            info = target.lstat()
            flags = getattr(info, "st_file_attributes", 0)
            if stat.S_ISLNK(info.st_mode) or flags & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_REPARSE_POINT):
                return False
            if stat.S_ISDIR(info.st_mode) and nested_project(target):
                return False
        return stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    except FileNotFoundError:
        return missing
    except OSError:
        return False


def is_link(p: Path) -> bool:
    """Also reject directory junctions on Windows with Python 3.11."""
    try:
        info = p.lstat()
        return stat.S_ISLNK(info.st_mode) or bool(
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        )
    except OSError:
        return False


def is_local(root: Path) -> bool:
    config = root / ".quilt" / "project.toml"
    return not is_link(config.parent) and not is_link(config) and config.is_file()


def local_page(path: str) -> bool:
    """Keep the private tree excluded everywhere except this one public namespace."""
    if not isinstance(path, str) or not path.startswith(LOCAL_WIKI):
        return False
    rel = path[len(LOCAL_WIKI):]
    return (rel.lower().endswith(".md") and allowed_path(rel)
            and all(not p.startswith(".") and not p.endswith((" ", "."))
                    and not any(c in p for c in '*?"<>|') and not _DEVICE.fullmatch(p)
                    for p in rel.split("/")))


def is_doc(path: str) -> bool:
    parts = path.lower().split("/")
    return local_page(path) or ("docs" in parts[:-1] and parts[-1].endswith(".md"))


def _doc_roots(root: Path):
    # Bound discovery cost for hook calls. Don't walk arbitrary source trees.
    if is_local(root):
        yield root / LOCAL_WIKI
        return
    yield root / "docs"
    for folder in root.iterdir():
        if folder.name.startswith(".") or folder.name.lower() in _SKIP | {"docs"}:
            continue
        if not folder.is_dir() or is_link(folder) or nested_project(folder):
            continue
        yield folder / "docs"
        if folder.name in {"apps", "packages", "services", "libs"}:
            for package in folder.iterdir():
                if package.name.startswith(".") or package.name.lower() in _SKIP | {"docs"}:
                    continue
                if package.is_dir() and not is_link(package) and not nested_project(package):
                    yield package / "docs"


def visible_lines(lines, allow_comments=False):
    """Ignore fenced examples, HTML comments and indented code blocks."""
    fence = None
    comment = False
    front = bool(lines and lines[0].strip() == "---")
    for pos, line in enumerate(lines):
        if front:
            if pos and line.strip() in {"---", "..."}:
                front = False
        elif fence:
            if re.fullmatch(r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", line):
                fence = None
        elif comment:
            comment = "-->" not in line
        elif marker := re.match(r"^ {0,3}(`{3,}|~{3,})", line):
            fence = marker[1]
        elif line.startswith(("    ", "\t")):
            pass
        elif "<!--" in line:
            comment = line.rfind("<!--") > line.rfind("-->")
            if allow_comments and line.lstrip().startswith("<!--"):
                yield line.strip()
                continue
        else:
            yield line.strip()
            continue
        yield None


_HEADER = re.compile(r"[ \t]*<!--[ \t]*quilt(?:-(credits|section))?:[ \t]*(.+?)[ \t]*-->[ \t]*", re.I)


def article_header(text: str):
    """Only annotations adjacent to the title are live. Ignore examples in the body."""
    for i, line in enumerate(text.split("\n", 17)[:17]):
        if not line.strip() or (i == 0 and line.startswith("# ")):
            continue
        match = _HEADER.fullmatch(line.rstrip("\r"))
        if not match:
            break
        yield i, (match[1] or "sources").lower(), match[2].strip()


def article_info(text: str) -> dict:
    info = {}
    for _, key, value in article_header(text):
        if key == "section" and value and len(value) <= 140 and value.isprintable():
            info[key] = value
        if key == "credits":
            roles = (part.strip() for part in value.split(","))
            info[key] = list(dict.fromkeys(r for r in roles if re.fullmatch(r"[a-z][a-z0-9-]{0,62}", r)))[:32]
    return info


def _metadata(rel: str, text: str) -> dict:
    # A usage example in a fenced block is not a live mapping.
    info = article_info(text)
    text = "\n".join(line or "" for line in visible_lines(text.splitlines(), allow_comments=True))
    name = PurePosixPath(rel)
    heading = re.search(r"^#[ \t]+(.+?)\s*$", text, re.M)
    title = heading.group(1).strip() if heading else name.stem.replace("-", " ").capitalize()
    patterns = []
    for value in _MARKER.findall(text):
        patterns.extend(p.strip() for p in value.split(","))
    # Recognize existing Agent Gates tables without maintaining a second registry.
    section = re.search(r"(?ims)^##[ \t]+(?:files|dateien)[ \t]*\r?\n(.*?)(?=^##[ \t]|\Z)", text)
    if section:
        for line in section.group(1).splitlines():
            if line.lstrip().startswith("|"):
                role = line.lstrip()[1:].split("|", 1)[0]
                if re.search(r"\b(owned by|owner doc|zuständig|verantwortet von)\b", role, re.I):
                    continue
                patterns.extend(re.findall(r"\x60([^\x60]+/[^\x60]*)\x60", line))
    covers = []
    invalid = False
    for item in patterns:
        item = item.replace("\\", "/").removeprefix("./")
        if item.endswith("/"):
            item += "**"
        if not allowed_path(item):
            invalid = True
        elif item not in covers:
            covers.append(item)
    page = {"path": rel, "title": title[:180], "covers": covers, **info}
    if invalid:
        page["invalidMapping"] = True
    # CommonMark drops closing hashes ("## Files ##"), so section anchors must too.
    headings = [re.sub(r"[ \t]+#+$", "", h) or h
                for h in re.findall(r"^#{2,3}[ \t]+(.+?)\s*$", text, re.M)]
    if headings:
        page["sections"] = [s[:140] for s in headings[:80]]
    return page


def _candidates(root: Path):
    """Yield the visible Markdown paths without opening articles or falling back to README."""
    for folder in _doc_roots(root):
        if not folder.is_dir() or is_link(folder) or nested_project(folder):
            continue
        for directory, dirs, names in os.walk(folder):
            here = Path(directory)
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in _SKIP
                       and not is_link(here / d) and not nested_project(here / d)]
            for name in names:
                if not name.lower().endswith(".md") or name.startswith("."):
                    continue
                p = here / name
                rel = p.relative_to(root).as_posix()
                if local_page(rel):
                    try:
                        if is_link(p) or not p.is_file() or p.stat().st_nlink != 1:
                            continue
                    except OSError:
                        continue
                elif not source_file(root, rel):
                    continue
                yield rel


def page_paths(root: Path):
    """Keep ignored files out of the shared reader and MCP, even in docs/."""
    if is_local(root):
        yield from _candidates(root)
        return
    from .pilot import _exclude_ignored
    names = dict.fromkeys(_candidates(root))
    if _exclude_ignored(root, names):
        yield from names


def pages(root: Path) -> list[dict]:
    """List visible pages without reading every document in full."""
    from .settings import guide_paths, configured
    result = []
    for rel in page_paths(root):
        try:
            with (root / rel).open(encoding="utf-8-sig", errors="replace") as f:
                result.append(_metadata(rel, f.read(65536)))
        except OSError:
            continue
    known = {page["path"] for page in result}
    for rel in guide_paths(root):
        if rel in known:
            continue
        try:
            with (root / rel).open(encoding="utf-8-sig", errors="replace") as f:
                # External guides are sources. Embedded comments cannot grant ownership.
                result.append(dict(_metadata(rel, f.read(65536)), guide=True, covers=[]))
        except OSError:
            continue
    if not result and not configured(root):
        # A freshly cloned project can be read immediately, even before init.
        for filename in ("README.md", "Readme.md", "readme.md"):
            p = root / filename
            if source_file(root, filename):
                from .pilot import _exclude_ignored
                names = {filename: None}
                if not _exclude_ignored(root, names) or not names:
                    break
                with p.open(encoding="utf-8-sig", errors="replace") as f:
                    result.append(_metadata(filename, f.read(65536)))
                break
    return sorted(result, key=lambda a: (a.get("guide", False),
                                         a["path"].casefold() not in ("docs/index.md", LOCAL_WIKI+"index.md"),
                                         a["path"].count("/"), a["title"].casefold()))


def _listed(root: Path, rel: str) -> bool:
    """Check membership by name. Only the README fallback depends on the other pages' contents."""
    from .pilot import _exclude_ignored
    from .settings import guide_paths, configured
    names = {rel: None}
    # Same result as page_paths(): Git applies ignore rules to each name on its own.
    if rel in _candidates(root) and (is_local(root) or (_exclude_ignored(root, names) and names)):
        return True
    if rel in guide_paths(root):
        return True
    return (rel in ("README.md", "Readme.md", "readme.md") and not configured(root)
            and any(p["path"] == rel for p in pages(root)))


def read_page(root: Path, rel: str) -> str:
    """Only serve regular Markdown pages already known to the wiki."""
    if not (allowed_path(rel) or local_page(rel)) or not _listed(root, rel):
        raise ValueError("Page not available")
    path = root / rel
    if (not path.resolve().is_relative_to(root.resolve()) or is_link(path) or not path.is_file()
            or path.stat().st_nlink != 1):
        raise ValueError("Page not available")
    with path.open("rb") as f:
        data = f.read(MAX_PAGE + 1)
    if len(data) > MAX_PAGE:
        raise ValueError("Page exceeds 2 MB")
    return data.decode("utf-8-sig", "replace")


@lru_cache(maxsize=512)
def _compiled(pattern: str):
    pieces = re.split(r"(\*\*/|\*\*|\*|\?)", pattern)
    syntax = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
    return re.compile("".join(syntax.get(piece, re.escape(piece)) for piece in pieces))


def _match(pattern: str, path: str) -> bool:
    # Literal paths can outnumber the regex cache in large projects.
    if "*" not in pattern and "?" not in pattern:
        return pattern == path
    return _compiled(pattern).fullmatch(path) is not None


def _owner_lookup(index: list[dict]):
    """Literal mappings are a dict lookup. Only globs are tested against each path."""
    literal, globs = {}, []
    for pos, page in enumerate(index):
        for pattern in page["covers"]:
            if "*" in pattern or "?" in pattern:
                globs.append((pos, pattern))
            else:
                literal.setdefault(pattern, set()).add(pos)
    return literal, globs


def owners(index: list[dict], path: str, lookup=None) -> list[dict]:
    # Existing manuals are ordinary source materials for a private wiki.
    if not allowed_path(path) or (is_doc(path) and not (index and local_page(index[0]["path"]))):
        return []
    literal, globs = lookup or _owner_lookup(index)
    found = set(literal.get(path, ()))
    for pos, pattern in globs:
        if pos not in found and _match(pattern, path):
            found.add(pos)
    return [index[pos] for pos in sorted(found)]


def review(index: list[dict], edits: list[dict]) -> list[dict]:
    """A co-edit is not evidence that the final source version was reviewed."""
    pending = {}
    lookup = _owner_lookup(index)
    for item in edits:
        for path in (item["path"], item.get("old_path")):
            if not path:
                continue
            for doc in owners(index, path, lookup):
                key = doc["path"]
                row = pending.setdefault(key, {"doc": key, "title": doc["title"], "paths": []})
                if path not in row["paths"]:
                    row["paths"].append(path)
    return list(pending.values())
