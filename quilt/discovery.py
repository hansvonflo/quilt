"""Bounded evidence inventory for agents. The project supplies the topics."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import re

from . import autowiki, core, pilot, settings
from .changes import _SENSITIVE
from .session import local_folder


_DOCUMENT = set("md markdown mdx adoc rst txt tex typ html htm".split())
_CONFIG = set("json toml yaml yml xml ini cfg".split())
_SUPPORTED = _DOCUMENT | _CONFIG | autowiki._CODE | set(
    "css scss less sass svg sql ps1 cmd bat sh bash lua dart ex exs scala r fs fsx zig pl".split())
_HEADING = re.compile(r"(?:#{1,6} |={1,6} |<h[1-6]>)([\w][\w -]{0,69})(?:</h[1-6]>)?$", re.I)
_CREDENTIAL = re.compile(
    r"""\b(?:[\w-]{0,64}[_-])?(?:secret|token|password|passwd|api[_-]?key|private[_-]?key)["']?\s*[:=]\s*["']\S""",
    re.I,
)
_REFERENCE = re.compile(r"[\w./-]+")
_IMPORT = re.compile(r"(?:from|import|require|#include|use)\b")
_MAX_SYMBOLS = 24


def _project(root):
    root = local_folder(root)
    if not settings.configured(root):
        raise ValueError("Choose a configured Quilt project.")
    config = settings.load(root)
    if "read" not in config["allow"]:
        raise ValueError("Source discovery requires read permission.")
    return root, config


def _eligible(name):
    return (re.fullmatch(r"[\w./ -]+", name) and autowiki._permitted(name)
            and Path(name).suffix[1:].lower() in _SUPPORTED)


def _decode(raw):
    if not raw or b"\0" in raw:
        return None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        return None
    if text.strip() and not _SENSITIVE.search(text) and not _CREDENTIAL.search(text):
        return text


def _scan(root, config):
    files, _, partial = pilot._candidates(root, config, None)
    files = {path: size for path, size in files.items() if size <= 512 * 1024 and _eligible(path)}
    if partial or not pilot._exclude_ignored(root, files) or sum(files.values()) > 64 * 1024**2:
        raise ValueError("Incomplete source scan. Narrow the project scope and try again.")
    for path, raw in autowiki._sources(root, sorted(files), first=True):
        text = _decode(raw)
        if text is not None:
            yield path, sha256(raw).hexdigest(), text


def sources(root: Path) -> dict[str, str]:
    """Map eligible relative source names to SHA-256 digests of the original bytes."""
    return {path: digest for path, digest, _ in _scan(*_project(root))}


def read_source(root: Path, name: str, expected_hash: str) -> str:
    """Revalidate scope and content before checking any claim against a source."""
    root, config = _project(root)
    if (isinstance(name, str) and core.visible_source(name) and _eligible(name)
            and settings.accepts(config, name)
            and (config["storage"] == "local" or not core.is_doc(name))
            and core.source_file(root, name)):
        names = {name: None}
        if pilot._exclude_ignored(root, names) and name in names:
            try:
                raw = autowiki._read(root, name)
                if sha256(raw).hexdigest() == expected_hash:
                    text = _decode(raw)
                    if text is not None:
                        return text
            except OSError:
                pass
    raise ValueError("Source changed or is unavailable. Refresh the project plan.")


def _kind(path):
    suffix = Path(path).suffix[1:].lower()
    if suffix in _DOCUMENT:
        return "document"
    if suffix in _CONFIG:
        return "configuration"
    return "test" if autowiki._TEST.search(path) else "code"


def _anchors(lines, kind):
    """Return short declaration identifiers or headings, never literals, prose or bodies."""
    anchors = []
    document = kind == "document"
    for number, line in enumerate(core.visible_lines(lines) if document else lines, 1):
        if not line or len(line) > 1024:
            continue
        match = (_HEADING if document else autowiki._DEF).match(line)
        if not match:
            continue
        name = match[1] or match[2]
        if autowiki._permitted(name):
            anchors.append({"name": name, "line": number})
            if len(anchors) == _MAX_SYMBOLS:
                break
    return anchors


def _family(path):
    stem = Path(path).stem.casefold()
    return re.sub(r"^test_|[._-](?:test|spec)$", "", stem)


def _related(path, lines, by_name, files):
    """Suggest inspection targets. A filename match or import hint is not proof."""
    siblings = by_name[_family(path)]
    hints = {p for p in siblings if p != path and (_kind(p) == "test" or _kind(path) == "test")}
    for line in lines:
        if len(hints) >= 12:
            break
        if len(line) > 1024:
            continue
        imported = _IMPORT.match(line.lstrip())
        for token in _REFERENCE.findall(line):
            reference = token.removeprefix("./")
            if reference != path and reference in files:
                hints.add(reference)
            elif imported:
                # Only resolve unambiguous module names within this approved inventory.
                module = reference.rsplit("/", 1)[-1].removesuffix(".js").rsplit(".", 1)[-1].casefold()
                matches = [p for p in by_name.get(module, ()) if _kind(p) != "test"]
                if len(matches) == 1 and matches[0] != path:
                    hints.add(matches[0])
    return sorted(hints)[:12]


def plan(root: Path, offset: int = 0, limit: int = 30) -> dict:
    """Page through stable, observed paths. Gaps and changes refer to the full inventory."""
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Use a nonnegative offset and a limit of 1–100 files.")
    root, config = _project(root)
    previous = pilot._reviewed(root)
    index = [p for p in core.pages(root) if not p.get("guide")]
    files, selected = {}, []
    by_name = defaultdict(list)
    unmapped = changed = 0
    for i, (path, digest, text) in enumerate(_scan(root, config)):
        files[path] = digest
        by_name[_family(path)].append(path)
        owners = [p["path"] for p in core.owners(index, path)]
        change = None
        if previous.get(path) != digest:
            change = "modified" if path in previous else "added"
            changed += 1
        if not owners:
            unmapped += 1
        if offset <= i < offset + limit:
            selected.append((path, text, owners, change))
    rows = []
    for path, text, owners, change in selected:
        lines, kind = text.splitlines(), _kind(path)
        rows.append({"path": path, "hash": files[path], "kind": kind, "lines": len(lines),
                     "symbols": _anchors(lines, kind), "related": _related(path, lines, by_name, files),
                     "pages": owners, "change": change})
    return {"total": len(files), "offset": offset, "next": offset + limit if offset + limit < len(files) else None,
            "unmapped": unmapped, "changed": changed, "files": rows}
