"""Synthetic projects only. No user repositories or active Quilt settings."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from quilt import dependencies, evidence, pilot, settings, status
from quilt.changes import changes
from quilt.core import pages, review
from quilt.quality import quality_issues


class EvidenceTests(unittest.TestCase):
    page = "docs/feature.md"

    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name).resolve() / "Prüfung"
        self.root.mkdir()

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
        return path

    def git(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                               "-c", "core.autocrlf=false", *args], cwd=self.root, env=env,
                              capture_output=True, check=True, timeout=10).stdout.decode()

    def init_git(self):
        self.git("init", "-q", "-b", "base")
        self.git("add", ".")
        self.git("commit", "-qm", "base")

    def feature(self, mapping="src/**"):
        self.write(self.page, f"# Feature\n<!-- quilt: {mapping} -->\n\nCurrent behavior.\n")
        return self.write("src/app.py", "v1")

    def inspect(self):
        return evidence.inspect_page(self.root, self.page)

    def verify(self):
        return evidence.confirm(self.root, self.page, self.inspect()["token"])

    def test_coedited_doc_then_same_size_source_with_restored_mtime(self):
        source = self.feature()
        self.init_git()
        self.write(self.page, "# Feature\n<!-- quilt: src/** -->\n\nAlready edited.\n")
        self.write("src/app.py", "v2")
        row = self.verify()
        self.assertEqual(row["state"], "verified")
        self.assertEqual(row["sourceHashes"], {"src/app.py": sha256(b"v2").hexdigest()})
        self.assertEqual(row["pageHash"], sha256((self.root / self.page).read_bytes()).hexdigest())
        self.assertEqual(row["revision"], self.git("rev-parse", "HEAD").strip())
        before = pilot.review_token(pilot.snapshot(self.root))
        pilot.mark_reviewed(self.root, before)
        old = source.stat()
        self.write("src/app.py", "v3")
        os.utime(source, ns=(old.st_atime_ns, old.st_mtime_ns))
        self.assertEqual(source.stat().st_mtime_ns, old.st_mtime_ns)
        self.assertEqual(self.inspect()["state"], "stale")
        self.assertEqual(self.inspect()["reasons"], ["sources_changed"])
        self.assertEqual(review(pages(self.root), changes(self.root))[0]["doc"], self.page)
        self.assertEqual(pilot.changed(self.root), [{"path": "src/app.py", "status": "modified"}])
        with self.assertRaisesRegex(ValueError, "changed"):
            evidence.confirm(self.root, self.page, row["token"])
        with self.assertRaisesRegex(ValueError, "changed"):
            pilot.mark_reviewed(self.root, before)
        pilot.mark_reviewed(self.root, pilot.review_token(pilot.snapshot(self.root)))
        self.assertEqual(self.inspect()["state"], "stale")
        self.assertIn("stale", pilot.reminder(self.root, "UserPromptSubmit"))
        self.assertEqual(self.verify()["state"], "verified")
        self.assertNotIn(".quilt", self.git("status", "--short", "-uall"))

    def test_twenty_pages_zero_mappings_nineteen_already_modified(self):
        for i in range(20):
            self.write(f"docs/area-{i}.md", f"# Area {i}\n")
        self.write("src/feature.py", "before")
        self.init_git()
        for i in range(19):
            self.write(f"docs/area-{i}.md", f"# Area {i}\n\nRevision\n")
        self.write("src/feature.py", "after")
        self.assertEqual(len([c for c in changes(self.root) if c["path"].endswith(".md")]), 19)
        self.assertEqual(sum(bool(p["covers"]) for p in pages(self.root)), 0)
        report = evidence.report(self.root)
        self.assertEqual(report["counts"], dict(unreviewed=20, verified=0, stale=0, contradicted=0))
        self.assertTrue(all(p["reasons"] == ["unmapped"] for p in report["pages"]))
        row = report["pages"][0]
        with self.assertRaisesRegex(ValueError, "unmapped"):
            evidence.confirm(self.root, row["path"], row["token"])

    def test_local_restart_page_bytes_and_per_page_scope(self):
        self.write(".quilt/project.toml", "version = 1\n")
        self.page = pilot.INDEX
        self.feature("src/app.py, docs/old-guide.md")
        self.write("docs/old-guide.md", "# Older reference")
        self.write(".quilt/wiki/other.md", "# Other")
        row = self.verify()
        self.assertEqual(row["sources"], 2)
        self.write("tests/test.py", "unrelated")
        self.write(".quilt/wiki/other.md", "# Other updated")
        self.assertEqual(self.inspect()["state"], "verified")
        code = ("from quilt.evidence import report\nfrom pathlib import Path\n"
                "import sys\nprint(report(Path(sys.argv[1]))['counts']['verified'])")
        check = subprocess.run([sys.executable, "-c", code, str(self.root)], check=True,
                               cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=10)
        self.assertEqual(check.stdout.strip(), b"1")
        with (self.root / self.page).open("ab") as page:
            page.write(b"more documentation")
        self.assertIn("page_changed", self.inspect()["reasons"])
        with self.assertRaisesRegex(ValueError, "changed"):
            evidence.confirm(self.root, self.page, row["token"])
        self.verify()
        config = settings.load(self.root)
        self.write(settings.PATH, settings.encode({**config, "exclude": ["tests"]}))
        self.assertEqual(self.inspect()["reasons"], ["scope_changed"])

    def test_untracked_rename_delete_and_missing_mapping(self):
        self.feature()
        self.init_git()
        self.verify()
        new = self.write("src/untracked.py", "new")
        self.assertIn("sources_changed", self.inspect()["reasons"])
        self.verify()
        new.rename(self.root / "src/other.py")
        self.assertEqual(self.inspect()["state"], "stale")
        self.assertEqual(self.inspect()["previous"]["removedSources"], 1)
        self.verify()
        (self.root / "src/app.py").unlink()
        self.assertEqual(self.inspect()["state"], "stale")
        (self.root / "src/other.py").unlink()
        with self.assertRaisesRegex(ValueError, "unmatched"):
            self.verify()
        self.feature("src/app.py, src/missing.*")
        with self.assertRaisesRegex(ValueError, "unmatched"):
            self.verify()
        self.feature("src/app.py, ../untrusted")
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.verify()

    def test_newly_ignored_and_excluded_names_are_never_reexposed(self):
        self.feature()
        self.init_git()
        name = "src/customer.py"
        target = self.write(name, "private source")
        self.verify()
        pilot.mark_reviewed(self.root, pilot.review_token(pilot.snapshot(self.root)))
        self.write(".gitignore", name + "\n")
        row = self.inspect()
        self.assertEqual(row["state"], "stale")
        self.assertIn("blocked", row["reasons"])
        self.assertNotIn(name, str(row))
        self.assertNotIn(name, str(pilot.changed(self.root)))
        self.assertEqual(evidence.report(self.root)["ignored"], 1)
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.verify()
        target.unlink()
        self.assertNotIn(name, str(pilot.changed(self.root)))
        self.write(".gitignore", "")
        self.write(name)
        self.write(settings.PATH, settings.encode({**settings.defaults(self.root), "exclude": [name]}))
        self.assertNotIn(name, str(self.inspect()))
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.verify()

    def test_partial_and_damaged_scans_never_certify(self):
        self.feature()
        self.verify()
        for guard in (patch("quilt.pilot._LIMIT", 1), patch("quilt.pilot._BYTES", 1),
                      patch("quilt.pilot._exclude_ignored", return_value=False)):
            with guard:
                report = evidence.report(self.root)
                self.assertTrue(report["partial"])
                self.assertEqual(report["counts"]["verified"], 0)
                with self.assertRaisesRegex(ValueError, "partial"):
                    self.verify()
                with self.assertRaisesRegex(ValueError, "Incomplete"):
                    pilot.mark_reviewed(self.root, pilot.review_token(pilot.snapshot(self.root)))
        record, = (self.root / ".quilt/local/evidence").glob("*.json")
        original = json.loads(record.read_bytes())
        record.write_text(json.dumps({**original, "outcome": "contradicted"}))
        self.assertEqual(self.inspect()["state"], "unreviewed")
        self.assertIn("damaged", self.inspect()["reasons"])
        with self.assertRaisesRegex(ValueError, "damaged"):
            self.verify()

    def test_explicit_contradiction_requires_evidence_private_in_summary(self):
        self.feature()
        token = self.inspect()["token"]
        for outcome in ("contradicted", "green", "passed"):
            with self.assertRaises(ValueError):
                evidence.confirm(self.root, self.page, token, outcome)
        finding = "Private finding against src/app.py behavior"
        row = evidence.confirm(self.root, self.page, token, "contradicted", finding)
        self.assertEqual(row["state"], "contradicted")
        self.assertEqual(row["previous"]["note"], finding)
        report = json.dumps(evidence.report(self.root))
        for text in (finding, "Current behavior", "src/app.py", str(self.root), "v1"):
            self.assertNotIn(text, report)
        self.write("src/app.py", "revised")
        self.assertEqual(self.inspect()["state"], "stale")
        self.assertEqual(self.verify()["state"], "verified")

    def test_concurrent_review_tokens_cannot_overwrite_and_are_page_specific(self):
        self.feature()
        self.write("docs/other.md", "# Other\n<!-- quilt: src/** -->\n")
        token = self.inspect()["token"]
        with self.assertRaisesRegex(ValueError, "changed"):
            evidence.confirm(self.root, "docs/other.md", token)

        def find(outcome):
            try:
                return evidence.confirm(self.root, self.page, token, outcome, "Observed behavior")["state"]
            except ValueError as exc:
                self.assertIn("changed", str(exc))
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(find, ("verified", "contradicted")))
        self.assertCountEqual(results, [self.inspect()["state"], None])
        self.assertEqual(evidence.report(self.root)["counts"]["unreviewed"], 1)
        self.assertNotEqual(token, self.inspect()["token"])

    def test_branch_merge_and_separate_checkout_need_new_review(self):
        self.feature()
        self.init_git()
        proof = self.verify()
        sibling = self.root.parent / "independent"
        # A distinct checkout with identical HEAD and no private Quilt state.
        shutil.copytree(self.root, sibling, ignore=shutil.ignore_patterns(".quilt"))
        with self.assertRaisesRegex(ValueError, "changed"):
            evidence.confirm(sibling, self.page, proof["token"])
        self.git("checkout", "-qb", "topic")
        self.assertIn("checkout_changed", self.inspect()["reasons"])
        self.write("other.txt", "unrelated change")
        self.git("add", "other.txt")
        self.git("commit", "-qm", "topic")
        self.git("checkout", "-q", "base")
        self.git("merge", "--no-ff", "-qm", "merge", "topic")
        current = self.inspect()
        self.assertEqual(current["state"], "stale")
        self.assertEqual(current["reasons"], ["revision_changed"])
        with self.assertRaisesRegex(ValueError, "changed"):
            evidence.confirm(self.root, self.page, proof["token"])
        self.assertEqual(self.verify()["state"], "verified")

    def test_language_scope_and_rules_do_not_leak_into_status(self):
        self.feature()
        config = {**settings.defaults(self.root), "language": "de", "rules": ["Individuelle Anweisung"],
                  "include": ["src"], "allow": ["read", "review"]}
        self.write(settings.PATH, settings.encode(config))
        self.write("test/outside.py", "ignored")
        self.assertEqual(list(pilot.snapshot(self.root)["files"]), ["src/app.py"])
        guidance = pilot.instructions(self.root)
        self.assertIn("Individuelle Anweisung", guidance)
        self.assertNotIn("quilt_edit", guidance)
        self.assertIn("Prüfung", guidance)
        self.assertIn("Wikis", pilot.reminder(self.root, "SessionStart"))
        self.assertNotIn("Individuelle Anweisung", str(evidence.report(self.root)))
        with self.assertRaisesRegex(ValueError, "Erneut prüfen"):
            evidence.confirm(self.root, self.page, "invalid")

    def test_quality_hints_use_project_language_in_both_stores(self):
        for folder in ("docs", ".quilt/wiki"):
            if folder == ".quilt/wiki":
                self.write(".quilt/project.toml", "version = 1\n")
            self.write(settings.PATH, settings.encode({**settings.defaults(self.root), "language": "de"}))
            prose = "Vertraulicher Beispieltext im Absatz, der im Hinweis nichts zu suchen hat. " * 3
            self.write(f"{folder}/index.md", "# Start\n[Ziel](a.md)\n")
            self.write(f"{folder}/a.md", "# Ablauf\n<!-- quilt: src/** -->\n\n" + prose)
            self.write(f"{folder}/b.md", "# Ablauf\n<!-- quilt: src/** -->\n\n" + prose +
                       "\n\n[Fehlt](weg.md?token=EXAMPLE)")
            self.write(f"{folder}/CamelCase.md", "Ohne Titel")
            self.write(f"{folder}/c.md", "# Titel\n# Zweiter Titel")
            issues = "\n".join(quality_issues(self.root, pages(self.root)))
            for label in ("mehrfach zugeordnet", "Wiederholter Absatz", "Doppelter Titel",
                          "Ungültiger Wiki-Link", "Verwaiste Seite", "Kürzel", "Ergänze", "Behalte"):
                self.assertIn(label, issues)
            self.assertNotIn("Vertraulicher", issues)
            self.assertNotIn("EXAMPLE", issues)

    def test_classic_quality_checks_imported_media_and_preserves_relative_assets(self):
        self.write("docs/index.md", "# Start\n![Image](assets/photo.jpg)\n")
        self.assertEqual(quality_issues(self.root, pages(self.root)), [])
        self.write("docs/index.md", "# Start\n![Image](.quilt/assets/missing.jpg)\n"
                   "![Import](assets/123456789012345678901234.jpg)\n" + "word " * 701)
        issues = "\n".join(quality_issues(self.root, pages(self.root)))
        self.assertEqual(issues.count("missing local media"), 2)
        self.assertIn("long article", issues)
        self.assertEqual(evidence.reason("sources_changed", "de"), "Quellen geändert")
        self.assertEqual(evidence.reason("stale", "en"), "review again")

    def test_scoped_provider_hashes_only_contract_and_manifest_without_opening_wiki(self):
        self.feature()
        self.write("package.json", '{"name":"example"}')
        self.write("src/contracts/entry.ts", "export {}")
        self.write("src/unrelated.txt", "unrelated")
        self.init_git()
        self.write(".gitignore", "src/contracts/ignored.ts\n")
        self.write("src/contracts/ignored.ts", "excluded")
        opened = []
        original = Path.open

        def watch(path, *args, **kwargs):
            opened.append(path.name)
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", watch):
            scan = pilot.snapshot(self.root, contracts=["src/contracts/**"])
        self.assertEqual(set(scan["files"]), {"package.json", "src/contracts/entry.ts"})
        self.assertEqual(scan["pages"], {})
        self.assertTrue(scan["partial"])
        self.assertEqual(scan["ignored"], 1)
        self.assertCountEqual(opened, ["entry.ts", "package.json"])
        exact = pilot.snapshot(self.root, contracts=["src/contracts/entry.ts"])
        self.assertFalse(exact["partial"])
        self.assertNotIn("ignored.ts", str(exact))
        self.assertIn("src/unrelated.txt", pilot.snapshot(self.root, contracts=["**"])["files"])

    def test_review_blocks_mixed_visible_and_hidden_or_truncated_mappings(self):
        self.feature("src/**/*.py")
        hidden = self.write("src/.internal/other.py")
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.verify()
        hidden.parent.rename(self.root / "src/excluded")
        self.write(settings.PATH, settings.encode({**settings.defaults(self.root), "exclude": ["src/excluded"]}))
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.verify()
        self.feature("src/app.py")
        with (self.root / self.page).open("ab") as page:
            page.write(b"content\n" * 10000 + b"\n<!-- quilt: src/unseen.py -->")
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.verify()

    def test_unprotected_or_git_tracked_review_store_is_refused(self):
        self.feature()
        self.init_git()
        self.write(".quilt/.gitignore", "# keep user's custom rules\n")
        with self.assertRaisesRegex(ValueError, "Git"):
            self.verify()
        self.assertFalse((self.root / ".quilt/local/evidence").exists())
        self.write(".quilt/.gitignore", "*\n")
        self.write(".quilt/local/leak.txt", "synthetic")
        self.git("add", "-f", ".quilt/local/leak.txt")
        with self.assertRaisesRegex(ValueError, "Git"):
            self.verify()

    def provider(self):
        self.feature()
        self.write(settings.PATH, settings.encode(settings.defaults(self.root)))
        self.write("src/app.py", "from shared_contract import parse")
        self.write("docs/other.md", "# Other\n<!-- quilt: standalone.py -->\n")
        self.write("standalone.py", "unrelated")
        provider = self.root.parent / "private-provider"
        (provider / ".quilt").mkdir(parents=True)
        (provider / ".quilt/project.toml").write_text("version = 1\n")
        (provider / "package.json").write_text('{"name":"shared_contract"}')
        (provider / "spec").mkdir()
        contract = provider / "spec/format.txt"
        contract.write_text("version 1")
        dependencies.grant(self.root, "private-alias", provider, scope=["spec/**"])
        return provider, contract

    def test_contract_hash_invalidates_only_affected_page_and_cannot_replay(self):
        provider, contract = self.provider()
        edge, = dependencies.report(self.root)
        self.assertEqual(edge["pages"], [self.page])
        self.assertEqual(edge["state"], "unreviewed")
        proof = self.verify()
        self.assertEqual(proof["state"], "verified")
        self.assertEqual(list(proof["dependencyHashes"].values()), [edge["fingerprint"]])
        other = evidence.inspect_page(self.root, "docs/other.md")
        evidence.confirm(self.root, other["path"], other["token"])
        dependencies.change(self.root, "private-alias", edge["token"])
        self.assertEqual(self.inspect()["token"], proof["token"])
        (provider / "outside.txt").write_text("unrelated")
        self.assertEqual(self.inspect()["token"], proof["token"])
        contract.write_text("version 2")
        data = status.summary(self.root)
        self.assertEqual(data["review"]["counts"]["verified"], 1)
        self.assertEqual(self.inspect()["reasons"], ["dependencies_changed"])
        self.assertEqual(evidence.inspect_page(self.root, other["path"])["state"], "verified")
        for marker in ("private-alias", "private-provider", "format.txt", "dependencyHashes", edge["fingerprint"]):
            self.assertNotIn(marker, json.dumps(data))
        with self.assertRaisesRegex(ValueError, "changed"):
            evidence.confirm(self.root, self.page, proof["token"])
        self.assertEqual(self.verify()["state"], "verified")
        dependencies.change(self.root, "private-alias")
        self.assertEqual(self.inspect()["reasons"], ["dependencies_changed"])
        self.assertEqual(self.inspect()["state"], "stale")

    def test_incomplete_or_unavailable_contract_prevents_reapproval(self):
        provider, contract = self.provider()
        proof = self.verify()
        contract.unlink()
        self.assertIn("dependency_incomplete", self.inspect()["reasons"])
        with self.assertRaisesRegex(ValueError, "dependency_incomplete"):
            self.verify()
        provider.rename(self.root.parent / "offline")
        links = dependencies.report(self.root)
        self.assertEqual(links[0]["pages"], [])
        self.assertEqual(links[0]["state"], "unavailable")
        with patch.object(dependencies, "report", side_effect=AssertionError("duplicate scan")):
            data = evidence.report(self.root, pilot.snapshot(self.root), links=links)
        self.assertTrue(data["partial"])
        self.assertEqual(data["counts"]["verified"], 0)
        self.assertIn("dependencies_changed", self.inspect()["reasons"])
        with self.assertRaisesRegex(ValueError, "changed"):
            evidence.confirm(self.root, self.page, proof["token"])
        with self.assertRaisesRegex(ValueError, "dependency_incomplete"):
            self.verify()
        self.write(".quilt/local/dependencies.json", "broken registry")
        with self.assertRaisesRegex(ValueError, "dependency_incomplete"):
            self.verify()
        self.assertIn("unvollständig", evidence.reason("dependency_incomplete", "de"))
        self.assertIn("Abhängigkeiten", evidence.reason("dependencies_changed", "de"))

    def test_legacy_proof_without_contracts_needs_review_after_new_grant(self):
        self.feature()
        self.write("src/app.py", "from shared_contract import parse")
        self.verify()
        file, = (self.root / ".quilt/local/evidence").glob("*.json")
        record = json.loads(file.read_bytes())
        del record["snapshot"]["dependencyHashes"], record["proof"]
        record["proof"] = pilot.fingerprint(record)
        file.write_text(json.dumps(record))
        self.assertEqual(self.inspect()["state"], "verified")
        self.provider()
        self.assertEqual(self.inspect()["reasons"], ["dependencies_changed"])
