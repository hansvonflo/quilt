"""Advisory wiki checks. Report locations, never paragraph text or link queries."""
from __future__ import annotations

from hashlib import blake2b
from pathlib import Path
import posixpath
import re
import unicodedata
from urllib.parse import unquote

from . import settings
from .core import MAX_PAGE, allowed_path, is_doc, is_link, local_page, owners, visible_lines


_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\.md")
_LINK = re.compile(r'(?<![!\\])\[([^\[\]]*)\]\(\s*(<[^>]+>|[^\s()]+)(?:\s+"[^"]*")?\s*\)')
_CODE = re.compile(r"`[^`]+`")
_ASSET = re.compile(r'!?\[[^\[\]]*\]\(\s*<?((?:\./)?(?:\.quilt/)?assets/[^\s()>]+)')
_NON_PROSE = re.compile(r"^(?:[#>|<]|[-*+]\s|\d+[.)]\s|\[[^\]]+\]:)")


def _read(root, name):
    """The index may predate a rename or a replacement with a link."""
    path = root
    for part in name.split("/"):
        path /= part
        if is_link(path):
            return None
    if not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > MAX_PAGE:
        return None
    with path.open("rb") as stream:
        data = stream.read(MAX_PAGE + 1)
    if len(data) <= MAX_PAGE:
        return data.decode("utf-8-sig", "replace")


def fold(text):
    """Compare without case. PDFs and macOS sources may store umlauts decomposed."""
    return unicodedata.normalize("NFC", text).casefold()


def unfold(text, folded, pos):
    """Map a position in folded NFC text back to the text. Casefolding lengthens ß."""
    if len(folded) == len(text):
        return pos
    size = 0
    for index, char in enumerate(text):
        size += len(char.casefold())
        if size > pos:
            return index
    return len(text)


def _area(name):
    if local_page(name):
        return ".quilt/wiki"
    parts = name.split("/")
    return "/".join(parts[:name.lower().split("/").index("docs") + 1])


def _targets(name, line):
    for match in _LINK.finditer(_CODE.sub("", line)):
        path = unquote(re.split(r"[?#]", match[2].strip("<>"), maxsplit=1)[0])
        if not path or ":" in path or path.startswith("/"):
            continue
        target = posixpath.normpath(posixpath.join(posixpath.dirname(name), path))
        if local_page(target) or (allowed_path(target) and is_doc(target)
                and not any(part.startswith(".") for part in target.split("/"))):
            yield target


def _paragraphs(lines):
    """Compare substantial runs of prose, not navigation, code or table rows."""
    block = []
    for number, line in enumerate(lines, 1):
        if line and not _NON_PROSE.match(line):
            block.append(line)
            continue
        if block:
            body = " ".join(block)
            prose = _LINK.sub("", _CODE.sub("", body))
            if len(prose) >= 120 and len(prose.split()) >= 18:
                normalized = " ".join(re.findall(r"\w+", _LINK.sub(r"\1", body).casefold()))
                yield number - len(block), blake2b(normalized.encode(), digest_size=16).digest()
            block.clear()


def find_pages(root: Path, index: list[dict], query: str) -> list[dict]:
    """Prefer a direct owner over incidental mentions. Never print page bodies."""
    path = query.strip().replace("\\", "/").removeprefix("./")
    if not path:
        return index
    direct = owners(index, path)
    if direct:
        return direct
    needle = " ".join(fold(path).split())
    words = needle.split()
    bodies = {}

    def body(page):
        if page["path"] not in bodies:
            try:
                text = _read(root, page["path"])
            except OSError:
                text = None
            bodies[page["path"]] = text and " ".join(fold(text).split())
        return bodies[page["path"]]

    # Fall back to all words in any order, as in the reader search.
    for found in ((lambda s: needle in s), (lambda s: all(w in s for w in words))):
        primary, secondary, mentions = [], [], []
        for page in index:
            fields = fold(" \n".join([page["title"], page["path"], *page["covers"]]))
            if found(fields):
                primary.append(page)
            elif found(fields + " \n" + fold(" \n".join(page.get("sections", [])))):
                secondary.append(page)
            elif (text := body(page)) and found(text):
                mentions.append(page)
        if primary or secondary or mentions or len(words) < 2:
            break
    return primary + secondary + mentions


