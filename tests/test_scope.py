"""Recheck the project boundary through both automatic and explicit reads."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from quilt import changes, editor, hooks, local, pilot, settings
from quilt.core import pages
from quilt.setup import configure


class ProjectScopeTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name).resolve()

    def write(self, name, data=b"sample"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=disabled-hooks", *args],
                       cwd=self.root, capture_output=True, check=True, timeout=15)

    def event(self, name):
        return hooks.run_hook(self.root, "codex", {
            "hook_event_name": "PostToolUse", "tool_name": "apply_patch",
            "tool_input": {"command": "*** Update File: " + name},
        })

    def test_source_scan_excludes_private_names_and_nested_local_project(self):
        configure(self.root, ("codex",), local=True, exclude=["private/**"])
        self.write("src/local.py")
        for name in ("src/private.py", "src/PriVate/app.js", "src/settings.local.js",
                     "src/service-account.json", "src/api_key.py", "keys/id_ecdsa",
                     "keys/identity.ppk", "keys/app.jks", "nested/.quilt/project.toml",
                     "nested/src/main.py"):
            self.write(name)
            self.assertIsNone(self.event(name))
        self.assertEqual(list(pilot.snapshot(self.root)["files"]), ["src/local.py"])
        self.assertEqual(hooks.recent_activity(self.root), [])
        self.assertEqual(settings.load(self.root)["exclude"], ["private/**"])

    def test_guide_history_and_media_follow_current_scope(self):
        self.write("app/guide.md", b"# Selected guide")
        self.write("app/preview.png", b"\x89PNG\r\n\x1a\n")
        configure(self.root, ("codex",), local=True, guide=["app/guide.md"])
        self.event("app/source.py")
        self.assertEqual(hooks.recent_activity(self.root)[0]["paths"], ["app/source.py"])
        self.assertEqual(settings.guide_paths(self.root), ["app/guide.md"])
        self.write("app/.quilt/project.toml", b"version = 1\n")
        self.assertEqual(settings.guide_paths(self.root), [])
        self.assertEqual(hooks.recent_activity(self.root), [])
        with self.assertRaises(ValueError):
            local.add_asset(self.root, "app/preview.png")

    def test_unrelated_project_and_private_pages_are_not_classic_wiki_sources(self):
        self.write("docs/index.md")
        self.write("docs/private/notes.md")
        self.write("nested/docs/guide.md")
        self.write("nested/.quilt/local/settings.json")
        self.assertEqual([page["path"] for page in pages(self.root)], ["docs/index.md"])
        for name in ("docs/private/notes.md", "nested/docs/guide.md"):
            with self.assertRaises(ValueError):
                editor.edit(self.root, name)

    def test_session_reminders_stay_in_the_intended_checkout(self):
        configure(self.root, ("claude",), local=True, rules=["Project-specific rule"])
        self.write("different/.quilt/project.toml")
        self.write("src/main.py")

        def start(folder):
            return hooks.run_hook(self.root, "claude", {"hook_event_name": "SessionStart", "cwd": str(folder)})

        self.assertIn("Project-specific rule", str(start(self.root / "src")))
        self.assertIsNone(start(self.root / "different"))
        self.assertIsNone(start(self.root.parent))

    def test_ignored_project_data_is_filtered_even_without_git(self):
        self.write(".gitignore", b"internal/\ndocs/**/draft*.md\n")
        self.write("internal/report.py")
        self.write("docs/v2/draft-02.md")
        self.write("docs/help.md")
        self.write("src/.gitignore", b"tmp-*.py")
        self.write("src/tmp-1.py")
        self.write("src/main.py")
        self.assertEqual([page["path"] for page in pages(self.root)], ["docs/help.md"])
        self.assertEqual(list(pilot.snapshot(self.root)["files"]), ["src/main.py"])
        self.assertIsNone(self.event("src/tmp-1.py"))
        self.write("src/.gitignore", b"\xff")
        state = pilot.snapshot(self.root)
        self.assertTrue(state["partial"])
        self.assertFalse(state["files"])

    @unittest.skipUnless(os.name == "nt", "Windows path policy")
    def test_windows_exclusions_also_cover_mixed_case_and_hidden_files(self):
        import ctypes

        configure(self.root, ("codex",), local=True, include=["src"], exclude=["src/internal/**"])
        self.write("Src/Internal/report.py")
        self.write("Src/main.py")
        hidden = self.write("Src/report.py")
        self.assertTrue(ctypes.windll.kernel32.SetFileAttributesW(str(hidden), 2))
        self.assertEqual(list(pilot.snapshot(self.root)["files"]), ["Src/main.py"])
        self.assertIsNone(self.event("Src/report.py"))
        self.assertIsNone(self.event("Src/Internal/report.py"))

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_hidden_and_linked_paths_are_filtered_from_git_and_activity(self):
        self.git("init", "-q")
        self.write("src/ordinary.py")
        self.write(".codex/config.toml", b"# User settings\n")
        self.write("src/other.local.py")
        os.link(self.write("src/base.py"), self.root / "src/linked.py")
        self.git("add", ".")
        self.assertEqual([row["path"] for row in changes.changes(self.root)], ["src/ordinary.py"])
        self.git("commit", "-qm", "Initial")
        commit, = changes.commits(self.root)
        self.assertEqual(commit["paths"], ["src/ordinary.py"])
        for name in (".codex/config.toml", "src/other.local.py", "src/linked.py"):
            self.assertEqual(changes.file_diff(self.root, name, commit=commit["id"]), "")
            self.assertIsNone(self.event(name))
        self.event("src/ordinary.py")
        self.assertEqual(len(hooks.recent_activity(self.root)), 1)
        configure(self.root, ("codex",), local=True, exclude=["src/**"])
        self.assertEqual(hooks.recent_activity(self.root), [])

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_new_ignore_rule_hides_previously_tracked_data(self):
        self.git("init", "-q")
        name = "client/draft.py"
        self.write(name)
        self.git("add", name)
        self.git("commit", "-qm", "Client notes")
        self.write(name, b"Revised")
        self.write(".gitignore", b"client/\n")
        self.assertNotIn(name, pilot.snapshot(self.root)["files"])
        self.assertFalse(changes.changes(self.root))
        commit, = changes.commits(self.root)
        self.assertEqual(commit["paths"], [])
        self.assertEqual(commit["title"], "[redacted]")
        self.assertEqual(changes.file_diff(self.root, name), "")
        self.assertEqual(changes.file_diff(self.root, name, commit=commit["id"]), "")
