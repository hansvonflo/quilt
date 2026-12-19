import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from quilt import pilot
from quilt.core import is_local, pages
from quilt.editor import edit, save
from quilt.hooks import recent_activity, run_hook
from quilt.setup import configure, SetupReport


class LocalProjectTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name).resolve() / "Créative project"
        self.root.mkdir()

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
        return path

    def setup_local(self, **kwargs):
        return configure(self.root, ("codex",), local=True, **kwargs)

    def test_preview_install_and_remove(self):
        existing = self.write("docs/index.md", "# Keep me")
        preview = self.setup_local(dry_run=True)
        self.assertEqual(list(self.root.iterdir()), [existing.parent])
        self.assertEqual(preview, self.setup_local())
        self.assertEqual(self.setup_local(), [])
        self.assertTrue(is_local(self.root))
        self.assertEqual([p["path"] for p in pages(self.root)], [pilot.INDEX])
        self.assertEqual(existing.read_bytes(), b"# Keep me")
        self.assertFalse((self.root / ".claude").exists())
        self.assertIn("/.quilt/", (self.root / ".gitignore").read_text())
        self.assertIn("quilt_project", (self.root / "AGENTS.md").read_text())
        hooks = json.loads((self.root / ".codex/hooks.json").read_bytes())["hooks"]
        self.assertEqual(set(hooks), {"SessionStart", "PreToolUse", "PostToolUse", "UserPromptSubmit"})
        self.assertNotIn("matcher", hooks["UserPromptSubmit"][0])
        self.assertIn("quilt_theme", pilot.instructions(self.root))
        preview = self.setup_local(remove=True, dry_run=True)
        self.assertEqual(self.setup_local(remove=True), preview)
        self.assertEqual(self.setup_local(remove=True), [])
        self.assertTrue(is_local(self.root))
        self.assertTrue((self.root / pilot.INDEX).is_file())
        self.assertFalse((self.root / ".codex/config.toml").exists())
        self.assertFalse((self.root / "AGENTS.md").exists())

    def test_custom_install_folder_and_existing_user_settings(self):
        config = self.write(".codex/config.toml", '# example\r\n[mcp_servers.extra]\r\ncommand = "other"')
        guide = self.write("AGENTS.md", "\ufeff# Notes\r\nKeep this")
        foreign = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "custom-check"}]}]}}
        hooks = self.write(".codex/hooks.json", json.dumps(foreign))
        original = config.read_bytes(), guide.read_bytes()
        page = self.write(pilot.INDEX, "# Our own page")
        pyz = self.root.parent / "custom bin" / "quilt.pyz"
        with patch.object(sys, "argv", [str(pyz), "init"]):
            self.setup_local()
            self.assertEqual(self.setup_local(), [])
            servers = tomllib.loads(config.read_bytes().decode())["mcp_servers"]
            self.assertEqual(servers["extra"]["command"], "other")
            # Existing, potentially shared configuration must remain portable.
            self.assertEqual(servers["quilt"], {"command": "quilt", "args": ["mcp", "--root", "."]})
            self.assertNotIn("quilt.pyz", hooks.read_text())
            self.setup_local(remove=True)
        self.assertEqual(original, (config.read_bytes(), guide.read_bytes()))
        self.assertEqual(json.loads(hooks.read_bytes()), foreign)
        self.assertEqual(page.read_text(), "# Our own page")

    def test_preflight_invalid_or_occupied_config(self):
        with patch.object(Path, "home", return_value=self.root):
            with self.assertRaisesRegex(ValueError, "global"):
                self.setup_local()
        self.assertEqual(list(self.root.iterdir()), [])
        for source in ("[malformed", '[mcp_servers.quilt]\ncommand = "custom"'):
            path = self.write(".codex/config.toml", source)
            with self.assertRaisesRegex(ValueError, "config.toml"):
                self.setup_local()
            self.assertFalse((self.root / ".quilt").exists())
            self.assertFalse((self.root / "AGENTS.md").exists())
            self.assertEqual(path.read_text(), source)
        with self.assertRaises(ValueError):
            self.setup_local(migrate=True)
        configure(self.root, ("claude",), local=True)
        self.assertIn("quilt hook claude", (self.root / ".claude/settings.json").read_text())
        self.assertEqual(path.read_text(), source)

    def test_customized_settings_survive_removal(self):
        self.setup_local()
        config = self.root / ".codex/config.toml"
        custom = config.read_bytes() + b"enabled = false\n"
        config.write_bytes(custom)
        report = SetupReport()
        self.setup_local(remove=True, report=report)
        self.assertEqual(config.read_bytes(), custom)
        self.assertTrue(any("config.toml" in note for note in report.notes))

    def test_move_installer_and_project_refreshes_generated_settings_only(self):
        self.write(".gitignore", "/.codex/config.toml\n/.codex/hooks.json\n")
        source = self.write(".codex/config.toml", '# preserve\nmodel = "local"')
        with patch.object(sys, "argv", [str(self.root.parent / "original" / "quilt.pyz")]):
            self.setup_local()
        with source.open("a", encoding="utf-8") as file:
            file.write('[mcp_servers.additional]\ncommand = "another"\n')
        moved = self.root.parent / "Moved"
        self.root.rename(moved)
        self.root = moved
        path = self.root / ".codex/config.toml"
        with patch.object(sys, "argv", [str(self.root.parent / "changed" / "quilt.pyz")]):
            self.setup_local()
            self.assertIn("changed", path.read_text())
            self.assertIn("Moved", path.read_text())
            hooks = (self.root / ".codex/hooks.json").read_text()
            self.assertIn("changed", hooks)
            self.assertNotIn("original", hooks)
        self.setup_local(remove=True)
        self.assertEqual(tomllib.loads(path.read_text()), {
            "model": "local", "mcp_servers": {"additional": {"command": "another"}}})
        self.assertFalse((self.root / ".codex/hooks.json").exists())

    def test_git_ignored_and_vendor_paths_excluded_from_review_and_activity(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.write(".gitignore", "customer/\n")
        self.write("story.md", "visible")
        subprocess.run(["git", "add", "story.md"], cwd=self.root, check=True)
        self.write("another.md", "untracked")
        self.write("customer/brief.md", "private")
        self.write("media/third_party/a.mp3")
        self.setup_local()
        self.assertEqual(set(pilot.snapshot(self.root)["files"]), {"story.md", "another.md"})
        payload = {"tool_name": "apply_patch", "hook_event_name": "PostToolUse",
                   "tool_input": {"command": "*** Update File: customer/brief.md"}}
        self.assertIsNone(run_hook(self.root, "codex", payload))
        self.assertEqual(recent_activity(self.root), [])

    def test_pending_until_exact_snapshot_acknowledged(self):
        self.setup_local()
        self.write("scripts/intro.md", "transcript body")
        for name in (".env", "private-key.pem", ".hidden/clip.mov",
                     "node_modules/other", "data/secrets.json", ".quilt/local/private.txt"):
            self.write(name, "sensitive")
        state = pilot.snapshot(self.root)
        token = pilot.review_token(state)
        self.assertEqual(pilot.changed(self.root, state), [{"path": "scripts/intro.md", "status": "added"}])
        pilot.mark_reviewed(self.root, token)
        self.assertNotIn("transcript body", (self.root / ".quilt/local/review.json").read_text())
        self.assertEqual(pilot.changed(self.root), [])
        self.write("scripts/intro.md", "longer transcript body")
        clip = self.write("footage/clip.mp4")
        with self.assertRaisesRegex(ValueError, "during review"):
            pilot.mark_reviewed(self.root, token)
        self.assertEqual(pilot.changed(self.root), [
            {"path": "footage/clip.mp4", "status": "added"},
            {"path": "scripts/intro.md", "status": "modified"},
        ])
        pilot.mark_reviewed(self.root, pilot.review_token(pilot.snapshot(self.root)))
        clip.unlink()
        self.assertEqual(pilot.changed(self.root), [{"path": "footage/clip.mp4", "status": "deleted"}])
        with patch("quilt.pilot._LIMIT", 1):
            self.assertIn("incomplete", pilot.instructions(self.root))
            self.assertFalse(any(row["status"] == "deleted" for row in pilot.changed(self.root)))

    def test_hook_reminders_name_only_tools_the_client_has(self):
        from quilt import autowiki
        configure(self.root, ("codex", "claude"), local=True)
        self.write("src/app.py", "def run():\n    return 1\n")
        autowiki.enable(self.root)

        def context(agent, event, **extra):
            payload = {"hook_event_name": event, **extra}
            return run_hook(self.root, agent, payload, connected=True)["hookSpecificOutput"]["additionalContext"]

        claude = context("claude", "SessionStart")
        self.assertIn("quilt plan --json", claude)
        self.assertNotIn("quilt_project", claude)
        self.assertIn("quilt_project", context("codex", "SessionStart"))
        save(self.root, edit(self.root, pilot.INDEX), text="# Overview\n<!-- quilt: src/app.py -->\n")
        pilot.mark_reviewed(self.root, pilot.review_token(pilot.snapshot(self.root)))
        self.write("src/more.py", "VALUE = 2\n")
        claude = context("claude", "UserPromptSubmit", prompt="Fix the build")
        self.assertIn("unreviewed", claude)
        self.assertIn("quilt check --json", claude)
        self.assertNotIn("quilt_project", claude)
        self.assertIn("Check quilt_project", context("codex", "UserPromptSubmit", prompt="Fix the build"))

    def test_hook_bootstrap_review_and_quiet_prompts(self):
        self.setup_local()
        self.write("brief.md", "private draft idea")
        start = run_hook(self.root, "codex", {"hook_event_name": "SessionStart"})
        self.assertIn("bootstrap", start["hookSpecificOutput"]["additionalContext"])
        key = edit(self.root, pilot.INDEX)
        save(self.root, key, text="# Overview\n<!-- quilt: brief.md -->\n")
        self.assertEqual(recent_activity(self.root)[0]["paths"], [pilot.INDEX])
        self.assertNotIn("Bootstrap", pilot.instructions(self.root))
        pilot.mark_reviewed(self.root, pilot.review_token(pilot.snapshot(self.root)))
        prompt = {"hook_event_name": "UserPromptSubmit", "prompt": "private request"}
        self.assertIsNone(run_hook(self.root, "codex", prompt))
        self.write("storyboard.md", "private text")
        result = run_hook(self.root, "codex", prompt)
        self.assertIn("unreviewed", result["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("private request", str(result))
        self.assertNotIn("private text", str(result))
        self.assertIsNone(run_hook(self.root, "claude", prompt))
        self.assertIsNone(run_hook(self.root, "codex", {"hook_event_name": "Stop"}))
        patch_data = {"tool_name": "apply_patch", "hook_event_name": "PostToolUse",
                      "tool_input": {"command": "*** Update File: brief.md"}}
        result = run_hook(self.root, "codex", patch_data)
        self.assertIn(pilot.INDEX, result["hookSpecificOutput"]["additionalContext"])
        patch_data["tool_input"]["command"] = "*** Update File: " + pilot.INDEX
        self.assertIsNone(run_hook(self.root, "codex", patch_data))
