"""Exercise work coordination over real CLI and stdio boundaries on every call."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


class WorkContractTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name).resolve() / "Aufträge"
        self.root.mkdir()
        self.page = "docs/index.md"
        (self.root / "parser.py").write_text("v1")
        (self.root / "docs").mkdir()
        (self.root / self.page).write_text("# Start\n")
        (self.root / "docs/manual.md").write_text("# Guide")
        self.command("init", "--classic", "--language", "de", "--agent", "codex",
                     "--guide", "docs/manual.md", "--no-register")

    def command(self, *args, data=b"", fail=False):
        source = str(Path(__file__).resolve().parents[1])
        code = f"import sys; sys.path.insert(0, {source!r}); from quilt.cli import main; sys.exit(main())"
        result = subprocess.run([sys.executable, "-B", "-I", "-c", code, *args],
                                input=data, capture_output=True, timeout=15, cwd=self.root,
                                env={k: v for k, v in os.environ.items()
                                     if k not in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "QUILT_WORK_ID")})
        self.assertEqual(result.returncode, int(fail), result.stderr.decode(errors="replace"))
        return (result.stderr if fail else result.stdout).decode("utf-8")

    def rpc(self, tool, fail=False, **args):
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": "quilt_" + tool, "arguments": args}}
        result = json.loads(self.command("mcp", data=json.dumps(request).encode() + b"\n"))["result"]
        text = result["content"][0]["text"]
        self.assertEqual(result["isError"], fail, text[:400])
        return text if fail else json.loads(text)

    def test_cli_and_mcp_recovery_share_private_handoff(self):
        start = json.loads(self.command("work", "start", "--goal", "Geheim", "--person", "Anja",
                                        "--agent", "Bot", "--file", "parser.py", "--page", self.page, "--json"))
        key = start["id"]
        self.assertEqual(self.rpc("work", work=key), start)
        winner = self.rpc("edit", path=self.page, work=key)["draft"]
        loser = self.rpc("edit", path=self.page, work=key)["draft"]
        self.rpc("save", draft=winner, text="# Erste Fassung")
        error = self.rpc("save", draft=loser, text="# Zweite Fassung", fail=True)
        self.assertIn("Konflikt", error)
        self.assertIn(loser, error)
        conflicts = json.loads(self.command("work", "conflicts", "--json"))
        self.assertEqual(conflicts, self.rpc("work", conflicts=True))
        self.assertEqual(conflicts["conflicts"][0]["draft"], loser)
        self.rpc("edit", path=self.page, resolve=loser, fail=True)
        self.rpc("edit", path=self.page, work=key, resolve=winner, fail=True)
        fresh = self.rpc("edit", path=self.page, work=key, resolve=loser)
        self.assertEqual(fresh["text"], "# Erste Fassung")
        self.assertEqual(fresh["proposal"], "# Zweite Fassung")
        self.rpc("save", draft=fresh["draft"], text="# Abgleich")
        self.assertFalse(self.rpc("work")["conflicts"])
        latest = json.loads(self.command("work", "show", key))
        self.assertEqual(latest["revision"], 3)
        self.assertEqual([e["agent"] for e in latest["events"]], ["unknown"] * 2)
        self.rpc("work", work=key, revision=1, data={"progress": "veraltet"}, fail=True)
        handoff = self.rpc("work", work=key, revision=3, data={"progress": "Prüfung", "next": ["Vergleich"]})
        self.assertEqual(json.loads(self.command("work", "show", key)), handoff)
        dashboard = self.rpc("status")
        self.assertEqual(dashboard, json.loads(self.command("status", "--json")))
        for value in ("Prüfung", "Anja", "Geheim", "Vergleich", "Abgleich", "Bot", loser, self.page):
            self.assertNotIn(value, json.dumps(dashboard, ensure_ascii=False))

    def test_permissions_are_rechecked_before_writing_an_existing_draft(self):
        self.rpc("edit", path="docs/manual.md", fail=True)
        job = self.rpc("work", data={"goal": "Ziel", "pages": [self.page]})
        key = job["id"]
        draft = self.rpc("edit", path=self.page, work=key)["draft"]
        self.command("init", "--allow", "read", "--allow", "edit", "--no-register")
        self.rpc("work", work=key, fail=True)
        self.rpc("work", data={"goal": "Schreiben"}, fail=True)
        self.rpc("edit", path=self.page, work=key, fail=True)
        self.rpc("save", draft=draft, text="# Unerlaubt", fail=True)
        self.assertNotIn("Unerlaubt", self.rpc("read", path=self.page)["text"])
        self.assertNotIn("Unerlaubt", (self.root / ".quilt/local/drafts" / draft / "page.md").read_text())
        self.command("init", "--allow", "read", "--allow", "jobs", "--no-register")
        self.rpc("save", draft=draft, text="# Unerlaubt", fail=True)
        self.rpc("edit", path=self.page, work=key, fail=True)
        self.assertEqual(self.rpc("work", work=key), job)
        self.rpc("work", data={"goal": "Test", "share": True}, fail=True)
        self.rpc("work", data={"goal": "Test", "files": ["../another/file.py"]}, fail=True)

    def test_cli_reconciles_then_closes_assignment(self):
        job = json.loads(self.command("work", "start", "--goal", "Übergabe", "--page", self.page))
        key = job["id"]
        def begin(*args):
            text = self.command("edit", self.page, "--work", key, *args)
            return re.search(r"drafts/([0-9a-f]{16})/page.md", text)[1]
        a, b = begin(), begin()
        for draft, content in ((a, "# First"), (b, "# Second")):
            (self.root / ".quilt/local/drafts" / draft / "page.md").write_text(content)
        self.command("save", a)
        self.assertIn("--resolve", self.command("save", b, fail=True))
        fresh = begin("--resolve", b)
        (self.root / ".quilt/local/drafts" / fresh / "page.md").write_text("# Combined")
        self.command("save", fresh)
        self.assertEqual((self.root / self.page).read_text(), "# Combined")
        self.assertIn("Übergabe", self.command("work", "update", key, "--revision", "1",
                                               "--state", "done", fail=True))
        job = json.loads(self.command("work", "update", key, "--revision", "3", "--state", "done",
                                      "--progress", "Übergeben", "--check", "unittest", "--next", "Prüfen"))
        self.assertEqual(job["state"], "done")
        self.assertEqual(job["next"], ["Prüfen"])
        self.assertTrue(json.loads(self.command("work", "list", "--json"))["jobs"][0]["handoff"])
