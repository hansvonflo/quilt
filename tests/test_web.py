"""Exercise the local server with real HTTP, CLI processes and temporary projects."""

from http.client import HTTPConnection
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from quilt.web import make_server, workspace


class WikiServerTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name).resolve()
        self.api = self.root / "api"
        self.ui = self.root / "ui"
        for folder in (self.api, self.ui):
            (folder / "docs").mkdir(parents=True)
            (folder / "docs/home.md").write_text(
                f"# {folder.name}\n<!-- quilt: src/** -->\n", encoding="utf-8")

    def start(self, *folders):
        server, url = make_server(workspace(list(folders)))
        self.assertEqual(server.server_address[0], "127.0.0.1")
        self.port = server.server_port
        self.prefix = urlsplit(url).path
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

    def get(self, route, *, status=200, headers=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", route if route.startswith("/") else self.prefix + route,
                         headers=headers or {})
            response = conn.getresponse()
            self.assertEqual(response.status, status, route)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return json.loads(response.read())
        finally:
            conn.close()

    def test_distinct_pages_and_unavailable_repo(self):
        (self.root / ".quilt.local.toml").write_text(
            '[repositories]\nserver="api"\nclient="ui"\nabsent="missing"\n')
        self.start(self.root)
        rows = self.get("api/index")
        self.assertEqual([r["name"] for r in rows], ["server", "client", "absent"])
        self.assertTrue(rows[-1]["missing"])
        self.assertEqual(rows[-1]["pages"], [])
        for alias, title in (("server", "api"), ("client", "ui")):
            data = self.get(f"api/page?repo={alias}&path=docs/home.md")
            self.assertTrue(data["text"].startswith("# " + title))
        self.assertEqual(self.get("api/activity")[-1]["agents"], [])
        self.assertEqual(workspace([self.api, self.ui]), {"api": self.api, "ui": self.ui})

    def test_large_wiki_follows_hub_sections_and_directory_indexes(self):
        docs = self.api / "docs"
        (docs / "reference").mkdir()
        for name in ("alpha", "zulu", "reference/index", "reference/data",
                     *(f"extra-{n}" for n in range(8))):
            (docs / f"{name}.md").write_text(f"# {name}\n", encoding="utf-8")
        hub = """# Guide
[Before a section](home.md)

## Setup
~~~md
[Example](home.md)
~~~
- [Zulu](zulu.md#install)
- [Alpha](./alpha.md)

## API
[Reference](reference/index.md)
[Repeated](zulu.md)
`[Example](home.md)`
"""
        for folder in (docs, self.ui / "docs"):
            (folder / "index.md").write_text(hub, encoding="utf-8")
        self.start(self.api, self.ui)
        large, small = self.get("api/index")
        items = [(p["path"], p.get("group")) for p in large["pages"]]
        self.assertEqual(len(items), 14)
        self.assertEqual(items[:5], [("docs/index.md", None), ("docs/zulu.md", "Setup"),
                                    ("docs/alpha.md", "Setup"), ("docs/reference/index.md", "API"),
                                    ("docs/reference/data.md", "API")])
        self.assertTrue(all(group == "More pages" for _, group in items[5:]))
        self.assertTrue(all("group" not in p for p in small["pages"]))
        (docs / "index.md").write_text("# Guide\n[Home](home.md)\n", encoding="utf-8")
        self.assertTrue(all("group" not in p for p in self.get("api/index")[0]["pages"]))

    def test_revision_reads_only_metadata_and_tracks_edits_moves_and_deletions(self):
        self.start(self.api, self.ui)
        initial = [project["revision"] for project in self.get("api/index")]
        docs = self.api / "docs"
        (docs / ".draft.md").write_text("Private")
        (docs / "credentials.md").write_text("Private")
        (docs / "note.txt").write_text("Other file")
        with patch("quilt.web.pages", side_effect=AssertionError), \
                patch("quilt.web.changes_and_commits", side_effect=AssertionError), \
                patch.object(Path, "open", side_effect=AssertionError):
            self.assertEqual(self.get("api/revision"), initial)
        home = docs / "home.md"
        home.write_text("# Updated\nNew text")
        edited = self.get("api/revision")
        self.assertNotEqual(edited[0], initial[0])
        self.assertEqual(edited[1], initial[1])
        self.assertEqual(self.get("api/index")[0]["revision"], edited[0])
        self.assertIn("New text", self.get("api/page?repo=api&path=docs/home.md")["text"])
        nested = self.api / "apps/web/docs"
        nested.mkdir(parents=True)
        other = nested / "other.md"
        other.write_text("# New\n")
        added = self.get("api/revision")
        self.assertNotEqual(added, edited)
        moved = other.rename(nested / "renamed.md")
        self.assertNotEqual(self.get("api/revision"), added)
        moved.unlink()
        self.assertEqual(self.get("api/revision"), edited)

    def test_revision_for_first_page_and_readme_fallback(self):
        repo = self.root / "empty"
        repo.mkdir()
        self.start(repo)
        empty = self.get("api/revision")
        (repo / "README.md").write_text("# Start")
        fallback = self.get("api/revision")
        self.assertNotEqual(empty, fallback)
        (repo / "docs").mkdir()
        (repo / "docs/index.md").write_text("# Guide")
        docs = self.get("api/revision")
        self.assertNotEqual(fallback, docs)
        (repo / "README.md").write_text("# Other")
        self.assertEqual(docs, self.get("api/revision"))

    def test_only_the_selected_wiki_is_served(self):
        self.start(self.api)
        route = "api/page?repo=api&path=docs/home.md"
        for url in ("/api/index", "/wrong/" + route, route.replace("repo=api", "repo=ui"),
                    "api/page?repo=api&path=..%2Fui%2Fdocs%2Fhome.md", "api/page?repo=api&path=.git/config"):
            self.assertNotIn("text", self.get(url, status=404))
        for headers in ({"Host": "other.invalid"}, {"Sec-Fetch-Site": "cross-site"}):
            self.assertNotIn("text", self.get(route, status=404, headers=headers))

    def cli(self, *args, data=""):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "quilt", *args],
                                cwd=Path(__file__).resolve().parents[1], input=data, encoding="utf-8",
                                capture_output=True, timeout=15, check=True)
        return result.stdout

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_cli_and_wiki_share_review_and_direct_edit_history(self):
        subprocess.run(["git", "init", "-q"], cwd=self.api, check=True)
        self.cli("init", str(self.api), "--agent", "codex")
        src = self.api / "src"
        src.mkdir()
        (src / "main.py").write_text("value = 1\n")
        subprocess.run(["git", "add", "."], cwd=self.api, check=True, capture_output=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=disabled-hooks",
                        "commit", "-qm", "Initial"], cwd=self.api, check=True)
        self.start(self.api, self.ui)
        (src / "main.py").write_text("value = 2\n")
        self.assertEqual(self.get("api/activity")[0]["agents"], [])
        event = {"cwd": str(src), "hook_event_name": "PostToolUse", "tool_name": "apply_patch",
                 "tool_input": {"command": "*** Begin Patch\n*** Update File: main.py\n"
                                           "@@\n-value = 1\n+value = 2\n*** End Patch"}}
        self.assertIn("docs/home.md", self.cli("hook", "codex", data=json.dumps(event)))
        self.assertEqual(self.cli("hook", "codex", data="malformed"), "")
        cli = json.loads(self.cli("check", str(self.api), "--json"))
        row, other = self.get("api/activity")
        self.assertEqual(row["review"], cli["review"])
        self.assertEqual(row["review"][0]["doc"], "docs/home.md")
        self.assertEqual(row["agents"][0]["agent"], "codex")
        self.assertEqual(row["agents"][0]["paths"], ["src/main.py"])
        self.assertEqual(other["agents"], [])
        self.assertEqual(row["history"][0]["title"], "Initial")
        self.assertIn("+value = 2", self.get("api/diff?repo=api&path=src/main.py")["text"])
        (self.api / "docs/home.md").write_text("# API\n<!-- quilt: src/** -->\nValue is 2.\n")
        self.assertEqual(self.get("api/activity")[0]["review"][0]["doc"], "docs/home.md")
