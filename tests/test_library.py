from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from quilt.core import page_paths
from quilt.editor import edit, save
from quilt.library import forget, lookup, projects, register, windows_data
from quilt.local import add_asset, set_theme
from quilt.settings import PATH, defaults, encode


class ProjectLibraryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.folder = self.base / "User data/Projects"
        self.set_env("QUILT_LIBRARY_DIR", str(self.folder))

    def set_env(self, key, value):
        if key in os.environ:
            self.addCleanup(os.environ.__setitem__, key, os.environ[key])
        else:
            self.addCleanup(os.environ.pop, key, None)
        os.environ[key] = value

    def project(self, name="Drehbuch"):
        root = self.base / name
        (root / ".quilt").mkdir(parents=True)
        (root / ".quilt/project.toml").write_text("version = 1")
        return root

    def test_idle_library_and_classic_projects_leave_no_files(self):
        self.assertEqual(projects(), [])
        forget("0" * 64)
        with self.assertRaises(ValueError):
            register(self.base)
        self.assertFalse(self.folder.parent.exists())

    def test_default_storage_location(self):
        os.environ.pop("QUILT_LIBRARY_DIR")
        self.set_env("LOCALAPPDATA", str(self.base))
        self.set_env("XDG_DATA_HOME", str(self.base))
        key = register(self.project())
        expected = "Quilt/Projects" if os.name == "nt" else "quilt/projects"
        self.assertTrue((self.base / expected / (key + ".json")).is_file())

    def test_windows_temporary_profile_does_not_hide_the_desktop_library(self):
        transient = self.base / "Packages/Codex/AC/#!sandbox.{abc}"
        self.set_env("LOCALAPPDATA", str(transient))
        home = self.base / "User"
        with patch.object(Path, "home", return_value=home):
            self.assertEqual(windows_data(), home / "AppData/Local")
            key = register(self.project())
            self.assertTrue((self.folder / (key + ".json")).is_file())
            if os.name == "nt":
                os.environ.pop("QUILT_LIBRARY_DIR")
                register(self.project("Second"))
                self.assertEqual(len(list((home / "AppData/Local/Quilt/Projects").glob("*.json"))), 1)
            self.assertFalse(transient.exists())
            os.environ["LOCALAPPDATA"] = str(self.base)
            self.assertEqual(windows_data(), self.base)
            os.environ.pop("LOCALAPPDATA")
            self.assertEqual(windows_data(), home / "AppData/Local")

    def test_reopening_updates_only_the_selected_project(self):
        a = self.project("Älterer Entwurf/Film")
        b = self.project("Neuer Entwurf/Film")
        with patch("quilt.library.time.time", side_effect=[10, 20, 30]):
            first = register(a)
            second = register(b)
            self.assertRegex(first, r"^[0-9a-f]{64}$")
            self.assertNotEqual(first, second)
            self.assertEqual([row["id"] for row in projects()], [second, first])
            self.assertEqual(register(a), first)
        self.assertEqual([(row["id"], row["opened"]) for row in projects()], [(first, 30), (second, 20)])
        self.assertEqual(lookup(first), a)
        forget(first)
        self.assertEqual(lookup(second), b)
        self.assertTrue((a / ".quilt/project.toml").is_file())
        with self.assertRaises(ValueError):
            lookup(first)

    def test_live_theme_and_counts_without_opening_markdown(self):
        root = self.project()
        with patch("quilt.library.time.time", return_value=123.5):
            key = register(root)
        self.assertEqual(projects()[0]["pages"], 0)
        (root / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        theme = {"name": "Stadt", "description": "Ein kurzer Film", "accent": "#AC43FF",
                 "logo": add_asset(root, "logo.png")}
        set_theme(root, theme)
        for page in ("index.md", "cast/anna.md"):
            save(root, edit(root, ".quilt/wiki/" + page), text="# Film")
        original = Path.open

        def metadata_only(file, *args, **kwargs):
            self.assertNotEqual(file.suffix, ".md")
            return original(file, *args, **kwargs)

        with patch.object(Path, "open", metadata_only):
            self.assertEqual(projects(), [theme | {
                "id": key, "path": str(root), "opened": 123.5, "available": True, "pages": 2,
            }])

    def test_page_counts_follow_folder_and_ignore_changes_without_rewalking(self):
        root = self.base / "Handbuch"
        (root / ".quilt/local").mkdir(parents=True)
        (root / PATH).write_text(encode(defaults(root)), encoding="utf-8")
        docs = root / "docs"
        docs.mkdir()
        (docs / "index.md").write_text("# Start")
        register(root)

        def count():
            return projects()[0]["pages"]

        # The library polls every few seconds. Git and the page checks run only after a change.
        with patch("quilt.library.page_paths", wraps=page_paths) as walk:
            self.assertEqual([count(), count(), count()], [1, 1, 1])
            self.assertEqual(walk.call_count, 1)
            (docs / "guide").mkdir()
            (docs / "guide/setup.md").write_text("# Setup")
            self.assertEqual(count(), 2)
            (root / ".gitignore").write_text("guide\n")
            self.assertEqual(count(), 1)
            (docs / "index.md").unlink()
            self.assertEqual([count(), count()], [0, 0])
            self.assertEqual(walk.call_count, 4)
            with patch("quilt.library._RECOUNT", 0):
                self.assertEqual(count(), 0)
            self.assertEqual(walk.call_count, 5)

    def test_offline_or_detached_projects_are_not_opened(self):
        root = self.project()
        key = register(root)
        moved = root.rename(self.base / "Moved")
        row, = projects()
        self.assertFalse(row["available"])
        self.assertEqual(row["path"], str(root))
        with self.assertRaises(ValueError):
            lookup(key)
        moved.rename(root)
        self.assertEqual(lookup(key), root)
        (root / ".quilt/project.toml").unlink()
        with self.assertRaises(ValueError):
            lookup(key)
        forget(key)
        self.assertEqual(projects(), [])

    def test_invalid_keys_and_corrupt_pointers_cannot_redirect_or_delete(self):
        other = self.project("Other")
        valid = register(other)
        root = self.project()
        key = register(root)
        entry = self.folder / (key + ".json")
        for bad in (None, "", "../" + key, str(entry), key.upper(), key + "\n"):
            for operation in (forget, lookup):
                with self.assertRaises(ValueError):
                    operation(bad)
        self.assertEqual(lookup(key), root)
        for payload in ("{", "[]", " " * 20_000, json.dumps({"path": str(other), "opened": 1}),
                        json.dumps({"path": str(root), "opened": float("nan")})):
            entry.write_text(payload, encoding="utf-8")
            self.assertEqual([row["id"] for row in projects()], [valid])
            for operation in (forget, lookup):
                with self.assertRaises(ValueError):
                    operation(key)
            self.assertTrue(entry.exists())

    def test_redirected_folders_and_entries_are_rejected(self):
        root = self.project()
        key = register(root)
        entry = self.folder / (key + ".json")
        for target in (root, root / ".quilt/wiki", self.folder, entry):
            with self.subTest(target=target), patch("quilt.library.is_link", side_effect=lambda p: p == target):
                with self.assertRaises(ValueError):
                    register(root)
                with self.assertRaises(ValueError):
                    lookup(key)
                if target in (self.folder, entry):
                    with self.assertRaises(ValueError):
                        forget(key)
        self.assertTrue(entry.is_file())

    def test_failed_replace_preserves_previous_entry(self):
        root = self.project()
        register(root)
        before = projects()
        with patch.object(Path, "replace", side_effect=OSError):
            with self.assertRaises(OSError):
                register(root)
        self.assertEqual(projects(), before)
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_windows_retries_a_transient_reader_collision(self):
        root = self.project()
        key = register(root)
        original = Path.replace

        def interrupted(file, target):
            if not attempts:
                attempts.append(target)
                raise PermissionError("Pointer is open")
            return original(file, target)

        attempts = []
        with patch.object(Path, "replace", interrupted):
            if os.name == "nt":
                self.assertEqual(register(root), key)
            else:
                with self.assertRaises(PermissionError):
                    register(root)
        self.assertEqual(attempts, [self.folder / (key + ".json")])
        self.assertEqual(lookup(key), root)

    def test_concurrent_processes_do_not_drop_entries(self):
        roots = [self.project(str(n)) for n in range(4)]
        worker = "from quilt.library import register; from pathlib import Path; import sys; register(Path(sys.argv[1]))"

        def open_project(root):
            subprocess.run([sys.executable, "-B", "-c", worker, str(root)], timeout=15, check=True,
                           cwd=Path(__file__).resolve().parents[1])

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(open_project, roots))
        self.assertEqual({row["path"] for row in projects()}, set(map(str, roots)))

    def test_registration_during_first_directory_creation(self):
        root = self.project()
        original = Path.resolve
        transitions = []

        def interleaved(path, strict=False):
            if path == self.folder and not transitions:
                transitions.append(path)
                path.mkdir(parents=True)
                if strict:
                    raise FileNotFoundError()
                return path / path.name
            return original(path, strict=strict)

        with patch.object(Path, "resolve", interleaved):
            key = register(root)
        self.assertEqual(transitions, [self.folder])
        self.assertEqual(lookup(key), root)
