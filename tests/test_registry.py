import unittest

from quilt.registry import convert_hub


REGISTRY = """## Source-of-truth registry

| Concept | Level | Owner doc | Code source |
|---------|-------|-----------|-------------|
"""
TOPICS = """## Topics

| Topic | Doc |
|-------|-----|
"""
ROW = "| Sign in | 1 | [auth.md](auth.md) | `src/auth/` |\n"


class HubTests(unittest.TestCase):
    def convert(self, text, *pages, path="docs/index.md", **kwargs):
        known = set(pages) | {path, "docs/auth.md"}
        out, mapped, notes = convert_hub(path, text, known, **kwargs)
        again, fresh, _ = convert_hub(path, out, known, **kwargs)
        self.assertEqual(again, out)
        self.assertEqual(fresh, {})
        return out, mapped, notes

    def test_group_pages_preserve_descriptions_and_fragments(self):
        text = ("# Identity\n\nSingle sign-on for multiple tenants.\n\n" + REGISTRY + ROW
                + "| Consent | 1 | [auth.md](auth.md#consent) | `src/auth/` |\n"
                + "| Cookies | 1 | [auth.md](auth.md#cookies) | `src/web.ts` |\n\n"
                + TOPICS + "| Login | [auth.md](auth.md) |\n"
                + "| CLI | [cli.md](cli.md) |\n\n## Deployment\n\nUse [CLI](cli.md).\n")
        out, mapped, notes = self.convert(text, "docs/cli.md")
        self.assertEqual(mapped, {"docs/auth.md": ["src/auth/**", "src/web.ts"]})
        self.assertFalse(notes)
        self.assertEqual(out.count("](auth.md)"), 1)
        self.assertIn("[Login](auth.md) — Sign in", out)
        self.assertIn("[Consent](auth.md#consent)", out)
        self.assertIn("[Cookies](auth.md#cookies)", out)
        self.assertIn("Single sign-on for multiple tenants.", out)
        self.assertIn("## Deployment\n\nUse [CLI](cli.md).", out)
        self.assertNotIn("Code source", out)
        self.assertNotIn("registry", out)

    def test_monorepo_hub_uses_link_relative_to_hub_and_source_relative_to_repo(self):
        text = ("# Web\n\n## Zuständigkeiten\n\n"
                "| Konzept | Ebene | Owner-Dokument | Code-Quelle |\n"
                "|---|---|---|---|\n"
                "| Anmeldung | 1 | [auth.md](../../../docs/auth.md#login) | `src/auth/` |\n"
                "| Menü | 2 | [nav.md](nav.md) | `apps/web/nav.ts`, `apps/web/ui/` |\n\n"
                "## Themen\n\n| Thema | Seite |\n|---|---|\n| Menü | [nav.md](nav.md) |\n")
        out, mapped, notes = self.convert(text.replace("\n", "\r\n"), "apps/web/docs/nav.md",
                                          path="apps/web/docs/index.md")
        self.assertFalse(notes)
        self.assertEqual(mapped, {"docs/auth.md": ["src/auth/**"],
                                  "apps/web/docs/nav.md": ["apps/web/nav.ts", "apps/web/ui/**"]})
        self.assertIn("## Themen\r\n\r\n- [Menü](nav.md)", out)
        self.assertIn("[Anmeldung](../../../docs/auth.md#login)", out)
        self.assertEqual(out.count("[Menü]"), 1)
        self.assertNotIn("## Topics", out)

    def test_german_registry_with_notes_and_separate_archive(self):
        text = """# Projekt

## Register der Zuständigkeiten

| Thema | Ebene | Zuständiges Dokument | Code |
| --- | --- | --- | --- |
| Vorgaben | 1 | [rules.md](rules.md) | - |
| Anmeldung | 1 | [auth.md](auth.md) | `src/auth/`, `src/web.ts` (LOGIN), `.env.prod` |
| Abmeldung | 1 | [auth.md](auth.md#ende) | `src/logout.ts` (logout), `src/web.ts` |
| Optionen | 1 | [auth.md](auth.md) | `apps/web/.ENVlocal`, `src/options.ts` |

## Entscheidungsdetails und archivierte Ideen

Vorschläge sind keine Anforderungen.

| Thema | Dokument |
| --- | --- |
| Entwürfe | [Entwurf](ideas/index.md) |
"""
        out, mapped, notes = self.convert(text, "docs/rules.md", "docs/ideas/index.md")
        self.assertFalse(notes)
        self.assertEqual(mapped, {"docs/auth.md": [
            "src/auth/**", "src/web.ts", "src/logout.ts", "src/options.ts"]})
        self.assertNotIn("Register der Zuständigkeiten", out)
        self.assertNotIn("|", out)
        self.assertIn("## Themen", out)
        self.assertIn("[Vorgaben](rules.md)", out)
        self.assertIn("`src/web.ts` (LOGIN)", out)
        self.assertIn("`.env.prod`", out)
        self.assertIn("[Abmeldung](auth.md#ende)", out)
        self.assertIn("`src/logout.ts` (logout)", out)
        first, archive = out.split("## Entscheidungsdetails und archivierte Ideen")
        self.assertIn("Anmeldung", first)
        self.assertNotIn("Entwürfe", first)
        self.assertIn("Vorschläge sind keine Anforderungen.", archive)
        self.assertIn("[Entwürfe](ideas/index.md)", archive)

    def test_no_mapping_inferred_from_ambiguous_notes_or_private_only_paths(self):
        for cell in ("`src/a.ts` (first) and elsewhere", "`src/a.ts`, `.env.local`, unknown",
                     "`private/.env.example`", "`.envfoo`", "`src/a.ts` (unclosed"):
            row = ROW.replace("`src/auth/`", cell)
            out, mapped, notes = self.convert(REGISTRY + row)
            self.assertIn(row, out)
            self.assertFalse(mapped)
            self.assertTrue(notes)

    def test_only_known_instructions_and_example_disappear(self):
        example = ("<!-- Example row - replace with your project's real concepts:\n"
                   "| Authentication & sessions | 1 | [auth.md](auth.md) | `src/auth/` |\n-->\n")
        text = ("# Identity\n\n## How these docs are maintained\n\n"
                "Check the service contract before every change.\n\n"
                + REGISTRY + example + ROW.replace("src/auth/", "backend/") + "\n"
                + TOPICS.replace("## Topics", "## Topics\n\n<!-- One row per detail doc. "
                                 "This is the table of contents. -->")
                + "| Login | [auth.md](auth.md) |\n")
        out, mapped, notes = self.convert(text)
        self.assertEqual(mapped, {"docs/auth.md": ["backend/**"]})
        self.assertFalse(notes)
        self.assertIn("Check the service contract", out)
        self.assertNotIn("Example row", out)
        self.assertNotIn("One row per", out)

    def test_invalid_or_ambiguous_rows_survive_and_do_not_create_patterns(self):
        for row in (ROW.replace("(auth.md)", "(obsolete.md)"),
                    ROW.replace("(auth.md)", "(../../docs/auth.md)"),
                    ROW.replace("(auth.md)", "(auth.md) or [a](auth.md)"),
                    *(ROW.replace("src/auth/", p) for p in (
                        "../other", "private/.env", "https://example.org", "src/-->", "one,two"))):
            with self.subTest(row=row):
                out, mapped, notes = self.convert(REGISTRY + ROW + row)
                self.assertEqual(mapped, {"docs/auth.md": ["src/auth/**"]})
                self.assertIn(row, out)
                self.assertTrue(notes)

    def test_examples_are_not_live_tables(self):
        inside = REGISTRY + ROW.replace("src/auth/", "hidden/")
        for wrapped in ("---\n" + inside + "---\n", "~~~md\n" + inside + "~~~\n",
                        "<!--\n" + inside + "-->\n", "```\n" + inside + "```\n"):
            with self.subTest(wrapped=wrapped):
                out, mapped, notes = self.convert(wrapped + "\n" + REGISTRY + ROW)
                self.assertIn(wrapped, out)
                self.assertFalse(notes)
                self.assertEqual(mapped, {"docs/auth.md": ["src/auth/**"]})

    def test_merge_a_plain_topic_list_once(self):
        text = "# Service\n\n" + REGISTRY + ROW + "\n## Themen\n\n- [Login](auth.md)\n"
        out, mapped, notes = self.convert(text)
        self.assertIn("## Themen\n\n- [Login](auth.md) — Sign in", out)
        self.assertEqual(out.count("](auth.md)"), 1)
        self.assertEqual(mapped, {"docs/auth.md": ["src/auth/**"]})
        self.assertFalse(notes)

    def test_keep_inbound_heading_targets(self):
        out, _, _ = self.convert(REGISTRY + ROW, anchors={"source-of-truth-registry"})
        self.assertIn("## Source-of-truth registry\n", out)

    def test_leave_unrecognized_pages_untouched(self):
        for text in ("# Team\n\n" + TOPICS + "| Sign in | [auth.md](auth.md) |",
                     "## Notes\r\n\r\n| User | Code |\r\n|---|---|\r\n| Team | `a.py` |\r\n"):
            self.assertEqual(self.convert(text), (text, {}, []))
        self.assertEqual(self.convert(REGISTRY + ROW, path="docs/guide.md"), (REGISTRY + ROW, {}, []))
        unsupported = REGISTRY.replace("Code source", "Comment") + ROW
        out, mapped, notes = self.convert(unsupported)
        self.assertEqual(out, unsupported)
        self.assertFalse(mapped)
        self.assertTrue(notes)
