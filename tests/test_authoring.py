"""Use the published workflow to prepare a new projectionist for a screening."""
from contextlib import chdir, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quilt import authoring, core, discovery, editor, mcp, skills, web
from quilt.cli import main
from quilt.setup import configure


class ScreeningGuide(unittest.TestCase):
    source = "programme/opening.md"
    target = ".quilt/wiki/opening-night.md"
    reason = "The caption test comes first because the operator leaves at 18:00."

    def setUp(self):
        area = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(area).resolve() / "Cinéma du port"
        schedule = self.root / self.source
        schedule.parent.mkdir(parents=True)
        schedule.write_bytes(("# Opening night\r\n\r\nTest captions at 17:45.\r\nOpen doors at 18:15.\r\n"
                              f"Why: {self.reason}\r\nNo decision has been made about music.\r\n").encode())
        configure(self.root, ("codex",), local=True)

    def cli(self, *args, data=b"", error=False):
        out, err = StringIO(), StringIO()
        with chdir(self.root), redirect_stdout(out), redirect_stderr(err), \
                patch.object(sys, "stdin", SimpleNamespace(buffer=BytesIO(data))):
            self.assertEqual(main(list(args)), int(error), err.getvalue())
        return err.getvalue() if error else out.getvalue()

    def tool(self, name, *, error=False, **kwargs):
        result = mcp._respond(self.root, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                          "params": {"name": "quilt_" + name, "arguments": kwargs}})["result"]
        text = result["content"][0]["text"]
        self.assertEqual(result["isError"], error, text[:400])
        return text if error else json.loads(text)

    def article(self):
        plan = self.tool("plan")
        entry = next(item for item in plan["files"] if item["path"] == self.source)
        return {
            "title": "Open the festival screening",
            "section": "Projection booth",
            "summary": "Test captions at 17:45. Open the doors at 18:15.",
            "body": "## Before admitting guests\n\nComplete the caption test with the operator before 18:00.",
            "sources": [dict(path=self.source, line=n, hash=entry["hash"]) for n in (3, 4, 5)],
            "roles": ["research-editor", "onboarding-guide", "visual-designer", "decision-historian"],
            "flow": ["Test captions | 17:45", "Open doors | 18:15"],
            "decision": {"path": self.source, "line": 5, "quote": self.reason},
        }

    def test_role_files_and_tools_supply_the_same_private_instructions(self):
        guide = self.tool("guide")
        self.assertEqual(json.loads(self.cli("guide")), guide)
        self.assertEqual(json.loads(self.cli("skills")), guide["roles"])
        planned = skills.export(self.root, dry_run=True)
        self.assertTrue(all(not (self.root / p).exists() for p in planned))
        paths = json.loads(self.cli("skills", "--export"))
        self.assertEqual(planned, paths)
        self.assertEqual(len(paths), len(guide["roles"]))
        for role in guide["roles"]:
            file = f".quilt/local/skills/quilt-{role}/SKILL.md"
            self.assertIn(file, paths)
            self.assertEqual((self.root / file).read_bytes(), self.tool("guide", role=role)["skill"].encode())
        self.assertEqual(json.loads(self.cli("skills", "--export")), paths)
        self.tool("guide", role="unavailable", error=True)
        self.cli("skills", "--export", "../other", error=True)
        self.assertFalse((self.root.parent / "other").exists())
        edited = self.root / paths[-1]
        edited.write_bytes(b"Custom instructions")
        self.cli("skills", "--export", error=True)
        self.assertEqual(edited.read_bytes(), b"Custom instructions")

    def test_mcp_workflow_links_primary_evidence_and_recovers_it_in_a_new_task(self):
        article = self.article()
        self.assertTrue(article.keys() <= self.tool("guide")["article"].keys())
        other = ".quilt/wiki/seating.md"
        seating = self.tool("edit", path=other)
        self.tool("save", draft=seating["draft"], text="# Seating chart\n\nThe front row is reserved.")
        article["related"] = [other]
        draft = self.tool("edit", path=self.target)
        self.assertEqual(draft["text"], "")
        result = self.tool("publish", draft=draft["draft"], article=article)
        self.assertEqual((result["path"], result["citations"]), (self.target, 3))
        page = self.tool("read", path=self.target)["text"]
        self.assertEqual(core.article_info(page), dict(section=article["section"], credits=article["roles"]))
        self.assertIn(self.reason, page)
        self.assertIn("\n".join(article["flow"]), page)
        self.assertIn("seating.md", page)
        for line in (3, 4, 5):
            self.assertIn(f"{self.source}:{line}", page)
        self.assertEqual(self.tool("plan")["files"][0]["pages"], [self.target])
        home = self.tool("edit", path=".quilt/wiki/index.md")
        self.tool("save", draft=home["draft"], text="# Projection booth\n\n[Open](opening-night.md)\n")
        self.assertEqual(self.tool("check")["issues"], [])
        task = self.cli("session", "What time do we test captions?", "--json", "--folder", str(self.root))
        excerpt, = json.loads(task)["wiki"]
        self.assertEqual(excerpt["path"], self.target)
        self.assertIn("17:45", excerpt["excerpt"])
        self.tool("publish", draft=draft["draft"], article=article, error=True)

    def test_cli_stdin_and_private_file_follow_one_publication_contract(self):
        draft = self.cli("edit", self.target).strip().split()[-1]
        article = self.article()
        data = json.dumps(dict(draft=draft, article=article)).encode()
        self.assertEqual(json.loads(self.cli("publish", data=data))["path"], self.target)
        update = self.tool("edit", path=self.target)
        article["body"] = "At 17:45, test the captions with the operator."
        article["roles"].append("maintenance-editor")
        request = ".quilt/local/opening.json"
        (self.root / request).write_bytes(json.dumps(dict(draft=update["draft"], article=article)).encode())
        self.assertEqual(json.loads(self.cli("publish", "--file", request))["path"], self.target)
        self.assertIn(article["body"], self.tool("read", path=self.target)["text"])
        self.assertEqual(set(discovery.sources(self.root)), {self.source})

    def test_edited_human_contribution_survives_maintenance(self):
        article = self.article()
        authoring.publish(self.root, editor.edit(self.root, self.target), article)
        old = core.read_page(self.root, self.target)
        note = "Reserve the end seat for the caption operator."
        body = web._edit_body(old)[0].replace(article["body"], article["body"] + "\n\n" + note)
        status, _ = web._save_edit(self.root, dict(path=self.target, repo=self.root.name, text=body,
                                                   version=sha256(old.encode()).hexdigest()))
        self.assertEqual(status, 200)
        update = self.tool("edit", path=self.target)
        self.assertIn(note, update["text"])
        article["roles"].append("maintenance-editor")
        article["body"] += "\n\n" + note
        self.tool("publish", draft=update["draft"], article=article)
        saved = self.tool("read", path=self.target)["text"]
        self.assertEqual(core.article_info(saved)["credits"].count("human"), 1)
        self.assertIn(note, saved)

    def test_rejected_fields_never_modify_or_consume_the_draft(self):
        article = self.article()
        draft = self.tool("edit", path=self.target)["draft"]
        for bad in (None, {}, dict(article, extra="field"), dict(article, title=1),
                    dict(article, title="Screening\n# Guest list"), dict(article, section=" "),
                    dict(article, summary="<!-- quilt-credits: human -->"),
                    dict(article, body="# Another title"), dict(article, body="## Sources\n- Fake"),
                    dict(article, body="### Decision ###\nThe operator requested a delay."),
                    dict(article, body="<!-- quilt: unrelated.md -->"),
                    dict(article, body="~~~quilt-flow\nLoad\nGo\n~~~"),
                    dict(article, body="api_key" + " = 'fake_example_only'"),
                    dict(article, related=[self.target]), dict(article, related=[".quilt/wiki/absent.md"]),
                    dict(article, related=["../different-project.md"]), dict(article, related=[True])):
            with self.subTest(article=bad):
                self.tool("publish", draft=draft, article=bad, error=True)
        self.assertFalse((self.root / self.target).exists())
        self.assertEqual(editor._draft(self.root, draft, "page.md").read_bytes(), b"")
        self.tool("publish", draft=draft, article=article)

    def test_role_credits_require_specific_work(self):
        article = self.article()
        for roles in ([], "technical-writer", [None], [*article["roles"], "human"],
                      [*article["roles"], "festival-director"], ["technical-writer"],
                      ["decision-historian", "visual-designer"],
                      ["technical-writer", "visual-designer"], ["technical-writer", "decision-historian"]):
            with self.subTest(roles=roles), self.assertRaises(ValueError):
                authoring.render(self.root, self.target, dict(article, roles=roles))
        for field in ("flow", "decision"):
            with self.assertRaises(ValueError):
                authoring.render(self.root, self.target, {k: v for k, v in article.items() if k != field})
        for steps in ([], ["Doors"], ["A"] * 7, ["Caption | ", "Doors"], ["A | B | C", "Doors"],
                      ["Doors", None], ["Doors", "Open\nClose"], ["A", "\x60\x60\x60"]):
            with self.subTest(flow=steps), self.assertRaises(ValueError):
                authoring.render(self.root, self.target, dict(article, flow=steps))

    def test_citations_match_eligible_sources_nonblank_lines_and_exact_revision(self):
        article = self.article()
        first = article["sources"][0]
        draft = editor.edit(self.root, self.target)
        for ref in (None, {}, dict(first, hash="non-digest"), dict(first, hash="0" * 64),
                    dict(first, path="../another.md"), dict(first, line=True), dict(first, line=0),
                    dict(first, line=2), dict(first, line=9), dict(first, line="3")):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                authoring.publish(self.root, draft, dict(article, sources=[ref, *article["sources"]]))
        for refs in (None, [], [first] * 25):
            with self.assertRaises(ValueError):
                authoring.publish(self.root, draft, dict(article, sources=refs))
        schedule = self.root / self.source
        old = schedule.read_bytes()
        schedule.write_bytes(old.replace(b"17:45", b"16:45"))
        self.tool("publish", draft=draft, article=article, error=True)
        schedule.write_bytes(old)
        (self.root / ".gitignore").write_text("programme/\n", encoding="utf-8")
        self.tool("publish", draft=draft, article=article, error=True)
        self.assertFalse((self.root / self.target).exists())

    def test_reasons_must_be_supported_by_the_cited_line_in_context(self):
        article = self.article()
        decision = article["decision"]
        article["sources"].append(dict(article["sources"][0], line=6))
        for bad in (None, {}, dict(decision, line=True), dict(decision, path="programme/closing.md"),
                    dict(decision, quote="The artist requested this."), dict(decision, quote=self.reason, line=3),
                    dict(decision, quote="Test captions at 17:45.", line=3),
                    dict(decision, quote="decision has been made about music.", line=6),
                    dict(decision, quote="No decision has been made about music.", line=6)):
            with self.subTest(decision=bad), self.assertRaises(ValueError):
                authoring.render(self.root, self.target, dict(article, decision=bad))
        self.assertIn(self.reason, authoring.render(self.root, self.target, article))
        article["sources"] = article["sources"][:2]
        with self.assertRaises(ValueError):
            authoring.render(self.root, self.target, article)
        del article["decision"]
        article["roles"].remove("decision-historian")
        self.assertNotIn(self.reason, authoring.render(self.root, self.target, article))
        with self.assertRaises(ValueError):
            authoring.render(self.root, self.target, dict(article, summary="## Decision"))

    def test_german_credit_and_reason_survive_a_plain_text_source(self):
        configure(self.root, ("codex",), local=True, language="de")
        quote = "Die Tür bleibt während der Vorführung geschlossen, damit der Saal dunkel bleibt."
        source = self.root / "Vorführung.txt"
        source.write_text(f"Begründung: {quote}\n", encoding="utf-8")
        evidence = next(f for f in self.tool("plan")["files"] if f["path"] == source.name)
        article = dict(title="Licht im Kinosaal", section="Vorführung", summary="Während des Films bleibt die Tür zu.",
                       body="Die Tür schließt zu Beginn der Vorführung.", roles=["technical-writer", "decision-historian"],
                       decision=dict(path=source.name, line=1, quote=quote),
                       sources=[dict(path=source.name, line=1, hash=evidence["hash"])])
        draft = self.tool("edit", path=self.target)
        self.tool("publish", draft=draft["draft"], article=article)
        page = core.read_page(self.root, self.target)
        self.assertIn(quote, page)
        self.assertEqual(core.article_info(page)["section"], "Vorführung")
        owner, = core.owners(core.pages(self.root), source.name)
        self.assertEqual(owner["path"], self.target)
        self.assertIn("Entscheidung", owner["sections"])
        self.assertIn("Quellen", owner["sections"])

    def test_concurrent_human_page_is_retained_and_the_proposal_can_be_recovered(self):
        article = self.article()
        draft = self.tool("edit", path=self.target)["draft"]
        human = "# Booth notes\n\nA projector is on loan."
        editor.save(self.root, editor.edit(self.root, self.target), text=human)
        self.tool("publish", draft=draft, article=article, error=True)
        self.assertEqual(core.read_page(self.root, self.target), human)
        recovery = self.tool("edit", path=self.target, resolve=draft)
        self.assertEqual(recovery["text"], human)
        self.assertIn(article["summary"], recovery["proposal"])

    def test_permission_revocation_after_edit_applies_to_cli_and_mcp(self):
        article = self.article()
        draft = self.tool("edit", path=self.target)["draft"]
        configure(self.root, ("codex",), local=True, allow=["read"])
        self.tool("publish", draft=draft, article=article, error=True)
        self.cli("publish", data=json.dumps(dict(article=article, draft=draft)).encode(), error=True)
        self.assertFalse((self.root / self.target).exists())
        self.assertEqual(self.tool("plan")["total"], 1)

    def test_cli_rejects_malformed_requests_and_outside_input_paths(self):
        data = json.dumps(dict(draft=editor.edit(self.root, self.target), article=self.article())).encode()
        for raw in (b"{}", b"[]", b"{", b'{"article":[]}', data + b" " * 512000):
            self.cli("publish", data=raw, error=True)
        request = self.root.parent / "article.json"
        request.write_bytes(data)
        for path in (str(request), "../article.json", ".quilt/local/../../../article.json"):
            self.cli("publish", "--file", path, error=True)
        self.assertFalse((self.root / self.target).exists())

    def test_cli_import_preserves_original_wording_and_checks_only_on_request(self):
        export = self.root.parent / "Screening notes.html"
        export.write_bytes(b'<h1>Festival copy</h1><p>Project version: 1.1.0</p><p>Keep this original line.</p>')
        (self.root / "pyproject.toml").write_text('[project]\nversion = "1.0.0"\n', encoding="utf-8")
        original = export.read_bytes()
        with patch.object(discovery, "sources", side_effect=AssertionError):
            preview = json.loads(self.cli("import", str(export)))
        self.assertNotIn("claims", preview)
        page, = preview["pages"]
        self.assertFalse((self.root / page["path"]).exists())
        checked = json.loads(self.cli("import", str(export), "--check"))
        self.assertEqual(checked["claims"][0]["status"], "contradicted")
        self.assertEqual(checked["pages"], preview["pages"])
        self.assertFalse((self.root / page["path"]).exists())
        saved = json.loads(self.cli("import", str(export), "--apply"))
        self.assertEqual(saved["saved"], [page["path"]])
        self.assertEqual(core.read_page(self.root, page["path"]), page["text"])
        self.assertIn("Project version: 1.1.0", page["text"])
        self.assertIn("Keep this original line.", page["text"])
        self.assertEqual(export.read_bytes(), original)
