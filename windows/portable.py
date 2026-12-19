"""Build a self-contained x64 Windows release using a local CPython installation."""
import argparse
import hashlib
import io
from pathlib import Path
import platform
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import tomllib
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = Path(sys.base_prefix)
MODULES = """
importer factcheck example
__init__ __main__ authoring autowiki bootstrap changes cli commands context core dependencies
desktop discovery editor evidence guard history hooks jobs knowledge launcher legacy library
local locking mcp migration pilot quality registry safety session settings setup skills status web
""".split()
ASSETS = """
app.js articles.css articles.js index.html library.css library.html library.js icon.png logo.png logo.svg
marked.js marked.LICENSE.md style.css
""".split()


LAUNCHER = "Quilt in Edge.cmd"


def bundle_python(target):
    """Include the official interpreter, Tcl/Tk and stdlib, without site packages."""
    for name in "python.exe pythonw.exe python314.dll python3.dll vcruntime140.dll vcruntime140_1.dll LICENSE.txt".split():
        shutil.copyfile(RUNTIME / name, target / name)
    for name in """
        _asyncio.pyd _bz2.pyd _ctypes.pyd _decimal.pyd _elementtree.pyd _hashlib.pyd _lzma.pyd
        _multiprocessing.pyd _overlapped.pyd _queue.pyd _socket.pyd _sqlite3.pyd _ssl.pyd _tkinter.pyd
        _uuid.pyd _wmi.pyd _zoneinfo.pyd _zstd.pyd libcrypto-3.dll libffi-8.dll libssl-3.dll pyexpat.pyd
        select.pyd sqlite3.dll tcl86t.dll tk86t.dll unicodedata.pyd zlib1.dll
    """.split():
        shutil.copyfile(RUNTIME / "DLLs" / name, target / name)
    lib = RUNTIME / "Lib"
    # CPython reads this ZIP directly. The outer release ZIP handles compression.
    with ZipFile(target / "python314.zip", "x") as archive:
        for module in sorted(sys.stdlib_module_names - {"ensurepip", "idlelib", "venv", "test"}):
            folder = lib / module
            files = sorted(folder.rglob("*.py")) if folder.is_dir() else [lib / (module + ".py")]
            for path in files:
                if path.is_file() and "test" not in path.relative_to(lib).parts:
                    archive.writestr(ZipInfo(path.relative_to(lib).as_posix()), path.read_bytes())
    # No imports from the working directory, environment, registry or another Python.
    (target / "python314._pth").write_text("python314.zip\n.\nquilt.pyz\n", encoding="ascii")
    for package in ("tcl8", "tcl8.6", "tk8.6"):
        for path in (RUNTIME / "tcl" / package).rglob("*"):
            if not path.is_file() or {"demos", "tzdata"} & set(path.relative_to(RUNTIME).parts):
                continue
            if path.name not in ("license.terms", "tclIndex") and path.suffix not in (
                    ".enc", ".tcl", ".tm", ".msg", ".gif", ".png"):
                continue
            dest = target / path.relative_to(RUNTIME)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)