def quality_issues(root: Path, index: list[dict], *, alias: str = "",
                   seen: dict | None = None) -> list[str]:
    """Share only paragraph digests and their locations for an explicit multi-repo check."""
    if is_link(root):
        return []
    index = [p for p in index if not p.get("guide")]
    known = {p["path"] for p in index if local_page(p["path"]) or
             (allowed_path(p["path"]) and is_doc(p["path"])
              and not any(part.startswith(".") for part in p["path"].split("/")))}
    issues = []
    german = settings.load(root)["language"] == "de"

    def hint(location, english, deutsch):
        issues.append(f"{location} — {deutsch if german else english}")

    mapped = {}
    for page in index:
        for pattern in page.get("covers", []):
            mapped.setdefault(pattern, []).append(page["path"])
    for pattern, paths in sorted(mapped.items()):
        if len(paths) > 1:
            places = ", ".join(paths)
            hint(pattern, f"shared mapping in {places}. Check which page explains each behavior.",
                 f"mehrfach zugeordnet in {places}. Prüfe, welche Seite welches Verhalten erklärt.")
    titles, edges = {}, {}
    paragraphs = {} if seen is None else seen
    for name in sorted(known):
        try:
            text = _read(root, name)
        except OSError:
            text = None
        if text is None:
            hint(name, "cannot check this page. Check its size and location.",
                 "Seite nicht prüfbar. Prüfe Größe und Pfad.")
            continue
        filename = posixpath.basename(name)
        if filename.casefold() not in {"index.md", "readme.md"} and not _NAME.fullmatch(filename):
            hint(name, "use a lowercase kebab-case filename, including acronyms.",
                 "Verwende einen Dateinamen in kebab-case. Schreibe auch Kürzel klein.")
        lines = list(visible_lines(text.splitlines()))
        if sum(len((line or "").split()) for line in lines) > 700:
            hint(name, "long article. Check for repetition or separate topics.",
                 "Langer Artikel. Prüfe, ob er Wiederholungen oder mehrere eigenständige Themen enthält.")
        lines.append("")  # Flush the last paragraph even without a trailing blank line.
        edges[name] = set()
        missing, repeated = set(), set()
        headings = []
        for number, line in enumerate(lines, 1):
            if not line:
                continue
            for asset in _ASSET.findall(_CODE.sub("", line)):
                ref = unquote(asset).removeprefix("./")
                if (not local_page(name) and not ref.startswith(".quilt/")
                        and not re.fullmatch(r"assets/[a-f0-9]{24}\.[a-zA-Z0-9]+", ref)):
                    continue  # Existing relative media in a shared handbook belong to the repository.
                from .local import media_path
                try:
                    media_path(root, ref)
                except (OSError, ValueError):
                    hint(f"{name}:{number}", "missing local media. Check the quilt_assets path.",
                         "Lokale Mediendatei fehlt. Prüfe den Pfad aus quilt_assets.")
            if heading := re.fullmatch(r"#[ \t]+(.+)", line):
                headings.append((number, re.sub(r"\s+#+$", "", heading[1])))
            elif (re.fullmatch(r"=+", line) and number > 1 and lines[number - 2]
                  and not _NON_PROSE.match(lines[number - 2])):
                headings.append((number - 1, lines[number - 2]))
            for target in _targets(name, line):
                if target in known:
                    edges[name].add(target)
                elif target not in missing:
                    hint(f"{name}:{number}", f"broken wiki link to {target}.",
                         f"Ungültiger Wiki-Link zu {target}.")
                    missing.add(target)
        if not headings:
            hint(name, "add a single H1 page title.", "Ergänze einen Seitentitel als H1.")
        elif len(headings) > 1:
            hint(f"{name}:{headings[1][0]}", "keep only one H1 page title.",
                 "Behalte nur einen H1-Seitentitel.")
        else:
            number, title = headings[0]
            key = _area(name), " ".join(title.casefold().split())
            if key in titles:
                hint(f"{name}:{number}", f"duplicate title. Distinguish it from {titles[key]}.",
                     f"Doppelter Titel. Wähle einen anderen Titel als in {titles[key]}.")
            else:
                titles[key] = name
        for number, digest in _paragraphs(lines):
            locations = paragraphs.setdefault(digest, {})
            for page, start in locations.items():
                if page in repeated or (page == (alias, name) and number == start):
                    continue
                other_alias, other = page
                if other_alias and other_alias != alias:
                    other = f"quilt:{other_alias}/{other}"
                same = page == (alias, name)
                action = "Keep one copy at" if same else "Consider linking to"
                vorschlag = "Behalte nur die Fassung in" if same else "Erwäge einen Link zu"
                hint(f"{name}:{number}", f"repeated paragraph. {action} {other}:{start}.",
                     f"Wiederholter Absatz. {vorschlag} {other}:{start}.")
                repeated.add(page)
            locations.setdefault((alias, name), number)

    # Count indirect links, and don't impose an index on a collection without one.
    hubs = {name for name, targets in edges.items()
            if name == _area(name) + "/index.md" and (local_page(name) or targets - {name})}
    areas = {_area(name) for name in hubs}
    reached = set(hubs)
    queue = list(hubs)
    while queue:
        for target in edges.get(queue.pop(), ()):
            if target not in reached:
                reached.add(target)
                queue.append(target)
    for name in sorted(edges.keys() - reached):
        if _area(name) in areas:
            hint(name, f"orphan page. Link it from {_area(name)}/index.md or a related page.",
                 f"Verwaiste Seite. Verlinke sie in {_area(name)}/index.md oder auf einer verwandten Seite.")
    return issues
