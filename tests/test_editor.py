from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from quilt.editor import edit, save
from quilt.hooks import run_hook, recent_activity
from quilt.safety import restore_backup


class DraftTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.name = "docs/field.md"
        self.path = self.root / self.name
        self.path.parent.mkdir()
        self.base = b"# Field\n\nOne\n\n## Second\n\nTwo\n"
        self.path.write_bytes(self.base)

    def draft(self, name=None):
        key = edit(self.root, name or self.name)
        return key, self.root / ".quilt/local/drafts" / key / "page.md"

    def simultaneous(self, *keys):
        # Independent interpreters share only the checkout.
        barrier = threading.Barrier(len(keys))
        def publish(key):
            barrier.wait(timeout=10)
            code = ("import sys; from pathlib import Path; from quilt.editor import save; "
                    "print(save(Path(sys.argv[1]), sys.argv[2]))")
            return subprocess.run([sys.executable, "-B", "-c", code, str(self.root), key],
                                  cwd=Path(__file__).resolve().parents[1], capture_output=True,
                                  text=True, timeout=15)
        with ThreadPoolExecutor(max_workers=len(keys)) as pool:
            return list(pool.map(publish, keys))

    def test_competing_edits_to_one_line_keep_loser_intact(self):
        a, pa = self.draft()
        b, pb = self.draft()
        self.assertNotEqual(a, b)
        pa.write_bytes(b"# First\n")
        pb.write_bytes(b"# Second\n")
        results = self.simultaneous(a, b)
        self.assertEqual(sorted(r.returncode for r in results), [0, 1], results)
        failed = next(i for i, r in enumerate(results) if r.returncode)
        self.assertIn("Conflict", results[failed].stderr)
        survivor = [pa, pb][failed]
        self.assertEqual({survivor.read_bytes(), self.path.read_bytes()}, {b"# First\n", b"# Second\n"})
        self.assertNotIn(b"<<<<", self.path.read_bytes())
        self.assertEqual(len(list((self.root / ".quilt/local/backups").iterdir())), 1)

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_concurrent_disjoint_edits_merge_with_line_endings(self):
        source = b"\xef\xbb\xbf" + self.base.replace(b"\n", b"\r\n")
        self.path.write_bytes(source)
        a, pa = self.draft()
        b, pb = self.draft()
        pa.write_bytes(source.replace(b"One", b"A"))
        pb.write_bytes(source.replace(b"Two", b"B"))
        results = self.simultaneous(a, b)
        self.assertEqual([r.returncode for r in results], [0, 0], results)
        self.assertEqual(self.path.read_bytes(), source.replace(b"One", b"A").replace(b"Two", b"B"))
        self.assertTrue(any("Merged" in r.stdout for r in results))
        self.assertFalse(pa.exists() or pb.exists())

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_disjoint_deletions_cannot_publish_an_empty_page(self):
        middle = b"\n\n\n"
        self.path.write_bytes(b"First\n" + middle + b"Last\n")
        a, pa = self.draft()
        b, pb = self.draft()
        pa.write_bytes(b"First\n" + middle)
        pb.write_bytes(middle + b"Last\n")
        save(self.root, a)
        with self.assertRaisesRegex(ValueError, "Conflict"):
            save(self.root, b)
        self.assertEqual(self.path.read_bytes(), b"First\n" + middle)
        self.assertEqual(pb.read_bytes(), middle + b"Last\n")

    def test_simultaneous_create_and_same_id_replay(self):
        a, pa = self.draft("docs/new.md")
        b, pb = self.draft("docs/new.md")
        pa.write_bytes(b"First")
        pb.write_bytes(b"Second")
        self.assertEqual(sorted(p.returncode for p in self.simultaneous(a, b)), [0, 1])
        new = self.root / "docs/new.md"
        self.assertEqual({new.read_bytes(), (pa if pa.exists() else pb).read_bytes()}, {b"First", b"Second"})
        a, pa = self.draft()
        pa.write_bytes(b"One save")
        self.assertEqual(sorted(p.returncode for p in self.simultaneous(a, a)), [0, 1])
        self.assertEqual(self.path.read_bytes(), b"One save")

    def test_missing_git_and_concurrent_external_change(self):
        key, page = self.draft()
        page.write_bytes(self.base + b"Another line\n")
        self.path.write_bytes(b"Other agent\n")
        with patch("quilt.editor.subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(ValueError, "Conflict"):
                save(self.root, key)
        self.assertEqual(self.path.read_bytes(), b"Other agent\n")
        self.assertTrue(page.exists())
        self.path.unlink()
        with self.assertRaisesRegex(ValueError, "Conflict"):
            save(self.root, key)
        self.assertFalse(self.path.exists())

    def test_move_delete_and_restore(self):
        a, first = self.draft()
        b, _ = self.draft()
        first.write_bytes(b"Moved\n")
        destination = self.root / "docs/destination.md"
        destination.write_bytes(b"Busy")
        with self.assertRaisesRegex(ValueError, "exists"):
            save(self.root, a, move="docs/destination.md")
        self.assertEqual(destination.read_bytes(), b"Busy")
        output = save(self.root, a, move="docs/free.md")
        self.assertEqual((self.root / "docs/free.md").read_bytes(), b"Moved\n")
        with self.assertRaisesRegex(ValueError, "Conflict"):
            save(self.root, b, delete=True)
        restore_backup(self.root, output.split()[-1])
        self.assertEqual(self.path.read_bytes(), self.base)
        self.assertFalse((self.root / "docs/free.md").exists())
        self.path.write_bytes(b"Other edits\n")
        with self.assertRaisesRegex(ValueError, "Conflict"):
            save(self.root, b, delete=True)
        c, _ = self.draft()
        output = save(self.root, c, delete=True)
        self.assertFalse(self.path.exists())
        restore_backup(self.root, output.split()[-1])
        self.assertEqual(self.path.read_bytes(), b"Other edits\n")

    def test_corruption_or_empty_writes_never_clobber(self):
        a, page = self.draft()
        page.write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "empty"):
            save(self.root, a)
        (page.parent / "base").write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "snapshot"):
            save(self.root, a)
        self.assertEqual(self.path.read_bytes(), self.base)
        with self.assertRaises(ValueError):
            save(self.root, "../bad")

    def test_only_visible_wiki_paths_and_never_generated_content(self):
        self.path.write_bytes(b"<!-- Generated by script -->\n# Inventory")
        (self.root / "docs/external/.git").mkdir(parents=True)
        for target in [self.name, "../docs/a.md", "docs/.h.md", "docs/external/a.md",
                       "x/y/docs/a.md", ".quilt/docs/a.md", "README.md", "docs/.env.md"]:
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.draft(target)

    def test_codex_preflight_and_activity_use_only_published_page(self):
        key, page = self.draft()
        def hook(name, event):
            payload = {"tool_name": "apply_patch", "hook_event_name": event,
                       "tool_input": {"command": "*** Begin Patch\n*** Update File: " + name +
                                      "\n@@\n-One\n+Updated\n*** End Patch"}}
            return run_hook(self.root, "codex", payload)
        denied = hook(self.name, "PreToolUse")["hookSpecificOutput"]
        self.assertEqual(denied["permissionDecision"], "deny")
        self.assertIn("quilt edit", denied["permissionDecisionReason"])
        self.assertIsNone(hook(str(page), "PreToolUse"))
        page.write_bytes(self.base.replace(b"One", b"Updated"))
        hook(str(page), "PostToolUse")
        self.assertEqual(recent_activity(self.root), [])
        save(self.root, key)
        activity, = recent_activity(self.root)
        self.assertEqual(activity["paths"], [self.name])
        self.assertNotIn(key, json.dumps(activity))
        self.assertEqual(activity["agent"], "codex")

    def test_patch_followed_by_unattributed_edit_is_not_logged_as_codex(self):
        key, page = self.draft()
        page.write_bytes(b"# Agent")
        run_hook(self.root, "codex", {"tool_name": "apply_patch", "hook_event_name": "PostToolUse",
                 "tool_input": {"command": "*** Update File: " + str(page)}})
        page.write_bytes(b"# Someone else")
        save(self.root, key)
        self.assertEqual(recent_activity(self.root), [])

    def test_read_only_page_keeps_draft_and_leaves_no_temp_file_or_backup(self):
        source = "\ufeff# Größe\r\n\r\nÜber Änderungen\r\n".encode("utf-8")
        name = "docs/Prüfung.md"
        path = self.root / name
        path.write_bytes(source)
        key, page = self.draft(name)
        page.write_bytes(source.replace("Über".encode(), b"Neu"))
        path.chmod(0o444)
        self.addCleanup(path.chmod, 0o666)
        with self.assertRaisesRegex(PermissionError, "Prüfung.md is read-only"):
            save(self.root, key)
        self.assertEqual(path.read_bytes(), source)
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ["Prüfung.md", "field.md"])
        self.assertFalse((self.root / ".quilt/local/backups").exists())
        path.chmod(0o666)
        output = save(self.root, key)
        self.assertEqual(path.read_bytes(), source.replace("Über".encode(), b"Neu"))
        restore_backup(self.root, output.split()[-1])
        self.assertEqual(path.read_bytes(), source)
