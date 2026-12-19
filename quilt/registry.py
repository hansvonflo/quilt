"""Convert only Agent Gates' known hub tables. No filesystem access."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import posixpath
import re
from urllib.parse import unquote

from .core import allowed_path, visible_lines


# Match the shipped instructions literally (apart from wrapping). A user's
# paragraph under the same heading must survive, even when it mentions rules.
_SKIP = {
    "0680e8edf29109ede9a038b4997cf70fa3d0d5235e569f2f9002140e46d8a642",
    "43bbd3f862489532ef34a6ac490d683d30c382843d50742c25e7eda5892fe291",
    "23a71ae9d3209496e0c1e967b019d7443b3117d992a4939bfe75d16501feb11a",
    "d636599e6de18d29a37afd9ff8eb1e788643195f74429f9ef4330120a2caf3c3",
    "c8e851e346b2fb881a32ce1fd195e977c773d3dcdf31fc8c508082c1c65892bb",
    "c691adfc21f36c980595362d23245c4fc0050f9e29253f140aa0f5843cf36d10",
    "4582ca15aaad625cd11733306f2042df7cecb37d928119bf3fc38607f659eca0",
    "4f2f8f8544765a5b1856d7dc977c00896730641e1957e0e0b4f79e45d1b94ab6",
    "18a157ba4ef91c24352f0d212e41fbfd4b8c72bee510fe225a74c7f82f7e8988",
    "0dfb972c7967af0ea9e7068c3efa34d15a296817777b930ae91e0230a95b21fe",
    "af3cfc707d175ac6184e330a47fde4127c1a1109f53daa03c30a6a267cb20036",
    "9cec2c21b16953d89a23a1f95ba088eb78f6cf9a9e5ae54582744e86f63538f4",
}
_REGISTRY = {"source-of-truth registry", "source of truth registry", "quellenregister",
             "wissensregister", "source-of-truth-register", "zuständigkeiten", "register",
             "register der zuständigkeiten"}
_TOPICS = {"topics", "themen"}
_RELATED = {"entscheidungsdetails und archivierte ideen"}
_HEADINGS = {"how knowledge is organized", "how these docs are maintained"} | _REGISTRY
_LINK = re.compile(r"\[([^\[\]]+)\]\(([^()\s]+)\)")
_SOURCE = re.compile(r"`([^`]+)`(?:[ \t]+(\([^`()]+\)))?")


def _clean(lines):
    visible = list(visible_lines(lines, allow_comments=True))
    output = []
    i = 0
    while i < len(lines):
        j = i + 1
        # The known three-line example sits between a separator and data rows.
        if lines[i].strip().startswith("<!-- Example row -"):
            j = min(i + 3, len(lines))
        elif lines[i].strip() and not lines[i].lstrip().startswith("|"):
            while j < len(lines) and lines[j].strip() and not lines[j].lstrip().startswith("|"):
                j += 1
        elif visible[i] == "| Level | Location | Holds |":
            j = min(i + 4, len(lines))
        block = " ".join(" ".join(lines[i:j]).split())
        if visible[i] and sha256(block.encode()).hexdigest() in _SKIP:
            if j < len(lines) and not lines[j].strip():
                j += 1
        elif (visible[i] and block.startswith("Hub and source-of-truth registry for ")
              and block.endswith(" Read this first on every coding task, then open the detail "
                                 "docs for the area you are touching.")):
            output.append(block.removeprefix("Hub and source-of-truth registry for ").rsplit(
                " Read this first on every coding task,", 1)[0])
        else:
            output.extend(lines[i:j])
        i = j
    return output


@dataclass(frozen=True)
class _Entry:
    page: str
    href: str
    label: str
    topic: str
    notes: tuple[str, ...] = ()


def _entry(hub, title, raw_link, known, notes=()):
    link = _LINK.fullmatch(raw_link)
    if not title or not link or "{{" in title:
        raise ValueError("use one topic and one local Markdown link")
    label, href = link.groups()
    dest = unquote(href.split("#", 1)[0])
    page = posixpath.normpath(posixpath.join(posixpath.dirname(hub), dest))
    if (not allowed_path(page) or not page.lower().endswith(".md")
            or page not in known or page == hub or any(c in dest for c in "\\?:")):
        raise ValueError(f"check the linked wiki page {href!r}")
    return _Entry(page, href, label, title, tuple(notes))


def _paths(cell):
    """Only backticks declare sources. Preserve symbol notes with their path."""
    if cell in {"-", "–", "—"}:
        return [], []
    patterns, notes = [], []
    pos = 0
    for match in _SOURCE.finditer(cell):
        if cell[pos:match.start()].strip() not in ({",", ";"} if pos else {""}):
            raise ValueError("separate source paths with commas")
        pos = match.end()
        pattern = match[1].strip().replace("\\", "/").removeprefix("./")
        if pattern.endswith("/"):
            pattern += "**"
        if any(part.lower().startswith(".env") for part in pattern.split("/")):
            # Keep the existing reference as prose, never as a Quilt mapping.
            notes.append(match[0])
            continue
        if not allowed_path(pattern) or any(c in pattern for c in ",<>|{}"):
            raise ValueError("check the repository-relative source path")
        patterns.append(pattern)
        if match[2]:
            notes.append(match[0])
    if not patterns or cell[pos:].strip():
        raise ValueError("check backticked source paths and exclude private files")
    return patterns, notes


def _list(entries):
    """Keep distinct anchors, grouping each page and its descriptions once."""
    pages = {}
    for entry in entries:
        groups = pages.setdefault(entry.page, {})
        titles = groups.setdefault(entry.href, {})
        titles[entry.topic] = None
        filename = posixpath.basename(entry.page)
        if entry.label not in {filename, entry.page, filename[:-3]}:
            titles[entry.label] = None
        for note in entry.notes:
            titles[note] = None
    result = []
    for page, groups in pages.items():
        plain = [href for href in groups if "#" not in href]
        for href in plain + [href for href in groups if "#" in href]:
            title, *details = groups[href]
            # "Workers & retries" and "Retries & failures" share one concept.
            if len(details) == 1 and " & " in title and " & " in details[0]:
                left, right = title.split(" & "), details[0].split(" & ")
                if left[-1].casefold() == right[0].casefold():
                    title = ", ".join(left) + " & " + " & ".join(right[1:])
                    details.clear()
            if "[" in title or "]" in title:
                details.insert(0, title)
                title = posixpath.basename(page)
            indent = "  " if plain and "#" in href else ""
            line = f"{indent}- [{title}]({href})"
            result.append(line + (" — " + " · ".join(details) if details else ""))
    return result


def _kind(header):
    if header in (["topic", "doc"], ["thema", "dokument"], ["thema", "seite"], ["thema", "doku"]):
        return "topics"
    if header == ["thema", "ebene", "zuständiges dokument", "code"]:
        return "registry"
    if (len(header) == 4 and header[0] in {"concept", "konzept"}
            and header[1] in {"level", "ebene"}
            and header[2] in {"owner doc", "owner", "owner-dokument", "zuständige seite"}
            and header[3] in {"code source", "code-quelle", "codequelle", "quellpfad"}):
        return "registry"
    return None


def _cells(line):
    return [cell.strip() for cell in line[1:-1].split("|")]


def convert_hub(path: str, text: str, known_pages: set[str], *,
                anchors: set[str] | None = None) -> tuple[str, dict[str, list[str]], list[str]]:
    """Return a lean hub and owner patterns. Leave unsupported rows for review."""
    if posixpath.basename(path).lower() != "index.md" or not allowed_path(path):
        return text, {}, []
    anchors = (anchors or set()) | {a.casefold() for a in re.findall(r"\]\([^)\n]*#([^)\n]+)\)", text)}
    lines = _clean(text.splitlines())
    visible = list(visible_lines(lines))
    owners, warnings = {}, []
    topics, concepts = [], []
    drop, headings, related = set(), {}, {}
    section = ""
    registry_at = topics_at = None
    saw_registry = False
    for i, line in enumerate(visible):
        if line and line.startswith("#"):
            section = line.removeprefix("## ").strip().casefold()
            headings[i] = section
        if not line or not line.startswith("|") or not line.endswith("|"):
            continue
        header = [cell.casefold() for cell in _cells(line)]
        kind = _kind(header)
        if not kind or (kind == "topics" and section not in _TOPICS | _RELATED):
            continue
        saw_registry |= kind == "registry"
        if i + 1 >= len(lines) or not visible[i + 1]:
            continue
        divider = _cells(visible[i + 1])
        if len(divider) != len(header) or not all(re.fullmatch(r":?-+:?", s) for s in divider):
            continue
        j = i + 2
        # A comment or example can interrupt a table. Never remove its header
        # while a later row might be left behind without a source mapping.
        end = j
        while end < len(lines) and visible[end] and visible[end].startswith("|"):
            end += 1
        while end < len(lines) and visible[end] is None:
            end += 1
        if end < len(lines) and visible[end].startswith("|"):
            warnings.append(f"{path} — kept interrupted {kind} table. Review the rows.")
            continue
        keep_header = False
        while j < len(lines) and visible[j] and visible[j].startswith("|"):
            row = _cells(visible[j])
            try:
                if not visible[j].endswith("|") or len(row) != len(header):
                    raise ValueError("check the number of columns")
                if kind == "registry":
                    if row[1] not in {"1", "2"}:
                        raise ValueError("check the area level")
                    patterns, notes = _paths(row[3])
                    item = _entry(path, row[0], row[2], known_pages, notes)
                    if patterns:
                        values = owners.setdefault(item.page, [])
                        values.extend(p for p in patterns if p not in values)
                    concepts.append(item)
                    if registry_at is None:
                        registry_at = i
                elif section in _RELATED:
                    # Editorial context above this table applies only to these links.
                    item = _entry(path, row[0], row[1], known_pages)
                    related.setdefault(i, []).append(item)
                else:
                    topics.append(_entry(path, row[0], row[1], known_pages))
                    if topics_at is None:
                        topics_at = i
                drop.add(j)
            except ValueError as error:
                warnings.append(f"{path} — kept {row[0][:80]!r}, {error}")
                keep_header = True
            j += 1
        if not keep_header and j > i + 2:
            drop.update((i, i + 1))

    if not concepts:
        if not saw_registry and not _REGISTRY.intersection(headings.values()):
            return text, {}, []
        if not warnings:
            warnings.append(f"{path} — check the registry columns, no mappings could be transferred")
        return text, {}, warnings
    # A hand-written Topics section may already use a plain list of links.
    topic_heading = next((i for i, name in headings.items() if name in _TOPICS), None)
    if topics_at is None and topic_heading is not None:
        topics_at = topic_heading + 1
        while topics_at < len(lines) and not lines[topics_at].strip():
            topics_at += 1
        end = next((i for i in headings if i > topic_heading), len(lines))
        bullets = [i for i in range(topics_at, end) if lines[i].strip()]
        if bullets and all(visible[i] and re.match(r"^[-*] ", lines[i])
                           and _LINK.fullmatch(lines[i][2:]) for i in bullets):
            try:
                topics = [_entry(path, _LINK.fullmatch(lines[i][2:])[1], lines[i][2:], known_pages)
                          for i in bullets]
                drop.update(bullets)
            except ValueError as error:
                warnings.append(f"{path} — kept the topic list, {error}")
    insert = topics_at if topics_at is not None else registry_at
    listing = _list(topics + concepts)
    if topics_at is None and insert in drop:
        german = any(v in _REGISTRY and not v.endswith("registry") for v in headings.values())
        listing[:0] = ["## Themen" if german else "## Topics", ""]
    if insert not in drop and insert < len(lines):
        listing.append("")
    for i, section in headings.items():
        if section not in _HEADINGS or section.replace(" ", "-") in anchors:
            continue
        j = i + 1
        while j < len(lines) and j not in headings and (j in drop or not lines[j].strip()):
            j += 1
        if j == len(lines) or j in headings:
            drop.update(range(i, j))
            if i < insert < j and j < len(lines):
                listing.append("")
    result = []
    for i in range(len(lines) + 1):
        if i == insert:
            if result and result[-1].strip():
                result.append("")
            result.extend(listing)
        if i in related:
            result.extend(_list(related[i]))
            if i not in drop:
                result.append("")
        if i < len(lines) and i not in drop:
            result.append(lines[i])
    nl = "\r\n" if "\r\n" in text else "\n"
    return nl.join(result).rstrip("\r\n") + (nl if text.endswith("\n") else ""), owners, warnings
