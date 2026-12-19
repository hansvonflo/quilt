"""Use real HTTP for human edits, stale snapshots and project permissions."""
from http.client import HTTPConnection, HTTPMessage
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit

from quilt import autowiki, editor, settings
from quilt.core import MAX_PAGE, article_info, read_page
from quilt.history import versions
from quilt.pilot import INDEX
from quilt.setup import configure
from quilt.web import make_server


class HumanEdits(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name).resolve()
        configure(self.root, standalone=True, local=True)
        self.name = ".quilt/wiki/sync.md"
        self.original = ("# Sync\n<!-- quilt: src/main.py -->\n<!-- quilt-section: Workflows -->\n"
                         "<!-- quilt-credits: technical-writer, visual-designer -->\n\nChoose a folder.\n")
        self.publish(self.name, self.original)
        self.server, url = make_server({"project": self.root})
        self.prefix = urlsplit(url).path + "api/"
        self.headers = {"Origin": "http://" + urlsplit(url).netloc, "Content-Type": "application/json",
                        "X-Quilt-Action": "edit"}
        worker = threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.server.shutdown)

    def publish(self, name, text):
        editor.save(self.root, editor.edit(self.root, name), text=text)

    def request(self, route, status=200, *, data=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            if data is None:
                conn.request("GET", self.prefix + route)
            else:
                conn.request("POST", self.prefix + route, json.dumps(data).encode(), self.headers | (headers or {}))
            response = conn.getresponse()
            payload = response.read()
            self.assertEqual(response.status, status, payload[:100])
            return json.loads(payload)
        finally:
            conn.close()

    def page(self, name=None):
        return self.request("page?" + urlencode({"repo": "project", "path": name or self.name}))

    def draft(self, name=None):
        return {"repo": "project", "path": name or self.name, **self.page(name)["edit"]}

    def test_preview_text_and_metadata_are_separate_and_save_is_reversible(self):
        draft = self.draft()
        self.assertEqual(draft["text"], "# Sync\n\nChoose a folder.\n")
        self.request("edit", data=draft)
        self.assertFalse(versions(self.root, self.name))
        draft["text"] = "# Approval\n\nChoose a trusted folder.\n"
        self.assertTrue(self.request("edit", data=draft)["ok"])
        self.assertEqual(versions(self.root, self.name)[0]["text"], self.original)
        self.assertEqual(self.page()["edit"]["text"], draft["text"])
        self.assertEqual(self.page()["credits"], ["technical-writer", "visual-designer", "human"])
        self.assertEqual(self.page()["section"], "Workflows")
        self.assertIn("<!-- quilt: src/main.py -->", self.page()["text"])
        self.request("edit", data=self.draft() | {"text": "# Second edit\n"})
        self.assertEqual(self.page()["text"].count("human"), 1)

    def test_stale_save_cannot_overwrite_an_agent_or_duplicate_another_human(self):
        stale = self.draft()
        self.publish(self.name, "# Concurrent update\n")
        self.assertEqual(self.request("edit", 409, data=stale)["error"], "changed")
        self.assertEqual(self.page()["text"], "# Concurrent update\n")
        update = self.draft() | {"text": "# Third revision\n"}
        self.request("edit", data=update)
        self.request("edit", 409, data=update)
        self.assertEqual(self.page()["credits"], ["human"])

    def test_reserved_headers_and_invalid_pages_are_rejected(self):
        draft = self.draft()
        for invalid in ("", " ", "No title", "# Title\0", "# Title\n<!-- quilt-credits: reviewer -->",
                        "# Title\n<!-- quilt-section: Other -->", "# Other\n<!-- quilt: private.py -->"):
            self.request("edit", 400, data=draft | {"text": invalid})
        self.request("edit", 413, data=draft | {"text": "# Text\n" + "a" * MAX_PAGE})
        self.assertEqual(self.page()["text"], self.original)
        self.assertFalse(article_info("# Example\n\n~~~md\n<!-- quilt-section: False -->\n~~~"))

    def test_can_only_edit_existing_permitted_articles_from_reader_origin(self):
        draft = self.draft() | {"text": "# Changed\n"}
        for headers in ({"Origin": "null"}, {"Host": "invalid.local"}, {"Sec-Fetch-Site": "cross-site"},
                        {"Content-Type": "text/plain"}, {"X-Quilt-Action": "restore"}):
            self.request("edit", 403, data=draft, headers=headers)
        for path in ("README.md", "docs/index.md", ".quilt/local/private.md", ".quilt/wiki/../index.md"):
            self.request("edit", 403, data=draft | {"path": path})
        missing = ".quilt/wiki/absent.md"
        self.request("edit", 409, data=draft | {"path": missing})
        self.assertFalse((self.root / missing).exists())
        self.assertEqual(self.page()["text"], self.original)
        config = settings.load(self.root)
        config["allow"] = ["read"]
        (self.root / settings.PATH).write_text(settings.encode(config), encoding="utf-8")
        self.request("edit", 403, data=draft)
        self.assertNotIn("edit", self.page())

    def restore_request(self, status, **changes):
        current = self.page()["text"]
        version = versions(self.root, self.name)[0]["id"]
        data = {"repo": "project", "path": self.name, "id": version, "current": current} | changes
        return self.request("restore", status, data=data, headers={"X-Quilt-Action": "restore"})

    def test_restore_reports_codes_and_honours_the_read_only_policy(self):
        self.request("edit", data=self.draft() | {"text": "# Second\n"})
        saved = self.page()["text"]
        history = self.request("history?" + urlencode({"repo": "project", "path": self.name}))
        self.assertTrue(history["restore"])
        self.assertEqual(self.restore_request(409, current="# Stale\n"), {"error": "changed"})
        config = settings.load(self.root)
        config["allow"] = ["read"]
        (self.root / settings.PATH).write_text(settings.encode(config), encoding="utf-8")
        self.assertEqual(self.restore_request(403), {"error": "readonly"})
        self.assertEqual(self.page()["text"], saved)
        history = self.request("history?" + urlencode({"repo": "project", "path": self.name}))
        self.assertFalse(history["restore"])
        self.assertEqual(len(history["versions"]), 1)

    def test_write_protected_page_is_reported_apart_from_a_read_only_project(self):
        self.request("edit", data=self.draft() | {"text": "# Second\n"})
        saved = self.page()["text"]
        path = self.root / self.name
        draft = self.draft() | {"text": "# Third\n"}
        path.chmod(0o444)
        self.addCleanup(path.chmod, 0o644)
        # The file is protected, not the project. The reader names the attribute to remove.
        self.assertEqual(self.request("edit", 403, data=draft), {"error": "protected"})
        self.assertEqual(self.restore_request(403), {"error": "protected"})
        path.chmod(0o644)
        self.assertEqual(self.page()["text"], saved)
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ["index.md", "sync.md"])

    def test_watch_explains_scope_problems_but_hides_internal_errors(self):
        headers = {"X-Quilt-Action": "watch"}
        data = {"repo": "project", "action": "poll"}
        scope = "Incomplete source scan. Narrow the project scope and try again."
        for error, message in ((ValueError(scope), scope),
                               (ValueError("Source replaced"), "Check folder access and project settings."),
                               (OSError("C:/secret/path"), "Check folder access and project settings.")):
            with patch("quilt.autowiki.poll", side_effect=error):
                self.assertEqual(self.request("watch", 409, data=data, headers=headers), {"error": message})

    def test_closed_reader_does_not_turn_into_an_error_response(self):
        handler_class = self.server.RequestHandlerClass
        body = json.dumps({"repo": "project", "action": "poll"}).encode()
        writes = []

        class Closed:
            def write(self, data):
                writes.append(data)
                raise ConnectionAbortedError(10053, "closed by the reader")

        handler = handler_class.__new__(handler_class)
        handler.server, handler.client_address = self.server, ("127.0.0.1", 0)
        handler.command, handler.path, handler.request_version = "POST", self.prefix + "watch", "HTTP/1.1"
        handler.requestline = "POST " + handler.path + " HTTP/1.1"
        handler.headers = HTTPMessage()
        for key, value in (self.headers | {"X-Quilt-Action": "watch", "Content-Length": str(len(body)),
                                           "Host": urlsplit(self.headers["Origin"]).netloc}).items():
            handler.headers[key] = value
        handler.rfile, handler.wfile = io.BytesIO(body), Closed()
        with patch("quilt.autowiki.poll", return_value={"state": "idle"}):
            handler.do_POST()
        self.assertEqual(len(writes), 1)

    def test_generated_files_remain_read_only(self):
        draft = self.draft() | {"text": "# Changed\n"}
        self.publish(self.name, "# API\n<!-- generated by an external tool -->\n\nCode.")
        self.assertNotIn("edit", self.page())
        self.request("edit", 403, data=draft)

    def test_custom_sections_group_related_articles_in_hub_order(self):
        self.publish(INDEX, "# Home\n\n## Recent changes\n[Sync](sync.md)\n[List](list.md)\n[End](end.md)\n")
        self.publish(".quilt/wiki/list.md", "# List\n<!-- quilt-section: Library -->\n")
        self.publish(".quilt/wiki/end.md", "# End\n<!-- quilt-section: Workflows -->\n")
        project, = self.request("index")
        self.assertEqual([(p["title"], p.get("group")) for p in project["pages"]], [
            ("Home", None), ("Sync", "Workflows"), ("End", "Workflows"), ("List", "Library")])

    def test_watcher_cannot_replace_human_edits(self):
        autowiki.enable(self.root)
        source = self.root / "example.js"
        source.write_text("// Keyboard: Press Enter to open Search.\n")
        name = autowiki.poll(self.root)["path"]
        draft = self.draft(name)
        self.assertNotIn("<!--", draft["text"])
        self.request("edit", data=draft | {"text": "# Keyboard\n\nA human correction.\n"})
        corrected = read_page(self.root, name)
        self.assertIn("A human correction.", corrected)
        source.write_text("// Keyboard: Press Ctrl+K to open Search.\n")
        autowiki.poll(self.root)
        self.assertEqual(read_page(self.root, name), corrected)
