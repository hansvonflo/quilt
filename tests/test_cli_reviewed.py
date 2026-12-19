"""Without MCP, `quilt check` acknowledges reviewed source changes like quilt_check."""
from contextlib import chdir, redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quilt import autowiki, pilot
from quilt.cli import main
from quilt.hooks import run_hook
from quilt.setup import configure


class CheckReviewedTests(unittest.TestCase):
    def setUp(self):
        area = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = area / "Claude projekt"
        self.root.mkdir()
        self.enterContext(patch.object(os, "environ", dict(os.environ, QUILT_LIBRARY_DIR=str(area / "Library"))))
        self.enterContext(chdir(self.root))
        (self.root / "brief.md").write_text("The brief", encoding="utf-8")
        configure(self.root, ("claude",), local=True)

    def cli(self, *args, expected=0):
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            self.assertEqual(main(list(args)), expected, errors.getvalue())
        return output.getvalue() + errors.getvalue()

    def pending(self):
        return len(pilot.changed(self.root))

    def test_check_exposes_token_and_acknowledges_only_the_reviewed_snapshot(self):
        (self.root / ".quilt/wiki/index.md").write_text("# Film\n<!-- quilt: brief.md -->\n", encoding="utf-8")
        autowiki.enable(self.root)
        prompt = {"hook_event_name": "UserPromptSubmit", "cwd": str(self.root)}
        self.assertIn("unreviewed", str(run_hook(self.root, "claude", prompt, connected=True)))
        first = json.loads(self.cli("check", "--json"))
        self.assertEqual(first["changeCount"], 1)
        self.assertEqual(first["reviewToken"], pilot.review_token(pilot.snapshot(self.root)))
        self.assertIn(f"quilt check --reviewed {first['reviewToken']}", self.cli("check"))
        (self.root / "brief.md").write_text("A revised brief", encoding="utf-8")
        self.assertIn("changed during review", self.cli("check", "--reviewed", first["reviewToken"], expected=1))
        self.assertEqual(self.pending(), 1)
        latest = json.loads(self.cli("check", "--json"))
        result = json.loads(self.cli("check", "--json", "--reviewed", latest["reviewToken"]))
        self.assertTrue(result["reviewed"])
        self.assertEqual(result["changeCount"], 0)
        self.assertEqual(self.pending(), 0)
        self.assertNotIn("--reviewed", self.cli("check"))
        self.assertNotIn("unreviewed", str(run_hook(self.root, "claude", prompt, connected=True)))

    def test_review_permission_is_required(self):
        configure(self.root, ("claude",), local=True, allow=["read", "edit"])
        token = json.loads(self.cli("check", "--json"))["reviewToken"]
        self.assertIn("Review unavailable", self.cli("check", "--reviewed", token, expected=1))
        self.assertEqual(self.pending(), 1)
        self.assertNotIn("--reviewed", self.cli("check"))


if __name__ == "__main__":
    unittest.main()
