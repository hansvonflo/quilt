"""Restore published local articles only through checked, reversible writes."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quilt import editor, safety
from quilt.history import restore, versions
from quilt.setup import configure


class PageHistory(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name).resolve()
        configure(self.root, standalone=True, local=True)
        self.name = ".quilt/wiki/Größe.md"
        self.path = self.root / self.name
        self.first = "\ufeff# Größe\r\n\r\nErste Fassung\r\n".encode("utf-8")
        self.second = "\ufeff# Größe\r\n\r\nZweite Fassung\r\n".encode("utf-8")
        self.publish(self.first)
        self.publish(self.second)

    def publish(self, data):
        key = editor.edit(self.root, self.name)
        (self.root / ".quilt/local/drafts" / key / "page.md").write_bytes(data)
        editor.save(self.root, key)

    def backups(self):
        return sorted(os.listdir(self.root / ".quilt/local/backups"))

    def test_versions_have_a_stable_kind_and_exact_text(self):
        entry, = versions(self.root, self.name)
        self.assertEqual(entry["kind"], "backup")
        self.assertEqual(entry["agent"], "Local backup")
        self.assertEqual(entry["text"], self.first.decode("utf-8-sig"))

    def test_restore_round_trip_keeps_bytes(self):
        entry, = versions(self.root, self.name)
        restore(self.root, self.name, entry["id"], self.second.decode("utf-8-sig"))
        self.assertEqual(self.path.read_bytes(), self.first)
        undo = versions(self.root, self.name)[0]
        restore(self.root, self.name, undo["id"], self.first.decode("utf-8-sig"))
        self.assertEqual(self.path.read_bytes(), self.second)

    def test_read_only_page_fails_clearly_without_leftovers(self):
        entry, = versions(self.root, self.name)
        before = self.backups()
        self.path.chmod(0o444)
        self.addCleanup(self.path.chmod, 0o666)
        with self.assertRaisesRegex(PermissionError, "read-only"):
            restore(self.root, self.name, entry["id"], self.second.decode("utf-8-sig"))
        self.assertEqual(self.path.read_bytes(), self.second)
        self.assertEqual(sorted(os.listdir(self.path.parent)), sorted(["Größe.md", "index.md"]))
        self.assertEqual(self.backups(), before)
        self.assertEqual(len(versions(self.root, self.name)), 1)

    def test_failed_replace_adds_no_phantom_version(self):
        entry, = versions(self.root, self.name)
        with patch.object(safety.os, "replace", side_effect=OSError("disk detached")):
            with self.assertRaisesRegex(OSError, "disk detached"):
                restore(self.root, self.name, entry["id"], self.second.decode("utf-8-sig"))
        self.assertEqual(self.path.read_bytes(), self.second)
        self.assertEqual([v["id"] for v in versions(self.root, self.name)], [entry["id"]])
