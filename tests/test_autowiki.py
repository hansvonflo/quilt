"""End-to-end checks for the local automatic writer. No hooks or model calls."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from quilt import autowiki, context, editor, pilot
from quilt.core import pages, read_page
from quilt.history import restore, versions
from quilt.quality import quality_issues
from quilt.setup import configure


class WriterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "Workspace"
        self.root.mkdir()
        self.source = "src/export.js"
        self.topic = ".quilt/wiki/export-format.md"
        self.baseline = ("// Unrelated: The sidebar displays available reports.\n"
                         "// Why: Report names may be long.\n"
                         "function listReports() { return []; }\n")
        self.added = ("// Export format: Press Ctrl+E to export the current report as CSV.\n"
                      "// Why: Keep reports readable in a spreadsheet.\n"
                      "function exportReport() { return 'csv'; }\n")

    def write(self, name, text):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\r\n")

    def start(self):
        self.write(self.source, self.baseline)
        configure(self.root, local=True, standalone=True)
        self.assertEqual(autowiki.enable(self.root)["state"], "watching")

    def test_create_followup_restart_and_no_loop(self):
        self.start()
        self.write(self.source, self.baseline + self.added)
        created = autowiki.poll(self.root)
        self.assertEqual((created["state"], created["path"], created["revision"]),
                         ("created", self.topic, 1))
        first = read_page(self.root, self.topic)
        self.assertIn("Press Ctrl+E", first)
        self.assertIn("## Decision\n\nKeep reports readable", first)
        self.assertIn("src/export.js:4", first)
        self.assertNotIn("Unrelated", first)
        self.assertNotIn("## Test", first)
        self.assertIn("[Export format](export-format.md)", read_page(self.root, pilot.INDEX))

        self.write("tests/test_export.py", "class TestExport:\n    def test_export_csv(self):\n        pass\n")
        updated = autowiki.poll(self.root)
        self.assertEqual((updated["state"], updated["path"], updated["revision"]),
                         ("updated", self.topic, 2))
        article = read_page(self.root, self.topic)
        self.assertIn("test_export_csv", article)
        self.assertIn("tests/test_export.py:2", article)
        self.assertIn("Press Ctrl+E", article)
        self.assertNotIn("passed", article.lower())
        self.assertEqual(len(pages(self.root)), 2)
        self.assertEqual(quality_issues(self.root, pages(self.root)), [])
        self.assertEqual(versions(self.root, self.topic)[0]["text"], first)

        with patch.object(autowiki, "commit_locked") as commit:
            self.assertEqual(autowiki.enable(self.root), updated)
            self.assertEqual(autowiki.status(self.root), updated)
            for _ in range(3):
                self.assertEqual(autowiki.poll(self.root), updated)
            commit.assert_not_called()
        query = "Show the export format next to Export."
        result = context.select(self.root, query)["pages"][0]
        self.assertEqual(result["path"], self.topic)
        self.assertIn("Ctrl+E", result["excerpt"])

    def test_edited_note_and_removing_a_reason(self):
        self.start()
        self.write(self.source, self.baseline + self.added)
        autowiki.poll(self.root)
        self.write(self.source, self.baseline + self.added.split("// Why:")[0].replace("Ctrl+E", "Ctrl+J"))
        result = autowiki.poll(self.root)
        self.assertEqual(result["path"], self.topic)
        page = read_page(self.root, self.topic)
        self.assertIn("Ctrl+J", page)
        self.assertNotIn("Ctrl+E", page)
        self.assertNotIn("Decision", page)

    def test_plain_code_changes_never_inherit_unrelated_reasons(self):
        self.start()
        self.write(self.source, self.baseline + "function pinReport() { return true; }\n")
        created = autowiki.poll(self.root)
        page = read_page(self.root, created["path"])
        self.assertIn("Added `pinReport`", page)
        self.assertIn("# Pin report", page)
        self.assertNotIn("Report names", page)
        self.assertNotIn("Decision", page)
        self.write(self.source, self.baseline + "function pinReport() { return false; }\n")
        updated = autowiki.poll(self.root)
        self.assertEqual(updated["path"], created["path"])
        self.assertEqual(updated["revision"], 2)
        self.assertIn("Updated `pinReport`", read_page(self.root, updated["path"]))

    def test_symbol_line_follows_lines_added_above(self):
        self.start()
        self.write("src/pins.js", "function pinReport() { return true; }\n")
        created = autowiki.poll(self.root)
        self.assertIn("`src/pins.js:1`", read_page(self.root, created["path"]))
        self.write("src/pins.js", "import { a } from './a.js';\nimport { b } from './b.js';\n"
                   "import { c } from './c.js';\n\nfunction pinReport() { return true; }\n")
        autowiki.poll(self.root)
        page = read_page(self.root, created["path"])
        self.assertIn("`src/pins.js:5`", page)
        self.assertNotIn("`src/pins.js:1`", page)

    def test_renamed_source_keeps_its_page(self):
        self.start()
        self.write(self.source, self.baseline + self.added)
        autowiki.poll(self.root)
        (self.root / self.source).rename(self.root / "src/exporter.js")
        result = autowiki.poll(self.root)
        self.assertEqual((result["state"], result["path"], result["revision"]), ("updated", self.topic, 2))
        page = read_page(self.root, self.topic)
        self.assertIn("<!-- quilt: src/exporter.js -->", page)
        self.assertIn("src/exporter.js:4", page)
        self.assertIn("Press Ctrl+E", page)
        self.assertNotIn("no longer visible", page)
        self.assertEqual(len(pages(self.root)), 2)
        # A rename with an edit still matches by the unchanged note or symbol names.
        (self.root / "src/exporter.js").unlink()
        self.write("src/csv.js", self.baseline + self.added + "function exportRows() { return []; }\n")
        self.assertEqual(autowiki.poll(self.root)["path"], self.topic)
        self.assertIn("src/csv.js:4", read_page(self.root, self.topic))
        self.write("src/pins.js", "function pinReport() { return true; }\n")
        pinned = autowiki.poll(self.root)["path"]
        (self.root / "src/pins.js").unlink()
        self.write("src/pinning.js", "function pinReport() { return false; }\n")
        self.assertEqual(autowiki.poll(self.root)["path"], pinned)
        self.assertIn("in `src/pinning.js`", read_page(self.root, pinned))
        self.assertEqual(len(pages(self.root)), 3)
        # One common name like `main` does not make an unrelated file a rename.
        self.write("src/billing.js", "function main() { return 'invoice'; }\n")
        billing = autowiki.poll(self.root)["path"]
        (self.root / "src/billing.js").unlink()
        self.write("src/weather.js", "function main() { return 'forecast'; }\n")
        autowiki.poll(self.root)
        self.assertIn("no longer visible", read_page(self.root, billing))
        weather = [p["path"] for p in pages(self.root) if "src/weather.js" in p["covers"]]
        self.assertEqual(len(weather), 1)
        self.assertNotEqual(weather[0], billing)

    def test_moved_project_folder_keeps_its_articles(self):
        self.start()
        self.write(self.source, self.baseline + self.added)
        autowiki.poll(self.root)
        moved = self.root.parent / "Workspace moved"
        self.root.rename(moved)
        self.root = moved
        self.assertFalse(autowiki.status(self.root)["enabled"])
        self.assertFalse(autowiki.poll(self.root)["enabled"])
        autowiki.enable(self.root)
        self.write(self.source, self.baseline + self.added.replace("Ctrl+E", "Ctrl+J"))
        result = autowiki.poll(self.root)
        self.assertEqual((result["state"], result["path"], result["revision"]), ("updated", self.topic, 2))
        self.assertEqual(len(pages(self.root)), 2)
        self.assertIn("Ctrl+J", read_page(self.root, pilot.INDEX))

    def test_restoring_the_exact_revision_resumes_updates(self):
        self.start()
        self.write(self.source, self.baseline + self.added)
        autowiki.poll(self.root)
        editor.save(self.root, editor.edit(self.root, self.topic), text="# Reviewed article")
        self.write(self.source, self.baseline + self.added.replace("Ctrl+E", "Ctrl+I"))
        paused = autowiki.poll(self.root)
        self.assertEqual((paused["state"], paused["path"]), ("paused", self.topic))
        self.assertEqual(autowiki.poll(self.root)["state"], "paused")
        restore(self.root, self.topic, versions(self.root, self.topic)[0]["id"], read_page(self.root, self.topic))
        self.assertEqual(autowiki.status(self.root)["state"], "watching")
        self.assertEqual(autowiki.poll(self.root)["state"], "watching")
        self.assertEqual(autowiki.status(self.root)["state"], "watching")
        self.write(self.source, self.baseline + self.added.replace("Ctrl+E", "Ctrl+J"))
        self.assertEqual(autowiki.poll(self.root)["state"], "updated")
        self.assertIn("Ctrl+J", read_page(self.root, self.topic))

    def age(self, *names):
        old = time.time_ns() - 3600 * 10**9
        for name in names:
            os.utime(self.root / name, ns=(old, old))

    def test_unchanged_polls_read_nothing_and_edits_still_show(self):
        self.write("src/other.js", "function other() { return 1; }\n")
        self.start()
        self.write(self.source, self.baseline + self.added)
        autowiki.poll(self.root)
        self.age(self.source, "src/other.js")
        autowiki.poll(self.root)
        with patch.object(autowiki, "_read", wraps=autowiki._read) as reads, \
                patch.object(pilot, "_exclude_ignored", wraps=pilot._exclude_ignored) as ignores:
            for _ in range(3):
                self.assertEqual(autowiki.poll(self.root)["state"], "created")
            self.assertEqual((reads.call_count, ignores.call_count), (0, 0))
            self.write(self.source, self.baseline + self.added.replace("Ctrl+E", "Ctrl+J"))
            self.assertEqual(autowiki.poll(self.root)["state"], "updated")
            self.assertEqual(reads.call_count, 1)
        self.assertIn("Ctrl+J", read_page(self.root, self.topic))
        # New ignore rules apply at once, without waiting for the periodic check.
        self.write("src/.gitignore", "other.js\n")
        self.assertEqual(autowiki.poll(self.root)["sources"], 1)
        (self.root / "src/.gitignore").unlink()
        self.assertEqual(autowiki.poll(self.root)["sources"], 2)

    def test_periodic_verification_finds_edits_that_keep_timestamps(self):
        self.start()
        self.write(self.source, self.baseline + self.added)
        autowiki.poll(self.root)
        self.age(self.source)
        autowiki.poll(self.root)
        info = (self.root / self.source).stat()
        self.write(self.source, self.baseline + self.added.replace("Ctrl+E", "Ctrl+J"))
        os.utime(self.root / self.source, ns=(info.st_atime_ns, info.st_mtime_ns))
        later = time.time_ns() + autowiki._VERIFY
        with patch.object(autowiki, "time_ns", return_value=later):
            self.assertEqual(autowiki.poll(self.root)["state"], "updated")
        self.assertIn("Ctrl+J", read_page(self.root, self.topic))

    def test_pause_and_resume_take_a_fresh_baseline(self):
        self.start()
        self.age(self.source)
        autowiki.poll(self.root)
        autowiki.poll(self.root)
        autowiki.disable(self.root)
        info = (self.root / self.source).stat()
        self.write(self.source, self.baseline.replace("long", "wide"))
        os.utime(self.root / self.source, ns=(info.st_atime_ns, info.st_mtime_ns))
        autowiki.enable(self.root)
        files = autowiki._load(self.root)["files"]
        self.assertEqual(files[self.source]["hash"], autowiki._digest((self.root / self.source).read_bytes()))
        self.assertEqual(autowiki.poll(self.root)["state"], "watching")
        self.assertEqual(len(pages(self.root)), 1)

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_git_exclude_changes_apply_immediately(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.write("src/other.js", "function other() { return 1; }\n")
        self.start()
        self.age(self.source, "src/other.js")
        autowiki.poll(self.root)
        autowiki.poll(self.root)
        exclude = self.root / ".git/info/exclude"
        exclude.write_text(exclude.read_text() + "src/other.js\n")
        self.assertEqual(autowiki.poll(self.root)["sources"], 1)

    def test_opt_in_is_checked_per_checkout_and_survives_restart(self):
        self.assertEqual(autowiki.poll(self.root)["state"], "off")
        self.assertFalse((self.root / ".quilt").exists())
        with self.assertRaises(ValueError):
            autowiki.enable(self.root)
        self.start()
        other = self.root.parent / "Other"
        shutil.copytree(self.root, other)
        self.assertFalse(autowiki.status(other)["enabled"])
        self.assertFalse(autowiki.poll(other)["enabled"])
        self.assertFalse(autowiki.disable(self.root)["enabled"])
        self.write(self.source, self.baseline + self.added)
        self.assertFalse(autowiki.poll(self.root)["enabled"])
        autowiki.enable(self.root)
        self.assertEqual(autowiki.poll(self.root)["state"], "watching")
        self.assertNotIn("Ctrl+E", str(context.select(self.root, "Ctrl+E")["pages"]))

    def test_curated_source_keeps_its_single_article(self):
        self.start()
        text = ("# Report export\n<!-- quilt: src/export.js -->\n"
                "<!-- quilt-credits: technical-writer -->\n\nChoose a report.")
        editor.save(self.root, editor.edit(self.root, self.topic), text=text)
        self.write(self.source, self.baseline + self.added)
        autowiki.poll(self.root)
        self.assertEqual(len(pages(self.root)), 2)
        self.assertEqual(read_page(self.root, self.topic), text)

    def test_manual_changes_and_conflicts_are_preserved(self):
        self.start()
        editor.save(self.root, editor.edit(self.root, pilot.INDEX), text="# Handwritten home")
        self.write(self.source, self.baseline + self.added)
        autowiki.poll(self.root)
        self.assertEqual(read_page(self.root, pilot.INDEX), "# Handwritten home")
        editor.save(self.root, editor.edit(self.root, self.topic), text="# Reviewed article")
        self.write(self.source, self.baseline + self.added.replace("Ctrl+E", "Ctrl+I"))
        result = autowiki.poll(self.root)
        self.assertEqual(result["state"], "paused")
        self.assertIn("kept your version", result["message"])
        self.assertEqual(read_page(self.root, self.topic), "# Reviewed article")

    def test_unrelated_article_with_same_name_is_never_claimed(self):
        self.start()
        editor.save(self.root, editor.edit(self.root, self.topic), text="# My version")
        self.write(self.source, self.baseline + self.added)
        created = autowiki.poll(self.root)
        self.assertNotEqual(created["path"], self.topic)
        self.assertEqual(read_page(self.root, self.topic), "# My version")
        self.assertIn("Ctrl+E", read_page(self.root, created["path"]))

    def test_missing_source_does_not_leave_stale_decisions(self):
        self.start()
        self.write(self.source, self.baseline + self.added)
        autowiki.poll(self.root)
        (self.root / self.source).unlink()
        self.assertEqual(autowiki.poll(self.root)["state"], "updated")
        page = read_page(self.root, self.topic)
        self.assertIn("no longer visible", page)
        self.assertNotIn("Ctrl+E", page)
        self.assertNotIn("Ctrl+E", read_page(self.root, pilot.INDEX))
        self.assertIn("Ctrl+E", versions(self.root, self.topic)[0]["text"])
        self.write(self.source, self.baseline + self.added.replace("Ctrl+E", "Ctrl+J"))
        self.assertEqual(autowiki.poll(self.root)["path"], self.topic)
        self.assertIn("Ctrl+J", read_page(self.root, self.topic))

    def test_bad_checkpoint_rolls_back_both_pages(self):
        self.start()
        before = read_page(self.root, pilot.INDEX)
        self.write(self.source, self.baseline + self.added)
        with patch.object(pilot, "_atomic_json", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                autowiki.poll(self.root)
        self.assertFalse((self.root / self.topic).exists())
        self.assertEqual(before, read_page(self.root, pilot.INDEX))
        self.assertEqual(autowiki.poll(self.root)["state"], "created")

    def test_oversized_state_names_the_remedy(self):
        self.write(self.source, self.baseline)
        configure(self.root, local=True, standalone=True)
        with patch.object(pilot, "_MAX_RECORD", 64):
            with self.assertRaisesRegex(ValueError, "^Too many sources .* Narrow the project scope"):
                autowiki.enable(self.root)
        self.assertFalse(autowiki.status(self.root)["enabled"])

    def test_scope_and_private_files_never_enter_the_index(self):
        configure(self.root, local=True, standalone=True, include=["src"], exclude=["src/scratch"])
        autowiki.enable(self.root)
        self.write(".gitignore", "src/ignored/\n")
        self.write("src/.gitignore", "skip*.py\n")
        for path in ("outside.py", "src/.hidden.py", "src/private/a.py", "src/local.config.js",
                     "src/scratch/draft.js", "src/ignored/source.py", "src/skipped.py", "src/secrets.py",
                     "src/key.pem", "src/password.js", "src/.env", "src/node_modules/dependency.js"):
            self.write(path, self.added)
        self.write("src/payment.py", "# Export format: This must never reach the wiki.\napi_key = 'demo_only_value'\n")
        self.write("src/nested/project.js", self.added)
        (self.root / "src/nested/.git").mkdir()
        self.write("src/linked.py", self.added)
        os.link(self.root / "src/linked.py", self.root / "src/copy.py")
        self.assertEqual(autowiki.poll(self.root)["sources"], 0)
        self.assertEqual(len(pages(self.root)), 1)
        state = (self.root / autowiki._STATE).read_text(encoding="utf-8")
        for item in ("private", "demo_only_value", "payment", "ignored", "export.js"):
            self.assertNotIn(item, state)

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_git_ignore_and_git_private_data(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.write(".gitignore", "ignored/\n")
        self.start()
        self.write("ignored/source.js", self.added)
        self.assertEqual(autowiki.poll(self.root)["state"], "watching")
        self.write(self.source, self.baseline + self.added)
        self.assertEqual(autowiki.poll(self.root)["state"], "created")
        result = subprocess.run(["git", "status", "--short", "--untracked-files=all"],
                                cwd=self.root, check=True, capture_output=True)
        self.assertNotIn(b".quilt/", result.stdout)
