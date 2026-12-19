"""Status views may reuse digests by file metadata. Review and evidence never do."""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

from quilt import pilot, status
from quilt.editor import edit, save
from quilt.setup import configure


class DisplayCacheTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "Prüf Projekt"
        self.root.mkdir()
        for i in range(6):
            self.write(f"src/m{i}.py", f"def run_{i}():\n    return {i}\n")
        configure(self.root, ("codex",), local=True)
        save(self.root, edit(self.root, pilot.INDEX), text="# Overview\n<!-- quilt: src/m0.py, src/m1.py -->\n")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
        return path

    def age(self):
        old = time.time_ns() - 3600 * 10**9
        for path in [*(self.root / "src").iterdir(), self.root / pilot.INDEX]:
            os.utime(path, ns=(old, old))

    def keep_time(self, name, text):
        """Rewrite a file without changing its size or modification time."""
        info = (self.root / name).stat()
        self.write(name, text)
        os.utime(self.root / name, ns=(info.st_atime_ns, info.st_mtime_ns))

    def test_display_matches_proof_and_skips_unchanged_files(self):
        self.age()
        proof = pilot.snapshot(self.root)
        self.assertEqual(pilot.snapshot(self.root, display=True), proof)
        with patch.object(pilot, "_digest", wraps=pilot._digest) as digests, \
                patch.object(pilot, "_metadata", wraps=pilot._metadata) as parsed:
            self.assertEqual(pilot.snapshot(self.root, display=True), proof)
            self.assertEqual((digests.call_count, parsed.call_count), (0, 0))
        self.assertEqual(status.summary(self.root), status.summary(self.root, proof))

    def test_edits_show_at_once_even_within_the_timestamp_resolution(self):
        self.age()
        pilot.snapshot(self.root, display=True)
        self.write("src/m2.py", "def run_2():\n    return 22\n")
        save(self.root, edit(self.root, pilot.INDEX), text="# Overview\n<!-- quilt: src/m2.py -->\n")
        self.assertEqual(pilot.snapshot(self.root, display=True), pilot.snapshot(self.root))
        # Same size and timestamp, as on a coarse file system. Recent files are never trusted.
        self.keep_time("src/m2.py", "def run_2():\n    return 23\n")
        self.assertEqual(pilot.snapshot(self.root, display=True), pilot.snapshot(self.root))

    def test_old_entries_are_rechecked_in_bounded_batches(self):
        self.age()
        pilot.snapshot(self.root, display=True)
        later = time.time_ns() + pilot._STALE
        with patch.object(pilot, "_RECHECK", 2), patch.object(pilot, "time_ns", return_value=later), \
                patch.object(pilot, "_digest", wraps=pilot._digest) as digests:
            pilot.snapshot(self.root, display=True)
            self.assertEqual(digests.call_count, 2)
        self.keep_time("src/m3.py", "def run_3():\n    return 9\n")
        proof = pilot.snapshot(self.root)
        with patch.object(pilot, "_RECHECK", 2), patch.object(pilot, "time_ns", return_value=later + pilot._STALE):
            for _ in range(4):
                state = pilot.snapshot(self.root, display=True)
        self.assertEqual(state, proof)

    def test_review_and_evidence_never_use_the_display_cache(self):
        self.age()
        pilot.snapshot(self.root, display=True)
        self.keep_time("src/m0.py", "def run_0():\n    return 7\n")
        expected = sha256((self.root / "src/m0.py").read_bytes()).hexdigest()
        with patch.object(pilot, "_display_cache", side_effect=AssertionError("display cache used as proof")):
            state = pilot.snapshot(self.root)
            self.assertEqual(state["files"]["src/m0.py"], expected)
            pilot.mark_reviewed(self.root, pilot.review_token(state))
            self.assertEqual(pilot.changed(self.root), [])
            row = status.review_page(self.root, pilot.INDEX)
            status.review_page(self.root, pilot.INDEX, row["token"])

    def test_summary_and_reminders_request_display_snapshots(self):
        with patch.object(pilot, "snapshot", wraps=pilot.snapshot) as snapshots:
            status.summary(self.root)
            pilot.reminder(self.root, "SessionStart", "codex")
        self.assertEqual([call.kwargs for call in snapshots.call_args_list], [{"display": True}] * 2)

    def test_cache_is_private_bound_to_the_checkout_and_optional(self):
        self.age()
        pilot.snapshot(self.root, display=True)
        cache = self.root / pilot._DISPLAY
        self.assertNotIn("return", cache.read_text(encoding="utf-8"))
        copy = self.root.parent / "Kopie"
        shutil.copytree(self.root, copy)
        with patch.object(pilot, "_digest", wraps=pilot._digest) as digests:
            files = pilot.snapshot(copy, display=True)["files"]
            self.assertEqual(digests.call_count, len(files))
        self.assertEqual(files, pilot.snapshot(self.root)["files"])
        cache.write_text("{broken", encoding="utf-8")
        self.assertEqual(pilot.snapshot(self.root, display=True), pilot.snapshot(self.root))
        plain = self.root.parent / "Plain"
        (plain / "src").mkdir(parents=True)
        (plain / "src/app.py").write_text("VALUE = 1\n")
        self.assertIn("src/app.py", pilot.snapshot(plain, display=True)["files"])
        self.assertFalse((plain / ".quilt").exists())


if __name__ == "__main__":
    unittest.main()
