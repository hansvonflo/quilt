"""Use real Git repositories. No working tree outside a temporary folder is edited."""
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from quilt.changes import changes, commits, file_diff


@unittest.skipUnless(shutil.which("git"), "requires Git")
class ChangeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name) / "my repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")

    def git(self, *args, data=b""):
        command = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                   "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false",
                   "-c", "core.hooksPath=disabled-hooks", *args]
        return subprocess.run(command, cwd=self.repo, input=data, capture_output=True,
                              check=True).stdout.decode().strip()

    def write(self, name, text="example\n"):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def commit(self, title="Example"):
        self.git("add", ".")
        self.git("commit", "-qm", title)
        return self.git("rev-parse", "HEAD")

    def test_initial_checkout_with_staged_and_unstaged_edits(self):
        self.assertEqual(changes(self.repo), [])
        self.assertEqual(commits(self.repo), [])
        self.write("start.py")
        self.git("add", "start.py")
        self.write("start.py", "after staging")
        self.write("notes.md")
        self.assertEqual(changes(self.repo), [
            {"path": "notes.md", "status": "untracked"},
            {"path": "start.py", "status": "added"},
        ])
        self.assertIn("+after staging", file_diff(self.repo, "start.py"))
        self.assertEqual(file_diff(self.repo, "notes.md"), "")

    def test_rename_delete_edit_and_ignored(self):
        self.write("before.txt", "move me")
        self.write("gone.py")
        self.write("docs/guide.md")
        self.write(".gitignore", "tmp/\n")
        self.commit()
        self.git("mv", "before.txt", "after ü.txt")
        (self.repo / "gone.py").unlink()
        self.write("docs/guide.md", "changed\n")
        self.write("tmp/skip")
        self.assertEqual(changes(self.repo), [
            {"path": "after ü.txt", "status": "renamed", "old_path": "before.txt"},
            {"path": "docs/guide.md", "status": "modified"},
            {"path": "gone.py", "status": "deleted"},
        ])
        self.assertIn("rename from before.txt", file_diff(self.repo, "after ü.txt"))
        self.assertIn("-example", file_diff(self.repo, "gone.py"))

    def test_merge_base_includes_this_branch_and_local_edits_only(self):
        self.write("common")
        self.commit()
        self.git("branch", "feature")
        self.write("other-branch")
        self.commit()
        self.git("checkout", "-q", "feature")
        self.write("mine")
        self.commit()
        self.write("common", "local")
        self.assertEqual([x["path"] for x in changes(self.repo, "main")], ["common", "mine"])
        self.assertIn("local", file_diff(self.repo, "common", base="main"))
        for ref in ("--help", "missing", "HEAD:docs/file"):
            with self.assertRaises(ValueError):
                changes(self.repo, ref)

    def test_commit_history_diff_and_empty_commit(self):
        self.write("topic.md", "one")
        first = self.commit("First")
        self.git("commit", "-q", "--allow-empty", "--allow-empty-message", "-m", "")
        self.write("topic.md", "two")
        second = self.commit("Second")
        self.write("topic.md", "three")
        log = commits(self.repo)
        self.assertEqual([x["id"] for x in commits(self.repo, 1)], [second])
        self.assertEqual([x["title"] for x in log], ["Second", "", "First"])
        self.assertEqual([x["paths"] for x in log], [["topic.md"], [], ["topic.md"]])
        self.assertIsNotNone(datetime.fromisoformat(log[0]["time"]).tzinfo)
        self.assertIn("+one", file_diff(self.repo, "topic.md", commit=first))
        patch = file_diff(self.repo, "topic.md", commit=second)
        self.assertIn("-one", patch)
        self.assertIn("+two", patch)
        self.assertNotIn("three", patch)
        self.assertEqual(file_diff(self.repo, "topic.md", commit="HEAD"), "")

    def test_sensitive_binary_and_literal_paths(self):
        self.write(".env", "private")
        self.write("file[1].py", "first")
        self.write("file1.py", "other")
        self.write("config.py", "api_key = 'example-credential'")
        (self.repo / "image.bin").write_bytes(b"\x00\xff")
        self.git("add", ".")
        self.assertNotIn(".env", [e["path"] for e in changes(self.repo)])
        self.assertNotIn("other", file_diff(self.repo, "file[1].py"))
        self.assertIn("first", file_diff(self.repo, "file[1].py"))
        for path in (".env", "../foo", "config.py", "*", "image.bin", ".git/config"):
            self.assertEqual(file_diff(self.repo, path), "")
        self.commit()
        self.assertNotIn(".env", commits(self.repo)[0]["paths"])

    def test_historical_symlink_excluded_even_when_unavailable_on_windows(self):
        blob = self.git("hash-object", "-w", "--stdin", data=b"../private")
        self.git("update-index", "--add", "--cacheinfo", "120000," + blob + ",link")
        self.git("commit", "-qm", "link")
        head = commits(self.repo)[0]
        self.assertEqual(head["paths"], [])
        self.assertEqual(file_diff(self.repo, "link", commit=head["id"]), "")

    def test_activity_view_asks_git_once_which_names_are_ignored(self):
        from quilt import pilot
        from quilt.changes import changes_and_commits

        self.write("keep.py")
        self.write("cache/old.py")
        self.commit("First")
        self.write(".gitignore", "cache/\n")
        self.write("keep.py", "changed\n")
        self.write("cache/old.py", "changed\n")
        self.write("cache/new.py")
        self.commit("Second")
        self.write("keep.py", "again\n")
        self.write("cache/old.py", "again\n")
        self.write("new.py")
        expected = changes(self.repo), commits(self.repo, 12)
        self.assertEqual([e["path"] for e in expected[0]], ["keep.py", "new.py"])
        self.assertEqual([c["paths"] for c in expected[1]], [["keep.py"], ["keep.py"]])
        with patch("quilt.pilot._exclude_ignored", wraps=pilot._exclude_ignored) as check:
            self.assertEqual(changes_and_commits(self.repo, 12), expected)
        self.assertEqual(check.call_count, 1)
        nested = self.repo / "src"
        nested.mkdir()
        self.assertEqual(changes_and_commits(nested), (None, []))

    def test_size_cap_and_no_implicit_parent_repo(self):
        self.write("large.txt", "äbc\n" * 25000)
        self.git("add", ".")
        patch = file_diff(self.repo, "large.txt")
        self.assertIn("…", patch)
        self.assertLessEqual(len(patch.encode()), 64 * 1024)
        self.commit()
        nested = self.repo / "src"
        nested.mkdir()
        with self.assertRaises(ValueError):
            changes(nested)
        self.assertEqual(commits(nested), [])
        self.assertEqual(file_diff(nested, "file"), "")
