from contextlib import redirect_stdout, redirect_stderr
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quilt.cli import main
from quilt.core import pages
from quilt.legacy import _RULES
from quilt.migration import migrate_docs, topic
from quilt.setup import configure, SetupReport, _OLD_GUIDANCE


HUB = """# Processing

## Source-of-truth registry

| Concept | Level | Owner doc | Code source |
|---------|-------|-----------|-------------|
| Data import | 1 | [Ingest](ingest.md) | `src/ingest.py` |
"""

PAGE = """# Data import

Each feed starts a new batch.

## Mechanism

A feed opens a transaction.

## Specifics

### Batch size

The first five items are samples.

## Avoid

## Files

| Role | Path |
|------|------|
| Import | `src/ingest.py` |
| Samples (owned by [Validation](validation.md)) | `src/validate.py` |
| Tests | `tests/test_import.py` |
"""


class MigrationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def write(self, name, text):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode())
        return p

    def snapshot(self):
        return {f.relative_to(self.root).as_posix(): f.read_bytes() for f in self.root.rglob("*")
                if f.is_file() and ".quilt" not in f.parts}

    def cli(self, *args, status=0):
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            self.assertEqual(main(list(args)), status, out.getvalue())
        return out.getvalue()

    def test_preview_migrate_idempotence_and_restore(self):
        self.write("README.md", PAGE)
        self.write("docs/index.md", HUB)
        page = self.write("docs/ingest.md", "\ufeff" + PAGE.replace("\n", "\r\n"))
        self.write("docs/validation.md", "# Validation\n<!-- quilt: src/validate.py -->\n")
        self.write(".claude/settings.json", '{"unknown":"private-setting"}')
        self.write("AGENTS.md", "Custom guidance\n")
        before = self.snapshot()
        preview = self.cli("init", "--migrate", "--dry-run", str(self.root))
        self.assertIn("+## Batch size", preview)
        self.assertNotIn("private-setting", preview)
        self.assertNotIn("Custom guidance", preview)
        self.assertEqual(before, self.snapshot())
        self.assertFalse((self.root / ".quilt").exists())

        output = self.cli("init", "--migrate", str(self.root))
        key = output.split("quilt restore ")[1].splitlines()[0]
        self.assertIn("Codex or Claude Code", output)
        self.assertEqual(self.snapshot()["README.md"], before["README.md"])
        self.assertNotIn(b"Owner doc", self.snapshot()["docs/index.md"])
        body = page.read_bytes()
        self.assertTrue(body.startswith(b"\xef\xbb\xbf# Data import\r\n<!-- quilt: src/ingest.py -->"))
        self.assertNotIn(b"\n", body.replace(b"\r\n", b""))
        self.assertIn(b"## How it works", body)
        self.assertNotIn(b"## Avoid", body)
        self.assertIn(b"## Code references", body)
        self.assertIn(b"tests/test_import.py", body)
        self.assertIn(b"[Validation](validation.md)", body)
        self.assertIn(b"first five items", body)
        self.assertEqual(configure(self.root, migrate=True), [])
        self.assertEqual(len(list((self.root / ".quilt/local/backups").iterdir())), 1)
        self.assertEqual(self.cli("check", str(self.root), "--json").count('"issues": []'), 1)
        page.write_bytes(body + b"\nNew work")
        changed = self.snapshot()
        self.assertIn("changed", self.cli("restore", key, str(self.root), status=1))
        self.assertEqual(changed, self.snapshot())
        page.write_bytes(body)
        self.cli("restore", key, str(self.root))
        self.assertEqual(before, self.snapshot())

    def test_unrelated_pages_and_examples_stay_intact(self):
        for text in ("# Recipe\n\n## Files\n\nSome regular text.\n",
                     "# Samples\n\n~~~md\n" + PAGE + "~~~\n",
                     "# Samples\n\n<!--\n" + PAGE + "-->\n"):
            self.assertEqual(topic(text, [], set()), (text, []))
        example = "\n    <!-- quilt: example/** -->\n"
        text = PAGE.replace("## Avoid", example + "\n## Avoid")
        converted, _ = topic(text, [], set())
        self.assertIn(example, converted)
        self.write("docs/ingest.md", converted)
        self.assertEqual(pages(self.root)[0]["covers"], ["src/ingest.py"])
        files = "# Example\n\n## Files\n" + PAGE.split("## Files\n")[1]
        self.assertIn("<!-- quilt: src/ingest.py -->", topic(files, [], set())[0])

    def test_registered_page_without_a_title_cancels_the_whole_plan(self):
        self.write("docs/index.md", HUB)
        self.write("docs/ingest.md", "Missing title\n")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Registry left intact"):
            configure(self.root, migrate=True)
        self.assertEqual(before, self.snapshot())

    def test_nested_registry_and_cross_page_anchors(self):
        self.write("docs/index.md", HUB.replace("ingest.md", "../api/docs/index.md")
                   .replace("src/ingest.py", "api/src/"))
        self.write("api/docs/index.md", HUB)
        self.write("api/docs/ingest.md", PAGE + "\n")
        self.write("api/docs/validation.md", "# Links\n[Registry](index.md#source-of-truth-registry)\n"
                   "[Start](ingest.md#mechanism)\n")
        configure(self.root, migrate=True)
        index = {page["path"]: page for page in pages(self.root)}
        self.assertEqual(index["api/docs/index.md"]["covers"], ["api/src/**"])
        self.assertIn("Source-of-truth registry", index["api/docs/index.md"]["sections"])
        self.assertIn("Mechanism", index["api/docs/ingest.md"]["sections"])
        self.assertEqual(index["api/docs/ingest.md"]["covers"], ["src/ingest.py"])
        self.assertEqual(configure(self.root, migrate=True), [])

    def test_registry_survives_when_mapping_would_be_outside_hook_read_limit(self):
        self.write("docs/index.md", HUB)
        self.write("docs/ingest.md", "<!--" + "x" * 66000 + "-->\n# Ingest\n")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Registry left intact"):
            configure(self.root, migrate=True)
        self.assertEqual(before, self.snapshot())

    def test_generated_pages_are_not_migrated_or_given_registry_mappings(self):
        row = "| Inventory | 1 | [Inventory](inventory.md) | `src/generate.py` |"
        self.write("docs/index.md", HUB + row + "\n")
        self.write("docs/ingest.md", PAGE)
        inventory = self.write("docs/inventory.md", "\ufeff<!-- Generated by build.py -->\r\n"
                               + PAGE.replace("\n", "\r\n"))
        detail = self.write("docs/inventory/index.md", "<!--\nDO NOT EDIT this file.\n-->\n" + HUB)
        before = inventory.read_bytes(), detail.read_bytes()
        notes = []
        plan = migrate_docs(self.root, notes)
        self.assertIn("docs/ingest.md", plan)
        self.assertIn(row.encode(), plan["docs/index.md"][1].splitlines())
        self.assertNotIn("docs/inventory.md", plan)
        self.assertNotIn("docs/inventory/index.md", plan)
        self.assertTrue(any("generated" in note and "inventory.md" in note for note in notes))
        configure(self.root, migrate=True)
        self.assertEqual((inventory.read_bytes(), detail.read_bytes()), before)
        self.assertEqual(configure(self.root, migrate=True), [])

    def test_source_inference_ignores_css_and_prefixes_but_keeps_real_paths(self):
        text = PAGE + ("| Styles | `src/style.css` (`.plot-line`, `.dev-world`) |\n"
                       "| Script | `audio.`, `main.ts`, `src/sounds/` |\n")
        updated, _ = topic(text, [], set())
        self.assertIn("<!-- quilt: src/ingest.py, src/style.css, main.ts, src/sounds/** -->", updated)
        self.assertIn("`.plot-line`", updated)
        self.assertIn("`audio.`", updated)

    def test_generated_marker_is_not_an_example_or_a_directory_name(self):
        text = PAGE.replace("# Data import", "# Data import\n<!-- quilt: src/generated/** -->")
        text += "\n## Usage\n\n~~~md\n<!-- Generated by build.py -->\n~~~\n"
        updated, _ = topic(text, [], set())
        self.assertIn("## How it works", updated)
        self.assertIn("<!-- Generated by build.py -->", updated)

    def test_interrupted_table_is_not_partially_removed(self):
        table = HUB + "<!-- Another component -->\n" + HUB.splitlines()[-1] + "\n"
        hub = self.write("docs/index.md", table)
        self.write("docs/ingest.md", "# Ingest\n")
        report = SetupReport()
        configure(self.root, migrate=True, report=report)
        self.assertTrue(report.notes)
        self.assertEqual(hub.read_bytes(), table.encode())

    def test_rules_and_managed_guidance(self):
        text = "Rule sample\n"
        rule = self.write(".claude/rules/style.md", text)
        self.write("AGENTS.md", _OLD_GUIDANCE)
        guide = self.write("CLAUDE.md", "Local " + _OLD_GUIDANCE.replace("Before", "Always before"))
        original = guide.read_bytes()
        page = self.write("docs/index.md", "# Home\n[Rule](../.claude/rules/style.md)\n")
        with patch.dict(_RULES, {"style.md": sha256(text.encode()).hexdigest()}):
            configure(self.root, migrate=True)
            self.assertTrue(rule.exists())
            self.assertEqual(guide.read_bytes(), original)
            self.assertIn(b"Write in English", (self.root / "AGENTS.md").read_bytes())
            page.write_bytes(b"# Home\n")
            configure(self.root, ("codex",), migrate=True)
            self.assertTrue(rule.exists())
            self.write("AGENTS.md", "Keep [.claude rule](.claude/rules/style.md)\n")
            configure(self.root, migrate=True)
            self.assertTrue(rule.exists())
            self.write("AGENTS.md", "Updated guidance\n")
            # Reselect Claude explicitly after the Codex-only setup.
            configure(self.root, ("codex", "claude"), migrate=True)
            self.assertFalse(rule.exists())

    def test_map_prefers_owners_and_finds_sections_or_prose(self):
        source = self.write("docs/ingest.md", "# Import\n<!-- quilt: src/** -->\n## Batch size\nRead five rows.")
        self.write("docs/guide.md", "# Guide\nSee src/file.py")
        for topic in ("src/file.py", "Batch size", "five rows"):
            result = json.loads(self.cli("map", topic, "--folder", str(self.root), "--json"))
            self.assertEqual([p["path"] for p in result], ["docs/ingest.md"])
            self.assertNotIn("Read five rows", str(result))
        self.write("docs/other.md", source.read_text().replace("Import", "Jobs"))
        self.assertIn("shared mapping", self.cli("check", str(self.root)))

    def test_shared_workspace_uses_aliases(self):
        self.write(".quilt.local.toml", '[repositories]\napi="backend"\nweb="frontend"\n')
        for area in ("backend", "frontend"):
            self.write(area + "/docs/home.md", "# Import\n\n" + "A long sentence about job imports. " * 7)
        data = json.loads(self.cli("map", "Import", "--folder", str(self.root), "--json"))
        self.assertEqual(set(data), {"api", "web"})
        result = json.loads(self.cli("check", str(self.root), "--json"))
        self.assertIn("quilt:api/docs/home.md", result["web"]["issues"][0])
