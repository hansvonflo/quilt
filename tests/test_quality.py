from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quilt.core import pages
from quilt.quality import quality_issues


PROSE = ("The service keeps a private list of prepared jobs in the queue until every active "
         "worker has confirmed that the batch can be completed in the current transaction.")


class QualityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def check(self):
        return quality_issues(self.root, pages(self.root))

    def test_lowercase_names_include_acronyms_but_not_readmes(self):
        self.write("README.md", "Project only")
        self.assertEqual(self.check(), [])
        for name in ("README", "index", "api-v2", "API", "CamelCase", "größen", "a_b"):
            self.write("docs/" + name + ".md", "# " + name)
        issues = self.check()
        self.assertEqual(len(issues), 4, issues)
        self.assertTrue(all("kebab-case" in message for message in issues))

    def test_titles_are_checked_within_their_wiki_area(self):
        self.write("docs/a.md", "# Invoice export")
        self.write("docs/b.md", "# Invoice    EXPORT ##")
        self.write("docs/c.md", "~~~md\n# Example\n~~~\n## Details")
        self.write("docs/d.md", "# Billing\n\n# Mistake")
        self.write("apps/demo/docs/guide.md", "Invoice export\n==============")
        issues = self.check()
        self.assertEqual(len(issues), 3, issues)
        self.assertIn("docs/a.md", issues[0])
        self.assertIn("docs/b.md:1", issues[0])
        self.assertIn("docs/c.md", issues[1])
        self.assertIn("docs/d.md:3", issues[2])

    def test_repeated_paragraphs_across_pages_do_not_echo_content(self):
        self.write("docs/a.md", f"# Queue\n\n{PROSE}")
        self.write("docs/b.md", "# Worker\n\n" + PROSE.upper().replace(" QUEUE ", "\nQUEUE  "))
        issue, = self.check()
        self.assertIn("docs/a.md:3", issue)
        self.assertIn("docs/b.md:3", issue)
        self.assertNotIn("private list", issue.lower())

    def test_repeated_definition_in_one_page_gives_one_hint(self):
        self.write("docs/jobs.md", f"# Jobs\n\n{PROSE}\n\n{PROSE.upper()}\n\n{PROSE}")
        issue, = self.check()
        self.assertIn("docs/jobs.md:3", issue)
        self.assertIn("docs/jobs.md:5", issue)
        self.assertNotIn("private list", issue.lower())

    def test_share_only_paragraphs_across_repos_and_disambiguate_same_paths(self):
        seen = {}

        def check(alias, body):
            self.write(f"{alias}/docs/jobs.md", "# Jobs\n\n" + body)
            folder = self.root / alias
            return quality_issues(folder, pages(folder), alias=alias, seen=seen)

        other = PROSE.replace("private list", "public list")
        self.assertEqual(check("api", PROSE), [])
        self.assertEqual(check("store", other), [])
        self.assertEqual(check("api", PROSE), [])
        cross, local = check("web", f"{PROSE}\n\n{PROSE}\n\n{PROSE}")
        self.assertIn("quilt:api/docs/jobs.md:3", cross)
        self.assertNotIn("quilt:", local)
        self.assertIn("docs/jobs.md:5", local)
        self.assertNotIn("private list", repr(seen))
        self.assertEqual(quality_issues(self.root / "api", pages(self.root / "api")), [])

    def test_ignore_private_material_examples_navigation_and_code(self):
        for name in ("a", "b"):
            self.write(f"docs/{name}.md", f"""---
# Front matter
---

# {name}

<!--
# Draft
{PROSE}
[Hidden](blind.md)
-->

```markdown
# Example
[Missing](example.md)
{PROSE}
```

    [Indented](code.md)

`[not a link](none.md)`

This is short.

- [{PROSE}](https://example.org)

[{PROSE}](https://example.org)

| {PROSE} |
""")
        self.assertEqual(self.check(), [])

    def test_link_graph_follows_indirect_links_and_keeps_queries_private(self):
        self.write("docs/index.md", "# Wiki\n[See](a.md#overview)")
        self.write("docs/a.md", "# Overview\n[Local](./area/%62.md)\n"
                               "[Missing](gone.md?credential=redacted#notes)\n"
                               "[Remote](quilt:other/docs/help.md)\n[Root](../README.md)\n"
                               "[Page](#note)\n[External](https://example.com/guide.md)\n"
                               "![Picture](draft.md)\n[Private](secrets.md)")
        self.write("docs/area/b.md", "# Nested\n[Cycle](../a.md)")
        self.write("docs/outside.md", "# Loose")
        self.write("apps/other/docs/self.md", "# Other")
        messages = self.check()
        self.assertEqual(len(messages), 2, messages)
        self.assertIn("docs/a.md:3", messages[0])
        self.assertIn("docs/gone.md", messages[0])
        self.assertNotIn("redacted", messages[0])
        self.assertIn("docs/outside.md", messages[1])
        self.assertIn("orphan", messages[1])

    def test_no_orphans_without_a_working_entry_point(self):
        self.write("docs/index.md", "# Guide\n[Index](index.md)")
        self.write("docs/other.md", "# Other")
        self.assertEqual(self.check(), [])

    def test_large_files_and_linked_parents_are_never_opened(self):
        self.write("docs/big.md", "# Page\n" + PROSE)
        self.write("docs/small.md", "# Fine")
        self.write("docs/archive/linked.md", "# Archive")
        index = pages(self.root) + [{"path": "../docs/page.md"}, {"path": "docs/.env.md"}]
        opened = []
        original = Path.open

        def record(path, *args, **kwargs):
            opened.append(path.name)
            return original(path, *args, **kwargs)

        with patch("quilt.quality.MAX_PAGE", 12), patch.object(Path, "open", record), \
                patch("quilt.quality.is_link", side_effect=lambda p: p.name == "archive"):
            issues = quality_issues(self.root, index)
        self.assertEqual(opened, ["small.md"])
        self.assertEqual(len(issues), 2)

    def test_map_matches_words_in_any_order_and_decomposed_umlauts(self):
        from unicodedata import normalize
        from quilt.quality import find_pages
        self.write("docs/search-shortcut.md", "# Search shortcut\n\nPress Ctrl+K next to the field.")
        self.write("docs/keyboard.md", "# Keyboard\n\nThe search field has a shortcut.")
        self.write("docs/resize.md", normalize("NFD", "# Größenänderung\n\nBilder werden verkleinert."))
        found = [p["path"] for p in find_pages(self.root, pages(self.root), "shortcut search")]
        self.assertEqual(found, ["docs/search-shortcut.md", "docs/keyboard.md"])
        self.assertEqual(find_pages(self.root, pages(self.root), "search shortcut")[0]["path"],
                         "docs/search-shortcut.md")
        self.assertEqual(find_pages(self.root, pages(self.root), "shortcut absent"), [])
        self.assertEqual([p["path"] for p in find_pages(self.root, pages(self.root), "Größenänderung")],
                         ["docs/resize.md"])
