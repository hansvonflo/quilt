from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quilt.guard import guard_patch


class GuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "project"
        (self.root / "docs").mkdir(parents=True)
        self.draft = ".quilt/local/drafts/0123456789abcdef/page.md"

    def check_patch(self, body, **kwargs):
        return guard_patch(self.root, {
            "hook_event_name": "PreToolUse", "tool_name": "apply_patch",
            "tool_input": {"command": "*** Begin Patch\n" + body + "\n*** End Patch"},
            **kwargs,
        })

    def test_denial_is_actionable_without_echoing_any_data(self):
        reason = self.check_patch("*** Update File: docs/private-secret.md\n@@\n-old\n+password")
        for hint in ("quilt edit docs/page.md", "apply_patch", ".quilt/local/drafts/<id>/page.md",
                     "quilt save <id>"):
            self.assertIn(hint, reason)
        self.assertNotIn("private-secret", reason)
        self.assertNotIn("password", reason)
        self.assertFalse((self.root / ".quilt").exists())

    def test_all_operations_and_paths_in_mixed_patch(self):
        for header in (
            "*** Add File: docs/new.md",
            "*** Delete File: packages/app/DoCs/sub/Page.MD",
            "  *** Update File:   apps/web/docs/some page.md  \r",
            "*** Update File: word.txt\n*** Move to: docs/new.md",
            "*** Update File: docs/guide.txt\n*** Move to: guide.md",
            "*** Update File: docs/old.md\n*** Move to: ../removed.txt",
            "*** Update File: src/./../docs/guide.md",
            r"*** Update File: src\..\docs\intro.md",
            f"*** Update File: {self.root}/docs/guide.md",
            "*** Update File: docs/guide.md. ",
            "*** Update File: docs/guide.md:stream",
        ):
            with self.subTest(header=header):
                self.assertTrue(self.check_patch("*** Add File: src/a.py\n+pass\n" + header))

    def test_resolves_working_directory(self):
        self.assertTrue(self.check_patch("*** Update File: Page.md", cwd=str(self.root / "docs")))
        self.assertTrue(self.check_patch(r"*** Update File: ..\docs\guide.md", cwd=r"services\app"))
        self.assertTrue(self.check_patch(f"*** Update File: {self.root}/docs/a.md", cwd=".."))

    def test_does_not_interpret_diff_text_as_headers(self):
        self.assertIsNone(self.check_patch(
            "*** Update File: sample.txt\n@@\n *** Update File: docs/a.md\n"
            "-*** Delete File: docs/a.md\n+*** Add File: docs/b.md\n"
            "*** Add File: docs/diagram.svg\n+*** Move to: docs/file.md"))

    def test_indented_patch_with_mixed_code_and_docs(self):
        body = ("  *** Begin Patch\r\n  *** Update File: src/app.py\r\n  @@\r\n"
                "  -before\r\n  +after\r\n  *** Add File: docs/guide.md\r\n  *** End Patch")
        self.assertTrue(self.check_patch("", tool_input={"command": body}))

    def test_ordinary_code_and_other_projects_are_unaffected(self):
        for name in ("README.md", "docs/api.ts", "src/mydocs/api.md", "docs/site.mdx",
                     "../other/docs/a.md", "../other/.quilt/local/backups/file",
                     str(self.root.parent / "other" / "docs" / "page.md")):
            with self.subTest(name=name):
                self.assertIsNone(self.check_patch("*** Update File: " + name))

    def test_other_tools_and_events_do_not_trigger(self):
        body = "*** Update File: docs/a.md"
        self.assertIsNone(self.check_patch(body, tool_name="Bash"))
        self.assertIsNone(self.check_patch(body, hook_event_name="PostToolUse"))
        self.assertIsNone(self.check_patch(body, tool_input={"command": None}))

    def test_only_update_an_existing_draft_page(self):
        page = self.root / self.draft
        self.assertTrue(self.check_patch("*** Update File: " + self.draft))
        page.parent.mkdir(parents=True)
        page.touch()
        self.assertIsNone(self.check_patch("*** Update File: " + self.draft))
        self.assertIsNone(self.check_patch("*** Update File: page.md", cwd=str(page.parent)))
        for header in (f"*** Add File: {self.draft}", f"*** Delete File: {self.draft}",
                       f"*** Update File: {self.draft}\n*** Move to: elsewhere.md",
                       f"*** Update File: elsewhere.md\n*** Move to: {self.draft}"):
            with self.subTest(header=header):
                self.assertTrue(self.check_patch(header))

    def test_local_state_is_protected(self):
        for name in ("drafts/0123456789abcdef/meta.json", "drafts/0123456789abcdef/base",
                     "drafts/unknown/page.md", "backups/snapshot/file", "activity/event.json",
                     "lock", "drafts/0123456789abcdef/../../lock"):
            with self.subTest(name=name):
                self.assertTrue(self.check_patch("*** Update File: .quilt/local/" + name))

    def test_links_into_and_out_of_wiki(self):
        # Windows does not always grant permission to create symbolic links.
        redirects = {
            self.root / "alias/guide.md": self.root / "docs/guide.md",
            self.root / "docs/page.md": self.root.parent / "external.txt",
            self.root / self.draft: self.root / "README.md",
        }
        with patch.object(Path, "resolve", lambda path: redirects.get(path, path)):
            for name in ("alias/guide.md", "docs/page.md", self.draft):
                self.assertTrue(self.check_patch("*** Update File: " + name))

    def test_hardlinked_drafts_are_never_writable(self):
        with patch("quilt.guard._safe") as safe:
            safe.return_value.is_file.return_value = True
            safe.return_value.stat.return_value.st_nlink = 2
            self.assertTrue(self.check_patch("*** Update File: " + self.draft))
