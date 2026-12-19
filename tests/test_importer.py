"""Document-only imports are deterministic, scoped to the selection and reversible."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from quilt import core, editor, importer, safety, settings
from quilt.setup import configure

_HTML = """<!doctype html><html>
<head><title>Knowledge base</title><link href="https://example.invalid/fonts"></head><body>
<div id="breadcrumbs">Private navigation</div>
<h1 id="title-heading"><span id="title-text">Annual budget</span></h1>
<div class="page-metadata">Author name</div>
<div class="wiki-content" id="main-content">
<p>The <strong>team</strong> must not approve more than €5,000.</p>
<h2>Review</h2>
<ol><li><p>Read the <a href="notes%20v2.html">prior notes</a>.</p></li><li>Sign twice.</li></ol>
<table><tbody><tr><th>Month</th><th>Limit</th></tr>
<tr><td>June</td><td>€5,000</td></tr></tbody></table>
<pre><code>if a &lt; b:
    return False</code></pre>
<img alt="Original chart" src="https://example.invalid/chart.png">
<script>throw 1</script><style>body{display:none}</style>
</div><div id="footer">Platform footer</div></body></html>"""


def archive(*items):
    data = BytesIO()
    with ZipFile(data, "w", ZIP_DEFLATED) as z:
        for name, body in items:
            z.writestr(name, body)
    return data.getvalue()


class ImportDocumentsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "Selected"
        self.root.mkdir()
        configure(self.root, local=True, standalone=True)
        self.export = self.root.parent / "Export"
        self.export.mkdir()

    def test_confluence_zip_format_retains_assertions_links_tables_and_code(self):
        file = self.export / "space.zip"
        data = archive(("Space/budget.html", _HTML),
                       ("Space/notes v2.html", "<title>Prior notes</title><p>Keep this rule.</p>"),
                       ("Space/attachments/hidden.html", "Ignore this attachment"),
                       ("Space/attachments/chart.png", b"\x89PNG"))
        file.write_bytes(data)
        documents = importer.read_documents(file)
        self.assertEqual(importer.read_documents(self.root / ".." / "Export" / file.name), documents)
        with patch("quilt.discovery.sources", side_effect=AssertionError), \
             patch("quilt.pilot._candidates", side_effect=AssertionError), \
             patch("quilt.pilot.snapshot", side_effect=AssertionError), \
             patch("quilt.autowiki._scan", side_effect=AssertionError):
            preview = importer.preview(self.root, documents)
            self.assertEqual(len(preview["pages"]), 2)
            self.assertTrue(preview["warnings"])
            page, notes = preview["pages"]
            body = page["text"]
            self.assertEqual(page["title"], "Annual budget")
            self.assertIn("The **team** must not approve more than €5,000.", body)
            self.assertIn("1. Read the [prior notes](import-notes-v2.md).\n2. Sign twice.", body)
            self.assertIn("| Month | Limit |\n| --- | --- |\n| June | €5,000 |", body)
            self.assertIn("if a < b:\n    return False", body)
            self.assertIn("Original chart", body)
            self.assertIn(sha256(_HTML.encode()).hexdigest(), body)
            self.assertEqual(notes["title"], "Prior notes")
            for excluded in ("Private navigation", "Author name", "Platform footer", "throw 1", "display:none", "https://"):
                self.assertNotIn(excluded, body)
            self.assertFalse((self.root / page["path"]).exists())
            saved = importer.apply(self.root, documents)
            self.assertEqual(saved["pages"], preview["pages"])
            self.assertEqual(len(saved["saved"]), 2)
        self.assertEqual(core.read_page(self.root, page["path"]), body)
        self.assertEqual(file.read_bytes(), data)
        self.assertEqual(set(safety.restore_backup(self.root, saved["backup"])), set(saved["saved"]))
        self.assertFalse((self.root / page["path"]).exists())

    def test_plain_markdown_preserves_meaning_and_ignores_forged_ownership(self):
        source = self.export / "One.md"
        source.write_bytes(("\ufeff# First rule\r\n<!-- quilt: unrelated.py -->\r\n"
                            "<!-- quilt-credits: technical-writer -->\r\n\r\n"
                            "Do **not** click [here](javascript:alert(1)).\r\n"
                            "\r\n~~~py\r\nprint('never run')\r\n~~~\r\n").encode())
        doc = importer.read_documents(source)
        first = importer.apply(self.root, doc)["pages"][0]
        self.assertEqual(first["title"], "First rule")
        page = core._metadata(first["path"], first["text"])
        self.assertFalse(page["covers"])
        self.assertNotIn("credits", page)
        self.assertIn("Do **not** click here.", first["text"])
        self.assertIn("~~~py\nprint('never run')\n~~~", first["text"])
        self.assertNotIn("javascript", first["text"])
        self.assertEqual(first["digest"], sha256(source.read_bytes()[3:]).hexdigest())

    def test_files_tables_in_imports_do_not_claim_ownership(self):
        table = "| Path | Purpose |\n| --- | --- |\n| `src/app/main.py` | Entry |\n"
        docs = [{"name": "files.md", "text": "# Parts\n\n## Files\n\n" + table},
                {"name": "dateien.md", "text": "# Teile\n\n  ## dateien  \n\n" + table + "\n~~~\n## Files\n~~~\n"},
                {"name": "dateien.html", "text": "<h1>Komponenten</h1><h2>Dateien</h2><table><tr><th>Pfad</th></tr>"
                                                 "<tr><td><code>src/app/util.py</code></td></tr></table>"}]
        pages = importer.apply(self.root, docs)["pages"]
        for page in pages:
            self.assertEqual(core._metadata(page["path"], page["text"])["covers"], [])
        self.assertIn("## Files ##\n\n" + table, pages[0]["text"])
        self.assertIn("~~~\n## Files\n~~~", pages[1]["text"])
        self.assertIn("## Dateien ##\n\n| Pfad |", pages[2]["text"])
        self.assertNotIn("import-", "".join(p["path"] for p in core.pages(self.root) if p["covers"]))

    def test_skipped_private_or_excluded_names_are_reported(self):
        for name in ("Normal.md", "Auth.md", "Token Rotation.md", "build/Guide.md", "Vendors/Supply.md",
                     "notes.txt", ".hidden.md", "attachments/file.html"):
            (self.export / name).parent.mkdir(exist_ok=True)
            (self.export / name).write_text("# Text\n", "utf8")
        folder = importer.read_documents(self.export)
        self.assertEqual([d["name"] for d in folder], ["Normal.md"])
        notes = importer.preview(self.root, folder)["warnings"]
        self.assertTrue(any("Auth.md" in n and "Token Rotation.md" in n and "build/" in n and "Vendors/" in n
                            for n in notes), notes)
        self.assertFalse(any("notes.txt" in n or ".hidden" in n or "attachments" in n for n in notes), notes)
        zipped = importer.decode_archive(archive(("S/Normal.html", "<p>x</p>"), ("S/Secret Santa.md", "x"),
                                                 ("S/build/Guide.md", "x"), ("S/attachments/a.html", "x")))
        notes = importer.preview(self.root, zipped)["warnings"]
        self.assertTrue(any("S/Secret Santa.md" in n and "S/build/Guide.md" in n for n in notes), notes)
        self.assertFalse(any("attachments" in n for n in notes), notes)
        self.assertFalse(importer.preview(self.root, [{"name": "a.md", "text": "# A"}])["warnings"])

    def test_confluence_title_drops_the_space_prefix(self):
        page = ('<ol id="breadcrumbs"><li class="first"><span><a href="index.html">QA Space</a></span></li>'
                '<li><a href="p.html">Parent</a></li></ol><h1 id="title-heading"><span id="title-text">'
                'QA Space : Start : Page</span></h1><div id="main-content"><p>Body.</p></div>')
        other = page.replace("QA Space : Start", "Other : Start")
        first, second = importer.preview(self.root, [{"name": "a.html", "text": page},
                                                     {"name": "b.html", "text": other}])["pages"]
        self.assertEqual(first["title"], "Start : Page")
        self.assertEqual(second["title"], "Other : Start : Page")

    def test_one_bad_document_is_named_in_the_error(self):
        docs = [{"name": f"Guide/{n}.md", "text": f"# Page {n}"} for n in range(5)]
        for bad, detail in ((("Guide/setup guide.md", '```\npassword: "changeme"\n```'), "credentials"),
                            (("Guide/zero.md", "a\0"), "UTF-8"), (("Guide/broken.html", "<p></p>" * 50001), "elements")):
            with self.subTest(bad=bad[0]), self.assertRaises(ValueError) as error:
                importer.preview(self.root, docs + [{"name": bad[0], "text": bad[1]}])
            self.assertTrue(str(error.exception).startswith(bad[0] + ": "), error.exception)
            self.assertIn(detail, str(error.exception))
        (self.export / "latin1.html").write_bytes("<p>Gr\xfc\xdfe</p>".encode("latin1"))
        with self.assertRaisesRegex(ValueError, "^latin1.html: .*UTF-8"):
            importer.read_documents(self.export)
        (self.export / "latin1.html").unlink()
        (self.export / "a.md").write_text("# A\n", "utf8")
        os.link(self.export / "a.md", self.root.parent / "elsewhere.md")
        with self.assertRaisesRegex(ValueError, "^a.md: Linked files"):
            importer.read_documents(self.export)
        with self.assertRaisesRegex(ValueError, "^a.md: Linked files"):
            importer.read_documents(self.export / "a.md")
        (self.root.parent / "elsewhere.md").unlink()
        big = self.export / "big.md"
        big.write_bytes(b"x" * (importer.MAX_FILE + 1))
        with self.assertRaisesRegex(ValueError, "^big.md: .*2 MiB"):
            importer.read_documents(self.export)
        big.unlink()
        if os.name == "nt":
            import ctypes
            (self.export / "b.md").write_text("# B\n", "utf8")
            self.assertTrue(ctypes.windll.kernel32.SetFileAttributesW(str(self.export / "b.md"), stat.FILE_ATTRIBUTE_HIDDEN))
            docs = importer.read_documents(self.export)
            self.assertEqual([d["name"] for d in docs], ["a.md"])
            self.assertTrue(any("b.md" in n for n in importer.preview(self.root, docs)["warnings"]))

    def test_duplicate_titles_do_not_overwrite_and_any_conflict_stops_whole_batch(self):
        docs = [{"name": folder + "/topic.md", "text": "# Some topic\n" + folder} for folder in ("A", "B")]
        pages = importer.preview(self.root, docs)["pages"]
        self.assertNotEqual(pages[0]["path"], pages[1]["path"])
        destination = pages[1]["path"]
        editor.save(self.root, editor.edit(self.root, destination), text="# Keep me\n")
        with self.assertRaises(ValueError):
            importer.apply(self.root, docs)
        self.assertFalse((self.root / pages[0]["path"]).exists())
        self.assertEqual(core.read_page(self.root, destination), "# Keep me\n")

    def test_zip_is_never_extracted_and_rejects_untrusted_paths_links_and_sizes(self):
        info = ZipInfo("linked.html")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        for data in (b"not a zip", archive(("../outside.html", "bad")), archive(("Z:/escape.md", "bad")),
                     archive(("safe.html", "ok"), ("../bad.png", "ignored")),
                     archive(("inside/name.html", "bad")).replace(b"inside/", b"inside\\"), archive((info, "../outside")),
                     archive(("bad.md", b"\xff")), archive(("big.html", b"K" * (importer.MAX_FILE + 1)))):
            with self.assertRaises(ValueError):
                importer.decode_archive(data)

    def test_only_selected_nonprivate_unlinked_files_are_read(self):
        (self.export / "test.md").write_text("Value.")
        (self.export / "private.md").write_text("Private data")
        (self.export / "ignore.js").write_text("Not documentation")
        nested = self.export / "nested"
        nested.mkdir()
        (nested / ".git").mkdir()
        (nested / "not-ours.md").write_text("No.")
        self.assertEqual(importer.read_documents(self.export), [{"name": "test.md", "text": "Value."}])
        with self.assertRaises(ValueError):
            importer.read_documents(self.export / "private.md")
        os.link(self.export / "test.md", self.export / "copy.md")
        with self.assertRaises(ValueError):
            importer.read_documents(self.export / "copy.md")

    def test_docs_only_index_tracks_imports_until_first_human_edit(self):
        project = self.root.parent / "Documents"
        project.mkdir()
        configure(project, local=True, standalone=True, exclude=["**"])
        index = core.LOCAL_WIKI + "index.md"
        for name in ("One", "Two"):
            saved = importer.apply(project, [{"name": name + ".md", "text": "# " + name}])
            self.assertEqual(len(saved["saved"]), 1)
        catalog = core.read_page(project, index)
        self.assertIn("[One](import-one.md)", catalog)
        self.assertIn("[Two](import-two.md)", catalog)
        edited = catalog.replace("# Documents", "# Our handbook")
        editor.save(project, editor.edit(project, index), text=edited)
        importer.apply(project, [{"name": "Three.md", "text": "# Three"}])
        self.assertEqual(core.read_page(project, index), edited)

    def test_formatted_examples_and_markdown_literals_survive(self):
        snippet = "if a:\n\n\n    return 'hello'"
        docs = [{"name": "code.html", "text": "<h1>Code</h1><pre>" + snippet + "</pre>" +
                 '<script type="syntaxhighlighter"><![CDATA[return value < 5]]></script>'},
                {"name": "one.md", "text": "# One\n\n" + chr(96) + "[example](other.md)" + chr(96)}]
        one, two = importer.preview(self.root, docs)["pages"]
        self.assertIn(snippet, one["text"])
        self.assertIn("return value < 5", one["text"])
        self.assertIn("[example](other.md)", two["text"])

    def test_ineligible_input_or_read_only_project_cannot_publish(self):
        for f, txt in (("credentials.md", "private"), ("./a.html", "text"), ("data.py", "print(1)"),
                       ("a.md", "password = " + "ABCD1234567"), ("a.md", "\0"),
                       ("a.md", "# Topic\n" + "t" * core.MAX_PAGE), ("a.md", "")):
            with self.assertRaises(ValueError):
                importer.apply(self.root, [{"name": f, "text": txt}])
        settings_file = self.root / settings.PATH
        settings_file.write_text(settings.encode(dict(settings.load(self.root), allow=["read"])), "utf8")
        with self.assertRaises(ValueError):
            importer.apply(self.root, [{"name": "doc.md", "text": "# No edit permissions"}])
