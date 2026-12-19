import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from quilt.hooks import recent_activity, run_hook


class HookTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name).resolve()
        for area in ("auth", "orders"):
            (self.root / "src" / area).mkdir(parents=True)
            (self.root / "src" / area / "main.py").write_text("value = 1")
            (self.root / "docs").mkdir(exist_ok=True)
            (self.root / "docs" / f"{area}.md").write_text(
                f"# {area}\n\n<!-- quilt: src/{area}/** -->\n\nPrivate page text.\n"
            )

    def codex(self, body, event="PostToolUse", **overrides):
        data = {"hook_event_name": event, "tool_name": "apply_patch",
                "tool_input": {"command": "*** Begin Patch\n" + body + "\n*** End Patch"},
                "tool_response": "Success", **overrides}
        return run_hook(self.root, "codex", data)

    def claude(self, file, tool="Edit", **overrides):
        field = "notebook_path" if tool == "NotebookEdit" else "file_path"
        data = {"hook_event_name": "PostToolUse", "tool_name": tool,
                "tool_input": {field: file}, **overrides}
        return run_hook(self.root, "claude", data)

    def context(self, result, event="PostToolUse"):
        self.assertEqual(set(result), {"hookSpecificOutput"})
        output = result["hookSpecificOutput"]
        self.assertEqual(set(output), {"hookEventName", "additionalContext"})
        self.assertEqual(output["hookEventName"], event)
        self.assertNotIn("Private page text", output["additionalContext"])
        return output["additionalContext"]

    def test_start_and_compaction_are_read_only(self):
        for agent in ("claude", "codex"):
            for source in ("startup", "resume", "compact"):
                result = run_hook(self.root, agent, {"hook_event_name": "SessionStart", "source": source})
                self.assertIn("docs/auth.md", self.context(result, "SessionStart"))
        self.assertFalse((self.root / ".quilt").exists())

    def test_codex_pre_post_and_move(self):
        move = "*** Update File: src/auth/main.py\n*** Move to: src/orders/new file.py"
        before = self.codex(move, "PreToolUse")
        self.assertIn("docs/auth.md", self.context(before, "PreToolUse"))
        self.assertEqual(recent_activity(self.root), [])
        result = self.codex(move + "\n*** Update File: docs/auth.md")
        text = self.context(result)
        self.assertIn("docs/orders.md", text)
        self.assertIn("docs/auth.md", text)
        self.assertEqual(recent_activity(self.root)[0]["paths"],
                         ["src/auth/main.py", "src/orders/new file.py", "docs/auth.md"])

    def test_same_patch_docs_still_require_review_and_docs_only_are_quiet(self):
        body = "*** Update File: docs/auth.md\n*** Delete File: src/auth/main.py"
        self.assertIn("docs/auth.md", self.context(self.codex(body)))
        self.assertIsNone(self.claude("docs/orders.md", "Write"))
        self.assertEqual(len(recent_activity(self.root)), 2)

    def test_claude_tools_resolve_relative_and_absolute_paths(self):
        for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            result = self.claude("main.py", tool, cwd=str(self.root / "src" / "orders"))
            self.assertIn("docs/orders.md", self.context(result))
        absolute = str(self.root / "src" / "auth" / "main.py")
        self.assertIn("docs/auth.md", self.context(self.claude(absolute)))
        self.assertEqual(recent_activity(self.root, limit=1)[0]["paths"], ["src/auth/main.py"])

    def test_no_prompt_patch_or_secret_data_in_activity(self):
        self.codex("*** Add File: src/auth/login.py\n+secret-patch\n+*** Add File: fake.py"
                   "\n*** Update File: .env\n*** Delete File: ../outside.md",
                   session_id="secret-session", prompt="secret-prompt")
        data = recent_activity(self.root)
        self.assertEqual(set(data[0]), {"time", "agent", "paths"})
        self.assertEqual(data[0]["paths"], ["src/auth/login.py"])
        logs = list((self.root / ".quilt" / "local" / "activity").glob("*.json"))
        self.assertEqual(json.loads(logs[0].read_text()), data[0])

    def test_ignore_unrelated_events_and_explicit_failures(self):
        self.assertIsNone(self.claude("../other/src/tool.py"))
        self.assertIsNone(self.claude("dist/tool.js"))
        self.assertIsNone(self.claude(".env"))
        self.assertIsNone(self.claude("src/auth/main.py", tool_response={"success": False}))
        self.assertIsNone(self.codex("*** Update File: src/auth/main.py", tool_response="Failed to apply"))
        self.assertIsNone(self.codex("*** Update File: src/auth/main.py", tool_name="Bash"))
        self.assertEqual(recent_activity(self.root), [])
        self.assertIsNone(self.claude("tests/test_billing.py"))
        self.assertIsNone(self.claude("package-lock.json"))
        self.assertIn("no mapping", self.context(self.claude("src/new.py")))

    def test_same_checkout_different_agents_never_share_obligations(self):
        self.claude("src/auth/main.py", session_id="one")
        text = self.context(self.codex("*** Update File: src/orders/main.py", session_id="two"))
        self.assertIn("docs/orders.md", text)
        self.assertNotIn("docs/auth.md", text)
        for agent in ("claude", "codex"):
            for event in ("Stop", "SubagentStop", "SessionEnd", "PostToolUseFailure"):
                for continued in (True, False):
                    self.assertIsNone(run_hook(self.root, agent, {
                        "hook_event_name": event, "stop_hook_active": continued}))
        self.assertEqual(len(recent_activity(self.root)), 2)

    def test_parallel_records_and_bounded_retention(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(self.claude, [f"docs/{i}.md" for i in range(24)]))
        self.assertEqual(len({r["paths"][0] for r in recent_activity(self.root)}), 24)
        with patch("quilt.hooks._KEEP", 5):
            self.claude("docs/auth.md")
        self.assertEqual(len(recent_activity(self.root)), 5)

    @unittest.skipUnless(os.name == "nt", "Windows rename sharing")
    def test_activity_survives_concurrent_ignore_creation(self):
        from quilt import locking
        original = locking._ensure_ignore
        blocked = True

        def delayed(root, create):
            nonlocal blocked
            if create and blocked:
                blocked = False
                raise PermissionError("file is being renamed")
            return original(root, create)

        with patch.object(locking, "_ensure_ignore", side_effect=delayed):
            self.claude("docs/auth.md")
        self.assertEqual(recent_activity(self.root)[0]["paths"], ["docs/auth.md"])
        self.assertEqual((self.root / ".quilt/.gitignore").read_bytes(), b"*\n")

    def test_unavailable_log_does_not_break_reminders(self):
        (self.root / ".quilt").write_text("already taken")
        self.assertIn("docs/auth.md", self.context(self.claude("src/auth/main.py")))
        self.assertEqual(recent_activity(self.root), [])

    def test_activity_skips_corrupt_records_and_rechecks_local_data(self):
        self.claude("docs/auth.md")
        folder = self.root / ".quilt" / "local" / "activity"
        file = next(folder.glob("*.json"))
        row = json.loads(file.read_text())
        row["prompt"] = "not public"
        row["paths"].extend(["../other.md", "/absolute.txt", ".env", None])
        file.write_text(json.dumps(row))
        (folder / ("9" * 20 + "-truncated.json")).write_text("{")
        records = recent_activity(self.root)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["paths"], ["docs/auth.md"])
        self.assertNotIn("prompt", records[0])
