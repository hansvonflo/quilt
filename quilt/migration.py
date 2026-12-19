"""Convert recognizable Agent Gates documentation without guessing project facts."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re

from .core import MAX_PAGE, _metadata, allowed_path, is_doc, is_link, pages, visible_lines
from .registry import convert_hub

# Only complete, recognizable structures are candidates for rewriting.
_HEAD = re.compile(r"^(#{1,6})[ \t]+(.+?)\s*$")
_MAPPING = re.compile(r"^\s*<!--\s*quilt:\s*(.*?)\s*-->\s*$", re.I)
_GENERATED = re.compile(r"^\s*@?(?:auto[- ]?)?generated\b|\bgenerated\s+by\b|\bdo\s+not\s+edit\b", re.I)
_LABELS = {
    "mechanism": "How it works", "mechanismus": "So funktioniert es",
    "specifics": "Details", "besonderheiten": "Details",
    "avoid": "Pitfalls", "vermeiden": "Stolperfallen",
    "files": "Code references", "dateien": "Im Code",
}


def _generated(text):
    """Look only in header comments, not examples or Quilt path mappings."""
    lines = text.removeprefix("\ufeff").split("\n", 32)[:32]
    for i, line in enumerate(visible_lines(lines, allow_comments=True)):
        if not line or line.startswith("# ") or _MAPPING.fullmatch(line):
            continue
        if not line.startswith("<!--"):
            break
        comment = "\n".join(lines[i:]).partition("<!--")[2].partition("-->")[0]
        if _GENERATED.search(comment):
            return True
    return False


def _visible(lines):
    for i, line in enumerate(visible_lines(lines, allow_comments=True)):
        if line is not None and (not line.startswith("<!--") or _MAPPING.fullmatch(line)):
            yield i


def _table(lines, visible, begin, end):
    """Turn a two-column role/path table into a short reference list, or leave it alone."""
    indexes = [i for i in range(begin, end) if lines[i].strip()]
    if len(indexes) < 3 or not all(i in visible for i in indexes):
        return []
    rows = []
    for i in indexes:
        text = lines[i].strip()
        if not text.startswith("|") or not text.endswith("|"):
            return []
        cols = [c.strip() for c in text[1:-1].split("|")]
        if len(cols) != 2 or not all(cols):
            return []
        rows.append(cols)
    if [x.casefold() for x in rows[0]] not in (["role", "path"], ["rolle", "pfad"]):
        return []
    if not all(re.fullmatch(r":?-{2,}:?", c) for c in rows[1]):
        return []
    return rows[2:]


def _sources(rows):
    for role, value in rows:
        if re.search(r"\b(owned by|owner doc|zuständig|verantwortet von)\b", role, re.I):
            continue
        for item in re.findall(r"\x60([^\x60]+)\x60", value):
            path = item.split("::", 1)[0].replace("\\", "/").removeprefix("./")
            # A Files row can also name selectors and symbol prefixes in backticks.
            if "/" not in path and not re.fullmatch(r"[\w*-][\w.*-]*\.[\w-]+", path):
                continue
            parts = PurePosixPath(path.lower()).parts
            if (not parts or is_doc(path) or {"tests", "test", "__tests__", "spec"} & set(parts)
                    or parts[-1].startswith("test_") or re.search(r"[._-](?:spec|test)\.", parts[-1])):
                continue
            if path.endswith("/"):
                path += "**"
            if allowed_path(path) and not re.search(r"[,<>{}|\x60]", path):
                yield path


def topic(text: str, registered: list[str], anchors: set[str]) -> tuple[str, list[str]]:
    """Preserve free-form sections, language, examples and existing link targets."""
    if _generated(text):
        return text, ["Generated page left unchanged."]
    lines = text.splitlines()
    visible = set(_visible(lines))
    headings = [(i, len(m[1]), m[2]) for i in sorted(visible) if (m := _HEAD.match(lines[i]))]
    titles = [i for i, size, _ in headings if size == 1]
    sections = [(i, name.casefold()) for i, size, name in headings if size == 2]
    names = {name for _, name in sections}
    looks_old = (bool(names & {"mechanism", "mechanismus", "specifics", "besonderheiten"})
                 and len(names & _LABELS.keys()) >= 2)
    if not looks_old:
        looks_old = any(
            name in {"files", "dateien"} and
            _table(lines, visible, start + 1, sections[i + 1][0] if i + 1 < len(sections) else len(lines))
            for i, (start, name) in enumerate(sections))
    if not looks_old and not registered:
        return text, []
    if len(titles) != 1 or (sections and titles[0] > sections[0][0]) or "{{" in lines[titles[0]]:
        return text, ["Review the page title and source mapping manually."]
    title = titles[0]
    markers = [i for i in sorted(visible) if _MAPPING.fullmatch(lines[i])]
    if any("{{" in p or "-->" in p or "," in p or not allowed_path(p) for p in registered):
        return text, ["Unrecognized code path in registry."]
    existing = [p.strip() for i in markers for p in _MAPPING.fullmatch(lines[i])[1].split(",")]
    if any(not p or not allowed_path(p.rstrip("/").removeprefix("./")) for p in existing):
        return text, ["Review custom Quilt mapping manually."]
    inferred, notes = [], []
    if looks_old:
        for idx, (start, name) in reversed(list(enumerate(sections))):
            if name not in _LABELS:
                continue
            end = sections[idx + 1][0] if idx + 1 < len(sections) else len(lines)
            body = lines[start + 1:end]
            if name in {"files", "dateien"}:
                rows = _table(lines, visible, start + 1, end)
                if rows:
                    inferred.extend(_sources(rows))
                    if name not in anchors:
                        lines[start + 1:end] = [""] + [f"- {role} — {value}" for role, value in rows] + [""]
                elif any(s.strip() for s in body):
                    notes.append("Non-standard file references preserved. Check their mapping.")
                    continue
            if name in anchors:
                continue
            if not any(s.strip() for s in body):
                del lines[start:end]
                continue
            if name in {"specifics", "besonderheiten"}:
                first = next(i for i in range(start + 1, end) if lines[i].strip())
                if first in visible and lines[first].startswith("### "):
                    for i in range(first, end):
                        if i in visible and re.match(r"^#{3,6}\s+", lines[i]):
                            lines[i] = lines[i][1:]
                    del lines[start:first]
                    continue
            lines[start] = "## " + _LABELS[name]
    covers = list(dict.fromkeys(existing + registered + inferred))
    if covers and (not markers or set(covers) != set(existing)):
        for i in reversed([i for i in _visible(lines) if _MAPPING.fullmatch(lines[i])]):
            del lines[i]
            if i < title:
                title -= 1
        lines.insert(title + 1, "<!-- quilt: " + ", ".join(covers) + " -->")
        if title + 2 < len(lines) and lines[title + 2].strip():
            lines.insert(title + 2, "")
    if not covers:
        notes.append("No code mapping found. Identify the source before adding one.")
    if lines == text.splitlines():
        return text, notes
    return "\n".join(lines).rstrip("\n") + "\n", notes


def _load(root, path):
    f = root / path
    if not f.resolve().is_relative_to(root) or is_link(f) or not f.is_file() or f.stat().st_size > MAX_PAGE:
        raise ValueError(f"{path} cannot safely be migrated")
    data = f.read_bytes()
    text = data.decode("utf-8-sig")
    if len(data) > MAX_PAGE or "\0" in text or "\r" in text.replace("\r\n", ""):
        raise ValueError(f"Check file encoding and size of {path}")
    if "\r\n" in text and "\n" in text.replace("\r\n", ""):
        raise ValueError(f"Mixed line endings in {path}. Normalize them before migration.")
    return data, text.replace("\r\n", "\n")


def migrate_docs(root: Path, notes: list[str], *, rules: list[str] | None = None) -> dict[str, tuple[bytes, bytes]]:
    """Plan all edits before applying any. Never follow links outside this checkout."""
    sources = {p["path"]: _load(root, p["path"]) for p in pages(root) if is_doc(p["path"])}
    originals = {p: text for p, (_, text) in sources.items()}
    revised = originals.copy()
    generated = {p for p, text in originals.items() if _generated(text)}
    editable = set(originals) - generated
    if generated:
        sample = ", ".join(sorted(generated)[:3])
        notes.append(f"Skipped {len(generated)} generated page(s): {sample}"
                     + (" …" if len(generated) > 3 else ""))
    # Protect anchors that other pages, including the registry, still link to.
    anchors = {a.casefold() for text in originals.values()
               for a in re.findall(r"\]\([^)\n]*#([^)\n]+)\)", text)}
    targets = defaultdict(list)
    for path, text in originals.items():
        if path in generated or PurePosixPath(path).name.casefold() != "index.md":
            continue
        title, _, rest = text.partition("\n")
        # Empty Agent Gates hub with only the project name substituted.
        if (title.startswith("# ") and sha256(rest.encode()).hexdigest()
                == "ed05c186cd53e365e847b20deeb07ffb95c77e769c9827b280421546bdedcdfa"):
            revised[path] = ("# Project wiki" if "{{" in title else title) + "\n"
            continue
        hub, mapping, warnings = convert_hub(path, text, editable, anchors=anchors)
        notes.extend(warnings)
        revised[path] = hub
        for page, patterns in mapping.items():
            targets[page].extend(patterns)
    for path, text in revised.items():
        if path in generated or (originals[path] != text and not targets[path]):
            continue
        result, warnings = topic(text, targets[path], anchors)
        if targets[path]:
            # Only discard a registry entry when the actual hook reader can see its replacement.
            mapped = _metadata(path, result[:65536])["covers"]
            if not set(targets[path]).issubset(mapped):
                reason = warnings[0] if warnings else "Source mapping is outside the visible page header."
                raise ValueError(f"{path}: {reason} Registry left intact.")
        notes.extend(f"{path}: {msg}" for msg in warnings)
        revised[path] = result
    if rules:
        for name in rules.copy():
            if any(name in text for text in revised.values()):
                notes.append(f"Kept {name} because a page still refers to it.")
                rules.remove(name)
    changes = {}
    for path, text in revised.items():
        data, old = sources[path]
        if old == text:
            continue
        encoding = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
        new = text.replace("\n", "\r\n") if b"\r\n" in data else text
        encoded = new.encode(encoding)
        if len(encoded) > MAX_PAGE:
            raise ValueError(f"Converted page exceeds 2 MB: {path}")
        changes[path] = data, encoded
    return changes
