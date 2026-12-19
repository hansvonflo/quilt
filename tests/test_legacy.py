from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quilt import legacy


class LegacyMigration(unittest.TestCase):
    def setUp(self):
        # Exercise matching with tiny stand-ins, without redistributing the old templates.
        self.body = "Stock introduction.\n\n1. Stock obligation."
        digest = sha256(self.body.encode()).hexdigest()
        self.enterContext(patch.dict(legacy._BLOCKS, {
            "AGENTS.md": (3, digest), "CLAUDE.md": (3, digest),
        }))

    def test_only_stock_block_is_removed(self):
        prefix = "\ufeff# Our project\r\n\r\n<!-- keep -->\r\n"
        suffix = "## Tests\r\nRun local checks."
        body = "# Agent instructions\r\n\r\n" + self.body.replace("\n", "\r\n") + "\r\n"
        result = legacy.clean_instructions("AGENTS.md", prefix + body + suffix)
        self.assertEqual(result, prefix + suffix)
        self.assertEqual(legacy.clean_instructions("AGENTS.md", result), result)
        self.assertEqual(legacy.clean_instructions("README.md", body), body)

    def test_claude_keeps_description_and_drops_active_import(self):
        intro = "# Example\n\n<!-- my note -->\nExample application.\n\n"
        old = intro + "@docs/index.md\n\n" + self.body
        self.assertEqual(legacy.clean_instructions("CLAUDE.md", old),
                         intro + "[Project wiki](docs/index.md)\n")
        changed = old.replace("Stock obligation", "Custom obligation")
        self.assertEqual(legacy.clean_instructions("CLAUDE.md", changed), changed)
        self.assertEqual(legacy.clean_instructions("CLAUDE.md", "@docs/index.md"), "@docs/index.md")

    def test_examples_are_not_active_guidance(self):
        for start, close in (("~~~md", "~~~"), ("<!--", "-->")):
            sample = f"{start}\n{self.body}\n{close}\n"
            self.assertEqual(legacy.clean_instructions("AGENTS.md", sample + self.body), sample)

    def test_only_unchanged_rules_with_original_names_are_selected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / ".claude" / "rules"
            folder.mkdir(parents=True)
            data = "First\nSecond\n"
            (folder / "docs.md").write_bytes(data.replace("\n", "\r\n").encode("utf-8-sig"))
            (folder / "style.md").write_bytes((data + "custom").encode())
            (folder / "memory.md").write_bytes(b"\xff")
            (folder / "my.md").write_bytes(data.encode())
            known = {name: sha256(data.encode()).hexdigest() for name in legacy._RULES}
            with patch.dict(legacy._RULES, known):
                self.assertEqual(legacy.stock_rules(root), [".claude/rules/docs.md"])
                with patch("quilt.legacy.is_link", side_effect=lambda path: path == folder.parent):
                    self.assertEqual(legacy.stock_rules(root), [])
            self.assertEqual(legacy.stock_rules(root), [])
