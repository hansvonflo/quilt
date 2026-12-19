"""Discover evidence from the selected project without returning source bodies."""
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quilt import discovery, editor, pilot
from quilt.setup import configure


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name).resolve()

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        return path

    def test_explicit_project_and_read_permission(self):
        self.write("main.py", "print(2)")
        with self.assertRaises(ValueError):
            discovery.plan(self.root)
        self.assertFalse((self.root / ".quilt").exists())
        configure(self.root, local=True, allow=[])
        with self.assertRaises(ValueError):
            discovery.sources(self.root)

    def test_work_plan_uses_owners_imports_and_actual_test_filenames(self):
        configure(self.root, local=True, standalone=True)
        self.write("src/reader.py", "from . import palette\n\ndef openBook():\n    return 'unpublished prose'\n")
        self.write("src/palette.py", "class Palette:\n    pass")
        self.write("tests/test_reader.py", "def test_open_book():\n    pass")
        self.write("tests/test_palette.py", "def test_palette():\n    pass")
        article = ".quilt/wiki/reading.md"
        editor.save(self.root, editor.edit(self.root, article), text="# Reading\n<!-- quilt: src/reader.py -->")
        result = discovery.plan(self.root, limit=2)
        self.assertEqual((result["total"], result["unmapped"], result["changed"], result["next"]), (4, 3, 4, 2))
        self.assertNotIn("unpublished prose", json.dumps(result))
        reader = result["files"][1]
        self.assertEqual(reader["path"], "src/reader.py")
        self.assertEqual(reader["pages"], [article])
        self.assertEqual(reader["symbols"], [{"name": "openBook", "line": 3}])
        self.assertEqual(reader["related"], ["src/palette.py", "tests/test_reader.py"])
        self.assertEqual(reader["change"], "added")
        second = discovery.plan(self.root, offset=result["next"], limit=2)
        self.assertIsNone(second["next"])
        self.assertEqual(second["files"][1]["kind"], "test")
        self.assertEqual(second["files"][1]["related"], ["src/reader.py"])
        self.assertEqual(second["files"][1]["symbols"], [{"name": "test_open_book", "line": 1}])
        pilot.mark_reviewed(self.root, pilot.review_token(pilot.snapshot(self.root)))
        self.assertEqual(discovery.plan(self.root)["changed"], 0)
        self.write("src/reader.py", "def closeBook():\n    pass")
        update = discovery.plan(self.root)
        self.assertEqual(update["changed"], 1)
        self.assertEqual(update["files"][1]["change"], "modified")
        self.assertIsNone(update["files"][0]["change"])

    def test_local_wiki_can_document_a_handbook_and_non_code_materials(self):
        configure(self.root, local=True, standalone=True)
        self.write("chapters/garden.txt", "An unpublished draft.")
        name = "docs/field-guide.md"
        source = ("---\r\n# Example\r\n---\r\n# Field guide\r\n"
                  "~~~\r\n## Not a heading\r\n~~~\r\n## Bäume\r\nSee chapters/garden.txt")
        raw = source.encode("utf-8-sig")
        self.write(name, raw)
        report = discovery.plan(self.root)
        self.assertEqual(report["total"], 2)
        guide = report["files"][1]
        self.assertEqual((guide["kind"], guide["lines"]), ("document", 9))
        self.assertEqual(guide["symbols"], [{"name": "Field guide", "line": 4}, {"name": "Bäume", "line": 8}])
        self.assertEqual(guide["related"], ["chapters/garden.txt"])
        self.assertEqual(guide["hash"], sha256(raw).hexdigest())
        self.assertEqual(discovery.sources(self.root)[name], guide["hash"])
        self.assertEqual(discovery.read_source(self.root, name, guide["hash"]), source)
        self.assertNotIn("unpublished draft", json.dumps(report))

    def test_active_classic_wiki_never_enters_discovery(self):
        configure(self.root, ("codex",), local=False)
        self.write("recipes.md", "# Ingredients")
        self.assertEqual(list(discovery.sources(self.root)), ["recipes.md"])
        name = "docs/index.md"
        with self.assertRaises(ValueError):
            discovery.read_source(self.root, name, sha256((self.root / name).read_bytes()).hexdigest())

    def test_private_ignored_nested_oversized_and_binary_material_is_never_returned(self):
        configure(self.root, local=True, standalone=True, include=["src"], exclude=["src/scratch"])
        self.write(".gitignore", "src/ignored/\n")
        raw = b"def hiddenLabel():\n    return 3"
        for path in ("outside.py", "src/.hidden.py", "src/private/a.py", "src/scratch/file.py",
                     "src/ignored/a.py", "src/nested/.quilt/project.toml", "src/nested/main.py",
                     "src/accounts.local.js", "src/env.py", "src/secrets.toml"):
            self.write(path, raw)
        os.link(self.write("src/copy.py", raw), self.root / "src/link.py")
        self.write("src/large.md", b"a" * (512 * 1024 + 1))
        self.write("src/unreadable.md", b"a\xff")
        self.write("src/binary.md", b"b\0")
        self.write("src/code.py", "api_key" + " = 'fake_example_only'")
        self.write("src/params.json", json.dumps(dict(access_token="fake_example_only")))
        self.write("src/valid.ts", "export function readTicket() {}")
        report = discovery.plan(self.root)
        self.assertEqual([p["path"] for p in report["files"]], ["src/valid.ts"])
        self.assertNotIn("fake_example_only", json.dumps(report))
        for name in ("../outside.py", "src/nested/main.py", "src/link.py", "src/private/a.py", "src/ignored/a.py"):
            with self.assertRaises(ValueError):
                discovery.read_source(self.root, name, sha256(raw).hexdigest())

    def test_recheck_content_and_exclusions_after_discovery(self):
        configure(self.root, local=True, standalone=True)
        path = "menu.md"
        self.write(path, "# Soup")
        digest = discovery.sources(self.root)[path]
        self.write(path, "# Stew")
        with self.assertRaises(ValueError):
            discovery.read_source(self.root, path, digest)
        self.write(path, "# Soup")
        self.write(".gitignore", "menu.md\n")
        with self.assertRaises(ValueError):
            discovery.read_source(self.root, path, digest)
        self.assertEqual(discovery.sources(self.root), {})
        with patch.object(pilot, "_exclude_ignored", return_value=False), self.assertRaises(ValueError):
            discovery.plan(self.root)

    def test_limit_and_offset_are_bounded(self):
        for offset, limit in ((-1, 1), (False, 1), (0, 0), (0, 101), (0, True)):
            with self.assertRaises(ValueError):
                discovery.plan(self.root, offset=offset, limit=limit)
