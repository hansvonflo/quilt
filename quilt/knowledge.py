"""Structured decisions stay in Markdown. Completion requires independent page evidence."""
import re
from hashlib import sha256

from .core import MAX_PAGE, _match, visible_lines
from .safety import _safe

TYPES = ("project", "existing", "decision", "delivery")
STAGES = ("planned", "decided", "implemented", "verified")
_TITLES = {
    "project": ("Project goals", "Projektziele"),
    "existing": ("Existing system", "Bestehendes System"),
    "decision": ("Architecture decision", "Architekturentscheidung"),
    "delivery": ("Delivery and acceptance", "Umsetzung und Abnahme"),
}
_FIELDS = {
    "goal": ("Goal", "Ziel"), "owner": ("Responsibility", "Zuständigkeit"),
    "architecture": ("Architecture and dependencies", "Architektur und Abhängigkeiten"),
    "baseline": ("Existing guides and behavior", "Vorhandene Anleitungen und Verhalten"),
    "decision": ("Decision and rationale", "Entscheidung und Begründung"),
    "alternatives": ("Rejected alternatives", "Verworfene Alternativen"),
    "failures": ("Earlier failed attempts", "Frühere Fehlversuche"),
    "risks": ("Risks and open work", "Risiken und offene Arbeiten"),
    "criteria": ("Acceptance criteria", "Abnahmekriterien"),
    "tests": ("Test references", "Testreferenzen"),
    "result": ("Result", "Ergebnis"), "asof": ("As of", "Stand"),
    "limits": ("Limits", "Grenzen"),
}
_MARKER = re.compile(r"<!--\s*quilt-record:\s*(project|existing|decision|delivery)\s+"
                     r"(planned|decided|implemented|verified)\s*-->")


def template(kind, language):
    if kind not in TYPES or language not in ("de", "en"):
        raise ValueError("Invalid template or language")
    de = language == "de"
    keys = ["goal", "owner"]
    if kind == "existing":
        keys.append("baseline")
    if kind != "delivery":
        keys.append("architecture")
    if kind in ("decision", "existing", "project"):
        keys.extend(["decision", "alternatives", "failures"])
    keys.extend(["risks", "criteria", "tests", "result", "asof", "limits"])
    hint = ("Echte Quellen zuordnen. Testpfade in Backticks. Bei Erfolg Ergebnis mit Bestanden beginnen."
            if de else "Map real sources. Put test paths in backticks. Start a successful result with PASS.")
    return (f"# {_TITLES[kind][de]}\n<!-- quilt: src/example.py, tests/test_example.py -->\n"
            f"<!-- quilt-record: {kind} planned -->\n<!-- {hint} -->\n\n"
            + "\n".join(f"## {_FIELDS[key][de]}\n" for key in keys))


def record(text):
    """Parse one record per article. Examples in fences or commented sections do not count."""
    kind = stage = section = None
    fields = {}
    headings = {title.casefold(): key for key, titles in _FIELDS.items() for title in titles}
    for line in visible_lines(text.splitlines(), allow_comments=True):
        if not line:
            continue
        if marker := _MARKER.fullmatch(line):
            if kind:
                return None
            kind, stage = marker.groups()
        elif line.startswith("## "):
            section = headings.get(line[3:].strip().casefold())
        elif section and not line.startswith(("#", "<!--")):
            fields[section] = fields.get(section, "") + line + "\n"
    if kind:
        return kind, stage, fields


def acceptance(root, index, proof, state):
    verified = {p["path"] for p in proof["pages"] if p["state"] == "verified"}
    results = []
    for page in index:
        if page.get("guide"):
            continue
        name = page["path"]
        try:
            path = _safe(root, name)
            if not path.is_file() or path.stat().st_nlink != 1:
                continue
            with path.open("rb") as stream:
                raw = stream.read(MAX_PAGE + 1)
            if sha256(raw).hexdigest() != state["pages"].get(name, {}).get("pageHash"):
                continue
            entry = record(raw.decode("utf-8-sig"))
        except (ValueError, OSError):
            continue
        if entry is None:
            continue
        kind, declared, fields = entry
        refs = re.findall(r"`([^`\n]+)`", fields.get("tests", ""))
        missing = [k for k in ("criteria", "tests", "result", "asof", "limits") if not fields.get(k)]
        if fields.get("result") and not re.match(r"(?i)^(pass(ed)?|bestanden)\b", fields["result"]):
            missing.append("pass")
        if "tests" not in missing and (not refs or any(
                ref not in state["files"] or not any(_match(p, ref) for p in page["covers"])
                for ref in refs)):
            missing.append("mappedTests")
        effective = declared
        if declared == "verified" and name not in verified:
            missing.append("review")
        if declared == "verified" and missing:
            effective = "implemented"
        results.append({"path": name, "kind": kind, "declared": declared,
                        "stage": effective, "missing": missing})
    return results
