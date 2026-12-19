"""The single clipboard prompt bootstraps only the intended local project."""
from contextlib import chdir, redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler

from quilt import autowiki, bootstrap, desktop, library, pilot, settings, skills
from quilt.cli import main
from quilt.hooks import run_hook
from quilt.setup import configure
from quilt.web import make_server


class AgentSetupTests(unittest.TestCase):
    def setUp(self):
        area = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(area).resolve()
        self.root = self.base / "Product studio"
        self.root.mkdir()
        self.enterContext(patch.object(os, "environ", dict(os.environ, QUILT_LIBRARY_DIR=str(self.base / "Library"))))
        self.enterContext(chdir(self.root))

    def setup_agent(self, *args, expected=0):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            self.assertEqual(main(["setup", *args]), expected, output.getvalue())
        return output.getvalue()

    def test_prompt_is_short_and_read_only_until_client_is_selected(self):
        server, url = make_server({}, desktop=True)
        with server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                client = build_opener(ProxyHandler({}))
                with client.open(url + "api/setup-prompt", timeout=4) as response:
                    self.assertEqual(json.load(response)["prompt"], "Run `quilt setup` and follow the steps.")
                with client.open(url, timeout=4) as response:
                    self.assertIn(b"Copy setup prompt", response.read())
            finally:
                server.shutdown()
                worker.join(timeout=3)
        recipe = self.setup_agent()
        self.assertIn("quilt setup --agent CLIENT --dry-run", recipe)
        preview = self.setup_agent("--agent", "codex", "--dry-run")
        self.assertIn(".codex/config.toml", preview)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(library.projects(), [])

    def test_portable_prompt_selects_this_archive_and_escapes_its_path(self):
        archive = self.base / "A user's tools" / "bin" / "quilt.pyz"
        with patch.object(sys, "argv", [str(archive)]):
            with patch("shutil.which", return_value=None):
                result = bootstrap.prompt()
                self.assertIn("follow the steps", result)
                self.assertIn("quilt.cmd" if os.name == "nt" else "quilt", result)
                if os.name == "nt":
                    self.assertIn("A user''s tools", result)
            name = "quilt.cmd" if os.name == "nt" else "quilt"
            with patch("shutil.which", return_value=str(archive.with_name(name))):
                self.assertIn("`quilt setup`", bootstrap.prompt())

    def test_connected_project_hooks_update_and_retrieve_without_a_reader(self):
        article = self.root / ".quilt/wiki/search-shortcut.md"
        self.assertIn("quilt plan --json", self.setup_agent("--agent", "codex"))
        generated = json.loads((self.root / ".codex/hooks.json").read_bytes())["hooks"]
        self.assertEqual(set(generated), {"PreToolUse", "PostToolUse", "SessionStart", "Stop", "UserPromptSubmit"})
        for hooks in generated.values():
            self.assertTrue(hooks[0]["hooks"][0]["command"].endswith("hook codex --connected"))
        self.assertIn("quilt guide", (self.root / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual(len(list((self.root / ".quilt/local/skills").glob("*/SKILL.md"))), len(skills.ROLES))
        task = {"hook_event_name": "UserPromptSubmit", "prompt": "Show the shortcut next to Search. task-marker"}
        start = run_hook(self.root, "codex", {"hook_event_name": "SessionStart"}, connected=True)
        self.assertIn("quilt guide", start["hookSpecificOutput"]["additionalContext"])
        (self.root / "search.js").write_text("// Search shortcut: Press Ctrl+K to open Search.\n")
        stop = {"hook_event_name": "Stop"}
        self.assertIsNone(run_hook(self.root, "codex", stop))
        self.assertIsNone(run_hook(self.root, "codex", stop | {"stop_hook_active": True}, connected=True))
        self.assertFalse(article.exists())
        self.assertIsNone(run_hook(self.root, "codex", stop, connected=True))
        self.assertTrue(article.exists())
        reply = run_hook(self.root, "codex", task, connected=True)["hookSpecificOutput"]["additionalContext"]
        self.assertIn(".quilt/wiki/search-shortcut.md", reply)
        self.assertIn("Ctrl+K", reply)
        self.assertNotIn("task-marker", reply)
        for path in (self.root / ".quilt").rglob("*"):
            if path.is_file():
                self.assertNotIn(b"task-marker", path.read_bytes())
        self.assertNotIn("Ctrl+K", str(run_hook(self.root, "codex", task)))
        self.assertIsNone(run_hook(self.root, "codex", task | {"cwd": str(self.base)}, connected=True))
        autowiki.disable(self.root)
        self.assertNotIn("Ctrl+K", str(run_hook(self.root, "codex", task, connected=True)))

    def test_repeat_setup_preserves_settings_and_ordinary_clients(self):
        configure(self.root, ("claude",), local=True, language="de", exclude=["private"])
        prior = (self.root / ".claude/settings.json").read_bytes()
        self.setup_agent("--agent", "codex")
        self.assertEqual((self.root / ".claude/settings.json").read_bytes(), prior)
        self.assertEqual(settings.load(self.root)["exclude"], ["private"])
        self.assertEqual(settings.load(self.root)["language"], "de")
        self.setup_agent("--agent", "claude")
        self.setup_agent("--agent", "codex")
        self.assertEqual(configure(self.root), [])
        for name in (".claude/settings.json", ".codex/hooks.json"):
            hooks = json.loads((self.root / name).read_bytes())["hooks"]
            self.assertTrue(all(len(group) == 1 for group in hooks.values()))
            self.assertEqual(len(hooks["Stop"]), 1)
            self.assertTrue(hooks["UserPromptSubmit"][0]["hooks"][0]["command"].endswith("--connected"))
        configure(self.root, remove=True)
        self.assertFalse((self.root / ".claude/settings.json").exists())
        self.assertFalse((self.root / ".codex/hooks.json").exists())
        self.assertTrue((self.root / ".quilt/wiki/index.md").is_file())

    def test_cli_client_leaves_other_clients_and_parent_alone(self):
        (self.base / ".git").mkdir()
        self.setup_agent("--agent", "cli", "--dry-run")
        self.assertFalse((self.root / ".quilt").exists())
        result = self.setup_agent("--agent", "cli")
        self.assertIn("quilt session", result)
        self.assertFalse((self.base / ".quilt").exists())
        self.assertFalse((self.root / ".codex").exists())
        self.assertFalse((self.root / ".claude").exists())
        self.assertTrue(autowiki.status(self.root)["enabled"])
        self.assertEqual(len(library.projects()), 1)

    def test_claude_setup_omits_the_codex_path_note(self):
        (self.root / ".codex").mkdir()
        (self.root / ".codex/config.toml").write_text("# Keep this comment\n", encoding="utf-8")
        self.assertIn("Shared Codex configuration", self.setup_agent("--agent", "codex"))
        output = self.setup_agent("--agent", "claude")
        self.assertNotIn("Codex", output.split("Watching locally")[0])
        self.assertTrue((self.root / ".codex/config.toml").read_text(encoding="utf-8").startswith("# Keep this"))

    def test_subfolder_setup_points_to_the_project_root(self):
        source = self.root / "src"
        source.mkdir()
        (source / "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
        self.setup_agent("--agent", "codex")
        before = pilot.snapshot(self.root)["files"]
        self.assertIn("src/app.py", before)
        with chdir(source):
            for args in (["setup", "--agent", "codex"], ["setup", "--agent", "claude", "--dry-run"],
                         ["setup", "--docs-only"], ["init", "--agent", "claude"], ["remove"]):
                output = StringIO()
                with redirect_stdout(output), redirect_stderr(output):
                    self.assertEqual(main(args), 1, args)
                self.assertIn(str(self.root), output.getvalue())
            self.assertEqual(list(source.iterdir()), [source / "app.py"])
            self.assertEqual(pilot.snapshot(self.root)["files"], before)
            self.assertEqual(len(library.projects()), 1)
            with redirect_stdout(StringIO()):
                self.assertEqual(main(["init", str(source), "--agent", "codex", "--no-register"]), 0)
        self.assertTrue(settings.configured(source))

    def test_setup_preserves_classic_and_respects_disabled_editing(self):
        configure(self.root, ("codex",), local=False)
        self.assertIn("Classic", self.setup_agent("--agent", "codex", expected=1))
        configure(self.root, ("codex",), local=True, allow=["read"])
        self.assertIn("permissions", self.setup_agent("--agent", "codex", expected=1))
        self.assertFalse((self.root / ".quilt/local/skills").exists())
        self.assertFalse(autowiki.status(self.root)["enabled"])

    def test_docs_only_excludes_all_sources_and_installs_no_agent(self):
        source = self.root / "sample.js"
        source.write_text("function sample() {}", encoding="utf-8")
        self.setup_agent("--docs-only", "--dry-run")
        self.assertEqual(list(self.root.iterdir()), [source])
        self.assertEqual(library.projects(), [])
        with patch("quilt.autowiki._scan", side_effect=AssertionError("unexpected source scan")):
            output = self.setup_agent("--docs-only")
            self.assertIn("quilt import PATH", output)
            self.assertEqual(pilot.snapshot(self.root)["files"], {})
            self.assertFalse(autowiki.status(self.root)["enabled"])
            self.assertEqual(len(library.projects()), 1)
            self.assertEqual(bootstrap.documents(self.root), [])
            self.assertIn("excluded", self.setup_agent("--agent", "codex", expected=1))
        for path in (".codex", ".claude", "AGENTS.md", ".quilt/local/skills", ".quilt/local/autowiki.json"):
            self.assertFalse((self.root / path).exists(), path)
        self.assertIn("Import pages", (self.root / pilot.INDEX).read_text(encoding="utf-8"))
        with patch("quilt.desktop._choose", return_value={"cancelled": True}) as choose:
            self.assertEqual(desktop.action("documents", {}), {"cancelled": True})
            choose.assert_called_once_with(documents=True)
            with self.assertRaises(ValueError):
                desktop.action("documents", {"path": "outside"})

    def test_docs_only_does_not_replace_an_existing_project(self):
        self.setup_agent("--agent", "codex")
        before = settings.load(self.root)
        self.assertIn("already", self.setup_agent("--docs-only", expected=1))
        self.assertTrue(autowiki.status(self.root)["enabled"])
        self.assertEqual(settings.load(self.root), before)

    def test_custom_skill_prevents_partial_client_setup(self):
        role = next(iter(skills.ROLES))
        path = self.root / ".quilt" / "local" / "skills" / ("quilt-" + role) / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text("Personal skill", encoding="utf-8")
        self.assertIn("skill", self.setup_agent("--agent", "codex", expected=1))
        self.assertFalse((self.root / ".codex").exists())
        self.assertEqual(path.read_text(encoding="utf-8"), "Personal skill")
