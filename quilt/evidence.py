"""Explicit editorial findings for one wiki page and its exact mapped source contents.

The compact report is safe for the status API. The page-specific inspector is
for an authorized reviewer and can additionally read the private review note.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from secrets import token_hex

from . import dependencies, pilot, settings
from .core import _match
from .locking import project_lock
from .safety import _safe


_STATES = ("unreviewed", "verified", "stale", "contradicted")
_INCOMPLETE = {"partial", "blocked", "unmapped", "unmatched", "damaged", "dependency_incomplete"}
_FIELDS = ("path", "pageHash", "sourceHashes", "checkout", "revision", "scope", "dependencyHashes")
_LABELS = {
    "unreviewed": ("unreviewed", "ungeprüft"),
    "verified": ("verified", "aktuell geprüft"),
    "stale": ("review again", "erneut prüfen"),
    "contradicted": ("documented contradiction", "belegter Widerspruch"),
    "partial": ("incomplete scan", "unvollständige Erfassung"),
    "blocked": ("unavailable page or source", "Seite oder Quelle nicht verfügbar"),
    "unmapped": ("no source mapping", "keine Quellzuordnung"),
    "unmatched": ("mapping without a visible source", "Zuordnung ohne sichtbare Quelle"),
    "damaged": ("invalid review record", "ungültiger Prüfnachweis"),
    "page_changed": ("page changed", "Seite geändert"),
    "sources_changed": ("sources changed", "Quellen geändert"),
    "checkout_changed": ("branch or checkout changed", "Branch oder Arbeitsverzeichnis geändert"),
    "revision_changed": ("Git revision changed", "Git-Revision geändert"),
    "scope_changed": ("source scope changed", "Quellbereich geändert"),
    "dependencies_changed": ("dependencies changed", "Abhängigkeiten geändert"),
    "dependency_incomplete": ("incomplete dependency scan", "Abhängigkeit unvollständig erfasst"),
}


def reason(code: str, language: str) -> str:
    return _LABELS.get(code, (code, code))[language == "de"]


def _record(root, path):
    key = sha256(path.encode()).hexdigest()
    return _safe(root, f".quilt/local/evidence/{key}.json")


def _load(root, path):
    """A missing record is normal. Corrupt evidence must never count as valid."""
    file = _record(root, path)
    if not file.exists():
        return None
    if not file.is_file() or file.stat().st_nlink != 1 or file.stat().st_size > pilot._MAX_RECORD:
        raise ValueError("Invalid evidence file")
    record = json.loads(file.read_bytes())
    proof = record.pop("proof")
    if (proof != pilot.fingerprint(record) or record["version"] != 1
            or not isinstance(record["reviewedAt"], str)
            or set(record["snapshot"]) not in (set(_FIELDS), set(_FIELDS) - {"dependencyHashes"})
            or record["snapshot"]["path"] != path
            or record["outcome"] not in ("verified", "contradicted")
            or not isinstance(record["snapshot"]["sourceHashes"], dict)
            or not isinstance(record["snapshot"].get("dependencyHashes", {}), dict)
            or not isinstance(record["note"], str)
            or (record["outcome"] == "contradicted" and not record["note"].strip())):
        raise ValueError("Invalid proof")
    # Older proofs are valid only when there are still no related contracts.
    record["snapshot"].setdefault("dependencyHashes", {})
    return {**record, "proof": proof}


def _mapped(page, files, reasons):
    if not page["covers"]:
        reasons.append("unmapped")
    sources = {}
    for pattern in page["covers"]:
        if "*" in pattern or "?" in pattern:
            found = {name: digest for name, digest in files.items() if _match(pattern, name)}
        else:
            found = {pattern: files[pattern]} if pattern in files else {}
        if not found and "unmatched" not in reasons:
            reasons.append("unmatched")
        sources.update(found)
    return sources


def _links(root, state):
    try:
        return dependencies.report(root, state)
    except (OSError, RuntimeError, ValueError):
        # A damaged registry has unknown coverage. Do not treat it as an empty one.
        return [{"pages": [], "partial": True}]


def _contracts(path, links, reasons):
    hashes = {}
    incomplete = False
    for edge in links:
        covered = path in edge["pages"]
        if not covered and edge["pages"]:
            continue
        # When a provider is offline the affected consumers may be unknowable.
        # Acknowledging a link is independent of reviewing a page against it.
        if edge["partial"] or not edge.get("fingerprint"):
            incomplete = True
        if covered and edge.get("fingerprint"):
            key = sha256(edge["alias"].encode()).hexdigest()
            hashes[key] = edge["fingerprint"]
    if incomplete:
        reasons.append("dependency_incomplete")
    return hashes


def _row(root, state, path, links, *, detail=False):
    page = state["pages"][path]
    reasons = []
    if state["partial"]:
        reasons.append("partial")
    if page["blocked"]:
        reasons.append("blocked")
    sources = _mapped(page, state["files"], reasons)
    snapshot = {"path": path, "pageHash": page["pageHash"], "sourceHashes": sources,
                "dependencyHashes": _contracts(path, links, reasons),
                "checkout": state["checkout"], "revision": state["revision"], "scope": state["scope"]}
    try:
        previous = _load(root, path)
    except (OSError, ValueError, AttributeError, KeyError, TypeError, RecursionError):
        previous = None
        reasons.append("damaged")
    status = "unreviewed"
    if previous:
        for field, reason in (("pageHash", "page_changed"), ("sourceHashes", "sources_changed"),
                              ("dependencyHashes", "dependencies_changed"),
                              ("checkout", "checkout_changed"), ("revision", "revision_changed"),
                              ("scope", "scope_changed")):
            if previous["snapshot"].get(field) != snapshot[field]:
                reasons.append(reason)
        status = "stale" if reasons else previous["outcome"]
    # Bind the token to the previous proof too, even for an identical outcome.
    # Two concurrent confirmations can never replace each other's findings.
    token = pilot.fingerprint([snapshot, previous and previous["proof"], reasons])
    row = {"path": path, "state": status, "reasons": reasons, "sources": len(sources), "token": token}
    if detail:
        row.update(snapshot)
        if previous:
            old = previous["snapshot"]
            # Do not re-expose names now ignored, deleted or outside the project policy.
            safe = {name: digest for name, digest in old["sourceHashes"].items() if name in sources}
            row["previous"] = {
                "outcome": previous["outcome"], "note": previous["note"],
                "reviewedAt": previous["reviewedAt"], "revision": old["revision"],
                "pageHash": old["pageHash"], "sourceHashes": safe,
                "dependencyHashes": old["dependencyHashes"],
                "removedSources": len(old["sourceHashes"]) - len(safe),
            }
    return row


def report(root: Path, state: dict | None = None, *, links: list | None = None) -> dict:
    """Never include titles, rules, notes, branch names, diffs, prompts or project paths."""
    state = state if state is not None else pilot.snapshot(root)
    if links is None:
        links = _links(root, state)
    rows = [_row(root, state, path, links) for path in sorted(state["pages"])]
    counts = dict.fromkeys(_STATES, 0)
    for row in rows:
        counts[row["state"]] += 1
    partial = (state["partial"] or any(link["partial"] for link in links)
               or any(p["pageHash"] is None for p in state["pages"].values())
               or any("damaged" in row["reasons"] for row in rows))
    return {"partial": partial, "ignored": state["ignored"], "revision": state["revision"],
            "counts": counts, "pages": rows}


def inspect_page(root: Path, path: str) -> dict:
    state = pilot.snapshot(root)
    if not isinstance(path, str) or path not in state["pages"]:
        de = settings.load(root)["language"] == "de"
        if state["partial"]:
            raise ValueError("Wiki-Seite nach unvollständiger Erfassung nicht verfügbar." if de else
                             "Wiki page unavailable after a partial scan.")
        raise ValueError("Wiki-Seite nicht verfügbar." if de else "Wiki page unavailable.")
    return _row(root, state, path, _links(root, state), detail=True)


def confirm(root: Path, path: str, token: str, outcome: str = "verified", note: str = "") -> dict:
    """Record an explicit judgment. A passing test or changed page never calls this function."""
    de = settings.load(root)["language"] == "de"
    if (outcome not in ("verified", "contradicted") or not isinstance(note, str)
            or len(note) > 4096 or "\0" in note):
        raise ValueError("Ungültiges Prüfergebnis oder zu lange Notiz." if de else
                         "Invalid finding or note longer than 4096 characters.")
    if outcome == "contradicted" and not note.strip():
        raise ValueError("Bitte den Widerspruch mit einem konkreten Beleg begründen." if de else
                         "Document the conflicting finding and evidence in the note.")
    settings.check_private(root)
    with project_lock(root):
        row = inspect_page(root, path)
        if token != row["token"]:
            raise ValueError("Seite, Quellen, Abhängigkeiten oder Prüfergebnis geändert. Erneut prüfen." if de else
                             "Page, sources, dependencies or review changed. Inspect and review again.")
        if _INCOMPLETE.intersection(row["reasons"]):
            if de:
                raise ValueError("Prüfung unvollständig. " + ", ".join(reason(r, "de") for r in row["reasons"]))
            raise ValueError("Incomplete review. Reasons " + ", ".join(row["reasons"]))
        snapshot = {name: row[name] for name in _FIELDS}
        record = {"version": 1, "snapshot": snapshot, "outcome": outcome, "note": note.strip(),
                  "reviewedAt": datetime.now(timezone.utc).isoformat(), "nonce": token_hex(16)}
        record["proof"] = pilot.fingerprint(record)
        pilot._atomic_json(root, _record(root, path), record)
    return inspect_page(root, path)