def bundle_quilt(target, version):
    # Run the installer's code without importing it, so no bytecode lands in the checkout.
    install = runpy.run_path(str(ROOT / "install.py"), run_name="quilt_install")
    package = install["_build"]()
    if install["_version"](package) != version:
        raise ValueError("Check Quilt's package version")
    data = package["quilt.pyz"][0]
    with ZipFile(io.BytesIO(data)) as archive:
        allowed = {"__main__.py", *(f"quilt/{name}.py" for name in MODULES),
                   *(f"quilt/static/{name}" for name in ASSETS)}
        index = archive.read("quilt/handbook/index.md").decode("utf-8")
        articles = set(re.findall(r"\(([a-z0-9-]+\.md)\)", index))
        if len(articles) != 60:
            raise ValueError("Check the 60 articles in the bundled Quilt wiki")
        allowed.update("quilt/handbook/" + name for name in articles | {
            "index.md", "theme.json", "assets/436dfd2b688ee54171ebbb1b.png",
            "assets/cab24aee066b4f4265d3fd15.png"})
        if set(archive.namelist()) != allowed:
            raise ValueError(f"Review release file changes: {set(archive.namelist()) ^ allowed}")
        (target.parent / "Marked-LICENSE.md").write_bytes(archive.read("quilt/static/marked.LICENSE.md"))
    (target / "quilt.pyz").write_bytes(data)
    (target / "quilt.cmd").write_text(
        '@echo off\nif /i "%~1"=="start" if "%~2"=="" (\n  start "" "%~dp0..\\Quilt.exe"\n  exit /b\n)\n'
        '"%~dp0python.exe" -I -B -X utf8 "%~dp0quilt.pyz" %*\n', encoding="ascii")
    # Smart App Control blocks the unsigned Quilt.exe. This opens the same library through
    # the signed Python and browser instead, so it needs no exception from Windows.
    (target.parent / LAUNCHER).write_text(
        '@echo off\nrem Opens Quilt in a browser app window, for example when Windows blocks Quilt.exe.\n'
        'start "" "%~dp0bin\\pythonw.exe" -I -B -X utf8 "%~dp0bin\\quilt.pyz" app\n', encoding="ascii")
    (target.parent / "THIRD-PARTY.txt").write_text(
        f"Quilt {version} for Windows x64\n"
        f"Includes CPython {platform.python_version()} for Windows with a packaged standard library,\n"
        "Tcl/Tk and an isolated import path. Development tools, examples, tests and\n"
        "third-party packages are omitted. See bin/LICENSE.txt, bin/tcl/tk8.6/license.terms,\n"
        "Marked-LICENSE.md, WebView2-LICENSE.txt and WebView2-NOTICE.txt.\n",
        encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    online = "https://github.com/hansvonflo/quilt/blob/main/"
    for folder in ("docs/", "quilt/static/", "quilt/handbook/"):
        readme = readme.replace("](" + folder, "](" + online + folder)
    (target.parent / "README.md").write_text(readme, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Directory for a new release ZIP")
    parser.add_argument("--sdk", type=Path, help="Extracted WebView2 SDK, if outside the NuGet cache")
    args = parser.parse_args()
    if (sys.platform != "win32" or sys.version_info[:2] != (3, 14)
            or platform.machine() != "AMD64" or sys.maxsize < 2**32):
        parser.error("Build with the full x64 CPython 3.14 Windows distribution including Tcl/Tk.")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    for name in ("Quilt.cs", "Quilt.manifest"):
        if f'"{version}.0"' not in (ROOT / "windows" / name).read_text("utf-8"):
            parser.error(f"Check the version in {name}")
    args.out.mkdir(parents=True, exist_ok=True)
    dest = args.out.resolve() / f"Quilt-{version}-windows-x64.zip"
    if dest.exists():
        parser.error(f"Choose a fresh output directory to avoid replacing {dest.name}")
    with tempfile.TemporaryDirectory() as staging:
        folder = Path(staging)
        # Process scope only: a source ZIP carries Mark-of-the-Web and policies may be Restricted.
        cmd = [shutil.which("pwsh") or "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
               str(ROOT / "windows/build.ps1"), "-OutputDir", str(folder)]
        if args.sdk:
            cmd += ["-WebViewSdkDirectory", str(args.sdk)]
        subprocess.run(cmd, check=True)
        runtime = folder / "bin"
        runtime.mkdir()
        bundle_quilt(runtime, version)
        bundle_python(runtime)
        with ZipFile(dest, "x", ZIP_DEFLATED) as archive:
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    archive.writestr(ZipInfo(path.relative_to(folder).as_posix()),
                                     path.read_bytes(), compress_type=ZIP_DEFLATED)
    print(dest)
    print(hashlib.sha256(dest.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
