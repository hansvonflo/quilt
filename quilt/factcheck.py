"""Read-only, conservative comparisons for the optional import review.

Compare individual, identifiable values. A matching declaration does not
verify an article or prove that a shortcut works at runtime.
"""
from __future__ import annotations

from itertools import islice
import json
from pathlib import Path
import re
import tomllib

from . import autowiki, core, discovery, settings


_MANIFESTS = {"pyproject.toml": "project", "Cargo.toml": "package", "package.json": None}
_NUMBER = r"\d{1,5}(?:\.\d{1,5}){1,3}(?:[-+][\w.-]{1,32})?"
_KEY = r"(?:ctrl|strg|cmd|alt|shift)(?:\s*\+\s*(?:ctrl|strg|cmd|alt|shift)){0,2}\s*\+\s*[a-z0-9]"
_SHORTCUT = re.compile(r"(?<![\w+])" + _KEY + r"(?![\w+])", re.I)
_REFERENCE = re.compile(r"`(?:\./)?([\w./-]{1,250}\.[a-z][a-z0-9]{0,9})(?::([1-9]\d{0,6}))?`", re.I)
_DECLARATION = re.compile(
    r"""(?:export\s+)?(?:(?:const|let|var)\s+)?([a-z]\w{0,34}?)[_-]?(?:Shortcut|Hotkey)\s*=\s*"""
    r"""["'](""" + _KEY + r""")["']\s*;?\s*""", re.I)
_SELECTOR = re.compile(
    r"""(?:const|let|var)\s+(\w+)\s*=\s*(?:\$|document\.querySelector)\(["']#([\w-]+)["']\)\s*;?""")
_HANDLER = re.compile(
    r"""(?:const|let|var)\s+(\w+)\s*=\s*(\w+)\.ctrlKey\s*&&\s*\2\.key(?:\.toLowerCase\(\))?"""
    r"""\s*={2,3}\s*["']([a-zA-Z0-9])["']\s*;?""")
_LABELS = {"suche": "search", "speichern": "save", "öffnen": "open"}
_LITERAL = re.compile(r"([a-zA-Z][\w-]{1,39})\s*[:=]\s*(-?\d{1,6}|true|false)[.!]?", re.I)
_PROTECTED = re.compile(r"pass|secret|token|key|auth|pin|credential|user|account|private|cookie|session|version", re.I)
_LIMIT = 16


def _version(path, text):
    """Use only the root package's version, never a dependency's or a lockfile's."""
    table = _MANIFESTS[path]
    try:
        if table:
            data = tomllib.loads(text).get(table)
            pattern = r"""(?m)^\s*version\s*=\s*["'](%s)["']"""
        else:
            data = json.loads(text)
            pattern = r'''"version"\s*:\s*"(%s)"'''
    except (ValueError, RecursionError):
        return
    if not isinstance(data, dict) or not isinstance(data.get("version"), str):
        return
    declarations = list(re.finditer(pattern % _NUMBER, text))
    if len(declarations) == 1 and declarations[0][1] == data["version"]:
        yield text.count("\n", 0, declarations[0].start(1)) + 1, data["version"]


def _settings(path, text, keys):
    """Match literal top-level integers and switches only, with unambiguous source lines."""
    toml = path.lower().endswith(".toml")
    try:
        data = tomllib.loads(text) if toml else json.loads(text)
    except (ValueError, RecursionError):
        return
    if not isinstance(data, dict):
        return
    field = r'(?m)^[ \t]*([a-zA-Z][\w-]{1,39})[ \t]*=' if toml else r'"([a-zA-Z][\w-]{1,39})"\s*:'
    matches = {}
    for match in re.finditer(field, text):
        key = match[1]
        if key in keys:
            matches[key] = None if key in matches else match
    for key, match in matches.items():
        if match is None or type(data.get(key)) not in (int, bool) or abs(data[key]) > 999999:
            continue
        value = str(data[key]).lower()
        if re.match(r"\s*" + value + r"\b", text[match.end():match.end() + 80]):
            yield key, text.count("\n", 0, match.start()) + 1, value


def _chord(text):
    return "+".join("Ctrl" if s.casefold() == "strg" else s.title()
                    for s in re.split(r"\s*\+\s*", text))


