"""Rank local Markdown passages and give the caller a bounded reading list."""
from functools import lru_cache
import re
import unicodedata

from . import dependencies, knowledge
from .core import owners, pages, visible_lines
from .quality import _read, fold, unfold

_STOP = set("how why what are was the and for to of on do does in can we i a an is with at as it its "
            "this that these my me our you your be by add make use using should would could will "
            "please into from not don doesn isn aren which where when who there then than if or so "
            "wie warum was ist sind wir ich die der das ein eine von für zum mit den zu und bei "
            "es sie er ihr mein meine dem des im am auf aus dass soll bitte nicht oder".split())
_GROUPS = (
    ("concurrent", "parallel", "simultaneous", "overlap", "conflict", "together", "gleichzeitig", "konflikt"),
    ("edit", "edits", "editing", "bearbeiten", "bearbeitung"),
    ("merge", "merging", "merged", "zusammenführen"),
    ("decision", "decisions", "rationale", "why", "entscheidung", "entscheidungen", "begründung", "warum"),
    ("test", "tests", "testing", "prüfung", "prüfen", "testreferenzen", "abnahme", "acceptance"),
    ("contract", "contracts", "vertrag", "verträge", "schema"),
    ("depend", "dependency", "dependencies", "abhängigkeit", "abhängigkeiten", "verbraucher", "consumer"),
    ("risk", "risks", "risiko", "risiken", "limits", "grenzen"),
)
_SYNONYMS = {word: group for group in _GROUPS for word in group}


def _terms(query):
    if not isinstance(query, str) or not query.strip() or len(query) > 512:
        raise ValueError("Expected a query of 1–512 characters")
    # Drop English contractions, so "it's" never searches for "s".
    words = re.findall(r"[\w@./-]+", re.sub(r"(?<=\w)['’]\w+", "", fold(query).replace("\\", "/")))
    terms = [w for w in dict.fromkeys(w.strip("./") for w in words) if w and (w not in _STOP or w in _SYNONYMS)]
    return [_SYNONYMS.get(w, (w,)) for w in terms[:16]]


@lru_cache(maxsize=256)
def _pattern(group):
    # "it" must not match "with". Longer words still match inflections and compounds ("Tastenkürzel").
    return re.compile("|".join(
        rf"(?<!\w){re.escape(w)}(?!\w)" if len(w) <= 3 else
        rf"(?<!\w){re.escape(w)}" if len(w) == 4 else re.escape(w) for w in group))


def _find(group, folded):
    if any(w in folded for w in group):
        return _pattern(group).search(folded)


def _hits(groups, text):
    folded = fold(text)
    return sum(1 for group in groups if _find(group, folded))


def _passages(body):
    heading = ""
    paragraph = []
    for line in visible_lines(body.splitlines() + [""]):
        if not line or line.startswith("#"):
            if paragraph:
                yield heading, " ".join(paragraph)
                paragraph.clear()
            if line:
                heading = line.lstrip("# ").strip()[:140]
        else:
            paragraph.append(line)


def _excerpt(line, groups):
    folded = fold(line)
    start = unfold(line, folded, min((m.start() for g in groups if (m := _find(g, folded))), default=0))
    if start < 240:
        return line
    space = line.find(" ", start - 90, start)
    return "…" + line[space + 1 if space >= 0 else start - 90:]


def _clip(text, size):
    if len(text) <= size:
        return text
    space = text.rfind(" ", 0, size + 1)
    return text[:space if space > size // 2 else size].rstrip()


def select(root, query, limit=4, budget=1800, *, wiki_only=False, index=None):
    if type(limit) is not int or type(budget) is not int or not 1 <= limit <= 20 or not 120 <= budget <= 12000:
        raise ValueError("Use 1–20 pages and 120–12000 excerpt characters")
    groups = _terms(query)
    decision = [_SYNONYMS["decision"]]
    why = decision[0] in groups
    # "Why" alone is no evidence that a page is about the task.
    topic = [group for group in groups if group != decision[0]] or groups
    bodies = {}
    if wiki_only:
        from .core import _metadata, page_paths, local_page
        # Never consult guides, a repository README or another project's grants.
        index = []
        for path in page_paths(root):
            if not local_page(path) or path == ".quilt/wiki/index.md":
                continue
            body = _read(root, path)
            if body:
                bodies[path] = body
                index.append(_metadata(path, body[:65536]))
    elif index is None:
        index = pages(root)
    paths = [term.strip(".,:`'\"()") for term in query.replace("\\", "/").split()]
    direct = {p["path"] for term in paths for p in owners(index, term)}
    links = [] if wiki_only else dependencies.report(root)
    related = set()
    named = set()
    for edge in links:
        exact = any(term.casefold() == edge["alias"].casefold() or term in edge["consumers"] for term in paths)
        if exact:
            named.update(edge["pages"])
        if exact or any(
                word in fold(query) for group in (_SYNONYMS["contract"], _SYNONYMS["dependency"])
                for word in group):
            related.update(edge["pages"])
    ranked = []
    for page in index:
        name = page["path"]
        try:
            body = unicodedata.normalize("NFC", bodies.get(name) or _read(root, name) or "")
        except OSError:
            continue
        meta = " ".join([page["title"], name, *page["covers"]])
        if name not in direct | related and not _hits(groups, meta + "\n" + body):
            continue
        record = knowledge.record(body)
        header = " ".join([*page.get("sections", []), *(record[:2] if record else ())])
        intro = _hits(groups, meta)
        headings = _hits(groups, header)
        lines = list(_passages(body))
        match = _hits(groups, " ".join([meta, header, *(line for _, line in lines)]))
        if wiki_only and name not in direct:
            # Every prompt reaches this path. One stray word of a long prompt is no evidence.
            seen = _hits(topic, " ".join([page["title"], header, *(s for _, s in lines)]))
            titled = _hits(topic, " ".join([page["title"], *page.get("sections", [])]))
            if seen < (1 if len(topic) <= 3 else 2) and not titled:
                continue
        if not match and name not in direct | related:
            continue
        passages = [(4 * _hits(groups, line) + 2 * _hits(groups, h), h, line)
                    for h, line in lines]
        weight = max((p[0] for p in passages), default=0)
        # A why-question asks for the recorded rationale, not the lead.
        _, section, line = max(passages, key=lambda p: (why and _hits(decision, p[1]) > 0, p[0]),
                               default=(0, "", ""))
        score = (1000 * (name in direct) + 30 * (name in named) + 12 * (name in related)
                 + 10 * match + 5 * intro + 3 * headings + weight)
        reasons = [key for key, yes in (("owner", name in direct), ("dependency", name in related),
                   ("topic", intro), ("section", headings), ("text", weight)) if yes]
        row = dict(path=name, title=page["title"], section=section, reasons=reasons,
                   guide=bool(page.get("guide")), excerpt=_excerpt(line, groups))
        if record:
            row.update(kind=record[0], declared=record[1])
        ranked.append((score, row))
    ranked.sort(key=lambda pair: -pair[0])
    rows = []
    remaining = budget
    for _, row in ranked[:limit]:
        if not remaining:
            break
        row["excerpt"] = _clip(row["excerpt"], min(600, remaining))
        remaining -= len(row["excerpt"])
        rows.append(row)
    return dict(pages=rows, matches=len(ranked), excerptCharacters=budget - remaining,
                dependencies=[{"alias": e["alias"], "kind": e["kind"], "state": e["state"]}
                              for e in links if set(e["pages"]) & related or _hits(groups, e["alias"])])
