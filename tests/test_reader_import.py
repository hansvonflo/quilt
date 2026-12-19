"""Import through a real reader server without loading any selected project code by default."""
from base64 import b64encode
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from zipfile import ZipFile

from quilt import settings
from quilt.setup import configure
from quilt.web import make_server


def selected(name, data):
    return {"name": name, "content": b64encode(data).decode("ascii")}


class ImportReader(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name).resolve()
        configure(self.root, standalone=True, local=True)
        self.server, url = make_server({"project": self.root})
        self.prefix = urlsplit(url).path + "api/"
        self.headers = {"Origin": "http://" + urlsplit(url).netloc, "Content-Type": "application/json",
                        "X-Quilt-Action": "import"}
        worker = threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.server.shutdown)
        self.docs = [selected("Search.md", b"# Search\n\nProject version: 1.3.0\n\nPress Ctrl+K to open Search.\n")]
        self.data = {"repo": "project", "action": "preview", "mode": "format", "files": self.docs}

    def request(self, data=None, status=200, *, route="import", headers=None):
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

    def test_format_does_not_read_project_and_preserves_import_marker_on_user_edit(self):
        with patch("quilt.discovery.sources", side_effect=AssertionError), \
                patch("quilt.pilot.snapshot", side_effect=AssertionError), \
                patch("quilt.factcheck.review", side_effect=AssertionError):
            preview = self.request(self.data)
            self.assertNotIn("findings", preview)
            page, = preview["pages"]
            target = self.root / page["path"]
            self.assertFalse(target.exists())
            save = self.data | {"action": "save", "confirmation": preview["confirmation"]}
            self.assertEqual(self.request(save)["saved"], [page["path"]])
            self.assertEqual(target.read_text("utf8"), page["text"])
            self.request(save, 409)
        draft = self.request(route="page?repo=project&path=" + page["path"])["edit"]
        self.assertNotIn("SHA-256", draft["text"])
        draft["text"] += "\nCorrection.\n"
        self.request({"repo": "project", "path": page["path"], **draft}, route="edit", headers={"X-Quilt-Action": "edit"})
        current = self.request(route="page?repo=project&path=" + page["path"])
        self.assertIn(page["digest"], current["text"])
        self.assertEqual(current["credits"], ["human"])
        self.assertNotIn("SHA-256", current["edit"]["text"])

    def test_review_is_separate_and_changed_evidence_requires_a_new_preview(self):
        manifest = self.root / "pyproject.toml"
        manifest.write_text('[project]\nversion = "1.0.0"\n', encoding="utf8")
        (self.root / "search.js").write_text('const searchShortcut = "Ctrl+K";\n', encoding="utf8")
        check = self.data | {"mode": "check"}
        preview = self.request(check)
        self.assertEqual(preview["pages"], self.request(self.data)["pages"])
        self.assertEqual([f["status"] for f in preview["findings"]], ["contradicted", "matched"])
        self.assertEqual(preview["findings"][0]["evidence"][0]["line"], 2)
        save = check | {"action": "save", "confirmation": preview["confirmation"]}
        manifest.write_text('[project]\nversion = "2.0.0"\n', encoding="utf8")
        self.assertEqual(self.request(save, 409)["error"], "changed")
        self.assertFalse((self.root / preview["pages"][0]["path"]).exists())
        save["confirmation"] = self.request(check)["confirmation"]
        path, = self.request(save)["saved"]
        self.assertIn("Project version: 1.3.0", (self.root / path).read_text("utf8"))

    def test_confirmation_binds_input_and_mode_without_trusting_a_path_from_the_client(self):
        confirmation = self.request(self.data)["confirmation"]
        save = self.data | {"action": "save", "confirmation": confirmation}
        self.request(save | {"files": [selected("Search.md", b"A different body")]}, 409)
        self.request(save | {"mode": "check"}, 409)
        self.request(self.data | {"action": "save"}, 400)
        self.request(self.data | {"mode": "convert"}, 400)
        self.request(self.data | {"path": "docs/override.md"}, 400)
        for name in ("../outside.md", "src\\doc.md", "/home/doc.md", "X:doc.md"):
            self.request(self.data | {"files": [selected(name, b"unsafe")]}, 409)
        self.request(self.data | {"files": [{"name": "doc.md", "content": "invalid!"}]}, 409)
        self.request(self.data | {"files": [selected("doc.md", b"\xff")]}, 400)
        self.assertFalse((self.root / ".quilt/wiki/import-search.md").exists())

    def test_confluence_export_archive(self):
        stream = BytesIO()
        with ZipFile(stream, "w") as archive:
            archive.writestr("Guide/Page.html", '<h1 id="title-text">Welcome</h1><div id="main-content"><p>Use <b>Save</b>.</p></div>')
            archive.writestr("Guide/Secret Santa.html", "<p>Skipped by name.</p>")
        docs = [selected("Export.zip", stream.getvalue())]
        self.request(self.data | {"files": docs + self.docs}, 409)
        preview = self.request(self.data | {"files": docs})
        self.assertIn("**Save**", preview["pages"][0]["text"])
        self.assertEqual(preview["pages"][0]["title"], "Welcome")
        self.assertTrue(any("Guide/Secret Santa.html" in note for note in preview["warnings"]), preview["warnings"])
        bad = self.request(self.data | {"files": self.docs + [selected("Setup.md", b'password: "changeme"\n')]}, 409)
        self.assertTrue(bad["detail"].startswith("Setup.md: "), bad)

    def test_only_the_local_reader_can_import_and_docs_only_has_no_check_or_watch(self):
        for headers in ({"Origin": "null"}, {"Host": "invalid.local"}, {"Sec-Fetch-Site": "cross-site"},
                        {"Content-Type": "text/plain"}, {"X-Quilt-Action": "edit"}):
            self.request(self.data, 403, headers=headers)
        config = settings.load(self.root)
        config["exclude"] = ["**"]
        (self.root / settings.PATH).write_text(settings.encode(config), encoding="utf8")
        project, = self.request(route="index")
        self.assertTrue(project["docsOnly"] and project["canImport"])
        self.assertNotIn("watch", project)
        self.request(self.data)
        self.request(self.data | {"mode": "check"}, 403)
        self.request({"repo": "project", "action": "enable"}, 400, route="watch", headers={"X-Quilt-Action": "watch"})
        with patch("quilt.web.changes_and_commits", side_effect=AssertionError):
            self.assertFalse(self.request(route="activity")[0]["pending"])
        with patch("quilt.pilot.snapshot", side_effect=AssertionError):
            self.request(status=403, route="status?repo=project")
        config["allow"] = ["read"]
        (self.root / settings.PATH).write_text(settings.encode(config), encoding="utf8")
        self.assertFalse(self.request(route="index")[0]["canImport"])
        self.request(self.data, 403)
