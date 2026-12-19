"""End-to-end offline acceptance using a packaged CLI and disposable German projects."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.parse import urlencode
from urllib.request import build_opener, ProxyHandler

from quilt import context, dependencies, evidence, jobs, knowledge, mcp, pilot, status
from quilt.core import pages
from quilt.quality import find_pages
from quilt.setup import configure
from quilt.web import make_server, workspace

SOURCE = Path(__file__).resolve().parents[1]
GUIDES = ["apps/android/README.md", "packages/contracts/README.md"]
PAGE = "docs/ausgabe.md"
MARKER = "SYNTHETIC-PRIVATE-ALPHA"
ARTICLE = f"""# Ausgabe der Belege
<!-- quilt: src/Export.ts, tests/export.ts -->
<!-- quilt-record: decision verified -->

## Entscheidung und Begründung

JSON erhält die Reihenfolge. {MARKER}

## Verworfene Alternativen

CSV verliert die Struktur.

## Abnahmekriterien

Reihenfolge erhalten.

## Testreferenzen

`tests/export.ts`

## Ergebnis

Bestanden am Beispielprojekt.

## Stand

2026-12-15

## Grenzen

Nur lokale Daten.
"""


def write(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    return path


def fixture(base):
    app, api = base / "Verbraucher", base / "Vertrag"
    write(app, "docs/index.md", "# Handbuch\n\n[Ausgabe](ausgabe.md)\n")
    write(app, PAGE, ARTICLE)
    write(app, GUIDES[0], "# Android\n\n## Installation\n\nGradle lokal starten.")
    write(app, GUIDES[1], "# Format\n\n## Schema\n\nVersionen der Schnittstelle vergleichen.")
    write(app, "apps/other/README.md", "# Not approved")
    write(app, "AGENTS.md", "Eigene Anweisung bleibt erhalten.\n")
    write(app, "src/Export.ts", "import {Beleg} from '@team/vertrag';")
    write(app, "tests/export.ts", "assert(order)")
    write(app, "package.json", '{"dependencies":{"@team/vertrag":"workspace:*"}}')
    write(api, "package.json", '{"name":"@team/vertrag"}')
    write(api, "spec/beleg.json", '{"type":"object"}')
    write(api, "notes/other.md", MARKER)
    return app, api


class SyntheticTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.app, self.api = fixture(self.base)

    def setup_projects(self):
        configure(self.app, ("codex",), local=False, language="de", guide=GUIDES)
        configure(self.api, ("codex",), local=True, language="de")

    def link(self, kind="auto"):
        return dependencies.grant(self.app, "vertrag", self.api, kind, ["spec/**"])

    def test_consumers_exact_contract_snapshot_and_no_other_project_writes(self):
        self.setup_projects()
        def tree():
            return {p.relative_to(self.api): p.read_bytes() for p in self.api.rglob("*") if p.is_file()}
        before = tree()
        self.link()
        row, = dependencies.report(self.app)
        self.assertEqual(row["kind"], "suspected")
        self.assertEqual(row["signals"], ["import", "manifest"])
        self.assertEqual(row["pages"], [PAGE])
        self.assertEqual(row["files"], 1)
        dependencies.change(self.app, "vertrag", row["token"])
        self.assertEqual(before, tree())
        proof = evidence.inspect_page(self.app, PAGE)
        evidence.confirm(self.app, PAGE, proof["token"])
        self.assertEqual(status.summary(self.app)["acceptance"][0]["stage"], "verified")
        write(self.api, "notes/other.md", "unrelated")
        current, = dependencies.report(self.app)
        self.assertEqual(current["state"], "current")
        write(self.api, "spec/beleg.json", '{"type":"string"}')
        with self.assertRaises(ValueError):
            dependencies.change(self.app, "vertrag", current["token"])
        now = status.summary(self.app)
        edge, = now["dependencies"]
        self.assertEqual((edge["state"], edge["areas"]), ("changed", [status.area(PAGE)]))
        self.assertEqual(now["acceptance"][0]["stage"], "implemented")
        self.assertEqual(now["review"]["counts"]["stale"], 1)
        report = context.select(self.app, "Vertrag Verbraucher")
        self.assertEqual(report["pages"][0]["path"], PAGE)
        self.assertEqual(report["dependencies"][0]["state"], "changed")
        write(self.app, "package.json", '{"dependencies":"bad-data"}')
        self.assertTrue(dependencies.report(self.app)[0]["partial"])

    def test_grants_cycles_missing_roots_and_partial_detection(self):
        self.setup_projects()
        for folder in (self.app, self.base, self.base / "absent", self.app / "apps"):
            with self.assertRaises(ValueError):
                dependencies.grant(self.app, "unsafe", folder)
        for pattern in ("../escape", "C:/outside", ".quilt/**", "secrets/**"):
            with self.assertRaises(ValueError):
                dependencies.grant(self.app, "unsafe", self.api, scope=[pattern])
        dependencies.grant(self.app, "vertrag", self.api, dry_run=True)
        self.assertEqual(dependencies.report(self.app), [])
        self.link("confirmed")
        dependencies.grant(self.api, "client", self.app, "manual")
        row, = dependencies.report(self.app)
        self.assertTrue(row["cycle"])
        self.assertEqual(row["kind"], "confirmed")
        self.assertEqual(dependencies.report(self.api)[0]["kind"], "manual")
        (self.api / "spec/beleg.json").unlink()
        missing, = dependencies.report(self.app)
        self.assertTrue(missing["partial"])
        with self.assertRaises(ValueError):
            dependencies.change(self.app, "vertrag", missing["token"])
        self.api.rename(self.base / "offline")
        self.assertEqual(dependencies.report(self.app)[0]["state"], "unavailable")
        dependencies.change(self.app, "vertrag")
        self.assertEqual(dependencies.report(self.app), [])

    def test_language_scope_and_record_proof(self):
        self.setup_projects()
        self.assertIn("Zuständigkeit", knowledge.template("project", "de"))
        for language in ("de", "en"):
            for kind in knowledge.TYPES:
                self.assertEqual(knowledge.record(knowledge.template(kind, language))[:2], (kind, "planned"))
        self.assertIsNone(knowledge.record("```md\n" + ARTICLE + "\n```"))
        self.assertEqual(status.summary(self.app)["acceptance"][0]["stage"], "implemented")
        proof = evidence.inspect_page(self.app, PAGE)
        evidence.confirm(self.app, PAGE, proof["token"], note=MARKER)
        data = status.summary(self.app)
        self.assertEqual(data["acceptance"][0]["stage"], "verified")
        self.assertFalse(any(word in json.dumps(data) for word in
                             (MARKER, str(self.app), PAGE, "Export.ts", "sourceHashes", "token", "Reihenfolge")))
        prior = pilot.snapshot(self.app)
        write(self.app, PAGE, ARTICLE.replace("Bestanden", "Fehlgeschlagen"))
        self.assertFalse(status.summary(self.app, prior)["acceptance"])
        new = evidence.inspect_page(self.app, PAGE)
        evidence.confirm(self.app, PAGE, new["token"])
        row, = status.summary(self.app)["acceptance"]
        self.assertEqual(row["stage"], "implemented")
        self.assertIn("pass", row["missing"])
        for path in [*GUIDES, "apps/other/README.md", ".quilt/wiki/index.md", "../docs/other.md"]:
            with self.assertRaises(ValueError):
                mcp._call(self.app, "quilt_edit", {"path": path})
        with self.assertRaises(ValueError):
            mcp._call(self.app, "quilt_read", {"path": "apps/other/README.md"})
        self.assertIn("Gradle", mcp._call(self.app, "quilt_read", {"path": GUIDES[0]})["text"])
        (self.app / GUIDES[0]).unlink()
        self.assertEqual(status.summary(self.app)["missingGuides"], 1)

    def test_explicit_consumer_when_discovery_cannot_follow_generated_code(self):
        self.setup_projects()
        write(self.app, "package.json", "{}")
        write(self.app, "src/Export.ts", "invokeGeneratedClient()")
        with self.assertRaises(ValueError):
            dependencies.grant(self.app, "vertrag", self.api, "manual", consumer=["../other"])
        dependencies.grant(self.app, "vertrag", self.api, "manual", ["spec/**"], consumer=["src/Export.ts"])
        edge, = dependencies.report(self.app)
        self.assertEqual(edge["signals"], ["manual"])
        self.assertEqual(edge["pages"], [PAGE])
        dependencies.change(self.app, "vertrag", edge["token"])
        pilot.mark_reviewed(self.app, pilot.review_token(pilot.snapshot(self.app)))
        write(self.api, "spec/beleg.json", "{}")
        self.assertIn("quilt dependencies", pilot.reminder(self.app, "UserPromptSubmit"))
        self.assertEqual(dependencies.report(self.app)[0]["state"], "changed")

    def test_reader_and_classic_mcp_privacy(self):
        self.setup_projects()
        self.link("manual")
        original = (self.app / PAGE).read_text(encoding="utf-8")
        draft = mcp._call(self.app, "quilt_edit", {"path": PAGE})
        self.assertEqual(draft["text"], original)
        mcp._call(self.app, "quilt_save", {"draft": draft["draft"], "text": original + "\nEin Zusatz."})
        mcp._call(self.app, "quilt_theme", {"theme": {"name": "Probe"}})
        self.assertEqual(mcp._call(self.app, "quilt_theme", {})["name"], "Probe")
        server, url = make_server({"app": self.app})
        thread = threading.Thread(target=server.serve_forever, args=(.03,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        client = build_opener(ProxyHandler({}))
        def api(key, **params):
            with client.open(url+"api/"+key+"?"+urlencode({"repo":"app", **params}), timeout=8) as response:
                return json.load(response)
        self.assertEqual(api("index")[0]["language"], "de")
        self.assertEqual(api("history", path=PAGE)["versions"][0]["text"], original)
        self.assertEqual(api("status"), mcp._call(self.app, "quilt_status", {}))
        self.assertNotIn(MARKER, json.dumps(api("status")))
        configure(self.app, ("codex",), allow=["read"])
        for tool, args in [("edit", {"path": PAGE}), ("check", {"reviewed": "x"}),
                           ("theme", {}), ("work", {}), ("review", {"path": PAGE})]:
            with self.assertRaises(ValueError):
                mcp._call(self.app, "quilt_" + tool, args)

    def test_dashboard_schema_privacy_and_action_boundaries(self):
        self.setup_projects()
        self.link("confirmed")
        for i in range(2):
            jobs.create(self.app, {"goal": MARKER, "people": [MARKER], "files": ["src/Export.ts"],
                                   "progress": MARKER, "risks": [MARKER]})
        token = evidence.inspect_page(self.app, PAGE)["token"]
        with self.assertRaises(ValueError):
            mcp._call(self.app, "quilt_review", {"path": PAGE, "token": token, "outcome": ""})
        evidence.confirm(self.app, PAGE, token, "contradicted", MARKER)
        data = mcp._call(self.app, "quilt_status", {})
        self.assertEqual(data["conflicts"][0]["kind"], "overlap")
        self.assertEqual(data["review"]["counts"]["contradicted"], 1)
        self.assertNotIn(MARKER, json.dumps(data))
        self.assertNotIn("vertrag", json.dumps(data))
        self.assertNotIn(token, json.dumps(data))

        def verify(value, spec):
            if "const" in spec:
                self.assertEqual(value, spec["const"])
            elif "enum" in spec:
                self.assertIn(value, spec["enum"])
            elif spec["type"] == "object":
                self.assertTrue(set(spec["required"]) <= value.keys() <= spec["properties"].keys())
                for k, item in value.items():
                    verify(item, spec["properties"][k])
            elif spec["type"] == "array":
                self.assertIsInstance(value, list)
                for item in value:
                    verify(item, spec["items"])
            elif spec["type"] == "string":
                self.assertRegex(value, re.compile(spec["pattern"]))
            elif spec["type"] == "integer":
                self.assertIs(type(value), int)
                self.assertGreaterEqual(value, spec["minimum"])
            else:
                self.assertEqual(spec["type"], "boolean")
                self.assertIs(type(value), bool)
        verify(data, status.schema())
        for name in ("quilt_status", "quilt_work", "quilt_dependencies", "quilt_context"):
            with self.assertRaises(ValueError):
                mcp._call(self.app, name, {"root": str(self.api)})
        write(self.app, ".quilt/local/dependencies.json", "bad registry")
        self.assertTrue(status.summary(self.app)["partial"])

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_shared_workspace_cannot_grant_access_and_git_respects_exclusions(self):
        from quilt.changes import changes, file_diff
        env = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
        def git(*args):
            subprocess.run(["git", *args], env=env, cwd=self.app, capture_output=True, check=True)
        git("init", "-q")
        write(self.app, ".quilt.local.toml", '[repositories]\napi="../Vertrag"')
        git("add", ".quilt.local.toml", "src/Export.ts")
        with self.assertRaises(ValueError):
            workspace([self.app])
        configure(self.app, ("codex",), exclude=["src/**"])
        self.assertFalse(any(f["path"].startswith("src/") for f in changes(self.app)))
        self.assertEqual(file_diff(self.app, "src/Export.ts"), "")

    def test_focused_retrieval(self):
        self.setup_projects()
        self.link()
        results = benchmark(self.app)
        self.assertEqual(sum(r["first"] for r in results), len(results), results)
        self.assertTrue(all(r["excerpt"] <= 240 for r in results))
        self.assertEqual(context.select(self.app, "src/Export.ts")["pages"][0]["reasons"][0], "owner")
        for kwargs in ({"limit": 0}, {"budget": 1}, {"limit": 1000}):
            with self.assertRaises(ValueError):
                context.select(self.app, "Test", **kwargs)

    def test_packaged_cli_rpc_contract_and_restart(self):
        bin_dir = self.base / "bin"
        archive = bin_dir / "quilt.pyz"
        env = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
        env["QUILT_LIBRARY_DIR"] = str(self.base / "library")
        def install():
            subprocess.run([sys.executable, "-I", str(SOURCE / "install.py"), "--bin", str(bin_dir)],
                           env=env, check=True, capture_output=True, timeout=15)
        def run(*args, root=None, data=b""):
            return subprocess.run([sys.executable, "-I", str(archive), *args], env=env,
                                  cwd=root or self.app, input=data, capture_output=True,
                                  check=True, timeout=20).stdout.decode()
        def rpc(name, **args):
            req = {"jsonrpc":"2.0", "id":1, "method":"tools/call",
                   "params":{"name":"quilt_"+name, "arguments":args}}
            result = json.loads(run("mcp", data=json.dumps(req).encode()+b"\n"))["result"]
            self.assertFalse(result["isError"], result)
            return json.loads(result["content"][0]["text"])
        install()
        if shutil.which("git"):
            subprocess.run(["git","init","-q"], env=env, cwd=self.app, check=True)
        flags = ["init","--classic","--agent","codex","--language","de","--guide",GUIDES[0],"--guide",GUIDES[1]]
        self.assertIn("Vorschau", run(*flags, "--dry-run"))
        self.assertFalse((self.app / ".quilt").exists())
        run(*flags)
        run("init","--local","--language","de",root=self.api)
        run("link","vertrag",str(self.api),"--contract","spec/**")
        self.assertFalse((self.app / ".claude").exists())
        self.assertIn("Eigene Anweisung", (self.app / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual(rpc("project")["language"], "de")
        self.assertEqual(json.loads(run("read",GUIDES[0],"--json")), rpc("read",path=GUIDES[0]))
        self.assertEqual(rpc("context", query="Gradle")["pages"][0]["path"], GUIDES[0])
        token = json.loads(run("review",PAGE,"--json"))["token"]
        self.assertEqual(rpc("review", path=PAGE, token=token)["state"], "verified")
        install()
        self.assertEqual(json.loads(run("status","--json")), rpc("status"))
        self.assertEqual(rpc("status")["review"]["counts"]["verified"], 1)
        self.assertEqual(json.loads(run("dependencies","--json")), rpc("dependencies")["dependencies"])
        self.assertEqual(run("template","decision").splitlines(), rpc("template",kind="decision")["text"].splitlines())
        if shutil.which("git"):
            names = subprocess.run(["git","ls-files","--others","--exclude-standard"], env=env,
                                   cwd=self.app, check=True, capture_output=True).stdout
            self.assertNotIn(b".quilt/", names)
            self.assertNotIn(b".codex/", names)


def benchmark(root):
    index = pages(root)
    results = []
    for query, goal in [("src/Export.ts",PAGE), ("Warum JSON Reihenfolge",PAGE),
                        ("Gradle Installation",GUIDES[0]), ("Schema Schnittstelle",GUIDES[1]),
                        ("Vertrag Verbraucher",PAGE), ("Testreferenzen Ausgabe",PAGE)]:
        legacy = find_pages(root, index, query)
        focused = context.select(root, query, limit=1, budget=240)
        rows = focused["pages"]
        results.append({"query":query, "mapFirst":bool(legacy and legacy[0]["path"] == goal),
                        "first":bool(rows and rows[0]["path"] == goal),
                        "excerpt":focused["excerptCharacters"],
                        "article":len((root / goal).read_text(encoding="utf-8"))})
    return results
