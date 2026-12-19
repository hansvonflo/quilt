import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quilt import safety


class MigrationWrites(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.a = self.root / "a.md"
        self.b = self.root / "b.md"
        self.a.write_bytes(b"one")
        self.b.write_bytes(b"two")
        self.edits = {"a.md": (b"one", b"first"), "b.md": (b"two", b"second")}

    def test_round_trip_binary_empty_new_and_removed(self):
        before = b"\xef\xbb\xbf# Title\r\n\r\n"
        self.a.write_bytes(before)
        self.b.write_bytes(b"")
        edits = {"a.md": (before, b"new"), "b.md": (b"", b"updated"),
                 "docs/new.md": (b"", b"new"), "remove.md": (b"old", b"")}
        removed = self.root / "remove.md"
        removed.write_bytes(b"old")
        key = safety.apply_changes(self.root, edits, backup=True, existing={"b.md"})
        self.assertFalse(removed.exists())
        self.assertEqual(self.b.read_bytes(), b"updated")
        directory = self.root / ".quilt/local/backups" / key
        self.assertEqual((directory / ".gitignore").read_bytes(), b"*\n")
        self.assertEqual((directory / "originals/a.md").read_bytes(), before)
        self.assertCountEqual(safety.restore_backup(self.root, key), edits)
        self.assertEqual(self.a.read_bytes(), before)
        self.assertEqual(self.b.read_bytes(), b"")
        self.assertEqual(removed.read_bytes(), b"old")
        self.assertFalse((self.root / "docs/new.md").exists())

    def test_stale_apply_fails_before_first_write(self):
        self.b.write_bytes(b"elsewhere")
        with self.assertRaisesRegex(ValueError, "changed"):
            safety.apply_changes(self.root, self.edits, backup=True)
        self.assertEqual(self.a.read_bytes(), b"one")
        self.assertFalse((self.root / ".quilt").exists())

    def test_stale_restore_and_damaged_backup(self):
        key = safety.apply_changes(self.root, self.edits, backup=True)
        self.b.write_bytes(b"changed by another session")
        with self.assertRaisesRegex(ValueError, "changed"):
            safety.restore_backup(self.root, key)
        self.assertEqual(self.a.read_bytes(), b"first")
        self.b.write_bytes(b"second")
        (self.root / ".quilt/local/backups" / key / "originals/b.md").write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "Damaged"):
            safety.restore_backup(self.root, key)
        self.assertEqual(self.a.read_bytes(), b"first")

    def test_rollback_preserves_other_sessions(self):
        write = safety._write
        for concurrent in (False, True):
            def fail_second(root, name, *args):
                if name == "b.md":
                    if concurrent:
                        self.a.write_bytes(b"someone else")
                    raise OSError("no space")
                write(root, name, *args)

            with patch.object(safety, "_write", side_effect=fail_second):
                with self.assertRaises(ValueError if concurrent else OSError):
                    safety.apply_changes(self.root, self.edits)
            self.assertEqual(self.a.read_bytes(), b"someone else" if concurrent else b"one")
            self.assertEqual(self.b.read_bytes(), b"two")

    def test_invalid_paths_and_links(self):
        for name in ("../a", "/other", "x:y", ".git/config", ".quilt/local/config"):
            with self.assertRaises(ValueError):
                safety.apply_changes(self.root, {name: (b"", b"content")})
        with self.assertRaises(ValueError):
            safety.restore_backup(self.root, "../invalid")
        for linked in ("docs", ".quilt"):
            with patch.object(safety, "is_link", side_effect=lambda p: p == self.root / linked):
                with self.assertRaisesRegex(ValueError, "link"):
                    safety.apply_changes(self.root, {"docs/new.md": (b"", b"x")}, backup=True)
        self.assertFalse((self.root / ".quilt").exists())

    def leftovers(self, folder):
        return sorted(p.name for p in folder.iterdir() if p.name not in ("a.md", "b.md", ".quilt", "docs"))

    def backups(self):
        folder = self.root / ".quilt/local/backups"
        return sorted(p.name for p in folder.iterdir()) if folder.exists() else []

    def test_read_only_page_fails_clearly_without_temp_files_or_backup(self):
        original = "\ufeff# Prüfung\r\n\r\nÄnderung über Größe\r\n".encode("utf-8")
        page = self.root / "docs/Größenprüfung.md"
        page.parent.mkdir()
        page.write_bytes(original)
        page.chmod(0o444)
        self.addCleanup(page.chmod, 0o666)
        for backup in (True, False):
            with self.assertRaisesRegex(PermissionError, "read-only") as caught:
                safety.apply_changes(self.root, {"docs/Größenprüfung.md": (original, b"# New\n")}, backup=backup)
            self.assertIn("Größenprüfung.md", str(caught.exception))
            self.assertEqual(page.read_bytes(), original)
            self.assertEqual(os.listdir(page.parent), ["Größenprüfung.md"])
            self.assertEqual(self.backups(), [])

    def test_temp_cleanup_keeps_the_original_error(self):
        # A read-only temporary copy must never hide why the replace failed.
        def fail(source, target):
            self.assertTrue(Path(source).name.startswith(".quilt-write-"))
            Path(source).chmod(0o444)
            raise OSError("disk detached")
        with patch.object(safety.os, "replace", side_effect=fail):
            with self.assertRaisesRegex(OSError, "disk detached"):
                safety.apply_changes(self.root, self.edits, backup=True)
        self.assertEqual((self.a.read_bytes(), self.b.read_bytes()), (b"one", b"two"))
        self.assertEqual(self.leftovers(self.root), [])
        self.assertEqual(self.backups(), [])

    def test_backup_survives_when_rollback_cannot_restore(self):
        write = safety._write
        def fail_second(root, name, *args):
            if name == "b.md":
                self.a.write_bytes(b"someone else")
                raise OSError("no space")
            write(root, name, *args)
        with patch.object(safety, "_write", side_effect=fail_second):
            with self.assertRaisesRegex(ValueError, "Rollback"):
                safety.apply_changes(self.root, self.edits, backup=True)
        key, = self.backups()
        folder = self.root / ".quilt/local/backups" / key
        self.assertEqual((folder / "originals/a.md").read_bytes(), b"one")

    @unittest.skipIf(os.name == "nt", "POSIX links the temporary file into place")
    def test_restored_file_keeps_its_permissions(self):
        # The temporary name is a hard link to the new page until it is removed.
        self.a.chmod(0o640)
        key = safety.apply_changes(self.root, {"a.md": (b"one", b"")}, backup=True)
        safety.restore_backup(self.root, key)
        self.assertEqual((self.a.read_bytes(), self.a.stat().st_mode & 0o777), (b"one", 0o640))
        self.assertEqual(self.leftovers(self.root), [])

    def test_next_write_removes_temp_files_left_by_a_crash(self):
        for name in (".quilt-write-crash.tmp", ".quilt-write-locked.tmp"):
            (self.root / name).write_bytes(b"partial")
        (self.root / ".quilt-write-locked.tmp").chmod(0o444)
        keep = ["notes.tmp", "tmpabc123", ".quilt-write-folder.tmp"]
        (self.root / keep[0]).write_bytes(b"user file")
        (self.root / keep[1]).write_bytes(b"user file")
        (self.root / keep[2]).mkdir()
        safety.apply_changes(self.root, self.edits)
        self.assertEqual(self.a.read_bytes(), b"first")
        self.assertEqual(self.leftovers(self.root), sorted(keep))

    @unittest.skipUnless(os.name == "nt", "Windows path limit")
    def test_deep_project_path_reports_a_clear_error(self):
        root = self.root
        while len(str(root)) < 205:
            root /= "Zahlungsverkehrsabstimmung"[:max(1, min(26, 205 - len(str(root)) - 1))]
        root.mkdir(parents=True)
        (root / "a.md").write_bytes(b"one")
        try:
            safety.apply_changes(root, {"a.md": (b"one", b"two")}, backup=True)
        except OSError as error:
            self.assertRegex(str(error), "too long")
            self.assertEqual((root / "a.md").read_bytes(), b"one")
        else:  # Long paths are enabled on this machine.
            self.assertEqual((root / "a.md").read_bytes(), b"two")
