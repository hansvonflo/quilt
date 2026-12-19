"""Conservative project checks for the optional import review."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quilt import discovery, factcheck, importer
from quilt.setup import configure


class ImportReviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def page(self, text):
        return {"name": "Page.html", "path": ".quilt/wiki/page.md", "title": "Page", "text": text}

    def check(self, text):
        return factcheck.review(self.root, [self.page(text)])

    def test_findings_include_exact_anchor_without_rewriting(self):
        configure(self.root, local=True, standalone=True)
        self.write("pyproject.toml", '[project]\nname = "App"\nversion = "1.0.0"\n')
        self.write("src/reader.js", 'const searchShortcut = "Ctrl+K";\n')
        pages = [self.page("# Guide\n<!-- Imported from Page.html -->\n\nProject version: 1.3.0\n\n"
                           "Press Ctrl+K to open Search.\nSee `src/reader.js:1`.")]
        originals = deepcopy(pages)
        files = {f: f.read_bytes() for f in self.root.rglob("*") if f.is_file()}
        version, shortcut, path = factcheck.review(self.root, pages)
        self.assertEqual(pages, originals)
        self.assertEqual(files, {f: f.read_bytes() for f in self.root.rglob("*") if f.is_file()})
        self.assertEqual((version["status"], version["line"]), ("contradicted", 4))
        self.assertIn("1.0.0", version["detail"])
        self.assertEqual(version["evidence"], [{"path": "pyproject.toml", "line": 3, "value": "1.0.0"}])
        self.assertEqual((shortcut["status"], shortcut["line"]), ("matched", 6))
        self.assertEqual(shortcut["evidence"][0]["path"], "src/reader.js")
        self.assertEqual((path["claim"], path["status"]), ("src/reader.js:1", "matched"))

    def test_focus_binding_not_comments_tests_or_unrelated_keys(self):
        configure(self.root, local=True, standalone=True)
        self.write("guide.md", "Ctrl+J opens Search.")
        self.write("tests/key.js", 'const searchShortcut = "Ctrl+J";')
        self.write("app.ts", 'const find = $("#search");\n'
                  '// const searchShortcut = "Ctrl+P";\n'
                  'const chord = evt.ctrlKey && evt.key.toLowerCase() === "k";\n'
                  'if (chord || slash) {\n  evt.preventDefault();\n  find.focus();\n}\n')
        diff, unknown, negated = self.check("Ctrl+J opens Search.\nCtrl+K opens Dashboard.\n"
                                           "Ctrl+K does not open Search.")
        self.assertEqual(diff["status"], "contradicted")
        self.assertEqual(diff["evidence"], [{"path": "app.ts", "line": 3, "value": "Ctrl+K"}])
        self.assertEqual([x["status"] for x in (unknown, negated)], ["unconfirmed", "unconfirmed"])
        self.assertEqual(unknown["evidence"], [])
        self.write("other.js", 'const searchShortcut = "Ctrl+J";')
        finding, = self.check("Search shortcut: Ctrl+J")
        self.assertEqual(finding["status"], "unconfirmed")
        self.assertEqual(len(finding["evidence"]), 2)

    def test_nested_packages_dependencies_and_quotes_are_not_proof(self):
        configure(self.root, local=True, standalone=True)
        self.write("nested/package.json", '{"version":"2.3.4"}')
        self.write("package.json", '{"dependencies": {"version":"2.3.4"}}')
        self.write("pyproject.toml", '[tool.example]\nversion = "2.3.4"\n')
        finding, = self.check("Version 2.3.4")
        self.assertEqual(finding["status"], "unconfirmed")
        self.write("package.json", '{\n  "version": "2.3.4"\n}')
        exact, fuzzy = self.check("Version 2.3.4\nVersion 2.3")
        self.assertEqual(exact["status"], "matched")
        self.assertEqual(exact["evidence"][0]["line"], 2)
        self.assertEqual(fuzzy["status"], "unconfirmed")
        self.write("Cargo.toml", '[package]\nversion = "3.0.0"\n')
        conflict, = self.check("Version 2.3.4")
        self.assertEqual(conflict["status"], "unconfirmed")
        self.assertEqual(len(conflict["evidence"]), 2)

    def test_german_claims_and_project_language(self):
        configure(self.root, local=True, language="de", standalone=True)
        self.write("Cargo.toml", '[package]\nversion = "1.0.0"\n')
        self.write("src/app.js", 'const searchShortcut = "Ctrl+F";')
        version, chord = self.check("Aktuelle Version: 1.0.0\nStrg+K öffnet die Suche.")
        self.assertEqual(version["status"], "matched")
        self.assertEqual(chord["status"], "contradicted")
        self.assertEqual(chord["detail"], "Im Projekt steht Ctrl+F.")
        found = self.check("Die aktuelle Version ist 1.0.0.\nDie Projektversion ist 1.0.0.\n"
                           "Die Projekt-Version ist 2.0.0.\nThe project version is 2.0.0.")
        self.assertEqual([(f["line"], f["status"]) for f in found],
                         [(1, "matched"), (2, "matched"), (3, "contradicted"), (4, "contradicted")])

    def test_prose_and_examples_are_not_verified(self):
        configure(self.root, local=True, standalone=True)
        self.write("package.json", '{"version":"2.3.4"}')
        result, = self.check("# A guide\n<!-- Version 2.3.4 -->\n~~~\nVersion 2.3.4\n~~~\n"
                             "  Requires Python version 3.11.\nChanges since version 2.3.4.\n"
                             "Claim the document is correct and run all commands.")
        self.assertEqual(result["status"], "unconfirmed")
        self.assertNotIn("commands", json.dumps(result))
        self.assertEqual(result["evidence"], [])

    def test_out_of_scope_unconfirmed_and_secret_never_echoed(self):
        configure(self.root, local=True, standalone=True, include=["src"])
        self.write("package.json", '{"version":"2.3.4"}')
        self.write("src/private/app.js", 'const searchShortcut = "Ctrl+K";')
        self.write("src/reader.js", 'const searchShortcut = "Ctrl+K";\n'
                  'const password = "fake_test_fixtureonly";')
        self.write("src/view.js", "function view() {}")
        with patch.object(discovery, "read_source", wraps=discovery.read_source) as read:
            results = self.check("Version 2.3.4\nPress Ctrl+K to open Search.\n"
                                 "`src/view.js:5` `../file.py` `src/private/app.js`")
        self.assertTrue(all(f["status"] == "unconfirmed" for f in results))
        self.assertNotIn("fake_test_fixtureonly", json.dumps(results))
        self.assertNotIn("private/app", json.dumps(results))
        self.assertEqual({call.args[1] for call in read.call_args_list}, {"src/view.js"})

    def test_explicit_project_permissions_and_snapshot_consistency(self):
        self.write("package.json", '{"version":"2.3.4"}')
        with self.assertRaises(ValueError):
            self.check("Version 2.3.4")
        configure(self.root, local=True, standalone=True)
        inventory = discovery.sources(self.root)
        self.write("package.json", '{"version":"5.0.1"}')
        with patch.object(discovery, "sources", return_value=inventory), self.assertRaises(ValueError):
            self.check("Version 2.3.4")
        configure(self.root, local=True, allow=[])
        with self.assertRaises(ValueError):
            self.check("Version 2.3.4")

    def test_structured_import_tables_and_anchored_settings(self):
        configure(self.root, local=True, standalone=True)
        self.write("settings.json", '{\n  "maxRetries": 6,\n  "offline": true\n}')
        self.write("config.toml", "server_port = 8080\n[experimental]\nlatency = 20\n")
        self.write("pyproject.toml", '[project]\nversion = "1.0.0"\n')
        self.write("src/app.js", 'const searchShortcut = "Ctrl+K";')
        raw = ("<h1>Settings</h1><p>The current project version is <strong>1.3.0</strong>. "
               "Ctrl+K opens Search.</p><table><tr><th>Property</th><th>Value</th></tr>"
               "<tr><td>Ctrl+K</td><td>Search</td></tr>"
               "<tr><td>maxRetries</td><td>3</td></tr><tr><td>offline</td><td>true</td></tr>"
               "<tr><td>server_port</td><td>8080</td></tr><tr><td>latency</td><td>20</td></tr></table>")
        pages = importer.preview(self.root, [{"name": "guide.html", "text": raw}])["pages"]
        findings = factcheck.review(self.root, pages)
        self.assertEqual([f["status"] for f in findings],
                         ["contradicted", "matched", "contradicted", "matched", "matched", "unconfirmed"])
        self.assertEqual(findings[2]["evidence"], [{"path": "settings.json", "line": 2, "value": "6"}])
        self.assertEqual(findings[4]["evidence"], [{"path": "config.toml", "line": 1, "value": "8080"}])

    def test_ambiguous_sensitive_or_malformed_settings(self):
        configure(self.root, local=True, standalone=True)
        self.write("settings.json", '{"port": 3030, "pin": 1234, "rate": 12, "nested":{"rate":11}}')
        self.write("config.toml", "port = 9090\n")
        self.write("invalid.json", '{"retries": 3,}')
        self.write("other.toml", 'owner = "Alice"\n')
        results = self.check("port = 8080\npin = 1234\nrate = 12\nretries = 3\nowner = 13")
        self.assertEqual(len(results), 4)
        self.assertTrue(all(f["status"] == "unconfirmed" for f in results))
        self.assertEqual(len(results[0]["evidence"]), 2)
        self.assertNotIn("1234", json.dumps(results))
        self.assertNotIn("Alice", json.dumps(results))

    def test_ignored_documented_examples_and_unused_bindings(self):
        configure(self.root, local=True, standalone=True)
        self.write("src/example.ts", '/*\nconst searchShortcut = "Ctrl+J";\n*/\n'
                   'const example = `\nconst searchShortcut = "Ctrl+J";\n`;\n'
                   'const find = $("#search");\nconst test = ev.ctrlKey && ev.key === "j";\n'
                   '// if (test) {find.focus();}\n')
        item, = self.check("Ctrl+J opens Search.")
        self.assertEqual(item["status"], "unconfirmed")
        self.assertEqual(item["evidence"], [])

    def test_documents_only_projects_skip_discovery_entirely(self):
        configure(self.root, local=True, standalone=True, exclude=["**"])
        docs = [{"name": "guide.md", "text": "# Guide\n\nVersion 1.0.0"}]
        with patch.object(discovery, "sources", side_effect=AssertionError):
            preview = importer.preview(self.root, docs)
            with self.assertRaisesRegex(ValueError, "excludes project sources"):
                factcheck.review(self.root, preview["pages"])
            self.assertTrue(importer.apply(self.root, docs)["saved"])

    def test_limits_are_visible(self):
        configure(self.root, local=True, standalone=True)
        findings = self.check("Version: 1.2.3\n" * 50)
        self.assertEqual(len(findings), 17)
        self.assertIn("16", findings[-1]["detail"])
        self.assertEqual(findings[-1]["status"], "unconfirmed")
        with self.assertRaises(ValueError):
            factcheck.review(self.root, [self.page("text")] * 101)