def _shortcuts(lines):
    """Only direct named declarations or a Ctrl key binding that focuses a known element."""
    selectors = {}
    comment = template = False
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not (comment or template) and line.startswith("//"):
            continue
        if comment or "/*" in line:
            comment = line.rfind("/*") > line.rfind("*/")
            continue
        if template or "`" in line:
            template ^= bool(line.count("`") % 2)
            continue
        if len(line) > 1024:
            continue
        if match := _DECLARATION.fullmatch(line):
            yield match[1].casefold(), number, _chord(match[2])
        elif match := _SELECTOR.fullmatch(line):
            selectors[match[1]] = match[2].casefold()
        elif match := _HANDLER.fullmatch(line):
            # Require the actual condition and a direct focus call inside that branch.
            block = " ".join(s.strip()[:256] for s in lines[number:number + 8] if not s.lstrip().startswith("//"))
            if "/*" in block or "`" in block:
                continue
            branch = re.search(r"\bif\s*\(\s*" + re.escape(match[1]) +
                               r"(?:\s*\|\|\s*\w+)?\s*\)\s*\{[^{}]{0,200}?\b(\w+)\.focus\(\)", block)
            if branch and branch[1] in selectors:
                yield selectors[branch[1]], number, "Ctrl+" + match[3].upper()


def _claims(page, version):
    """Keep only the literal under review. Do not copy surrounding imported prose."""
    seen_keys = set()
    for number, line in enumerate(core.visible_lines(page["text"].splitlines()), 1):
        if not line or len(line) > 1200:
            continue
        plain = re.sub(r"[*`]", "", line).strip("#-> |")
        plain = plain.replace(r"\_", "_")
        if plain.count("|") == 1:
            left, right = (cell.strip() for cell in plain.split("|"))
            if _SHORTCUT.fullmatch(left):
                left, right = right, left
            if _SHORTCUT.fullmatch(right) and re.fullmatch(r"\w+", left):
                left += " shortcut"
            plain = f"{left}: {right}"
        for item in re.split(r"(?<=[.!?])\s+", plain):
            if match := version.fullmatch(item):
                yield number, "version", "", match[1]
            elif match := _LITERAL.fullmatch(item):
                if not _PROTECTED.search(match[1]) and autowiki._permitted(match[1]):
                    yield number, "setting", match[1], match[2].lower()
            elif match := _SHORTCUT.search(item):
                # Limit comparisons to a positive assertion with a named action.
                marker = item[:match.start()] + "@" + item[match.end():]
                action = re.fullmatch(
                    r"(?:(?:use|press|drücke|nutze)\s+)?@\s+(?:to open|to|opens?|for|für|öffnet|startet)"
                    r"\s+(?:the |die |den )?(\w{1,35})(?: from any page)?[.!]?|"
                    r"(?:the )?(\w{1,35})[\s-]+(?:shortcut|hotkey|tastenkürzel)\s*(?:is|ist|[:=])?\s*@[.!]?",
                    marker, re.I)
                key = (action[1] or action[2]).casefold() if action else ""
                if _PROTECTED.search(key) or not autowiki._permitted(key):
                    key = ""
                action_key = _LABELS.get(key, key), _chord(match[0])
                if action_key not in seen_keys:
                    yield number, "shortcut", *action_key
                    seen_keys.add(action_key)
        for path, ref in _REFERENCE.findall(line):
            if core.visible_source(path) and autowiki._permitted(path):
                yield number, "path", path, int(ref) if ref else None


def _evidence(root, requests):
    inventory = discovery.sources(root)
    versions, shortcuts, references, values = [], {}, {}, {}
    keys = {key for _, kind, key, _ in requests if kind == "setting"}
    configs = [p for p in inventory if "/" not in p and p.lower().endswith((".toml", ".json"))]
    if keys and len(configs) <= 32:
        for path in configs:
            data = discovery.read_source(root, path, inventory[path])
            for key, line, value in _settings(path, data, keys):
                values.setdefault(key, {}).setdefault(value, dict(path=path, line=line, value=value))
    actions = {key for _, kind, key, _ in requests if kind == "shortcut" and key}
    scripts = [p for p in inventory if p.endswith((".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"))
               and not autowiki._TEST.search(p)]
    # Never infer a unique shortcut from a silently truncated inventory.
    if actions and len(scripts) <= 96:
        for path in scripts:
            lines = discovery.read_source(root, path, inventory[path]).splitlines()
            for key, line, value in _shortcuts(lines):
                if key in actions:
                    shortcuts.setdefault(key, {}).setdefault(value, dict(path=path, line=line, value=value))
    if any(kind == "version" for _, kind, _, _ in requests):
        for path in sorted(_MANIFESTS.keys() & inventory.keys()):
            text = discovery.read_source(root, path, inventory[path])
            for line, value in _version(path, text):
                versions.append(dict(path=path, line=line, value=value))
    for _, kind, path, line in requests:
        if kind == "path" and path in inventory and (path, line) not in references:
            if len(references) >= 96:
                continue
            lines = discovery.read_source(root, path, inventory[path]).splitlines()
            if line is None:
                line = next(i for i, text in enumerate(lines, 1) if text.strip())
                references[path, None] = [dict(path=path, line=line, value=path)]
            elif line <= len(lines) and lines[line - 1].strip():
                references[path, line] = [dict(path=path, line=line, value=f"{path}:{line}")]
            else:
                references[path, line] = []
    return versions, shortcuts, references, values


