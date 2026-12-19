"""Desktop project library. The reader and the library share a single loopback port."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import urlencode

from . import library

_picker = threading.Lock()
_open_picker = []


def start() -> int:
    """Open the installed Windows application, or the standalone folder picker."""
    if os.name == "nt":
        exe = library.windows_data() / "Programs" / "Quilt" / "Quilt.exe"
        if exe.is_file():
            os.startfile(str(exe))
            return 0
    from .launcher import launch
    return launch()


def _choose(*, advanced=False, documents=False) -> dict:
    # Tk windows need an owning UI thread. Run a short-lived dialog process,
    # never system shell commands or a path supplied by the web client.
    if not _picker.acquire(blocking=False):
        raise ValueError("A folder picker is already open.")
    try:
        archive = Path(sys.argv[0]).resolve()
        cmd = ([sys.executable, "-I", "-B", str(archive)] if archive.name == "quilt.pyz"
               else [sys.executable, "-B", "-m", "quilt"])
        mode = ["--documents"] if documents else ([] if advanced else ["--quick"])
        # The shell's stdin pipe is blocked in wait_for_shell. On Windows a child that
        # inherits it hangs while starting, until the window closes.
        with subprocess.Popen([*cmd, "desktop", "--pick", *mode], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as child:
            _open_picker[:] = [child]
            try:
                stdout, stderr = child.communicate()
            finally:
                _open_picker.clear()
        if child.returncode:
            # Only this known message is safe and useful to show. Others may name internal state.
            detail = stderr.decode("utf-8", "replace")
            hint = re.search(r"Project path is too long for Windows[^\r\n]*", detail)
            raise ValueError(hint[0] if hint else "Setup could not finish. Check folder permissions and try again.")
        return json.loads(stdout)
    finally:
        _picker.release()


def _close_picker():
    # A dialog must not outlive the window that asked for it.
    for child in list(_open_picker):
        try:
            child.kill()
        except OSError:
            pass


def projects():
    from .settings import load
    from .example import location
    entries = library.projects()
    example = location()
    for entry in entries:
        if Path(entry["path"]) == example:
            entry["example"] = True
        if entry["available"]:
            try:
                config = load(Path(entry["path"]))
                entry.update({key: config[key] for key in ("storage", "language", "agents")})
            except (OSError, RuntimeError, ValueError):
                entry["available"] = False
        if entry.get("logo"):
            args = urlencode({"repo": Path(entry["path"]).name, "path": entry["logo"]})
            entry["logo"] = f"project/{entry['id']}/api/asset?{args}"
    return {"projects": entries}


def action(name, args):
    if name == "example" and args == {}:
        from .example import open_example
        return {"id": library.register(open_example())}
    if name == "add" and args == {}:
        return _choose()
    if name == "configure" and args == {}:
        return _choose(advanced=True)
    if name == "documents" and args == {}:
        return _choose(documents=True)
    if not isinstance(args, dict) or set(args) != {"id"} or not isinstance(args["id"], str):
        raise ValueError("Invalid project selection.")
    key = args["id"]
    if name == "open":
        try:
            root = library.lookup(key)
        except (OSError, ValueError):
            raise ValueError("Project unavailable. Add the folder again.") from None
        library.register(root)
        return {"url": f"project/{key}/"}
    if name == "forget":
        library.forget(key)
        return {"ok": True}
    raise ValueError("Unknown action.")


def _pick_documents():
    import tkinter as tk
    from tkinter import filedialog, messagebox
    from .bootstrap import documents

    app = tk.Tk()
    app.withdraw()
    app.attributes("-topmost", True)
    try:
        folder = filedialog.askdirectory(parent=app, title="Quilt · Choose a folder for your wiki",
                                         mustexist=True)
        if not folder:
            return None
        root = Path(folder)
        if documents(root, dry_run=True):
            if not messagebox.askokcancel("Create a documents-only wiki?",
                    f"{root}\n\nQuilt will save imported copies under .quilt/ in this folder. "
                    "All project sources stay excluded. No agents or file monitoring will be connected.",
                    parent=app):
                return None
            documents(root)
        return root
    except (OSError, ValueError, RuntimeError) as exc:
        messagebox.showerror("Quilt", str(exc), parent=app)
        raise
    finally:
        app.destroy()


def run(pick=False, *, quick=False, documents=False) -> int:
    if pick:
        from .launcher import choose_project
        root = _pick_documents() if documents else (choose_project(quick=True) if quick else choose_project())
        print(json.dumps({"id": library.register(root)} if root else {"cancelled": True}), flush=True)
        return 0

    from .web import make_server
    server, url = make_server({}, desktop=True)
    # The native window owns stdin. An orderly close and a crash both
    # terminate the server, so no permanent background service is needed.
    def wait_for_shell():
        try:
            sys.stdin.buffer.read(1)
        finally:
            _close_picker()
            server.shutdown()

    with server:
        threading.Thread(target=wait_for_shell, daemon=True).start()
        print(url, flush=True)
        try:
            server.serve_forever(poll_interval=0.1)
        except KeyboardInterrupt:
            pass
    return 0


# Chromium-based browsers open a page as its own app window. Their publishers sign them,
# so this also works where Smart App Control blocks the unsigned Quilt.exe.
_WINDOWS_BROWSERS = ("msedge.exe", "chrome.exe", "brave.exe")
_LINUX_BROWSERS = ("microsoft-edge", "microsoft-edge-stable", "google-chrome", "google-chrome-stable",
                   "chromium", "chromium-browser", "brave-browser")
_MAC_BROWSERS = ("Microsoft Edge", "Google Chrome", "Chromium", "Brave Browser")
_IDLE = 600  # Seconds without a page report before a server without its own window stops.
_HANDOFF = 10  # A browser that exits sooner passed the window to an instance that was running.


def _browsers():
    if os.name == "nt":
        import winreg
        for name in _WINDOWS_BROWSERS:
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(hive, "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\" + name) as key:
                        yield winreg.QueryValue(key, None)
                except OSError:
                    pass
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                     os.environ.get("LOCALAPPDATA")):
            if base:
                for rest in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe",
                             r"BraveSoftware\Brave-Browser\Application\brave.exe"):
                    yield str(Path(base) / rest)
    elif sys.platform == "darwin":
        for name in _MAC_BROWSERS:
            for base in (Path("/Applications"), Path.home() / "Applications"):
                yield str(base / f"{name}.app" / "Contents" / "MacOS" / name)
    else:
        for name in _LINUX_BROWSERS:
            yield shutil.which(name)


def _browser():
    return next((path.strip('"') for path in _browsers() if path and Path(path.strip('"')).is_file()), None)


def _snap(browser: str):
    """Return the snap name when the browser runs as a Linux snap."""
    if os.name == "nt" or sys.platform == "darwin":
        return None
    path = Path(browser)
    try:
        if browser.startswith("/snap/bin/"):
            return path.name
        # Ubuntu's chromium-browser is a small wrapper script that starts the snap.
        if path.resolve().name == "snap" or path.stat().st_size >= 8192:
            return path.name if path.resolve().name == "snap" else None
        found = re.search(rb"/snap/bin/([\w.-]+)", path.read_bytes())
        return found[1].decode() if found else None
    except OSError:
        return None


def _profile(state: Path, browser: str) -> Path:
    # A snap browser may only write below ~/snap/<name>/ and cannot use a hidden data folder.
    if name := _snap(browser):
        return Path.home() / "snap" / name / "common" / "quilt-window"
    return state / "browser"


def _show(url: str, state: Path):
    """Open url as an app window. Return the browser process, or None after using the default browser."""
    browser = _browser()
    if browser:
        try:
            return subprocess.Popen(
                [browser, f"--user-data-dir={_profile(state, browser)}", f"--app={url}", "--no-first-run",
                 "--no-default-browser-check", "--disable-sync", "--disable-background-networking",
                 "--disable-component-update", "--window-size=1240,820"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
    import webbrowser
    webbrowser.open(url)
    return None


def _lock(handle) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _say(text: str):
    # pythonw.exe has no console. Its standard streams are None.
    if sys.stdout:
        print(text, flush=True)


def app(*, idle: float = _IDLE, show=_show) -> int:
    """Serve the project library and open it in an app window. One instance per user."""
    from .web import make_server
    state = library._directory().parent / "app"
    state.mkdir(parents=True, exist_ok=True)
    info = state / "instance.json"
    with open(state / "instance.lock", "a+b") as handle:
        if not _lock(handle):
            # Another instance owns the server. Ask it for another window instead.
            try:
                url = json.loads(info.read_text("utf-8"))["url"]
            except (OSError, ValueError, KeyError):
                raise ValueError("Quilt is already starting. Try again in a moment.") from None
            show(url, state)
            return 0
        server, url = make_server({}, desktop=True)
        seen = [time.monotonic()]
        process_request = server.process_request

        def track(request, address):
            seen[0] = time.monotonic()
            process_request(request, address)
        server.process_request = track
        with server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
            thread.start()
            info.write_text(json.dumps({"url": url, "pid": os.getpid()}), "utf-8")
            _say(f"Quilt is open at {url}\nClose its window or press Ctrl+C to stop.")
            opened = time.monotonic()
            window = show(url, state)
            fallback = window is None
            try:
                while True:
                    time.sleep(0.5)
                    now = time.monotonic()
                    if window is not None and window.poll() is not None:
                        if now - opened > _HANDOFF:
                            break  # The user closed the window this process owns.
                        window = None  # The browser handed the window to a running instance.
                    if not fallback and window is None and now - opened > 15 and seen[0] < opened:
                        # No page ever loaded, so the browser could not start. Use the default one.
                        fallback = True
                        import webbrowser
                        webbrowser.open(url)
                    # macOS keeps a browser running without windows. Stop once every page went quiet.
                    if now - seen[0] > idle and (window is None or sys.platform == "darwin"):
                        break
            except KeyboardInterrupt:
                pass
            finally:
                if window is not None and window.poll() is None and sys.platform == "darwin":
                    window.terminate()
                _close_picker()
                server.shutdown()
                thread.join(5)
                try:
                    info.unlink()
                except OSError:
                    pass
    return 0
