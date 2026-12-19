"""Version 1 local dashboard projection. Never include free text, paths or review credentials."""
from hashlib import sha256
from pathlib import Path

from . import dependencies, evidence, jobs, knowledge, pilot, settings
from .core import pages


def area(name):
    return sha256(name.encode()).hexdigest()[:16]


def schema():
    """Strict producer schema. Consumers can ignore additional fields in version 1."""
    integer = {"type": "integer", "minimum": 0}
    flag = {"type": "boolean"}
    key = {"type": "string", "pattern": "^[0-9a-f]{16}$"}

    def obj(**fields):
        return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}

    def array(items):
        return {"type": "array", "items": items}

    def enum(*values):
        return {"type": "string", "enum": list(values)}

    stages = enum(*knowledge.STAGES)
    counts = obj(unreviewed=integer, verified=integer, stale=integer, contradicted=integer)
    conflict = obj(kind=enum("merge", "draft", "overlap", "worktree", "checkout"), jobs=array(key), count=integer)
    conflict["properties"]["changed"] = integer
    fields = obj(
        schemaVersion={"const": 1}, storage=enum("classic", "local"), partial=flag, missingGuides=integer,
        review=obj(counts=counts, ignored=integer,
                   areas=array(obj(id=key, state=enum(*counts["required"]), sources=integer,
                                   reasons=array({"type": "string", "pattern": "^[a-z_]+$"})))),
        jobs=array(obj(id=key, revision=integer, state=enum("active", "paused", "done"), worktree=key,
                       branchChanged=flag, headChanged=flag, handoff=flag, people=integer, agents=integer,
                       unknown=integer, files=integer, pages=integer, saves=integer)),
        conflicts=array(conflict),
        dependencies=array(obj(id=key, kind=enum("auto", "manual", "confirmed", "suspected", "unknown"),
                               state=enum("unavailable", "unreviewed", "changed", "current", "incomplete"),
                               cycle=flag, partial=flag, areas=array(key), consumers=integer)),
        acceptance=array(obj(id=key, kind=enum(*knowledge.TYPES), declared=stages, stage=stages,
                             missing=array(enum("criteria", "tests", "result", "limits", "asof",
                                                "pass", "mappedTests", "review")))),
    )
    return {"$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Quilt status v1", **fields}


def summary(root: Path, state=None):
    # A display without a caller's snapshot may reuse digests by metadata. It carries no tokens.
    state = state or pilot.snapshot(root, display=True)
    links = dependencies.report(root, state)
    proof = evidence.report(root, state, links=links)
    work = jobs.status(root, state)
    index = pages(root)
    missing = len(set(settings.load(root)["guide"]) - {p["path"] for p in index})
    records = knowledge.acceptance(root, index, proof, state)
    return {
        "schemaVersion": 1,
        "storage": settings.load(root)["storage"],
        "partial": bool(proof["partial"] or work["partial"] or missing or any(d["partial"] for d in links)),
        "missingGuides": missing,
        "review": {"counts": proof["counts"], "ignored": proof["ignored"],
                   "areas": [{"id": area(p["path"]), "state": p["state"],
                              "sources": p["sources"], "reasons": p["reasons"]} for p in proof["pages"]]},
        "jobs": work["jobs"], "conflicts": work["conflicts"],
        "dependencies": [{"id": area(d["alias"]), "kind": d["kind"], "state": d["state"],
                          "cycle": d["cycle"], "partial": d["partial"],
                          "areas": [area(p) for p in d["pages"]], "consumers": len(d["consumers"])}
                         for d in links],
        "acceptance": [{"id": area(r["path"]), "kind": r["kind"], "declared": r["declared"],
                        "stage": r["stage"], "missing": r["missing"]} for r in records],
    }


def review_page(root, path, token=None, outcome=None, note=None):
    if token is None:
        if outcome is not None or note is not None:
            raise ValueError("Inspect the page and supply its token before confirming")
        return evidence.inspect_page(root, path)
    return evidence.confirm(root, path, token, "verified" if outcome is None else outcome, note or "")


def display(root, data):
    de = settings.load(root)["language"] == "de"
    names = {area(p["path"]): p["path"] for p in pages(root)}
    language = "de" if de else "en"
    print(f"Quilt · {data['storage']} · v{data['schemaVersion']}")
    if data["partial"]:
        print("Unvollständige Erfassung" if de else "Incomplete scan")
    for row in data["review"]["areas"]:
        parts = [names.get(row["id"], row["id"]), evidence.reason(row["state"], language)]
        print(" · ".join(parts + [evidence.reason(code, language) for code in row["reasons"]]))
    for key, label in (("jobs", "Aufträge"), ("conflicts", "Konflikte"),
                       ("dependencies", "Abhängigkeiten"), ("acceptance", "Abnahme")):
        print(f"{label if de else key} · {len(data[key])}")
        for row in data[key]:
            print("  ", names.get(row.get("id"), row.get("id", "")), row.get("kind", ""),
                  row.get("stage", row.get("state", "")), *row.get("jobs", []))
