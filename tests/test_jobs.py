"""Coordinated edits, session handoff and real, disposable Git checkouts."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from quilt import editor, jobs
from quilt.hooks import run_hook


class WorkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "Wiki Projekt"
        self.page = "docs/index.md"
        self.source = "parser.py"
        (self.root / "docs").mkdir(parents=True)
        (self.root / self.page).write_text("# Start\n")
        (self.root / self.source).write_text("v1")
        self.fields = {"goal": "private goal", "files": [self.source], "pages": [self.page],
                       "people": ["person A"], "agents": ["agent B"], "decisions": ["one"],
                       "risks": ["two"], "checks": ["three"], "next": ["four"]}

    def test_resume_from_another_process_and_compare_revisions(self):
        job = jobs.create(self.root, self.fields)
        code = ("from quilt import jobs; import sys,json; from pathlib import Path; "
                "print(json.dumps(jobs.get(Path(sys.argv[1]),sys.argv[2])))")
        resumed = subprocess.run([sys.executable, "-B", "-c", code, str(self.root), job["id"]],
                                 cwd=Path(__file__).resolve().parents[1], check=True,
                                 capture_output=True, timeout=15)
        self.assertEqual(json.loads(resumed.stdout), job)
        self.assertEqual(job["participants"], [
            {"kind": "person", "name": "person A", "source": "declared"},
            {"kind": "agent", "name": "agent B", "source": "declared"}])
        barrier = threading.Barrier(2)
        def annotate(value):
            barrier.wait(timeout=5)
            try:
                return jobs.update(self.root, job["id"], 1, {"progress": value})
            except ValueError as exc:
                self.assertIn("changed", str(exc))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(annotate, ["note 1", "note 2"]))
        winner, = [r for r in results if r]
        self.assertEqual(jobs.get(self.root, job["id"]), winner)
        self.assertEqual(winner["revision"], 2)
        self.assertEqual(winner["checks"], ["three"])
        self.assertTrue(jobs.status(self.root)["jobs"][0]["handoff"])

    def test_only_declared_scope_overlaps_and_no_authorship_from_diff(self):
        job = jobs.create(self.root, self.fields)
        other = jobs.create(self.root, {"goal": "related", "files": [self.source]})
        (self.root / self.source).write_text("v2")
        summary = jobs.status(self.root)
        overlap, = summary["conflicts"]
        self.assertEqual(overlap["kind"], "overlap")
        self.assertEqual(overlap["count"], 1)
        self.assertEqual(overlap["changed"], 1)
        self.assertEqual(set(overlap["jobs"]), {job["id"], other["id"]})
        for value in ("private goal", "person A", "agent B", self.source, self.page, self.root.name):
            self.assertNotIn(value, json.dumps(summary))
        self.assertEqual(jobs.call(self.root, {"conflicts": True})["conflicts"][0]["paths"], [self.source])
        observed, = jobs.get(self.root, job["id"])["observed"]
        self.assertEqual(observed, {"path": self.source, "source": "snapshot", "author": "unknown"})
        jobs.update(self.root, other["id"], 1, {"state": "done"})
        self.assertFalse(jobs.status(self.root)["conflicts"])
        with self.assertRaises(ValueError):
            editor.edit(self.root, self.page, work=other["id"])

    def test_completed_work_does_not_consume_future_source_edits(self):
        job = jobs.create(self.root, self.fields)
        done = jobs.update(self.root, job["id"], 1, {"state": "done"})
        (self.root / self.source).write_text("v2")
        self.assertEqual(done, jobs.get(self.root, job["id"]))
        self.assertEqual(jobs.status(self.root)["jobs"][0]["unknown"], 0)
        with self.assertRaises(ValueError):
            jobs.create(self.root, self.fields, share=True)

    def test_explicit_successful_tool_only_and_no_session_data(self):
        job = jobs.create(self.root, self.fields)
        with patch.object(os, "environ", dict(os.environ, QUILT_WORK_ID=job["id"])):
            event = {"hook_event_name": "PostToolUse", "tool_name": "apply_patch",
                     "tool_input": {"command": "*** Update File: parser.py\n*** Update File: test.py"},
                     "session_id": "never expose", "prompt": "private prompt"}
            run_hook(self.root, "codex", event | {"error": "failed"})
            run_hook(self.root, "codex", event | {"tool_name": "shell"})
            run_hook(self.root, "codex", event)
        record = jobs.get(self.root, job["id"])
        tool, = record["events"]
        self.assertEqual(tool["paths"], [self.source])
        self.assertEqual((tool["source"], tool["agent"]), ("hook", "codex"))
        for term in ("never expose", "private prompt", "test.py"):
            self.assertNotIn(term, json.dumps(record))

    def test_private_status_rejects_malformed_records(self):
        bad = [{"goal": None}, {"goal": "X", "people": [""]}, {"goal": "X", "files": ["../src.py"]},
               {"goal": "X", "files": [".git/index"]}, {"goal": "X", "pages": ["README.md"]},
               {"goal": "X", "people": "X"}, {"goal": "X", "share": True},
               {"goal": "X", "state": "anything"}]
        for data in bad:
            with self.subTest(data=data), self.assertRaises(ValueError):
                jobs.call(self.root, {"data": data})
        job = jobs.call(self.root, {"data": self.fields})
        with self.assertRaises(ValueError):
            jobs.call(self.root, {"work": job["id"], "revision": True, "data": {"goal": "X"}})
        path = self.root / ".quilt/local/work" / (job["id"] + ".json")
        raw = json.loads(path.read_bytes())
        raw["worktree"] = "D:/private/secret"
        path.write_text(json.dumps(raw))
        self.assertEqual(jobs.status(self.root), {"jobs": [], "conflicts": [], "partial": True})
        with self.assertRaises(ValueError):
            jobs.call(self.root, {"work": job["id"]})

    def test_linked_private_state_is_rejected_without_writing(self):
        job = jobs.create(self.root, self.fields)
        path = self.root / ".quilt/local/work" / (job["id"] + ".json")
        original = path.read_bytes()
        with patch("quilt.safety.is_link", side_effect=lambda p: p == path):
            self.assertTrue(jobs.status(self.root)["partial"])
            with self.assertRaises(ValueError):
                jobs.update(self.root, job["id"], 1, {"progress": "B"})
        self.assertEqual(path.read_bytes(), original)

    def test_failed_assignment_journal_rolls_back_page(self):
        job = jobs.create(self.root, self.fields)
        key = editor.edit(self.root, self.page, work=job["id"])
        with patch.object(jobs, "_atomic", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                editor.save(self.root, key, text="# Test")
        self.assertEqual((self.root / self.page).read_text(), "# Start\n")
        self.assertEqual(jobs.get(self.root, job["id"])["events"], [])
        editor.save(self.root, key, text="# Test")
        self.assertEqual((self.root / self.page).read_text(), "# Test")
        event, = jobs.get(self.root, job["id"])["events"]
        self.assertEqual(event["agent"], "unknown")
        self.assertEqual(event["source"], "mcp")

    def test_parallel_saves_reconcile_conflict_once(self):
        a = jobs.create(self.root, {"goal": "A"})["id"]
        b = jobs.create(self.root, {"goal": "B"})["id"]
        keys = {k: editor.edit(self.root, self.page, work=k) for k in (a, b)}
        barrier = threading.Barrier(2)
        def publish(k):
            barrier.wait(timeout=5)
            try:
                editor.save(self.root, keys[k], text="# " + k)
            except ValueError as exc:
                self.assertIn("--resolve", str(exc))
                return k
        with ThreadPoolExecutor(max_workers=2) as pool:
            failed, = [k for k in pool.map(publish, keys) if k]
        details = jobs.status(self.root, private=True)
        draft, = [c for c in details["conflicts"] if c["kind"] == "draft"]
        self.assertEqual(draft["draft"], keys[failed])
        self.assertNotIn(keys[failed], json.dumps(jobs.status(self.root)))
        with self.assertRaises(ValueError):
            editor.edit(self.root, "docs/other.md", work=failed, resolve=keys[failed])
        preserved = self.root / ".quilt/local/drafts" / keys[failed] / "page.md"
        self.assertEqual(preserved.read_text(), "# " + failed)
        fresh = editor.edit(self.root, self.page, work=failed, resolve=keys[failed])
        with patch.object(jobs, "_atomic", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                editor.save(self.root, fresh, text="# Both")
        self.assertTrue(any(c["kind"] == "draft" for c in jobs.status(self.root)["conflicts"]))
        editor.save(self.root, fresh, text="# Both")
        self.assertEqual(preserved.read_text(), "# " + failed)
        with self.assertRaisesRegex(ValueError, "resolved"):
            editor.save(self.root, keys[failed])
        self.assertEqual([c["kind"] for c in jobs.status(self.root)["conflicts"]], ["overlap"])
        self.assertEqual(jobs.status(self.root)["conflicts"][0]["changed"], 1)
        self.assertEqual((self.root / self.page).read_text(), "# Both")

    def test_mode_change_and_legacy_draft_boundaries(self):
        for name in ("docs/credentials.md", "docs/NUL.md", "docs/con/new.md", "docs/private/token.md"):
            with self.assertRaises(ValueError):
                editor.edit(self.root, name)
        key = editor.edit(self.root, self.page)
        meta = self.root / ".quilt/local/drafts" / key / "meta.json"
        old = json.loads(meta.read_bytes())
        meta.write_text(json.dumps({k: old[k] for k in ("path", "base")}))
        marker = self.root / ".quilt/project.toml"
        marker.write_text("version = 1")
        with self.assertRaises(ValueError):
            editor.save(self.root, key, text="# Hidden")
        marker.unlink()
        editor.save(self.root, key, text="# Legacy")
        self.assertEqual((self.root / self.page).read_text(), "# Legacy")

    def git(self, root, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                               "-c", "commit.gpgSign=false", "-c", "core.hooksPath=" + str(root / "nohooks"),
                               *args], cwd=root, capture_output=True, timeout=20, check=True,
                              env=env).stdout

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_unmerged_git_index_blocks_page_publication(self):
        self.git(self.root, "init", "-q", "-b", "main")
        self.git(self.root, "add", ".")
        self.git(self.root, "commit", "-qm", "Initial")
        self.git(self.root, "switch", "-c", "feature")
        (self.root / self.page).write_text("# Feature\n")
        self.git(self.root, "commit", "-qam", "Feature")
        self.git(self.root, "switch", "main")
        (self.root / self.page).write_text("# Main\n")
        self.git(self.root, "commit", "-qam", "Main")
        draft = editor.edit(self.root, self.page)
        with self.assertRaises(subprocess.CalledProcessError):
            self.git(self.root, "merge", "feature")
        summary = jobs.status(self.root)
        self.assertTrue(summary["partial"])
        self.assertEqual(summary["conflicts"], [{"kind": "merge", "jobs": [], "count": 1}])
        with self.assertRaisesRegex(ValueError, "Git conflict"):
            editor.edit(self.root, self.page)
        with self.assertRaisesRegex(ValueError, "Git conflict"):
            editor.save(self.root, draft, text="# Neither")
        self.assertIn("<<<<<<<", (self.root / self.page).read_text())

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_ignored_source_is_incomplete_instead_of_deleted(self):
        self.git(self.root, "init", "-q", "-b", "main")
        job = jobs.create(self.root, self.fields)
        (self.root / ".gitignore").write_text("parser.py\n")
        record = jobs.get(self.root, job["id"])
        self.assertTrue(record["partial"])
        self.assertEqual(record["observed"], [])

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_private_pages_never_count_as_shared_worktree_claims(self):
        self.git(self.root, "init", "-q", "-b", "main")
        self.git(self.root, "add", ".")
        self.git(self.root, "commit", "-qm", "Initial")
        peer = self.root.parent / "Local peer"
        self.git(self.root, "worktree", "add", "-qb", "feature", str(peer))
        page = ".quilt/wiki/internal.md"
        for root in (self.root, peer):
            (root / ".quilt").mkdir()
            (root / ".quilt/project.toml").write_text("version = 1")
            jobs.create(root, self.fields | {"pages": [page]}, share=True)
        claims = peer / ".quilt/local/work/claims"
        published, = claims.glob("*.json")
        self.assertEqual(len(json.loads(published.read_bytes())), 1)
        self.assertNotIn(self.source, published.read_text())
        (claims / "0000000000000000.json").write_text("corrupt")
        before = {p: p.read_bytes() for p in (peer / ".quilt").rglob("*") if p.is_file()}
        report = jobs.status(self.root, private=True)
        self.assertTrue(report["partial"])
        self.assertEqual(report["conflicts"][0]["paths"], [self.source])
        self.assertEqual(before, {p: p.read_bytes() for p in (peer / ".quilt").rglob("*") if p.is_file()})

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_isolated_linked_worktree_merge_and_branch_change(self):
        self.git(self.root, "init", "-q", "-b", "main")
        (self.root / ".gitignore").write_text("docs/hidden.md\n")
        self.git(self.root, "add", ".")
        self.git(self.root, "commit", "-qm", "Initial")
        with self.assertRaises(ValueError):
            editor.edit(self.root, "docs/hidden.md")
        peer = self.root.parent / "Other tree"
        self.git(self.root, "worktree", "add", "-qb", "private-branch", str(peer))
        job = jobs.create(self.root, self.fields, share=True)
        other = jobs.create(peer, self.fields)
        self.assertFalse(jobs.status(self.root)["conflicts"])
        jobs.update(peer, other["id"], 1, {}, share=True)
        for root in (self.root, peer):
            summary = jobs.status(root)
            self.assertFalse(summary["partial"])
            self.assertNotIn("private-branch", json.dumps(summary))
            event, = summary["conflicts"]
            self.assertEqual(event["kind"], "worktree")
            self.assertEqual(event["count"], 2)
            self.assertNotIn(b".quilt", self.git(root, "ls-files", "-o", "--exclude-standard"))
        with self.assertRaises(ValueError):
            jobs.get(peer, job["id"])
        draft = editor.edit(self.root, self.page, work=job["id"])
        (peer / self.source).write_text("v3")
        self.git(peer, "commit", "-qam", "Update")
        self.git(self.root, "merge", "--no-ff", "-m", "Merge", "private-branch")
        with self.assertRaisesRegex(ValueError, "Conflict"):
            editor.save(self.root, draft, text="# After merge")
        self.assertEqual((self.root / self.page).read_text(), "# Start\n")
        self.assertTrue(jobs.status(self.root)["jobs"][0]["headChanged"])
        self.git(self.root, "switch", "-c", "another-branch")
        with self.assertRaisesRegex(ValueError, "Checkout"):
            editor.edit(self.root, self.page, work=job["id"])
        self.assertTrue(jobs.status(self.root)["jobs"][0]["branchChanged"])
        jobs.update(self.root, job["id"], 1, {"progress": "Reviewed both checkouts"},
                    rebind=True, share=False)
        self.assertFalse(jobs.status(peer)["conflicts"])
        fresh = editor.edit(self.root, self.page, work=job["id"], resolve=draft)
        editor.save(self.root, fresh, text="# After merge")
        self.assertFalse(jobs.status(self.root)["conflicts"])
