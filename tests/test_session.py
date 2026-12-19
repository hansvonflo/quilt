import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.client import HTTPConnection
from urllib.parse import urlsplit

from quilt import autowiki, session
from quilt.web import make_server


class NewSession(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        base = Path(work.name).resolve()
        self.root = base / "one" / "Quilt"
        self.other = base / "two" / "Quilt"
        for root in (self.root, self.other):
            root.mkdir(parents=True)
            (root / "app.js").write_text("function openSearch() {}\n")
            (root / "README.md").write_text("# Search shortcut\n\nREADME only.")
            (root / ".codex").mkdir()
            (root / ".codex/hooks.json").write_text("{}")
            session.approve(root)
            self.assertEqual((root / ".codex/hooks.json").read_text(), "{}")
            self.assertFalse((root / "AGENTS.md").exists())
            self.assertFalse((root / ".gitignore").exists())
            self.assertFalse((root / ".codex/config.toml").exists())
        self.task = "Show the shortcut next to Search."

    def test_isolated_wiki_only_even_if_guides_or_links_are_available(self):
        for root, chord in ((self.root,"F8"),(self.other,"F9")):
            (root / "app.js").write_text("// Search shortcut: Open Search with " + chord + ".\n")
            self.assertEqual(autowiki.poll(root)["revision"], 1)
        with patch("quilt.dependencies.report", side_effect=AssertionError), \
                patch("quilt.settings.guide_paths", side_effect=AssertionError):
            data = session.prepare(self.root, self.task)
            self.assertEqual(data["wiki"], [dict(title="Search shortcut", path=".quilt/wiki/search-shortcut.md",
                                                  excerpt="Open Search with F8.")])
            (self.root / data["wiki"][0]["path"]).unlink()
            self.assertEqual(session.prepare(self.root, self.task)["wiki"], [])
            self.assertIn("F9", str(session.prepare(self.other, self.task)))
            self.assertEqual(session.prepare(self.other, "Render an invoice")["wiki"], [])
        with self.assertRaises(ValueError):
            session.prepare(self.root.parent, self.task)

    def test_reader_watch_is_scoped_and_can_be_paused(self):
        server, url = make_server({"Quilt": self.root})
        self.addCleanup(server.server_close)
        worker = threading.Thread(target=server.serve_forever,args=(.01,),daemon=True)
        worker.start()
        self.addCleanup(worker.join,2)
        self.addCleanup(server.shutdown)
        parsed = urlsplit(url)
        def post(action, *, origin="http://" + parsed.netloc):
            c = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                c.request("POST", parsed.path + "api/watch", json.dumps(dict(repo="Quilt",action=action)),
                          {"Content-Type":"application/json","Origin":origin,"X-Quilt-Action":"watch"})
                r = c.getresponse()
                return r.status, json.loads(r.read())
            finally:
                c.close()
        (self.root / "app.js").write_text("// Search shortcut: Press F8 for Search.\n")
        self.assertEqual(post("poll",origin="null")[0],403)
        self.assertEqual(post("poll")[1]["state"],"created")
        self.assertFalse(post("disable")[1]["enabled"])
        (self.root / "app.js").write_text("// Search shortcut: Press F1 for Search.\n")
        self.assertEqual(post("poll")[1]["state"],"off")
        self.assertEqual(post("enable")[1]["state"],"watching")
        self.assertEqual(autowiki.status(self.other)["revision"],0)

    def test_relevant_excerpts_only_decisions_for_why_and_one_read_per_page(self):
        from unicodedata import normalize
        from quilt import context
        wiki = self.root / ".quilt/wiki"
        wiki.mkdir(parents=True, exist_ok=True)
        pages = {
            "search-shortcut.md": "# Search shortcut\n\nPress Ctrl+K to open Search. The hint Ctrl+K is shown next "
                                  "to the search field.\n\n## Decision\n\nUsers did not find the search box without "
                                  "a visible keyboard hint.\n",
            "search-index.md": "# Search index\n\nThe reader keeps a disposable SQLite index. It refreshes on "
                               "every query with content hashes.\n",
            "release-notes.md": "# Release notes\n\nWe renamed the shortcut for export and moved the search box.\n",
            "invoice-settings.md": "# Invoice settings\n\nInvoices use the company address from the settings "
                                   "page and are rendered as PDF.\n",
            "tastenkuerzel.md": "# Tastenkürzel für die Suche\n\nStrg+K öffnet die Suche. Das Kürzel steht neben "
                                "dem Suchfeld, damit Nutzer es finden.\n\n## Entscheidung\n\nWir zeigen das Kürzel "
                                "dauerhaft an, weil Nutzer die Suche sonst übersehen.\n",
            "datenexport.md": "# Datenexport\n\nDer Export schreibt CSV-Dateien mit Semikolon für Excel.\n",
            "strassen.md": "# Straßenverzeichnis\n\n" + "Die Straße heißt Große Straße. " * 30
                           + "Das Zielwort Postleitzahl steht hier. " + "Weiter geht es mit Text. " * 10 + "\n",
        }
        for name, text in pages.items():
            (wiki / name).write_text(text, encoding="utf-8")
        (wiki / "groesse.md").write_bytes(normalize("NFD", "# Größenänderung\n\nDie Größenänderung erfolgt "
                                                           "beim Import.\n").encode())
        def first(task):
            rows = session.prepare(self.root, task)["wiki"]
            return (rows[0]["path"].removeprefix(".quilt/wiki/"), rows[0]["excerpt"]) if rows else None
        with patch("quilt.context._read", wraps=context._read) as read:
            self.assertIn("Ctrl+K", first(self.task)[1])
            self.assertEqual(read.call_count, len(pages) + 1)
        for task in ("Make it faster", "Add dark mode", "Rename the user avatar upload button"):
            self.assertEqual(session.prepare(self.root, task)["wiki"], [], task)
        self.assertEqual(first("Render an invoice as PDF")[0], "invoice-settings.md")
        self.assertIn("did not find the search box", first("Why do we show the search shortcut hint?")[1])
        self.assertIn("übersehen", first("Warum steht das Kürzel neben dem Suchfeld?")[1])
        self.assertEqual(first("Kürzel")[0], "tastenkuerzel.md")
        self.assertEqual(first("Exportformat für Excel ändern")[0], "datenexport.md")
        self.assertEqual(first("Größenänderung prüfen")[0], "groesse.md")
        path, excerpt = first("Postleitzahl im Straßenverzeichnis")
        self.assertEqual(path, "strassen.md")
        self.assertIn("Postleitzahl", excerpt)
        self.assertIn(excerpt.split()[0], ("…Die", "…Straße", "…heißt", "…Große"))
