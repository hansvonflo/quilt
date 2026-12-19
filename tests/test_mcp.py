"""MCP transport and tool workflows, using an isolated non-Git project."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from quilt import mcp
from quilt.core import MAX_PAGE


def request(key, method, **params):
    return {"jsonrpc": "2.0", "id": key, "method": method, "params": params}


class LocalMCPTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "Film für Mai"
        (self.root / ".quilt/wiki").mkdir(parents=True)
        self.marker = self.root / ".quilt/project.toml"
        self.marker.write_text("version = 1\n")
        self.home = ".quilt/wiki/index.md"

    def tool(self, name, *, error=False, **args):
        response = mcp._respond(self.root, request(1, "tools/call", name="quilt_" + name, arguments=args))
        result = response["result"]
        text = result["content"][0]["text"]
        self.assertEqual(result["isError"], error, text[:400])
        return text if error else json.loads(text)

    def test_installed_server_speaks_utf8_stdio_and_skips_notifications(self):
        package = self.root.parent / "local bin"
        source = Path(__file__).resolve().parents[1]
        subprocess.run([sys.executable, "-I", str(source / "install.py"), "--bin", str(package)],
                       capture_output=True, check=True, timeout=15)
        (self.root / self.home).write_bytes("# März 🎥\n".encode())
        messages = [
            request(0, "initialize", protocolVersion="2025-11-25"),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            request("catalog", "tools/list"),
            request(2, "tools/call", name="quilt_read", arguments={"path": self.home}),
            {"jsonrpc": "2.0", "method": "tools/call",
             "params": {"name": "quilt_edit", "arguments": {"path": self.home}}},
            request(3, "missing"), request(4, "ping"),
        ]
        data = b"bad json\n" + b"".join(json.dumps(msg).encode() + b"\n" for msg in messages)
        process = subprocess.run([sys.executable, "-I", str(package / "quilt.pyz"), "mcp"],
                                 cwd=self.root, input=data, capture_output=True, timeout=15)
        self.assertEqual(process.returncode, 0, process.stderr)
        responses = [json.loads(line) for line in process.stdout.splitlines()]
        self.assertEqual([msg["id"] for msg in responses], [None, 0, "catalog", 2, 3, 4])
        error, hello, catalog, page, missing, ping = responses
        self.assertEqual(error["error"]["code"], -32700)
        self.assertEqual(hello["result"]["protocolVersion"], "2025-11-25")
        self.assertIn("tools", hello["result"]["capabilities"])
        self.assertEqual({tool["name"] for tool in catalog["result"]["tools"]},
                         {"quilt_project", "quilt_read", "quilt_search", "quilt_edit", "quilt_save",
                          "quilt_check", "quilt_theme", "quilt_assets", "quilt_status", "quilt_work",
                          "quilt_context", "quilt_dependencies", "quilt_review", "quilt_template",
                          "quilt_guide", "quilt_plan", "quilt_publish", "quilt_compare"})
        self.assertIn("März 🎥", page["result"]["content"][0]["text"])
        self.assertFalse((self.root / ".quilt/local/drafts").exists())
        self.assertEqual(missing["error"]["code"], -32601)
        self.assertEqual(ping["result"], {})

    def test_discovery_falls_back_to_supported_handshake(self):
        probe = mcp._respond(self.root, request(7, "server/discover"))
        self.assertEqual(probe["error"]["code"], -32601)
        for requested, version in (("2026-07-28", "2025-11-25"), ("2025-06-18", "2025-06-18")):
            response = mcp._respond(self.root, request(8, "initialize", protocolVersion=requested))
            self.assertEqual(response["result"]["protocolVersion"], version)
        for bad in ([], None, {"id": 1}, request(1, "tools/call", name=[]), request(1, "tools/call", name="bogus")):
            self.assertIn("error", mcp._respond(self.root, bad))

    def test_oversized_request_is_discarded_until_newline(self):
        tail = request(1, "tools/call", name="quilt_edit", arguments={"path": self.home})
        data = b"x" * 257 + json.dumps(tail).encode() + b"\n" + json.dumps(request(2, "ping")).encode() + b"\n"
        with patch.object(mcp, "_MAX_LINE", 256), patch.object(mcp, "sys") as streams:
            streams.stdin.buffer = io.BytesIO(data)
            streams.stdout.buffer = io.BytesIO()
            self.assertEqual(mcp.run_server(self.root), 0)
            error, ping = map(json.loads, streams.stdout.buffer.getvalue().splitlines())
        self.assertEqual(error["error"]["code"], -32700)
        self.assertEqual(ping["id"], 2)
        self.assertFalse((self.root / ".quilt/local/drafts").exists())

    def test_publish_search_and_reconcile_concurrent_edits(self):
        topic = ".quilt/wiki/script.md"
        intro = self.tool("edit", path=self.home)
        self.assertEqual(intro["text"], "")
        self.tool("save", draft=intro["draft"], text="# Film\n\n[Script](script.md)\n")
        self.assertIn("script.md", str(self.tool("check")["issues"]))
        a = self.tool("edit", path=topic)["draft"]
        b = self.tool("edit", path=topic)["draft"]
        self.tool("save", draft=a, text="# Script\n\nKamera läuft.\n")
        self.assertIn("Conflict", self.tool("save", draft=b, text="# Alternate", error=True))
        self.assertEqual((self.root / ".quilt/local/drafts" / b / "page.md").read_bytes(), b"# Alternate")
        self.tool("save", draft=a, text="# Replay", error=True)
        self.assertEqual(self.tool("read", path=topic)["text"], "# Script\n\nKamera läuft.\n")
        self.assertEqual(self.tool("edit", path=topic)["text"], "# Script\n\nKamera läuft.\n")
        self.assertEqual(self.tool("search", query="Kamera")["pages"][0]["path"], topic)
        self.assertEqual(self.tool("check")["issues"], [])

    def test_only_the_reviewed_snapshot_can_be_acknowledged(self):
        (self.root / "brief.md").write_text("The brief")
        (self.root / self.home).write_bytes(b"# Film\n<!-- quilt: brief.md -->\n")
        first = self.tool("project")
        self.assertTrue(first["instructions"])
        self.tool("check", reviewed=first["review"])
        (self.root / "brief.md").write_text("A revised brief")
        self.tool("check", reviewed=first["review"], error=True)
        self.tool("check", reviewed=True, error=True)
        latest = self.tool("project")
        self.assertIn("brief.md", [item["path"] for item in latest["changes"]])
        self.assertEqual(latest["affectedPages"][0]["doc"], self.home)
        self.assertEqual(self.tool("check")["affectedPages"], latest["affectedPages"])
        self.assertEqual(self.tool("project", offset=latest["changeCount"])["changes"], [])
        self.assertTrue(self.tool("check", reviewed=latest["review"])["reviewed"])
        self.assertEqual(self.tool("project")["changes"], [])

    def test_reject_foreign_paths_bad_values_and_external_draft_changes(self):
        for path in ("README.md", "docs/index.md", ".quilt/wiki/../../docs/index.md", ".quilt/local/base.md",
                     ".quilt/wiki/x.md:stream.md", ".quilt/wiki/NUL.md", str(self.root / self.home)):
            self.tool("edit", path=path, error=True)
            self.tool("read", path=path, error=True)
        self.tool("project", root="elsewhere", error=True)
        self.tool("search", offset=True, error=True)
        self.tool("read", error=True)
        self.tool("edit", path=None, error=True)
        self.tool("save", draft="../arbitrary", text="new", error=True)
        draft = self.tool("edit", path=self.home)["draft"]
        page = self.root / ".quilt/local/drafts" / draft / "page.md"
        for text in ("", " \n ", "\0", "x" * (MAX_PAGE + 1), ["bad"], None):
            self.tool("save", draft=draft, text=text, error=True)
            self.assertEqual(page.read_bytes(), b"")
        page.write_bytes(b"Manual changes")
        self.tool("save", draft=draft, text="# Changed", error=True)
        self.assertEqual(page.read_bytes(), b"Manual changes")
        self.assertFalse((self.root / self.home).exists())
        self.marker.unlink()
        self.tool("project", error=True)

    def test_reject_links_to_external_files(self):
        outside = self.root.parent / "outside.md"
        outside.write_bytes(b"# Outside")
        try:
            os.link(outside, self.root / self.home)
        except OSError:
            self.skipTest("Hard links unavailable")
        self.tool("read", path=self.home, error=True)
        self.tool("edit", path=self.home, error=True)
        self.assertEqual(self.tool("search")["total"], 0)
        self.assertEqual(outside.read_bytes(), b"# Outside")

    def test_project_assets_and_theme(self):
        image = self.root / "cover.png"
        image.write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="))
        self.tool("assets", source="../cover.png", error=True)
        self.tool("assets", source=str(image), error=True)
        asset = self.tool("assets", source=image.name)["path"]
        self.assertTrue(asset.startswith("assets/"))
        self.assertIn(asset, str(self.tool("assets")["assets"]))
        self.tool("theme", theme={"name": "Studio", "logo": asset, "style": "editorial"})
        self.tool("theme", theme={"accent": "#aa2244"})
        self.tool("theme", theme={"logo": "../cover.png"}, error=True)
        self.tool("theme", theme={"style": []}, error=True)
        theme = self.tool("theme")
        self.assertEqual(theme["name"], "Studio")
        self.assertEqual(theme["logo"], asset)
        self.assertEqual(theme["accent"], "#aa2244")
        self.assertNotIn("logo", self.tool("theme", theme={"logo": None}))
        self.assertIn(asset, self.tool("assets")["assets"])
