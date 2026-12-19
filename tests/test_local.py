"""Exercise the same local Markdown, SQLite and HTTP paths as the reader."""
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit, urlencode

from quilt.core import pages, read_page
from quilt.editor import edit, save
from quilt.guard import guard_patch
from quilt.history import versions
from quilt.local import add_asset, get_theme, set_theme, list_assets, search
from quilt.pilot import INDEX, mark_reviewed, review_token, snapshot
from quilt.quality import quality_issues
from quilt.setup import configure
from quilt.web import make_server, workspace


class LocalReaderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "Internal tools"
        self.root.mkdir()
        configure(self.root, ("codex",), local=True)
        self.topic = ".quilt/wiki/guides/export.md"
        self.home = "# Workspace\n\n## Help\n\n[Export](guides/export.md)\n"
        self.original = "# Customer export\n<!-- quilt: src/export.py -->\n\nSearch for Größe and Umsatz.\n"
        self.publish(INDEX, self.home)
        self.publish(self.topic, self.original)

    def publish(self, target, content):
        return save(self.root, edit(self.root, target), text=content)

    def start(self):
        self.server, url = make_server(workspace([self.root]))
        self.prefix = urlsplit(url).path
        self.port = self.server.server_port
        self.host = f"127.0.0.1:{self.port}"
        worker = threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.server.shutdown)

    def request(self, name, status=200, *, args=None, body=None, headers=None, raw=False):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        route = self.prefix + "api/" + name
        payload = None
        if args:
            route += "?" + urlencode({"repo": self.root.name, **args})
        if body is not None:
            payload = json.dumps({"repo": self.root.name, **body}).encode()
        try:
            conn.request("GET" if payload is None else "POST", route, body=payload, headers=headers or {})
            response = conn.getresponse()
            data = response.read()
            self.assertEqual(response.status, status, (route, data[:150]))
            return (response.headers, data) if raw else json.loads(data)
        finally:
            conn.close()

    def test_confirmed_restore_is_conditional_reversible_and_only_one_page(self):
        self.start()
        new = "# Customer export\n\nThe new guide."
        self.publish(self.topic, new)
        entry, = self.request("history", args={"path": self.topic})["versions"]
        self.assertEqual(entry["text"], self.original)
        body = {"path": self.topic, "id": entry["id"], "current": new}
        headers = {"Content-Type": "application/json", "X-Quilt-Action": "restore",
                   "Origin": "http://" + self.host}
        for change in ({"Origin": "null"}, {"X-Quilt-Action": ""}, {"Host": "invalid.local"},
                       {"Sec-Fetch-Site": "cross-site"}, {"Content-Type": "text/plain"}):
            self.request("restore", 403, body=body, headers=headers | change)
        for change in ({"current": self.original}, {"path": INDEX}, {"id": "../other"},
                       {"path": ".codex/hooks.json"}, {"repo": "missing"}):
            self.request("restore", 409, body=body | change, headers=headers)
        self.assertEqual(read_page(self.root, self.topic), new)
        result = self.request("restore", body=body, headers=headers)
        self.assertTrue(result["ok"])
        self.assertEqual(result["current"], self.original)
        self.assertEqual(read_page(self.root, self.topic), self.original)
        self.request("restore", 409, body=body, headers=headers)
        undo = versions(self.root, self.topic)[0]
        self.assertEqual(undo["text"], new)
        self.request("restore", body=body | {"id": undo["id"], "current": self.original}, headers=headers)
        self.assertEqual(read_page(self.root, self.topic), new)
        self.assertEqual(read_page(self.root, INDEX), self.home)

    def test_corrupted_snapshot_never_replaces_page(self):
        self.publish(self.topic, "# Revision")
        key = versions(self.root, self.topic)[0]["id"]
        backup = self.root / ".quilt/local/backups" / key / "originals" / self.topic
        backup.write_text("corrupted")
        self.assertEqual(versions(self.root, self.topic), [])
        self.assertEqual(read_page(self.root, self.topic), "# Revision")

    def test_search_uses_project_index_rechecks_removed_and_changed_pages(self):
        self.start()
        data = self.request("index")[0]
        self.assertTrue(data["local"])
        self.assertEqual(data["pages"][0]["path"], INDEX)
        self.assertEqual(data["pages"][1]["group"], "Help")
        result, = self.request("search", args={"q": "UMSATZ   GRÖSSE"})["results"]
        self.assertIn("Größe", result["snippet"])
        self.assertEqual(search(self.root, "src/export.py")[0]["path"], self.topic)
        self.assertTrue((self.root / ".quilt/local/quilt.db").is_file())
        self.publish(self.topic, "# New\n\nDifferent content\n")
        self.assertFalse(search(self.root, "umsatz"))
        with patch("quilt.local.sqlite3.connect", side_effect=sqlite3.OperationalError):
            self.assertEqual(search(self.root, "different")[0]["path"], self.topic)
        save(self.root, edit(self.root, self.topic), delete=True)
        self.assertEqual(search(self.root, "different"), [])
        self.assertIn("broken wiki link", str(quality_issues(self.root, pages(self.root))))

    def test_only_local_articles_are_guarded_and_readable(self):
        (self.root / "docs").mkdir()
        (self.root / "docs/index.md").write_text("Separate wiki")
        def check(name):
            return guard_patch(self.root, {"tool_name": "apply_patch",
                               "tool_input": {"command": "*** Update File: " + name}})
        self.assertIsNone(check("docs/index.md"))
        self.assertTrue(check(self.topic))
        self.assertTrue(check(".quilt/theme.json"))
        for path in ("docs/index.md", "README.md", ".quilt/local/note.md", ".quilt/wiki/./index.md"):
            with self.assertRaises(ValueError):
                edit(self.root, path)
            with self.assertRaises(ValueError):
                read_page(self.root, path)
        self.assertEqual(quality_issues(self.root, pages(self.root)), [])

    def test_theme_validation_and_live_refresh(self):
        self.start()
        before = self.request("revision")
        style = {"name": "Kernwerk", "accent": "#451da8", "style": "modern"}
        set_theme(self.root, style)
        self.assertEqual(self.request("index")[0]["theme"], style)
        self.assertNotEqual(before, self.request("revision"))
        for invalid in ({"css": "body{}"}, {"style": "custom"}, {"accent": "green;"},
                        {"logo": "https://example.com/x.png"}, {"name": "bad\nname"}):
            with self.assertRaises(ValueError):
                set_theme(self.root, invalid)
            self.assertEqual(get_theme(self.root), style)
        set_theme(self.root, {"accent": None})
        self.assertNotIn("accent", get_theme(self.root))

    def test_existing_docs_are_sources_and_pending_until_reviewed(self):
        manual = self.root / "docs" / "manual.md"
        manual.parent.mkdir()
        manual.write_text("# Manual")
        self.publish(self.topic, "# Export\n<!-- quilt: docs/manual.md -->\n")
        self.start()
        data, = self.request("activity")
        self.assertIn("docs/manual.md", data["pending"])
        self.assertEqual(data["review"][0]["doc"], self.topic)
        self.assertNotIn("<!--", search(self.root, "docs/manual.md")[0]["snippet"])
        mark_reviewed(self.root, review_token(snapshot(self.root)))
        self.assertEqual(self.request("activity")[0]["pending"], [])
        self.assertEqual(manual.read_text(), "# Manual")

    def test_hints_for_oversized_prose_broken_media_and_empty_index(self):
        self.publish(INDEX, "# Home")
        self.publish(self.topic, "# Export\n\n![Clip](assets/absent.mp4)\n\n" + "word " * 701)
        issues = quality_issues(self.root, pages(self.root))
        for expected in ("missing local media", "long article", "orphan page"):
            self.assertIn(expected, str(issues))
        self.publish(INDEX, self.home)
        self.publish(self.topic, "# Export\n\n`![Clip](assets/absent.mp4)`\n")
        self.assertEqual(quality_issues(self.root, pages(self.root)), [])

    def test_import_only_selected_media_and_serve_byte_ranges(self):
        self.start()
        clip = b"\0\0\0\x18ftypisom" + b"m" * 80000
        (self.root / "video.mp4").write_bytes(clip)
        (self.root / "other.png").write_text("not an image")
        for path in ("../video.mp4", ".quilt/local/video.mp4", "other.png", "video.mp4:stream"):
            with self.assertRaises(ValueError):
                add_asset(self.root, path)
        ref = add_asset(self.root, "video.mp4")
        self.assertEqual(ref, add_asset(self.root, "video.mp4"))
        self.assertEqual(list_assets(self.root), [ref])
        for path in ("video.mp4", "assets/../video.mp4", ".quilt/local/review.json"):
            self.request("asset", 404, args={"path": path})
        headers, body = self.request("asset", args={"path": ref}, raw=True)
        self.assertEqual(body, clip)
        self.assertEqual(headers["Content-Type"], "video/mp4")
        headers, body = self.request("asset", 206, args={"path": ref},
                                     headers={"Range": "bytes=4-7"}, raw=True)
        self.assertEqual(body, b"ftyp")
        self.assertEqual(headers["Content-Range"], f"bytes 4-7/{len(clip)}")
        for span in ("bytes=4-1", "bytes=-0", "bytes=9999999-"):
            self.request("asset", 416, args={"path": ref}, headers={"Range": span})

    def test_workspace_isolation_and_no_classic_index_writes(self):
        classic = self.root.parent / "public"
        classic.mkdir()
        (classic / "README.md").write_text("# Public")
        self.assertFalse(search(classic, "umsatz"))
        self.assertFalse((classic / ".quilt").exists())
        self.assertFalse(search(self.root, "public"))
        self.assertEqual(list(workspace([classic, self.root])), ["public", self.root.name])

    def test_search_rereads_an_edit_that_keeps_size_and_time(self):
        import os
        page = self.root / self.topic
        hour = page.stat().st_mtime_ns - 3600 * 10**9
        os.utime(page, ns=(hour, hour))  # Outside the window in which new files are always reread.
        self.assertTrue(search(self.root, "Umsatz"))
        before = page.stat()
        page.write_bytes(page.read_bytes().replace(b"Umsatz", b"Kosten"))
        os.utime(page, ns=(before.st_atime_ns, before.st_mtime_ns))
        with patch("quilt.local._VERIFY", 0):
            self.assertEqual(search(self.root, "Umsatz"), [])
            self.assertEqual([r["path"] for r in search(self.root, "Kosten")], [self.topic])

    def test_search_hides_comments_ranks_articles_before_overview_and_keeps_snippet_offsets(self):
        from unicodedata import normalize
        self.publish(INDEX, "# Workspace\n\n- [Search shortcut](search.md): Press Ctrl+K to open Search.\n")
        self.publish(".quilt/wiki/search.md", "# Search shortcut\n<!-- quilt-section: Reader -->\n"
                     "<!-- quilt-credits: writer -->\n\nPress Ctrl+K to open Search.\n\n"
                     "<!-- source snapshot f9a24191088a35e2 -->\n")
        streets = ("Die Straße heißt Große Straße. " * 30) + "Das Zielwort Postleitzahl steht hier. "
        self.publish(".quilt/wiki/streets.md", "# Straßen\n\n" + streets + "Weiter geht es mit Text. " * 10)
        (self.root / ".quilt/wiki/resize.md").write_bytes(
            normalize("NFD", "# Größenänderung\n\nBilder werden verkleinert.\n").encode())
        self.publish(".quilt/wiki/html.md", "# HTML notes\n\nStart a comment with `<!--` here.\n\nTail visible.\n"
                     "<!-- unclosed draft\nhiddenword\n")
        self.assertEqual(search(self.root, "source snapshot"), [])
        self.assertEqual(search(self.root, "f9a2"), [])
        self.assertEqual([r["path"] for r in search(self.root, "tail visible")], [".quilt/wiki/html.md"])
        self.assertEqual(search(self.root, "hiddenword"), [])
        results = search(self.root, "ctrl+k")
        self.assertEqual([r["path"] for r in results], [".quilt/wiki/search.md", INDEX])
        self.assertTrue(all("<!--" not in r["snippet"] and "-->" not in r["snippet"] for r in results))
        self.assertEqual([r["path"] for r in search(self.root, "Ctrl+K.")], [r["path"] for r in results])
        self.assertEqual(search(self.root, "Größenänderung")[0]["path"], ".quilt/wiki/resize.md")
        snippet = search(self.root, "Postleitzahl")[0]["snippet"]
        self.assertIn("Postleitzahl", snippet)
        self.assertTrue(snippet.startswith("…") and snippet.endswith("…"), snippet)
        self.assertLessEqual(set(snippet.strip("…").split()), set((streets + "Weiter geht es mit Text.").split()))

    def test_search_index_rereads_only_changed_pages_and_caches_privacy_check(self):
        import os
        import shutil
        import subprocess
        import time
        from quilt import local
        page = self.root / self.topic
        old = time.time_ns() - 10**10
        os.utime(page, ns=(old, old))
        os.utime(self.root / INDEX, ns=(old, old))
        search(self.root, "umsatz")
        with patch("quilt.local._read", wraps=local._read) as read:
            self.assertEqual(search(self.root, "umsatz")[0]["path"], self.topic)
            self.assertEqual(read.call_count, 0)
            self.publish(self.topic, "# Customer export\n\nSearch for Größe and Absatz.\n")
            self.assertEqual(search(self.root, "umsatz"), [])
            self.assertEqual(search(self.root, "absatz")[0]["path"], self.topic)
            self.assertEqual({c.args[1] for c in read.call_args_list}, {self.topic})
        if not shutil.which("git"):
            return
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "init", "-q"], cwd=self.root, env=env, check=True)
        (self.root / "a.txt").write_text("a")
        subprocess.run(["git", "add", "a.txt"], cwd=self.root, env=env, check=True)
        for name in (".git/index", ".quilt/.gitignore"):
            os.utime(self.root / name, ns=(old, old))
        with patch("quilt.local.check_private", wraps=local.check_private) as check:
            search(self.root, "absatz")
            search(self.root, "absatz")
            self.assertEqual(check.call_count, 1)
            subprocess.run(["git", "add", "-f", ".quilt/wiki/guides/export.md"], cwd=self.root, env=env, check=True)
            os.utime(self.root / ".git/index", ns=(old + 10**9, old + 10**9))
            self.assertEqual(search(self.root, "absatz")[0]["path"], self.topic)
            self.assertEqual(check.call_count, 2)
