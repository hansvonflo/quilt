"""Exercise setup and cancellation without opening a native window."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from quilt.cli import main
from quilt.launcher import launch, _choose_settings, _defaults
from quilt.settings import load
from quilt.pilot import INDEX
from quilt.setup import _guidance, configure


class SetupControlsTests(unittest.TestCase):
    def test_native_form_renders_both_languages_and_returns_selected_scope(self):
        try:
            import tkinter as tk
            from tkinter import ttk
        except ImportError:
            self.skipTest("Tk is optional for terminal users")
        try:
            app = tk.Tk()
        except tk.TclError:
            self.skipTest("No display for Tk")
        app.withdraw()
        self.addCleanup(app.destroy)
        # Exercise the actual widget bindings without displaying a modal dialog.
        self.enterContext(patch.object(tk.Toplevel, "deiconify"))
        self.enterContext(patch.object(tk.Toplevel, "grab_set"))
        def widgets(widget):
            for child in widget.winfo_children():
                yield child
                yield from widgets(child)
        def select(dialog):
            controls = list(widgets(dialog))
            storage, language, clients = [x for x in controls if isinstance(x, ttk.Combobox)]
            # New folders start in English, like the library, the CLI and Quick setup.
            self.assertEqual((storage.current(), language.current(), clients.current()), (0, 1, 0))
            self.assertEqual("Quilt · Setup", dialog.title())
            storage.current(1)
            language.current(0)
            language.event_generate("<<ComboboxSelected>>")
            self.assertIn("Einrichtung", dialog.title())
            clients.current(2)
            sources, _, _, rules = [x for x in controls if isinstance(x, tk.Text)]
            sources.insert("1.0", "src/**\ntests")
            rules.insert("1.0", "Project rule")
            buttons = {x.cget("text"): x for x in controls if isinstance(x, (ttk.Button, ttk.Checkbutton))}
            buttons["Lesen, Suche und Status"].invoke()
            buttons["Vorschau"].invoke()
        self.enterContext(patch.object(app, "wait_window", select))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            options = _choose_settings(app, root, _defaults(root))
            self.assertEqual(options, {"local": False, "language": "de", "agents": ("codex", "claude"),
                                       "include": ["src/**", "tests"], "rules": ["Project rule"], "allow": []})
            self.assertEqual(list(root.iterdir()), [])

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime unavailable")
    def test_library_prompts_select_language_clients_and_storage(self):
        library = Path(__file__).resolve().parents[1] / "quilt/static/library.js"
        script = """
        const vm = require("node:vm"), fs = require("node:fs"), assert = require("node:assert/strict");
        const dummy = {addEventListener() {}, querySelectorAll() { return []; }, querySelector() { return {}; }};
        const ctx = {document: {...dummy, hidden:true}, window:dummy, setInterval() {}, clearInterval() {}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
        for (const language of ["de", "en"]) for (const client of ["codex", "claude", "both"])
          for (const storage of ["classic", "local", "auto"]) {
            const {init, wiki} = ctx.setupPrompts(storage, language, client);
            assert(init.includes("--language " + language));
            assert.equal(init.includes("--agent codex"), client !== "claude");
            assert.equal(init.includes("--agent claude"), client !== "codex");
            assert.equal(init.includes("--classic"), storage === "classic");
            assert.equal(init.includes("--local"), storage === "local");
            assert(init.includes("--register --dry-run"));
            assert(wiki.includes(language === "de" ? "Deutsch" : "English"));
            assert(wiki.includes(client === "claude" ? "quilt map" : "quilt_project"));
          }
        """
        subprocess.run(["node", "-e", script, str(library)], timeout=15, check=True)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime unavailable")
    def test_library_polls_only_while_visible(self):
        library = Path(__file__).resolve().parents[1] / "quilt/static/library.js"
        script = """
        const vm = require("node:vm"), fs = require("node:fs"), assert = require("node:assert/strict");
        const listeners = {}, timers = new Set(), requests = [], beats = [];
        const dummy = {addEventListener(name, f) { listeners[name] = f; }, querySelectorAll() { return []; },
                       querySelector() { return {}; }};
        const doc = {...dummy, hidden:true};
        const ctx = {document:doc, window:dummy, fetch(url) { requests.push(url); return new Promise(() => {}); },
                     setInterval(f, ms) {
                       // The `quilt app` heartbeat runs while hidden too. It only reports that the page is open.
                       if (ms === 30000) { beats.push(f); return f; }
                       assert.equal(ms, 4000); timers.add(f); return f; },
                     clearInterval(f) { timers.delete(f); }};
        vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
        assert.equal(beats.length, 1);
        beats[0]();
        assert.deepEqual(requests, ["api/alive"]);
        requests.length = 0;
        assert.equal(timers.size, 0);
        assert.equal(requests.length, 0);
        doc.hidden = false;
        listeners.visibilitychange();
        assert.equal(timers.size, 1);
        assert.deepEqual(requests, ["api/projects"]);
        doc.hidden = true;
        listeners.visibilitychange();
        assert.equal(timers.size, 0);
        """
        subprocess.run(["node", "-e", script, str(library)], timeout=15, check=True)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime unavailable")
    def test_library_paths_keep_the_folder_that_tells_same_names_apart(self):
        library = Path(__file__).resolve().parents[1] / "quilt/static/library.js"
        script = r"""
        const vm = require("node:vm"), fs = require("node:fs"), assert = require("node:assert/strict");
        const dummy = {addEventListener() {}, querySelectorAll() { return []; }, querySelector() { return {}; }};
        const ctx = {document: {...dummy, hidden:true}, window:dummy, setInterval() {}, clearInterval() {},
                     setTimeout() {}, clearTimeout() {}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
        const one = "C:\\Users\\Test\\Documents\\Kunden\\Kunde Ü-1\\packages\\Prüf Projekt";
        const two = "C:\\Users\\Test\\Documents\\Kunden\\Kunde Ü-2\\packages\\Prüf Projekt";
        assert.equal(ctx.pathLabel(one), "C:\\…\\packages\\Prüf Projekt");
        assert.equal(ctx.pathLabel(one, [two]), "C:\\…\\Kunde Ü-1\\packages\\Prüf Projekt");
        assert.equal(ctx.pathLabel(two, [one]), "C:\\…\\Kunde Ü-2\\packages\\Prüf Projekt");
        const deep = "/home/test-user/work/clients/north/checkouts/main/apps/web-frontend";
        assert.equal(ctx.pathLabel(deep, ["/home/test-user/work/clients/south/checkouts/main/apps/web-frontend"]),
                     "/…/north/checkouts/main/apps/web-frontend");
        // Over 58 characters, so only the drive tells them apart and the full path stays.
        const drive = "D:\\a\\b\\c\\d\\e\\f\\g\\h\\i\\j\\k\\l\\m\\n\\o\\p\\q\\r\\s\\t\\u\\v\\w\\x\\y\\z\\web-app";
        assert.equal(ctx.pathLabel(drive), "D:\\…\\z\\web-app");
        assert.equal(ctx.pathLabel(drive, ["E" + drive.slice(1)]), drive);
        assert.equal(ctx.pathLabel("C:\\Short\\Prüf Projekt", ["D:\\Short\\Prüf Projekt"]), "C:\\Short\\Prüf Projekt");
        """
        subprocess.run(["node", "-e", script, str(library)], timeout=15, check=True)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.enterContext(patch("quilt.library._directory", return_value=self.root / ".library"))
        tk = MagicMock()
        self.enterContext(patch.dict("sys.modules", {"tkinter": tk}))
        self.picker = tk.filedialog.askdirectory
        self.picker.return_value = str(self.root)
        self.dialog = tk.messagebox
        self.serve = self.enterContext(patch("quilt.web.serve"))
        def accept_defaults(app, root, config):
            return dict(local=config["storage"] == "local", agents=tuple(config["agents"]),
                        language=config["language"])
        self.settings = self.enterContext(patch("quilt.launcher._choose_settings", side_effect=accept_defaults))

    def test_cancel_never_writes_or_opens(self):
        self.picker.side_effect = ("", str(self.root))
        self.dialog.askokcancel.return_value = False
        self.assertEqual(launch(), 0)
        self.assertEqual(launch(), 0)
        self.dialog.askokcancel.assert_called_once()
        self.assertEqual(list(self.root.iterdir()), [])
        self.serve.assert_not_called()

    def test_existing_handbook_defaults_to_classic_and_prior_choices_win(self):
        manual = self.root / "docs" / "manual.md"
        manual.parent.mkdir()
        manual.write_text("# Existing")
        self.assertEqual(_defaults(self.root)["storage"], "classic")
        self.dialog.askokcancel.return_value = True
        self.assertEqual(launch(), 0)
        self.assertIn("classic · en · codex", self.dialog.askokcancel.call_args.args[1])
        self.assertIn("quilt restore ", self.dialog.showinfo.call_args.args[1])
        self.assertFalse((self.root / INDEX).exists())
        self.assertFalse((self.root / ".claude").exists())
        self.assertEqual(manual.read_text(), "# Existing")
        self.settings.side_effect = lambda *args: dict(local=True, language="en", agents=("claude",),
                                                       include=["src"], rules=["Use examples"], allow=["read"])
        self.assertEqual(launch(), 0)
        self.assertIn("Apply these changes?", self.dialog.askokcancel.call_args.args[1])
        self.assertEqual(_defaults(self.root), load(self.root))
        self.assertEqual(load(self.root)["agents"], ["claude"])
        self.assertEqual(load(self.root)["rules"], ["Use examples"])
        self.assertEqual(load(self.root)["include"], ["src"])
        self.assertEqual(load(self.root)["allow"], ["read"])

    def test_new_folders_default_to_english_unless_agent_guidance_is_german(self):
        self.assertEqual(_defaults(self.root)["language"], "en")
        (self.root / "AGENTS.md").write_text(_guidance(True, "de"), encoding="utf-8")
        self.assertEqual(_defaults(self.root)["language"], "de")

    def test_cancelling_options_leaves_folder_alone(self):
        self.settings.side_effect = lambda *args: None
        self.assertEqual(launch(), 0)
        self.dialog.askokcancel.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])
        self.serve.assert_not_called()

    def test_setup_reopen_and_reattach_with_confirmation(self):
        self.dialog.askokcancel.return_value = True
        self.assertEqual(launch(), 0)
        self.serve.assert_called_once_with([self.root])
        self.assertIn(".codex/config.toml", self.dialog.askokcancel.call_args.args[1])
        self.assertTrue((self.root / ".quilt/local/quilt.db").exists())
        self.assertTrue((self.root / INDEX).exists())
        self.assertEqual(launch(), 0)
        self.dialog.askokcancel.assert_called_once()
        self.assertEqual(self.serve.call_count, 2)
        configure(self.root, ("codex",), local=True, remove=True)
        self.assertEqual(launch(), 0)
        self.assertEqual(self.dialog.askokcancel.call_count, 2)
        self.assertTrue((self.root / ".codex/config.toml").exists())
        self.assertEqual(self.serve.call_count, 3)

    def test_reports_preflight_errors(self):
        folder = self.root / ".codex"
        folder.mkdir()
        (folder / "config.toml").write_text("invalid={")
        self.assertEqual(launch(), 1)
        self.dialog.showerror.assert_called_once()
        self.assertFalse((self.root / ".quilt").exists())
        self.serve.assert_not_called()

    def test_default_init_is_codex_only_for_new_projects(self):
        with patch("sys.argv", ["quilt", "init", str(self.root)]), patch("builtins.print"):
            self.assertEqual(main(), 0)
        self.assertTrue((self.root / INDEX).exists())
        self.assertTrue((self.root / ".codex/config.toml").exists())
        self.assertFalse((self.root / ".claude").exists())
        self.assertFalse((self.root / "docs").exists())
