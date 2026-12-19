import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quilt.core import pages
from quilt.setup import SetupReport, configure


class ProjectSetup(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "Sample project"
        self.root.mkdir()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
        return path

    def test_preview_install_and_remove_are_idempotent(self):
        changes = configure(self.root, dry_run=True)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(configure(self.root), changes)
        self.assertEqual(configure(self.root), [])
        for agent, name in (("codex", ".codex/hooks.json"), ("claude", ".claude/settings.json")):
            hooks = json.loads((self.root / name).read_bytes())["hooks"]
            events = {"SessionStart", "PreToolUse", "PostToolUse"}
            self.assertEqual(set(hooks), events | ({"UserPromptSubmit"} if agent == "codex" else set()))
            for event, groups in hooks.items():
                self.assertEqual(len(groups), 1)
                self.assertEqual(groups[0]["hooks"][0]["command"], f"quilt hook {agent}")
                if event in ("PreToolUse", "PostToolUse"):
                    self.assertNotIn("Bash", groups[0]["matcher"])
                    self.assertIn("apply_patch" if agent == "codex" else "Edit", groups[0]["matcher"])
        wiki = self.root / "docs/index.md"
        self.assertEqual(pages(self.root)[0]["covers"], [])
        preview = configure(self.root, remove=True, dry_run=True)
        self.assertEqual(configure(self.root, remove=True), preview)
        self.assertEqual(configure(self.root, remove=True), [])
        self.assertTrue(wiki.is_file())
        self.assertIn(".quilt/local/", (self.root / ".gitignore").read_text())

    def test_existing_wiki_and_instructions_survive(self):
        before = "\ufeff# Mein Projekt\r\n\r\nGrüße"
        instructions = self.write("AGENTS.md", before)
        docs = self.write("docs/area/start.md", "# Start")
        gitignore = self.write(".gitignore", ".quilt/local/\r\ncustom/")
        configure(self.root, ("codex",))
        self.assertFalse((self.root / "CLAUDE.md").exists())
        self.assertFalse((self.root / ".claude").exists())
        self.assertFalse((self.root / "docs/index.md").exists())
        self.assertEqual(docs.read_bytes(), b"# Start")
        self.assertEqual(gitignore.read_bytes(), b".quilt/local/\r\ncustom/\r\n/.quilt.local.toml\r\n")
        self.assertIn(b"\r\n<!-- quilt:start -->", instructions.read_bytes())
        configure(self.root, remove=True)
        self.assertEqual(instructions.read_bytes(), before.encode())

    def test_custom_guidance_is_not_erased(self):
        configure(self.root)
        path = self.root / "CLAUDE.md"
        customized = path.read_bytes().replace(b"## Project wiki", b"## Our custom guide")
        path.write_bytes(customized)
        self.assertEqual(configure(self.root), [])
        configure(self.root, remove=True)
        self.assertEqual(path.read_bytes(), customized)

    def test_claude_import_uses_the_shared_guidance_once(self):
        path = self.write("CLAUDE.md", "@AGENTS.md\n")
        configure(self.root, ("claude", "codex"), migrate=True)
        self.assertEqual(path.read_bytes(), b"@AGENTS.md\n")
        self.assertIn(b"Write in English", (self.root / "AGENTS.md").read_bytes())
        self.assertEqual(configure(self.root), [])
        self.assertIn(b"quilt hook claude", (self.root / ".claude/settings.json").read_bytes())

    def test_existing_monorepo_needs_no_placeholder(self):
        self.write("apps/core/docs/install.md", "# Installation")
        configure(self.root)
        self.assertFalse((self.root / "docs/index.md").exists())

    def test_foreign_settings_and_sibling_hooks_survive(self):
        foreign = {"type": "command", "command": "custom-check"}
        old = {"language": "German", "hooks": {"Stop": [{"hooks": [foreign]}]}}
        settings = self.write(".claude/settings.json", json.dumps(old))
        configure(self.root)
        data = json.loads(settings.read_bytes())
        data["hooks"]["PostToolUse"][0]["hooks"].append(foreign)
        settings.write_text(json.dumps(data))
        self.assertEqual(configure(self.root), [])
        configure(self.root, ("claude",), remove=True)
        remaining = json.loads(settings.read_bytes())
        self.assertEqual(remaining["hooks"].pop("PostToolUse")[0]["hooks"], [foreign])
        self.assertEqual(remaining, old)
        self.assertIn(b"quilt hook codex", (self.root / ".codex/hooks.json").read_bytes())

    def test_scanning_hooks_get_longer_timeouts_and_old_defaults_upgrade(self):
        configure(self.root, ("codex", "claude"), local=True, connect="codex")
        configure(self.root, ("codex", "claude"), local=True, connect="claude")
        expected = {"SessionStart": 15, "UserPromptSubmit": 15, "Stop": 15, "PreToolUse": 5, "PostToolUse": 5}
        files = {name: self.root / name for name in (".claude/settings.json", ".codex/hooks.json")}

        def timeouts(path):
            return {event: [h["timeout"] for g in groups for h in g["hooks"]]
                    for event, groups in json.loads(path.read_bytes())["hooks"].items()}

        for path in files.values():
            self.assertEqual(timeouts(path), {event: [value] for event, value in expected.items()})
            # Earlier releases wrote 5 s everywhere. A customized timeout stays.
            data = json.loads(path.read_bytes())
            for groups in data["hooks"].values():
                groups[0]["hooks"][0]["timeout"] = 5
            data["hooks"]["Stop"][0]["hooks"][0]["timeout"] = 60
            path.write_text(json.dumps(data))
        self.assertEqual(sorted(configure(self.root)), sorted(files))
        self.assertEqual(configure(self.root), [])
        for path in files.values():
            self.assertEqual(timeouts(path), {event: [value] for event, value in (expected | {"Stop": 60}).items()})
            data = json.loads(path.read_bytes())
            data["hooks"]["Stop"][0]["hooks"][0]["timeout"] = 15
            path.write_text(json.dumps(data))
        configure(self.root, remove=True)
        for path in files.values():
            self.assertFalse(path.exists())

    def test_conflict_detected_before_any_changes(self):
        legacy = {"hooks": {"Stop": [{"hooks": [
            {"type": "command", "command": 'python ".agent/hooks/gate.py" stop --agent claude'}
        ]}]}}
        for contents in ("{oops", '{"hooks":{},"hooks":{}}', '{"hooks":2}', json.dumps(legacy)):
            with self.subTest(settings=contents):
                settings = self.write(".claude/settings.json", contents)
                with self.assertRaisesRegex(ValueError, "settings.json"):
                    configure(self.root)
                self.assertFalse((self.root / "AGENTS.md").exists())
                self.assertEqual(settings.read_bytes(), contents.encode())

    def test_explicit_migration_keeps_all_unrelated_hooks(self):
        other = {"type": "command", "command": "custom-check"}
        for agent, name, prefix in (
                ("codex", ".codex/hooks.json", "$(git rev-parse --show-toplevel)"),
                ("claude", ".claude/settings.json", "$CLAUDE_PROJECT_DIR")):
            stop = {"type": "command", "command": f'python "{prefix}/.agent/hooks/gate.py" stop --agent {agent}'}
            file = self.write(name, json.dumps({"hooks": {"Stop": [{"hooks": [other, stop]}]}}))
            configure(self.root, (agent,), migrate=True, dry_run=True)
            self.assertIn("gate.py", file.read_text())
            configure(self.root, (agent,), migrate=True)
            self.assertEqual(json.loads(file.read_bytes())["hooks"]["Stop"], [{"hooks": [other]}])
            self.assertEqual(configure(self.root, (agent,), migrate=True), [])
            stop["command"] += " && do-something-else"
            original = json.dumps({"hooks": {"Stop": [{"hooks": [stop]}]}})
            self.write(name, original)
            with self.assertRaises(ValueError):
                configure(self.root, (agent,), migrate=True)
            self.assertEqual(file.read_text(), original)

    def test_split_hooks_require_migration_and_leave_no_old_gates(self):
        def hook(script):
            return {"type": "command", "command": f'python "$CLAUDE_PROJECT_DIR/.agent/hooks/{script}.py"'}

        old = {
            "SessionStart": [{"hooks": [hook("docs-session-start")]}],
            "PreToolUse": [{"matcher": "Edit|Write", "hooks": [hook("edit-guard")]}],
            "PostToolUse": [{"matcher": "Write|Bash", "hooks": [hook("docs-track")]},
                            {"matcher": "Read|Write|Bash", "hooks": [hook("debt-track")]}],
            "Stop": [{"hooks": [hook("docs-stop-gate"), dict(hook("debt-stop-gate"), timeout=300)]}],
            "SessionEnd": [{"hooks": [hook("docs-session-end")]}],
        }
        source = json.dumps({"language": "English", "hooks": old})
        path = self.write(".claude/settings.json", source)
        with self.assertRaisesRegex(ValueError, "--migrate"):
            configure(self.root)
        self.assertFalse((self.root / ".codex/hooks.json").exists())
        for preview in (True, False):
            report = SetupReport()
            configure(self.root, migrate=True, dry_run=preview, report=report)
            self.assertTrue(any("edit-guard" in note and "protections" in note for note in report.notes))
            if preview:
                self.assertEqual(path.read_text(), source)
        config = json.loads(path.read_text())
        self.assertEqual(config["language"], "English")
        self.assertEqual(set(config["hooks"]), {"SessionStart", "PreToolUse", "PostToolUse"})
        for groups in config["hooks"].values():
            commands = [h["command"] for group in groups for h in group["hooks"]]
            self.assertEqual(commands, ["quilt hook claude"])
        self.assertEqual(configure(self.root, migrate=True), [])

    def test_split_hooks_do_not_swallow_custom_commands(self):
        other = {"type": "command", "command": 'python ".agent/hooks/project-guard.py"'}
        command = 'python3 "$CLAUDE_PROJECT_DIR/.agent/hooks/docs-stop-gate.py"'
        gate = {"type": "command", "command": command}
        for event, handler in (
                ("Stop", dict(gate, command=command + " && custom")),
                ("Stop", dict(gate, command="custom | " + command)),
                ("Stop", dict(gate, command=command + " --project")),
                ("Stop", dict(gate, commandWindows="custom")),
                ("Stop", dict(gate, command=command.replace("/", "\\"))),
                ("SessionEnd", gate),
        ):
            with self.subTest(event=event, handler=handler):
                source = json.dumps({"hooks": {event: [{"hooks": [other, handler]}]}})
                path = self.write(".claude/settings.json", source)
                with self.assertRaisesRegex(ValueError, "Unrecognized Agent Gates"):
                    configure(self.root, migrate=True)
                self.assertEqual(path.read_text(), source)
                self.assertFalse((self.root / "AGENTS.md").exists())
        path = self.write(".claude/settings.json", json.dumps({
            "hooks": {"Stop": [{"hooks": [gate, other]}]}
        }))
        configure(self.root, migrate=True)
        self.assertEqual(json.loads(path.read_text())["hooks"]["Stop"], [{"hooks": [other]}])

    def test_guard_against_external_target(self):
        outside = self.root.parent / "other-project"
        outside.mkdir()
        link = self.root / ".claude"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            # Windows may disallow creating links. Simulate a junction in that case.
            with patch("quilt.setup.is_link", side_effect=lambda path: path == link):
                with self.assertRaisesRegex(ValueError, "through a link"):
                    configure(self.root)
        else:
            with self.assertRaisesRegex(ValueError, "through a link"):
                configure(self.root)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse((self.root / "AGENTS.md").exists())
