"""Exercise an extracted portable archive with no system Python, Git, model or prior project."""
from argparse import ArgumentParser
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.parse import urlsplit
from zipfile import ZipFile

CANCEL = """import tkinter, tkinter.filedialog
class Tk:
    def __getattr__(self, name):
        return lambda *args, **kwargs: None
tkinter.Tk = Tk
tkinter.filedialog.askdirectory = lambda **kwargs: ""
"""


def test_runtime(archive: Path, folder: Path):
    with ZipFile(archive) as package:
        package.extractall(folder)
    assert (folder / "Quilt.exe").is_file()
    assert not (folder / "runtime.txt").exists(), "Installed paths would override the portable runtime"
    assert not list(folder.rglob(".quilt"))
    runtime = folder / "bin"
    project = folder.parent / "Test project"
    project.mkdir()
    env = dict(os.environ, HOME=str(folder.parent), USERPROFILE=str(folder.parent),
               LOCALAPPDATA=str(folder.parent / "Local"), APPDATA=str(folder.parent / "Roaming"),
               PATH=os.path.join(os.environ["SystemRoot"], "System32"),
               QUILT_LIBRARY_DIR=str(folder.parent / "Library"))
    options = dict(cwd=project, env=env)

    def cli(*args):
        return subprocess.check_output([runtime / "quilt.cmd", *args], **options, timeout=30, encoding="utf-8")

    assert cli("--version").strip() == "Quilt " + archive.name.split("-")[1]
    # The Edge launcher must point at files that exist and run the library without Quilt.exe.
    launcher = (folder / "Quilt in Edge.cmd").read_text("ascii")
    assert "bin\\pythonw.exe" in launcher and "bin\\quilt.pyz" in launcher and launcher.rstrip().endswith(" app")
    assert (runtime / "pythonw.exe").is_file()
    probe = (
        "import json, sys, urllib.request\n"
        "from quilt import desktop\n"
        "pages = []\n"
        "def show(url, state):\n"
        "    pages.append(urllib.request.urlopen(url, timeout=10).read())\n"
        "    pages.append(urllib.request.urlopen(url + 'api/alive', timeout=10).read())\n"
        "desktop.app(idle=1.5, show=show)\n"
        "print(json.dumps([b'library.js' in pages[0], pages[1] == b'{}']))\n")
    shown = subprocess.check_output([runtime / "python.exe", "-I", "-B", "-c", probe], **options,
                                    timeout=60, encoding="utf-8")
    assert json.loads(shown.strip().splitlines()[-1]) == [True, True], shown
    python = [runtime / "python.exe", "-I", "-B"]
    paths = subprocess.check_output([*python, "-c", "import sys, json;print(json.dumps(sys.path))"],
                                    **options, timeout=10)
    assert all(Path(path).is_relative_to(runtime) for path in json.loads(paths))
    command = [*python, runtime / "quilt.pyz", "desktop"]
    source = project / "export.js"
    source.write_text("function reports() { return []; }\n", encoding="utf-8")
    cli("setup", "--agent", "cli", "--dry-run")
    assert set(project.iterdir()) == {source}
    cli("setup", "--agent", "cli")
    assert (project / ".quilt/local/skills").is_dir()
    assert cli("guide").strip()
    assert json.loads(cli("plan", "--json"))
    assert json.loads(cli("watch", "status"))["state"] == "watching"
    assert not (project / ".codex").exists() and not (project / ".claude").exists()
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, **options) as app:
        try:
            url = urlsplit(app.stdout.readline().decode().strip())
            assert url.hostname == "127.0.0.1" and url.port
            origin = f"http://{url.netloc}"

            def request(path, data=None):
                connection = HTTPConnection(url.hostname, url.port, timeout=10)
                try:
                    if data is None:
                        connection.request("GET", url.path + path)
                    else:
                        headers = {"Content-Type": "application/json", "Origin": origin, "X-Quilt-Action": path.rsplit("/", 1)[-1]}
                        connection.request("POST", url.path + path, json.dumps(data), headers)
                    response = connection.getresponse()
                    assert response.status == 200, (path, response.status)
                    return response.read()
                finally:
                    connection.close()

            assert b"library.js" in request("")
            item, = json.loads(request("api/projects"))["projects"]
            reader = "project/" + item["id"] + "/"
            assert b"app.js" in request(reader)
            for asset in ("app.js", "style.css", "articles.js", "articles.css"):
                assert request(reader + asset)
            source.write_text("// Export format: Press Ctrl+E to export reports.\n"
                              "// Why: Keep reports easy to share.\n"
                              "function exportReport() { return 'csv'; }\n", encoding="utf-8")
            body = {"repo": project.name, "action": "poll"}
            event = json.loads(request(reader + "api/watch", body))
            assert event["state"] == "created", event
            (project / "test_export.py").write_text("def test_export_csv(): pass\n", encoding="utf-8")
            update = json.loads(request(reader + "api/watch", body))
            assert update["state"] == "updated" and event["path"] == update["path"]
            assert json.loads(request(reader + "api/watch", body))["revision"] == 2
            example = json.loads(request("api/example", {}))
            example_url = json.loads(request("api/open", example))["url"]
            assert example_url != reader
            page = json.loads(request(example_url + "api/page?repo=Quilt&path=.quilt/wiki/search-shortcut.md"))
            assert "Press Ctrl+K to open Search from any page." in page["text"]
            assert len(json.loads(request("api/projects"))["projects"]) == 2
            assert not list(folder.rglob(".quilt")), "Example must not modify the installed program"
            # Quilt.exe keeps stdin open. The bundled picker child must still answer at once.
            # Only this extracted copy loads a stub that cancels instead of opening Tk.
            config, = runtime.glob("python*._pth")
            original = config.read_bytes()
            (runtime / "sitecustomize.py").write_text(CANCEL, encoding="utf-8")
            config.write_bytes(original + b"import site\n")
            try:
                started = time.monotonic()
                assert json.loads(request("api/add", {})) == {"cancelled": True}
                assert time.monotonic() - started < 10
            finally:
                config.write_bytes(original)
                (runtime / "sitecustomize.py").unlink()
        finally:
            app.stdin.close()
            try:
                assert app.wait(10) == 0
            except subprocess.TimeoutExpired:
                app.kill()
                raise
    result = json.loads(cli("session", "Show the export format next to Export.", "--json"))
    assert result["wiki"][0]["path"] == event["path"]
    assert "Ctrl+E" in result["wiki"][0]["excerpt"]


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Trusted local release ZIP from windows/portable.py")
    if not __debug__:
        parser.error("Run tests without -O.")
    with tempfile.TemporaryDirectory() as temporary:
        test_runtime(parser.parse_args().archive, Path(temporary).resolve() / "Portable Quilt")
    print("PASS. Portable CLI, server, assets, automatic notes, fresh session, bundled wiki and folder picker.")
