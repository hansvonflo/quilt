"""Both storage trees share checkout-scoped policy. All folders here are disposable."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from quilt import settings
from quilt.cli import main
from quilt.core import is_local, pages, read_page
from quilt.editor import edit, save
from quilt.hooks import recent_activity, run_hook
from quilt.pilot import INDEX, snapshot
from quilt.safety import restore_backup
from quilt.setup import configure, SetupReport, _GUIDANCE


class SharedSettingsTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.base = Path(area.name).resolve()
        self.root = self.base / "Büro"
        self.root.mkdir()
        self.enterContext(patch.object(os, "environ", dict(os.environ, QUILT_LIBRARY_DIR=str(self.base / "library"))))

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
        return path

    def git(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        return subprocess.run(["git", *args], cwd=self.root, env=env, timeout=8,
                              capture_output=True, check=True).stdout.decode()

    def cli(self, *args):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            self.assertEqual(main(["init", str(self.root), *args]), 0, output.getvalue())
        return output.getvalue()

    def test_setup_preview_and_switches_never_copy_private_data(self):
        self.git("init", "-q")
        self.write("AGENTS.md", "# Eigene Regeln\nErhalten.\n")
        self.write("docs/index.md", "# Shared\n")
        self.write("apps/android/README.md", "# Android")
        self.write("apps/android/other.md", "# Other")
        self.write("src/release.py")
        self.write("src/hidden/private.py")
        args = ("--agent", "codex", "--language", "de", "--local", "--no-register",
                "--include", "src", "--exclude", "src/hidden/**", "--guide", "apps/android/README.md",
                "--rule", "Private Regel")
        preview = self.cli(*args, "--dry-run")
        self.assertIn("Vorschau", preview)
        self.assertNotIn("Private Regel", preview)
        self.assertFalse((self.root / ".quilt").exists())
        self.assertIn("quilt restore ", self.cli(*args))
        self.assertFalse((self.base / "library").exists())
        self.assertFalse((self.root / ".claude").exists())
        self.assertIn("Schreibe auf Deutsch", (self.root / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertIn("Projektwiki", read_page(self.root, INDEX))
        self.assertEqual(set(snapshot(self.root)["files"]), {"apps/android/README.md", "src/release.py"})
        self.assertIn("Android", read_page(self.root, "apps/android/README.md"))
        with self.assertRaises(ValueError):
            read_page(self.root, "apps/android/other.md")
        with self.assertRaises(ValueError):
            edit(self.root, "apps/android/README.md")
        save(self.root, edit(self.root, INDEX), text="# Intern bleiben\n")
        draft = edit(self.root, INDEX)
        self.cli("--classic")
        self.assertFalse(is_local(self.root))
        self.assertEqual(settings.load(self.root)["agents"], ["codex"])
        self.assertEqual(settings.load(self.root)["language"], "de")
        self.assertEqual(read_page(self.root, "docs/index.md"), "# Shared\n")
        with self.assertRaises(ValueError):
            save(self.root, draft, text="# Stale")
        self.assertTrue((self.root / ".quilt/local/drafts" / draft / "page.md").exists())
        self.assertEqual(self.cli("--dry-run").count("Keine Änderungen."), 1)
        self.cli("--local", "--no-register")
        self.assertEqual(read_page(self.root, INDEX), "# Intern bleiben\n")
        self.assertEqual((self.root / "docs/index.md").read_bytes(), b"# Shared\n")
        self.git("add", ".")
        for path in self.git("ls-files").splitlines():
            self.assertFalse(path.startswith(".quilt/"))
            for private in ("Private Regel", "Intern bleiben", str(self.root)):
                self.assertNotIn(private.encode(), (self.root / path).read_bytes())

    def test_tracked_configuration_is_portable_even_from_custom_archive(self):
        self.git("init", "-q")
        config = self.write(".codex/config.toml", '# preserve\n[mcp_servers.extra]\ncommand = "other"\n')
        hooks = self.write(".codex/hooks.json", '{"custom": 123}')
        self.git("add", ".codex")
        with patch.object(sys, "argv", [str(self.base / "private install" / "quilt.pyz")]):
            for local in (True, False):
                configure(self.root, ("codex",), local=local)
                servers = tomllib.loads(config.read_text(encoding="utf-8"))["mcp_servers"]
                self.assertEqual(servers["quilt"], {"command": "quilt", "args": ["mcp", "--root", "."]})
                self.assertEqual(servers["extra"], {"command": "other"})
                self.assertEqual(json.loads(hooks.read_bytes())["custom"], 123)
                self.assertNotIn("private install", hooks.read_text())
                self.assertNotIn("private install", self.git("diff"))
        self.write(".quilt/local/forced", "committed")
        self.git("add", "-f", ".quilt/local/forced")
        with self.assertRaisesRegex(ValueError, "already tracks"):
            configure(self.root, ("codex",), language="de")
        self.assertEqual(settings.load(self.root)["language"], "en")

    def test_legacy_clients_rule_preservation_and_undo(self):
        self.git("init", "-q")
        guide = self.write("AGENTS.md", "<!-- quilt:start -->\nCustom body\n<!-- quilt:end -->\n")
        claude = self.write("CLAUDE.md", "Our rules\n\n" + _GUIDANCE)
        old = guide.read_bytes(), claude.read_bytes()
        report = SetupReport()
        configure(self.root, ("codex",), language="de", report=report)
        self.assertTrue(any("AGENTS.md" in note for note in report.notes))
        self.assertEqual(guide.read_bytes(), old[0])
        self.assertEqual(claude.read_bytes(), b"Our rules\n")
        self.assertTrue(report.backup)
        restore_backup(self.root, report.backup)
        self.assertEqual((guide.read_bytes(), claude.read_bytes()), old)
        self.assertFalse(settings.configured(self.root))
        self.assertNotIn(".quilt/", self.git("ls-files", "-o", "--exclude-standard"))

    def test_german_hooks_and_excluded_paths_in_both_storages(self):
        self.write("src/tool.py")
        self.write("private/notes.py")
        for local in (True, False):
            configure(self.root, ("codex", "claude"), local=local, language="de",
                      include=["src/**"], rules=["Belege ergänzen"])
            page = INDEX if local else "docs/index.md"
            save(self.root, edit(self.root, page), text="# Hilfe\n<!-- quilt: src/tool.py -->")
            for agent in ("codex", "claude"):
                welcome = run_hook(self.root, agent, {"hook_event_name": "SessionStart"})
                self.assertIn("Belege ergänzen", welcome["hookSpecificOutput"]["additionalContext"])
            cmd = {"hook_event_name": "PostToolUse", "tool_name": "apply_patch",
                   "tool_input": {"command": "*** Update File: src/tool.py"}}
            after = run_hook(self.root, "codex", cmd)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("Prüfe", after)
            self.assertIn(page, after)
            cmd["tool_input"]["command"] = "*** Update File: private/notes.py"
            self.assertIsNone(run_hook(self.root, "codex", cmd))
            self.assertNotIn("notes.py", str(recent_activity(self.root)))
            cmd["tool_input"]["command"] = "*** Update File: " + page
            cmd["hook_event_name"] = "PreToolUse"
            denied = run_hook(self.root, "codex", cmd)["hookSpecificOutput"]
            self.assertIn("schützt", denied["permissionDecisionReason"])
            self.assertEqual(denied["permissionDecision"], "deny")

    def test_client_removal_and_permissions_survive_restarts(self):
        self.cli("--classic", "--language", "de", "--agent", "codex", "--agent", "claude",
                 "--rule", "Prüfen", "--allow", "read")
        self.assertTrue(settings.enabled(self.root, "read"))
        self.assertFalse(settings.enabled(self.root, "edit"))
        self.cli("--agent", "codex", "--clear", "rules", "--clear", "allow")
        self.assertFalse((self.root / ".codex/config.toml").exists())
        self.assertFalse((self.root / "CLAUDE.md").exists())
        self.assertFalse((self.root / ".claude/settings.json").exists())
        self.assertFalse(settings.enabled(self.root, "read"))
        self.assertEqual(settings.load(self.root)["rules"], [])
        self.cli("--allow", "read", "--allow", "review")
        self.assertTrue(settings.enabled(self.root, "review"))
        self.assertEqual(configure(self.root), [])
        configure(self.root, remove=True)
        self.assertTrue(settings.configured(self.root))
        self.assertFalse(settings.enabled(self.root, "read"))
        self.assertTrue((self.root / "docs/index.md").exists())

    def test_no_guides_through_hidden_ignored_malformed_or_nested_paths(self):
        self.git("init", "-q")
        self.write("nested/.git")
        self.write(".gitignore", "skip/\n")
        for name in ("skip/README.md", "nested/README.md", ".hidden/README.md", "secrets.md", "README.md"):
            self.write(name)
        for name in ("skip/README.md", "nested/README.md", ".hidden/README.md", "secrets.md", "*.md",
                     "../README.md", "missing.md", "README.md:stream.md", "other.txt", "a/../README.md"):
            with self.subTest(path=name), self.assertRaises(ValueError):
                configure(self.root, guide=[name])
        self.assertFalse((self.root / "AGENTS.md").exists())
        configure(self.root, guide=["README.md"])
        self.assertIn("README.md", [p["path"] for p in pages(self.root)])
        self.write(".gitignore", "README.md\n")
        self.assertNotIn("README.md", [p["path"] for p in pages(self.root)])
        self.assertEqual(settings.guide_paths(self.root), [])

    def test_existing_ignore_exceptions_do_not_expose_private_state(self):
        self.git("init", "-q")
        rule = self.write(".quilt/.gitignore", "*\n!local/\n")
        for dry_run in (True, False):
            with self.assertRaisesRegex(ValueError, ".gitignore"):
                configure(self.root, dry_run=dry_run)
        self.assertEqual(rule.read_bytes(), b"*\n!local/\n")
        self.assertFalse((self.root / ".quilt/local").exists())

    def test_upgrading_classic_and_new_checkout_keep_the_known_client_and_language(self):
        self.write("docs/index.md", "# Original")
        previous = self.write("AGENTS.md", _GUIDANCE)
        custom = {"type": "command", "command": "quilt hook codex", "timeout": 12}
        hooks = self.write(".codex/hooks.json", json.dumps({"hooks": {"SessionStart": [{"hooks": [custom]}]}}))
        self.cli("--language", "de")
        self.assertFalse((self.root / ".claude").exists())
        self.assertEqual(json.loads(hooks.read_bytes())["hooks"]["SessionStart"], [{"hooks": [custom]}])
        cloned = self.base / "clone"
        (cloned / "docs").mkdir(parents=True)
        (cloned / "docs/index.md").write_bytes(b"# Original")
        (cloned / "AGENTS.md").write_bytes(previous.read_bytes())
        self.assertFalse(settings.enabled(cloned, "read"))
        configure(cloned)
        self.assertEqual(settings.load(cloned)["agents"], ["codex"])
        self.assertEqual(settings.load(cloned)["language"], "de")
        self.assertTrue(settings.enabled(cloned, "read"))

    def test_detach_legacy_local_keeps_articles_and_disables_mcp(self):
        self.write(".quilt/project.toml", "version = 1\n")
        self.write(INDEX, "# Legacy")
        self.assertTrue(settings.enabled(self.root, "read"))
        configure(self.root, remove=True)
        self.assertFalse(settings.enabled(self.root, "read"))
        self.assertEqual(read_page(self.root, INDEX), "# Legacy")
