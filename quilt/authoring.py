"""Build a cited wiki page from role contributions. The project owns the subject matter."""
from __future__ import annotations

import json
from pathlib import Path
import posixpath
import re

from . import core, discovery, editor, settings, skills
from .changes import _SENSITIVE

_REQUIRED = {"title", "section", "summary", "body", "sources", "roles"}
_OPTIONAL = {"flow", "decision", "related"}
_MOTIVE = re.compile(r"\b(?:why|decision|rationale|reason|because|so that|in order to|"
                     r"warum|entscheidung|grund|weil|damit|begründung)\b", re.I)


def _line(value, limit, field):
    if (not isinstance(value, str) or not 1 <= len(value.strip()) <= limit or not value.isprintable()
            or any(t in value for t in ("<!--", "-->", "\x00")) or _SENSITIVE.search(value)):
        raise ValueError(f"Check {field}. Expected one line of up to {limit} characters.")
    return value.strip()


def _references(root, sources):
    if not isinstance(sources, list) or not 1 <= len(sources) <= 24:
        raise ValueError("Provide 1 to 24 exact source references.")
    files, anchors = {}, {}
    for ref in sources:
        if not isinstance(ref, dict) or set(ref) != {"path", "line", "hash"}:
            raise ValueError("Each citation needs path, line and hash from quilt plan.")
        path, number, digest = ref["path"], ref["line"], ref["hash"]
        if (not isinstance(path, str) or not isinstance(digest, str) or type(number) is not int
                or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            raise ValueError("Invalid source reference.")
        if (path, digest) not in files:
            files[path, digest] = discovery.read_source(root, path, digest).splitlines()
        lines = files[path, digest]
        if number < 1 or number > len(lines) or not lines[number - 1].strip():
            raise ValueError(f"Select a nonblank source line in {path}.")
        anchors[path, number] = lines[number - 1].strip()
    return anchors


def _related(root, target, paths):
    if not isinstance(paths, list) or len(paths) > 10 or not all(isinstance(s, str) for s in paths):
        raise ValueError("Select up to ten related pages.")
    if not paths:
        return []
    known = {p["path"]: p["title"] for p in core.pages(root) if not p.get("guide")}
    links = []
    for path in dict.fromkeys(paths):
        if path not in known or path == target:
            raise ValueError("Link an existing, different article in this project.")
        url = posixpath.relpath(path, posixpath.dirname(target))
        title = re.sub(r"[\[\]<>]", "", known[path])
        links.append(f"- [{title}](<{url}>)")
    return links


def render(root, target, article, previous=""):
    """Validate structural evidence. This does not certify the truth of free prose."""
    if not isinstance(article, dict) or _REQUIRED - article.keys() or article.keys() - _REQUIRED - _OPTIONAL:
        raise ValueError("Check article fields with quilt guide.")
    title = _line(article["title"], 120, "title")
    section = _line(article["section"], 80, "section")
    summary = _line(article["summary"], 420, "summary")
    if summary.startswith(("#", ">", "~~~", "\x60\x60\x60", "<")):
        raise ValueError("Use a plain summary, not a heading or block.")
    body = article["body"]
    if (not isinstance(body, str) or not body.strip() or len(body) > 100000
            or re.search(r"(?im)^\s*#\s|^\s*#{2,6}\s+(?:sources|quellen|decisions?|rationale|entscheidung|why|warum)\s*#*\s*$"
                         r"|<!--|\0|(?:\x60{3}|~~~)\s*quilt-flow", body) or _SENSITIVE.search(body)):
        raise ValueError("Write the article body without title, source list, raw metadata or separate decisions.")
    roles = article["roles"]
    if (not isinstance(roles, list) or not 1 <= len(roles) <= len(skills.ROLES)
            or not all(isinstance(r, str) and r in skills.ROLES for r in roles)
            or not {"technical-writer", "onboarding-guide"}.intersection(roles)):
        raise ValueError("List the skills used, including the writer or onboarding guide.")
    active = list(dict.fromkeys(roles))
    evidence = _references(root, article["sources"])
    parts = [summary]
    de = settings.load(root)["language"] == "de"
    if "flow" in article:
        flow = article["flow"]
        if not isinstance(flow, list) or not 2 <= len(flow) <= 6 or "visual-designer" not in active:
            raise ValueError("A visual designer's flow needs two to six steps.")
        steps = [_line(s, 100, "flow step") for s in flow]
        if any(s.count("|") > 1 or any(not part.strip() for part in s.split("|"))
               or "\x60" in s for s in steps):
            raise ValueError("Use a label and optional detail separated by one |.")
        parts.append("\x60\x60\x60quilt-flow\n" + "\n".join(steps) + "\n\x60\x60\x60")
    elif "visual-designer" in active:
        raise ValueError("Credit the visual designer only with a flow.")
    parts.append(body.strip())
    if "decision" in article:
        item = article["decision"]
        if (not isinstance(item, dict) or set(item) != {"path", "line", "quote"}
                or not isinstance(item["path"], str) or type(item["line"]) is not int
                or "decision-historian" not in active):
            raise ValueError("Cite the decision historian's exact source line and quote.")
        line = evidence.get((item["path"], item["line"]), "")
        quote = _line(item["quote"], 400, "decision")
        prose = re.sub(r"^(?://+|#+|>|[-*])\s*", "", line)
        statement = re.sub(r"(?i)^(?:why|decision|rationale|reason|warum|entscheidung|grund|begründung)\s*:\s*", "", prose)
        if (len(quote) < 8 or quote not in (line, prose, statement) or not _MOTIVE.search(line)
                or re.search(r"(?i)\b(?:no decision|undecided|keine entscheidung)\b", line)):
            raise ValueError("An explicit reason must occur on the cited line. Omit unsubstantiated decisions.")
        parts += ["## Entscheidung" if de else "## Decision", "> " + quote,
                  f"\x60{item['path']}:{item['line']}\x60"]
    elif "decision-historian" in active:
        raise ValueError("Credit the historian only with a documented decision.")
    links = _related(root, target, article.get("related", []))
    if links:
        parts += ["## Verwandte Artikel" if de else "## Related articles", "\n".join(links)]
    parts += ["## Quellen" if de else "## Sources",
              "\n".join(f"- \x60{path}:{line}\x60" for path, line in evidence)]
    if "human" in core.article_info(previous).get("credits", []):
        active.append("human")
    mapping = ", ".join(dict.fromkeys(path for path, _ in evidence))
    header = (f"# {title}\n<!-- quilt: {mapping} -->\n<!-- quilt-section: {section} -->\n"
              f"<!-- quilt-credits: {', '.join(active)} -->")
    return "\n\n".join([header, *parts]) + "\n"


def publish(root: Path, draft: str, article: dict):
    root = root.resolve(strict=True)
    config = settings.load(root)
    if not settings.configured(root) or not {"read", "edit"}.issubset(config["allow"]):
        raise ValueError("Article publishing requires an approved project and edit permission.")
    meta = json.loads(editor._bytes(editor._draft(root, draft, "meta.json")))
    if not isinstance(meta, dict) or not isinstance(meta.get("path"), str):
        raise ValueError("Invalid draft.")
    target = meta["path"]
    editor._path(root, target)
    before = editor._bytes(editor._draft(root, draft, "base")).decode("utf-8-sig")
    text = render(root, target, article, before)
    message = editor.save(root, draft, text=text, allow_work="jobs" in config["allow"])
    return {"path": target, "message": message, "citations": len(article["sources"])}
