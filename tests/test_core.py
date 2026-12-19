from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from quilt.cli import project_root
from quilt.core import owners, pages, read_page, review


class WikiTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)

    def write(self, name, content="# Wiki"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8"))

    def test_global_settings_cannot_capture_an_uninitialized_project(self):
        home = self.root / "profile"
        project = home / "projects" / "example"
        project.mkdir(parents=True)
        self.write("profile/.claude/settings.json", "{}")
        self.write("profile/.codex/hooks.json", "{}")
        with patch.object(Path, "home", return_value=home):
            self.assertEqual(project_root(project), project.resolve())
            self.write("profile/.git/config", "")
            self.assertEqual(project_root(project), project.resolve())

    def test_project_markers_below_home_still_work(self):
        with patch.object(Path, "home", return_value=self.root):
            for i, marker in enumerate((".git", ".quilt.local.toml", ".codex/hooks.json",
                                        ".claude/settings.json")):
                root = self.root / str(i)
                self.write(f"{i}/{marker}", "")
                self.assertEqual(project_root(root / "docs"), root.resolve())

    def test_discovery_skips_private_and_nested_projects(self):
        visible = ["docs/index.md", "docs/de/intro.md", "backend/docs/api.md", "apps/ui/docs/ui.md"]
        hidden = ["docs/.draft.md", "docs/credentials.md", "docs/file.js", "vendor/docs/x.md",
                  "child/.git/config", "child/docs/private.md", "other.md"]
        for path in visible + hidden:
            self.write(path)
        index = pages(self.root)
        self.assertEqual(index[0]["path"], "docs/index.md")
        self.assertCountEqual([doc["path"] for doc in index], visible)
        self.assertEqual(read_page(self.root, visible[1]), "# Wiki")
        for path in hidden + ["../other.md", "/docs/index.md", "docs/../other.md"]:
            with self.assertRaises(ValueError):
                read_page(self.root, path)

    def test_table_and_marker_are_combined_and_deduplicated(self):
        for title in ("Files", "Dateien"):
            self.write("docs/cli.md", f"\ufeff# Menü\r\n<!-- quilt: ./src/cli.py -->\r\n"
                       f"## {title}\r\n| CLI | `src/cli.py`, `src/main.py` |\r\n"
                       "## Other\r\n| Ignore | `src/other.py` |")
            page, = pages(self.root)
            self.assertEqual(page["title"], "Menü")
            self.assertEqual(page["covers"], ["src/cli.py", "src/main.py"])

    def test_globs_match_only_intended_paths(self):
        self.write("docs/account.md", "<!-- quilt: src/**/login?.ts, api/*.py, server/ -->")
        index = pages(self.root)
        for path in ("src/login1.ts", "src/a/b/login2.ts", "api/auth.py", "server/auth/link.ts"):
            self.assertEqual(owners(index, path), index, path)
        for path in ("src/login11.ts", "api/v1/auth.py", "server2/routes.js", "server/docs/api.md"):
            self.assertEqual(owners(index, path), [], path)

    def test_sections_drop_closing_hashes_like_the_reader(self):
        self.write("docs/import.md", "# Imported\n\n## Files ##\n\n### Notes #\n\n## C# tips\n")
        self.assertEqual(pages(self.root)[0]["sections"], ["Files", "Notes", "C# tips"])

    def test_literal_mappings_do_not_evict_globs_from_the_regex_cache(self):
        from quilt.core import _compiled

        paths = [f"src/{i}.[test]+.ts" for i in range(600)]
        index = [{"path": "docs/app.md", "covers": [*paths, "tests/*.ts"]}]
        with patch("quilt.core._compiled", wraps=_compiled) as compile_glob:
            self.assertEqual(owners(index, paths[-1]), index)
            self.assertEqual(owners(index, "src/599.test.ts"), [])
            self.assertEqual(owners(index, "tests/example.ts"), index)
        self.assertEqual(compile_glob.call_count, 2)

    def test_review_looks_up_literal_mappings_and_matches_only_globs(self):
        from quilt import core

        index = [{"path": f"docs/{i}.md", "title": str(i), "covers": [f"src/{i}.py", f"src/{i}b.py"]}
                 for i in range(300)]
        index[150]["covers"].append("src/**")
        index.append({"path": "docs/tests.md", "title": "Tests", "covers": ["tests/*.py", "src/7.py"]})
        edits = [{"path": f"src/{i}.py", "status": "modified"} for i in range(300)]
        edits += [{"path": "tests/a.py", "status": "added"}, {"path": "src/new.py", "old_path": "src/7b.py"}]
        expected = {}
        for item in edits:
            for path in filter(None, (item["path"], item.get("old_path"))):
                for page in index:
                    if any(core._compiled(p).fullmatch(path) for p in page["covers"]):
                        paths = expected.setdefault(page["path"], [])
                        paths.append(path) if path not in paths else None
        with patch("quilt.core._match", wraps=core._match) as match:
            rows = review(index, edits)
        self.assertEqual([(row["doc"], row["paths"]) for row in rows], list(expected.items()))
        self.assertIn({"doc": "docs/7.md", "title": "7", "paths": ["src/7.py", "src/7b.py"]}, rows)
        self.assertEqual(owners(index, "src/7.py"), [index[7], index[150], index[300]])
        self.assertLessEqual(match.call_count, 2 * 304)  # Two globs for each of 304 paths.

    def test_reading_one_page_does_not_parse_the_others(self):
        from quilt import settings
        for i in range(5):
            self.write(f"docs/page-{i}.md", f"# Page {i}\n")
        self.write("GUIDE.md", "# Guide\n")
        config = settings.defaults(self.root) | {"guide": ["GUIDE.md"]}
        self.write(settings.PATH, settings.encode(config))
        with patch("quilt.core._metadata", side_effect=AssertionError):
            self.assertEqual(read_page(self.root, "docs/page-3.md"), "# Page 3\n")
            self.assertEqual(read_page(self.root, "GUIDE.md"), "# Guide\n")
            for path in ("docs/absent.md", "README.md", "other.md"):
                with self.assertRaises(ValueError):
                    read_page(self.root, path)
        self.write("README.md", "# Home\n")
        with self.assertRaises(ValueError):
            read_page(self.root, "README.md")
        (self.root / settings.PATH).unlink()
        for i in range(5):
            (self.root / f"docs/page-{i}.md").unlink()
        self.assertEqual(read_page(self.root, "README.md"), "# Home\n")

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_reading_a_page_still_applies_git_ignore_rules(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.write(".gitignore", "docs/drafts/\n")
        self.write("docs/index.md", "# Home\n")
        self.write("docs/drafts/plan.md", "# Plan\n")
        self.assertEqual([p["path"] for p in pages(self.root)], ["docs/index.md"])
        self.assertEqual(read_page(self.root, "docs/index.md"), "# Home\n")
        with self.assertRaises(ValueError):
            read_page(self.root, "docs/drafts/plan.md")

    def test_examples_are_not_mappings_and_readme_is_a_fallback(self):
        self.write("README.md", "# Home\n~~~md\n<!-- quilt: src/** -->\n~~~\n")
        self.assertEqual(pages(self.root), [{"path": "README.md", "title": "Home", "covers": []}])
        self.write("docs/index.md", "# First\n")
        self.assertEqual([p["path"] for p in pages(self.root)], ["docs/index.md"])

    def test_each_page_is_reviewed_independently(self):
        self.write("docs/auth.md", "<!-- quilt: src/auth/** -->")
        self.write("docs/api.md", "<!-- quilt: src/** -->")
        index = pages(self.root)
        edits = [{"path": p, "status": "modified"}
                 for p in ("src/auth/login.py", "src/pay.py", "docs/unrelated.md")]
        self.assertEqual(len(review(index, edits)), 2)
        edits.append({"path": "docs/api.md", "status": "modified"})
        expected = {"docs/auth.md": ["src/auth/login.py"], "docs/api.md": ["src/auth/login.py", "src/pay.py"]}
        self.assertEqual({row["doc"]: row["paths"] for row in review(index, edits)}, expected)
        edits.append({"path": "docs/auth.md", "status": "modified"})
        self.assertEqual({row["doc"]: row["paths"] for row in review(index, edits)}, expected)

    def test_rename_checks_both_areas(self):
        self.write("docs/before.md", "<!-- quilt: old/ -->")
        self.write("docs/after.md", "<!-- quilt: new/ -->")
        edits = [{"path": "new/thing.py", "old_path": "old/thing.py", "status": "renamed"}]
        self.assertCountEqual([r["doc"] for r in review(pages(self.root), edits)],
                              ["docs/before.md", "docs/after.md"])
