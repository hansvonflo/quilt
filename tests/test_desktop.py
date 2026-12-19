"""The native desktop serves one library, with separately scoped readers."""
import ast
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from http.client import HTTPConnection

from quilt import desktop, library
from quilt.cli import main
from quilt.local import set_theme, add_asset
from quilt.pilot import INDEX
from quilt.web import make_server


class LibraryServerTests(unittest.TestCase):
    def test_setup_failure_names_only_a_too_long_path(self):
        class Child:
            def __init__(self, stderr):
                self.stderr, self.returncode = stderr, 1
            def __call__(self, *args, **kwargs):
                return self
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
            def communicate(self):
                return b"", self.stderr
        long = "Quilt: Project path is too long for Windows (300 characters needed, 259 allowed). Move it.\r\n"
        with patch("quilt.desktop.subprocess.Popen", Child(long.encode())):
            with self.assertRaisesRegex(ValueError, r"^Project path is too long for Windows \(300.*Move it\.$"):
                desktop._choose()
        with patch("quilt.desktop.subprocess.Popen", Child(b"Quilt: C:\\secret\\state.json broken")):
            with self.assertRaisesRegex(ValueError, "^Setup could not finish"):
                desktop._choose()

    def test_closing_the_window_also_closes_an_open_folder_picker(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(child.kill)
        desktop._open_picker[:] = [child]
        try:
            desktop._close_picker()
            self.assertIsNotNone(child.wait(10))
        finally:
            desktop._open_picker.clear()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.enterContext(patch("quilt.library._directory", return_value=base / "app-data"))
        self.enterContext(patch("builtins.print"))
        self.root = base / "A & B" / "work"
        self.root.mkdir(parents=True)
        self.server, url = make_server({}, desktop=True)
        self.prefix = urlsplit(url).path
        self.origin = "http://" + urlsplit(url).netloc
        worker = threading.Thread(target=self.server.serve_forever, args=(.03,), daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.server.shutdown)

    def call(self, path, status=200, *, action=None, data=None, headers=None, raw=False):
        client = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            if action:
                h = {"Origin": self.origin, "Content-Type": "application/json", "X-Quilt-Action": action}
                client.request("POST", self.prefix + path, json.dumps(data or {}), h | (headers or {}))
            else:
                client.request("GET", self.prefix + path, headers=headers or {})
            response = client.getresponse()
            body = response.read()
            self.assertEqual(status, response.status, (path, body[:100]))
            return body if raw else json.loads(body)
        finally:
            client.close()

    def init(self):
        self.assertEqual(main(["init", "--local", str(self.root)]), 0)
        return self.call("api/projects")["projects"][0]

    def test_bundled_handbook_is_opt_in_and_keeps_edits_after_forget(self):
        self.assertIn(b'id="example"', self.call("", raw=True))
        self.assertEqual(self.call("api/projects")["projects"], [])
        self.call("api/example", 409, action="example", data={"path": str(self.root)})
        self.call("api/example", 403, action="example", headers={"Origin": "null"})
        item = self.call("api/example", action="example")
        entry, = self.call("api/projects")["projects"]
        self.assertTrue(entry["example"])
        self.assertEqual(entry["pages"], 61)
        self.assertEqual(entry["agents"], [])
        reader = self.call("api/open", action="open", data=item)["url"]
        self.call(reader + "api/example", 403, action="example")
        self.assertTrue(self.call(entry["logo"], raw=True).startswith(b"\x89PNG"))
        page = reader + "api/page?repo=Quilt&path=.quilt/wiki/search-shortcut.md"
        self.assertIn("Press Ctrl+K to open Search from any page.", self.call(page)["text"])
        wiki = Path(entry["path"]) / ".quilt"
        config = json.loads((wiki / "local/settings.json").read_bytes())
        self.assertEqual(config["exclude"], ["**"])
        self.assertIn("edit", config["allow"])
        articles = [p.read_text("utf-8") for p in (wiki / "wiki").glob("*.md")]
        self.assertEqual(sum(p.count("```quilt-flow") for p in articles), 37)
        self.assertEqual(len([s for s in (wiki / "wiki/index.md").read_text("utf-8").splitlines()
                              if s.startswith("## ")]), 13)
        note = wiki / "wiki/search-shortcut.md"
        note.write_text("# My own shortcut", encoding="utf-8")
        self.call("api/forget", action="forget", data=item)
        self.assertEqual(self.call("api/example", action="example"), item)
        self.assertEqual(self.call(page)["text"], "# My own shortcut")
        self.assertFalse((self.root / ".quilt").exists())

    def test_bundled_handbook_fails_closed_for_an_unrelated_folder(self):
        from quilt.example import location
        folder = location()
        folder.mkdir(parents=True)
        other = folder / "existing.md"
        other.write_bytes(b"untouched")
        self.call("api/example", 409, action="example")
        self.assertEqual(list(folder.iterdir()), [other])
        self.assertEqual(other.read_bytes(), b"untouched")
        self.assertEqual(library.projects(), [])

    def test_open_example_from_cli_works_outside_a_project(self):
        from quilt.example import location
        with patch("quilt.web.serve") as serve:
            self.assertEqual(main(["open", "--example", str(self.root)]), 1)
            serve.assert_not_called()
            self.assertFalse(location().exists())
            self.assertEqual(main(["open", "--example", "--no-browser", "--port", "8123"]), 0)
            serve.assert_called_once_with([location()], 8123, False)
            self.assertTrue((location() / INDEX).is_file())

    def test_register_while_open_and_forget_keeps_wiki(self):
        self.assertIn(b"library.js", self.call("", raw=True))
        self.assertTrue(self.call("logo.png", raw=True).startswith(b"\x89PNG"))
        # Pages load the small icon on every visit. The full logo is only artwork for packaging.
        icon = self.call("icon.png", raw=True)
        self.assertTrue(icon.startswith(b"\x89PNG") and len(icon) < 32_000)
        for page in ("library.html", "index.html"):
            html = (Path(desktop.__file__).parent / "static" / page).read_text("utf-8")
            self.assertNotIn("logo.png", html)
        self.assertEqual(main(["init", "--local", "--dry-run", str(self.root)]), 0)
        self.assertEqual(self.call("api/projects"), {"projects": []})
        entry = self.init()
        self.assertEqual(self.init()["id"], entry["id"])
        self.assertEqual(len(self.call("api/projects")["projects"]), 1)
        item = {"id": entry["id"]}
        reader = self.call("api/open", action="open", data=item)["url"]
        self.assertIn(b"app.js", self.call(reader, raw=True))
        self.assertEqual(self.call(reader + "api/index")[0]["library"], "../../")
        page = reader + "api/page?repo=work&path=" + INDEX
        self.assertTrue(self.call(page)["starter"])
        self.call("api/forget", action="forget", data=item)
        self.assertEqual(self.call("api/projects")["projects"], [])
        self.call(page, 404)
        self.assertTrue((self.root / INDEX).is_file())
        self.assertTrue((self.root / ".codex/config.toml").is_file())

    def test_classic_registration_shows_language_and_clients_but_no_private_rules(self):
        self.assertEqual(main(["init", "--classic", "--language", "de", "--agent", "codex",
                               "--rule", "Private local rule", "--register", str(self.root)]), 0)
        project, = self.call("api/projects")["projects"]
        self.assertEqual(project["storage"], "classic")
        self.assertEqual(project["language"], "de")
        self.assertEqual(project["agents"], ["codex"])
        self.assertNotIn("Private local rule", str(project))
        page = self.call("project/" + project["id"] + "/api/page?repo=work&path=docs/index.md")
        self.assertIn("Projektwiki", page["text"])

    def test_same_folder_name_independent_logo_and_theme(self):
        first = self.init()
        (self.root / "img.gif").write_bytes(b"GIF89atest")
        set_theme(self.root, {"name": "First", "logo": add_asset(self.root, "img.gif")})
        self.root = self.root.parent.parent / "another" / "work"
        self.root.mkdir(parents=True)
        self.init()
        set_theme(self.root, {"name": "Second"})
        a, b = self.call("api/projects")["projects"]
        self.assertEqual({a["name"], b["name"]}, {"First", "Second"})
        for entry in (a, b):
            doc = self.call("project/" + entry["id"] + "/api/index")[0]
            self.assertEqual(doc["theme"]["name"], entry["name"])
            if entry["id"] == first["id"]:
                self.assertEqual(self.call(entry["logo"], raw=True), b"GIF89atest")
            else:
                self.assertIsNone(entry["logo"])

    def test_actions_require_window_origin_and_registered_ids(self):
        item = {"id": self.init()["id"]}
        for headers in ({"Origin": "null"}, {"Host": "not-local"}, {"Content-Type": "text/plain"},
                        {"Sec-Fetch-Site": "cross-site"}, {"X-Quilt-Action": "open"}):
            self.call("api/forget", 403, action="forget", data=item, headers=headers)
        self.assertEqual(len(self.call("api/projects")["projects"]), 1)
        for key in ["../secret", "a" * 64, str(self.root), None]:
            self.call("api/open", 409, action="open", data={"id": key})
        self.call("api/index", 404)
        self.call("api/restore", 403, action="restore")
        self.call("project/" + item["id"] + "/api/projects", 404)
        self.call("api/projects", 404, headers={"Host": "example.test"})

    def test_add_only_uses_native_picker(self):
        with patch("quilt.desktop._choose", return_value={"cancelled": True}) as choose:
            self.call("api/add", 409, action="add", data={"path": str(self.root)})
            choose.assert_not_called()
            self.assertEqual(self.call("api/add", action="add"), {"cancelled": True})
            choose.assert_called_once_with()
        self.assertEqual(self.call("api/projects")["projects"], [])

    def test_installer_reports_registration_failure_and_can_retry(self):
        with patch("quilt.library.register", side_effect=PermissionError):
            self.assertEqual(main(["init", "--local", str(self.root)]), 1)
        self.assertTrue((self.root / INDEX).exists())
        self.assertEqual(self.init()["pages"], 1)

    def test_dialog_subprocess_cancel_and_success(self):
        with patch("quilt.launcher.choose_project", return_value=None):
            self.assertEqual(desktop.run(True), 0)
        self.assertEqual(library.projects(), [])
        entry = self.init()
        with patch("quilt.launcher.choose_project", return_value=self.root):
            self.assertEqual(desktop.run(True), 0)
        self.assertEqual(library.projects()[0]["id"], entry["id"])


REPO = Path(__file__).resolve().parents[1]
# Replaces the Tk folder picker with an instant cancel, so no window opens.
CANCEL = """import tkinter, tkinter.filedialog
class Tk:
    def __getattr__(self, name):
        return lambda *args, **kwargs: None
tkinter.Tk = Tk
tkinter.filedialog.askdirectory = lambda **kwargs: ""
"""


class ShellContractTests(unittest.TestCase):
    """Quilt.exe keeps a redirected stdin open while the server runs."""

    def test_child_processes_never_inherit_the_shell_pipe(self):
        # A child that shares the pipe the server blocks on hangs while starting on Windows.
        for path in (REPO / "quilt").glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text("utf-8"))):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"
                        and node.func.attr in {"run", "Popen", "call", "check_call", "check_output"}):
                    self.assertTrue({"stdin", "input"} & {k.arg for k in node.keywords},
                                    f"{path.name}:{node.lineno} inherits stdin")

    def test_folder_picker_answers_while_the_shell_holds_stdin(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        (base / "stub").mkdir()
        (base / "stub/sitecustomize.py").write_text(CANCEL, encoding="utf-8")
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(base / "stub"), str(REPO)]),
                   QUILT_LIBRARY_DIR=str(base / "library"))
        for key in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "CODEX_HOME", "XDG_DATA_HOME"):
            env[key] = str(base / "user" / key)
        server = subprocess.Popen([sys.executable, "-B", "-m", "quilt", "desktop"], cwd=base, env=env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            url = urlsplit(server.stdout.readline().decode().strip())
            self.assertEqual(url.hostname, "127.0.0.1")
            for _ in range(2):
                client = HTTPConnection(url.hostname, url.port, timeout=20)
                started = time.monotonic()
                try:
                    client.request("POST", url.path + "api/add", "{}", {
                        "Origin": f"http://{url.netloc}", "Content-Type": "application/json",
                        "X-Quilt-Action": "add"})
                    response = client.getresponse()
                    self.assertEqual((response.status, json.loads(response.read())), (200, {"cancelled": True}))
                finally:
                    client.close()
                self.assertLess(time.monotonic() - started, 15)
        finally:
            server.stdin.close()
            try:
                server.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()
                server.communicate()
        self.assertEqual(server.returncode, 0)


class AppWindowTests(unittest.TestCase):
    """`quilt app` serves the library to a browser window on any platform."""
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.base = Path(area.name)
        env = patch.dict(os.environ, {"QUILT_LIBRARY_DIR": str(self.base / "library" / "projects")})
        env.start()
        self.addCleanup(env.stop)
        self.state = self.base / "library" / "app"
        quiet = patch("quilt.desktop._say")
        quiet.start()
        self.addCleanup(quiet.stop)

    def test_without_an_own_window_the_server_stops_once_pages_go_quiet(self):
        from urllib.request import urlopen
        seen = []

        def show(url, state):
            seen.append(urlopen(url, timeout=5).read())
            seen.append(urlopen(url + "api/alive", timeout=5).read())
            self.assertTrue((state / "instance.json").is_file())
        started = time.monotonic()
        self.assertEqual(desktop.app(idle=0.8, show=show), 0)
        self.assertLess(time.monotonic() - started, 10)
        self.assertIn(b"library.js", seen[0])
        self.assertEqual(seen[1], b"{}")
        self.assertFalse((self.state / "instance.json").exists())

    def test_closing_the_owned_window_stops_the_server(self):
        class Window:
            calls = 0
            def poll(self):
                Window.calls += 1
                return None if Window.calls < 3 else 0
        with patch("quilt.desktop._HANDOFF", 0):
            self.assertEqual(desktop.app(idle=3600, show=lambda url, state: Window()), 0)
        self.assertGreaterEqual(Window.calls, 3)

    def test_a_second_start_asks_the_running_instance_for_a_window(self):
        self.state.mkdir(parents=True)
        (self.state / "instance.json").write_text(json.dumps({"url": "http://127.0.0.1:9/x/"}), "utf-8")
        with open(self.state / "instance.lock", "a+b") as held:
            self.assertTrue(desktop._lock(held))
            shown = []
            self.assertEqual(desktop.app(show=lambda url, state: shown.append(url)), 0)
        self.assertEqual(shown, ["http://127.0.0.1:9/x/"])

    def test_app_window_uses_its_own_profile_and_falls_back_to_the_default_browser(self):
        with patch("quilt.desktop._browser", return_value="C:/Browser/browser.exe"), \
                patch("quilt.desktop.subprocess.Popen") as popen:
            desktop._show("http://127.0.0.1:1/p/", self.state)
        args = popen.call_args[0][0]
        self.assertEqual(args[0], "C:/Browser/browser.exe")
        self.assertIn("--app=http://127.0.0.1:1/p/", args)
        self.assertIn(f"--user-data-dir={self.state / 'browser'}", args)
        with patch("quilt.desktop._browser", return_value=None), patch("webbrowser.open") as opened:
            self.assertIsNone(desktop._show("http://127.0.0.1:1/p/", self.state))
        opened.assert_called_once_with("http://127.0.0.1:1/p/")

    def test_first_existing_browser_wins(self):
        real = self.base / "chrome.exe"
        real.write_bytes(b"")
        with patch("quilt.desktop._browsers", return_value=iter([None, str(self.base / "missing.exe"), f'"{real}"'])):
            self.assertEqual(desktop._browser(), str(real))

    @unittest.skipIf(os.name == "nt", "Snap is a Linux packaging format")
    def test_snap_browsers_keep_their_profile_inside_the_snap_home(self):
        wrapper = self.base / "chromium-browser"
        wrapper.write_text("#!/bin/sh\nexec /snap/bin/chromium \"$@\"\n")
        with patch("quilt.desktop.sys.platform", "linux"):
            self.assertEqual(desktop._profile(self.state, str(wrapper)),
                             Path.home() / "snap" / "chromium" / "common" / "quilt-window")
