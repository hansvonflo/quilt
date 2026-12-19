from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from quilt.locking import project_lock


_WORKER = """
from pathlib import Path
import sys, time
from quilt.locking import project_lock

root = Path(sys.argv[1])
with project_lock(root):
    if sys.argv[2] == 'hold':
        (root / 'ready').touch()
        time.sleep(20)
    else:
        counter = root / 'counter'
        old = int(counter.read_text())
        time.sleep(0.06)
        counter.write_text(str(old + 1))
"""


class ProjectLockTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.lock = self.root / ".quilt/local/write.lock"

    def worker(self, mode):
        proc = subprocess.Popen(
            [sys.executable, "-B", "-c", _WORKER, str(self.root), mode],
            cwd=Path(__file__).resolve().parents[1], stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(self.stop, proc)
        return proc

    @staticmethod
    def stop(proc):
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=5)

    def test_racing_processes_serialize_on_first_use(self):
        counter = self.root / "counter"
        counter.write_text("0")
        workers = [self.worker("increment") for _ in range(4)]
        for proc in workers:
            _, errors = proc.communicate(timeout=10)
            self.assertEqual(proc.returncode, 0, errors)
        self.assertEqual(counter.read_text(), "4")
        self.assertTrue(self.lock.is_file())

    def test_bounded_wait_and_release_after_abrupt_exit(self):
        worker = self.worker("hold")
        deadline = time.monotonic() + 8
        while not (self.root / "ready").exists():
            if worker.poll() is not None:
                self.fail(worker.communicate()[1])
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)
        start = time.monotonic()
        with self.assertRaisesRegex(ValueError, "busy"):
            with project_lock(self.root):
                self.fail("Overlapping writers")
        self.assertTrue(1.8 < time.monotonic() - start < 4)
        self.stop(worker)
        with project_lock(self.root):
            self.assertTrue(self.lock.is_file())

    def test_failure_does_not_mask_error_or_leave_a_stale_lock(self):
        with self.assertRaisesRegex(OSError, "write failed"):
            with project_lock(self.root):
                previous = self.lock.stat()
                raise OSError("write failed")
        with project_lock(self.root):
            self.assertEqual(previous.st_ino, self.lock.stat().st_ino)

    def test_rejects_redirected_paths(self):
        for target in (self.root, self.root / ".quilt", self.lock.parent, self.lock):
            with self.subTest(target=target), patch("quilt.locking.is_link", side_effect=lambda p: p == target):
                with self.assertRaises(ValueError):
                    with project_lock(self.root):
                        self.fail("Following a link")
        self.assertFalse(self.lock.exists())

    def test_non_file_at_lock_path_survives(self):
        self.lock.mkdir(parents=True)
        with self.assertRaises(ValueError):
            with project_lock(self.root):
                self.fail("A directory cannot be the lock file")
        self.assertTrue(self.lock.is_dir())