def review(root: Path, pages: list[dict]) -> list[dict]:
    """Check selected literal claims. Preserve the import and project byte-for-byte."""
    if not isinstance(pages, list) or not 1 <= len(pages) <= 100:
        raise ValueError("Check 1–100 imported pages at a time.")
    config = settings.load(root)
    if not config["agents"] and config["exclude"] == ["**"]:
        raise ValueError("This wiki excludes project sources. Import without --check.")
    version = re.compile(r"(?:(?:the |die |der )?(?:(?:current|aktuelle) )?(?:(?:project |app |projekt-?)?version)|"
                         + re.escape(root.name) + r"(?: version)?)\s*(?:is |ist |[:=] *)?v?("
                         + _NUMBER + r")\.?", re.I)
    batches = []
    for page in pages:
        if (not isinstance(page, dict) or any(not isinstance(page.get(k), str) for k in ("path", "name", "text"))
                or len(page["text"]) > core.MAX_PAGE):
            raise ValueError("Expected an import preview.")
        batches.append(list(islice(_claims(page, version), _LIMIT + 1)))
    versions, shortcuts, references, values = _evidence(root, [r for batch in batches for r in batch[:_LIMIT]])
    de = config["language"] == "de"

    def t(en, german):
        return german if de else en

    results = []
    for page, claims in zip(pages, batches):
        line = 1

        def report(claim, detail, status="unconfirmed", evidence=()):
            results.append(dict(name=page["name"], path=page["path"], line=line, claim=claim,
                                status=status, detail=detail, evidence=list(evidence)[:3]))

        if not claims:
            report(t("Review text", "Text prüfen"), t("No comparable literal found. Check the text manually.",
                                                     "Kein vergleichbarer Wert. Bitte den Text manuell prüfen."))
        for line, kind, key, value in claims[:_LIMIT]:
            if kind == "path":
                refs = references.get((key, value))
                claim = f"{key}:{value}" if value else key
                if refs:
                    report(claim, t("Reference exists in scope.", "Verweis im Quellbereich vorhanden."), "matched", refs)
                else:
                    report(claim, t("Reference unavailable in scope.", "Verweis im Quellbereich nicht verfügbar."))
                continue
            if kind == "version":
                claim, refs = "Version " + value, versions
            elif kind == "setting":
                claim, refs = f"{key} = {value}", list(values.get(key, {}).values())
            else:
                claim = (key.title() + " · " if key else "") + value
                refs = list(shortcuts.get(key, {}).values())
            if not refs:
                report(claim, t("No comparable declaration in scope.", "Keine vergleichbare Angabe im Quellbereich."))
            elif len({r["value"] for r in refs}) != 1:
                report(claim, t("Several values declared. Review manually.", "Mehrere Werte. Bitte manuell prüfen."),
                       evidence=refs)
            elif refs[0]["value"] == value:
                report(claim, t("Matches the declaration.", "Stimmt mit der Angabe überein."), "matched", refs)
            elif kind == "version" and (value.startswith(refs[0]["value"] + ".") or
                                        refs[0]["value"].startswith(value + ".")):
                report(claim, t("Version precision differs.", "Versionsgenauigkeit weicht ab."), evidence=refs)
            else:
                found = refs[0]["value"]
                report(claim, t(f"The project declares {found}.", f"Im Projekt steht {found}."), "contradicted", refs)
        if len(claims) > _LIMIT:
            line = claims[-1][0]
            report(t("Review remaining text", "Restlichen Text prüfen"),
                   t("Only the first 16 comparisons are shown.", "Nur die ersten 16 Vergleiche werden angezeigt."))
    return results
