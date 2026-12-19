"""Rehearse CLI installation only in isolated, disposable directories."""
import base64
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import install
from quilt import __version__


SOURCE = Path(__file__).resolve().parents[1]
LEGACY = "0.9.0"  # Synthetic previous release built from this checkout.
WINDOWS = SOURCE / "windows"
POWERSHELL = Path(os.environ.get("SYSTEMROOT", "C:/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
RELEASE_RUNTIME = (sys.platform == "win32" and sys.version_info[:2] == (3, 14)
                   and platform.machine() == "AMD64" and (Path(sys.base_prefix) / "DLLs").is_dir())


def snapshot(folder):
    return {p.relative_to(folder).as_posix(): (p.read_bytes(), p.stat().st_mode)
            for p in folder.rglob("*") if p.is_file()}


class InstallationTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.base = Path(area.name).resolve()
        self.bin = self.base / "Quilt bin"
        self.project = self.base / "Muster"
        self.project.mkdir()
        search = [str(self.bin), str(Path(sys.executable).parent)]
        if os.name == "nt":
            search.append(str(Path(os.environ["SYSTEMROOT"]) / "System32"))
        else:
            search.append(os.defpath)
        if git := shutil.which("git"):
            search.append(str(Path(git).parent))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(self.base), USERPROFILE=str(self.base),
                        LOCALAPPDATA=str(self.base / "local"), APPDATA=str(self.base / "app"),
                        CODEX_HOME=str(self.base / "codex"), QUILT_LIBRARY_DIR=str(self.base / "library"),
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_NO_LAZY_FETCH="1",
                        PATH=os.pathsep.join(search))

    def command(self, *args, fail=False, cwd=None):
        result = subprocess.run(args, cwd=cwd or self.project, env=self.env, capture_output=True,
                                timeout=20)
        self.assertEqual(result.returncode, int(fail), result.stderr.decode(errors="replace"))
        return (result.stderr if fail else result.stdout).decode("utf-8", errors="replace")

    def installer(self, *args, source=SOURCE, fail=False):
        return self.command(sys.executable, "-I", str(source / "install.py"), "--bin", str(self.bin),
                            *args, fail=fail)

    def quilt(self, *args):
        return self.command(sys.executable, "-I", str(self.bin / "quilt.pyz"), *args)

    def launcher_version(self):
        if os.name == "nt":
            self.assertTrue((self.bin / "quilt.cmd").is_file())
            return self.command(self.env["COMSPEC"], "/d", "/c", "quilt.cmd --version").strip()
        return self.command(str(self.bin / "quilt"), "--version").strip()

    def legacy(self):
        # Git history is not part of every clone, so the previous release is this checkout
        # with a lower version. The upgrade still replaces a different, older package.
        self.assertNotEqual(__version__, LEGACY)
        legacy = self.base / f"source {LEGACY}"
        shutil.copytree(SOURCE / "quilt", legacy / "quilt", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(SOURCE / "install.py", legacy / "install.py")
        init = legacy / "quilt/__init__.py"
        body, count = re.subn(rb'^__version__ = "[0-9.]+"', f'__version__ = "{LEGACY}"'.encode(),
                              init.read_bytes(), count=1, flags=re.M)
        self.assertEqual(count, 1)
        init.write_bytes(body)
        self.installer(source=legacy)
        self.assertEqual(self.launcher_version(), f"Quilt {LEGACY}")

    def test_package_version_matches_cli_and_windows(self):
        version = tomllib.loads((SOURCE / "pyproject.toml").read_text("utf-8"))["project"]["version"]
        self.assertEqual(__version__, version)
        self.assertEqual(install._version(install._build()), version)
        host = (SOURCE / "windows/Quilt.cs").read_text("utf-8")
        manifest = (SOURCE / "windows/Quilt.manifest").read_text("utf-8")
        self.assertIn(f'AssemblyVersion("{version}.0")', host)
        self.assertIn(f'AssemblyFileVersion("{version}.0")', host)
        self.assertIn(f'AssemblyInformationalVersion("{version}")', host)
        self.assertIn(f'assemblyIdentity name="Quilt.Desktop" version="{version}.0"', manifest)

    def test_preview_fresh_install_and_no_rollback_before_upgrade(self):
        self.assertIn("Preview", self.installer("--dry-run"))
        self.assertFalse(self.bin.exists())
        self.installer()
        self.assertEqual(self.launcher_version(), f"Quilt {__version__}")
        before = snapshot(self.bin)
        self.assertIn("Nothing to change", self.installer())
        self.assertIn("No previous", self.installer("--rollback", fail=True))
        self.assertEqual(snapshot(self.bin), before)

    def test_upgrade_restart_and_rollback_preserve_projects_and_drafts(self):
        self.legacy()
        old = snapshot(self.bin)
        (self.project / "docs").mkdir()
        (self.project / "docs/index.md").write_bytes(b"# Shared manual\n")
        self.quilt("init", "--local")
        def draft(name, body):
            output = self.quilt("edit", ".quilt/wiki/" + name)
            key = re.search(r"drafts/([0-9a-f]{16})/page.md", output)[1]
            (self.project / ".quilt/local/drafts" / key / "page.md").write_bytes(body)
            return key
        self.quilt("save", draft("index.md", b"# Personal wiki\n"))
        pending = draft("history.md", b"# Private history\n")
        untouched = draft("other.md", b"# Still open\n")
        project = snapshot(self.project)
        registry = snapshot(self.base / "library")
        self.assertTrue(registry)
        self.assertTrue(any("local/backups/" in k for k in project))
        self.assertIn(f"{LEGACY} -> {__version__}", self.installer("--dry-run"))
        self.assertEqual(snapshot(self.bin), old)
        self.installer()
        self.assertEqual(snapshot(self.project), project)
        upgraded = snapshot(self.bin)
        self.assertIn(install.CHECKPOINT, upgraded)
        self.assertEqual(self.launcher_version(), "Quilt " + __version__)
        self.assertEqual(json.loads(self.quilt("status", "--json"))["storage"], "local")
        self.quilt("save", pending)
        self.assertEqual((self.project / ".quilt/wiki/history.md").read_bytes(), b"# Private history\n")
        project = snapshot(self.project)
        self.assertIn("Nothing to change", self.installer())
        self.assertIn(f"{__version__} -> {LEGACY}", self.installer("--rollback", "--dry-run"))
        self.assertEqual(snapshot(self.bin), upgraded)
        self.installer("--rollback")
        # The first install's checkpoint has nothing to restore; rollback consumes it.
        self.assertEqual(json.loads(ZipFile(BytesIO(old.pop(install.CHECKPOINT)[0])).read("manifest.json"))
                         ["previous"], {})
        self.assertEqual(snapshot(self.bin), old)
        self.assertEqual(snapshot(self.project), project)
        self.assertEqual(snapshot(self.base / "library"), registry)
        self.assertEqual(self.launcher_version(), f"Quilt {LEGACY}")
        self.quilt("save", untouched)
        self.assertEqual((self.project / ".quilt/wiki/other.md").read_bytes(), b"# Still open\n")
        self.installer()
        self.assertEqual(self.launcher_version(), "Quilt " + __version__)
        self.assertIn("Private history", self.quilt("map", "history"))
        self.assertEqual((self.project / "docs/index.md").read_bytes(), b"# Shared manual\n")

    def test_never_replace_foreign_or_modified_files(self):
        destination = self.bin
        for name in ("quilt.exe", "quilt.ps1", "quilt", "quilt.pyz", install.CHECKPOINT):
            with self.subTest(name=name):
                self.bin = self.base / ("bin " + name)
                self.bin.mkdir()
                (self.bin / name).write_bytes(b"# quilt-wiki: local install\ncustom file")
                before = snapshot(self.bin)
                self.installer("--dry-run", fail=True)
                self.installer(fail=True)
                self.assertEqual(snapshot(self.bin), before)
        self.bin = destination
        self.legacy()
        self.installer()
        for name in ("quilt.pyz", "quilt", install.CHECKPOINT):
            with self.subTest(changed=name):
                path = self.bin / name
                original = path.read_bytes()
                path.write_bytes(original + b"edited" if name != install.CHECKPOINT else b"damaged")
                before = snapshot(self.bin)
                self.installer("--rollback", fail=True)
                self.installer(fail=True)
                self.assertEqual(snapshot(self.bin), before)
                path.write_bytes(original)

    def test_failed_upgrade_restores_previous_commands(self):
        self.legacy()
        before = snapshot(self.bin)
        replace = install._replace
        def fail_on_checkpoint(path, old, new):
            if path.name == install.CHECKPOINT:
                raise OSError("no space")
            return replace(path, old, new)
        with patch.object(install, "_replace", side_effect=fail_on_checkpoint), patch("builtins.print"):
            with self.assertRaises(OSError):
                install.install(self.bin)
        self.assertEqual(snapshot(self.bin), before)
        self.assertEqual(self.launcher_version(), f"Quilt {LEGACY}")

    def test_refuse_redirect_or_competing_installation(self):
        self.bin.mkdir()
        with patch.object(install, "_redirected", side_effect=lambda p: p == self.bin):
            with self.assertRaises(ValueError):
                install.install(self.bin)
        self.assertEqual(snapshot(self.bin), {})
        apply = install._apply
        def intervene(*args):
            (self.bin / "quilt").write_bytes(b"another program")
            return apply(*args)
        with patch.object(install, "_apply", side_effect=intervene), patch("builtins.print"):
            with self.assertRaisesRegex(ValueError, "changed"):
                install.install(self.bin)
        self.assertEqual((self.bin / "quilt").read_bytes(), b"another program")
        self.assertEqual(set(snapshot(self.bin)), {"quilt"})


class WindowsReleaseTests(unittest.TestCase):
    """Check release scripts piece by piece. The installers themselves never run here."""

    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.base = Path(area.name).resolve()
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("PYTHON", "PSExecutionPolicy", "GIT_"))}
        self.env.update(HOME=str(self.base), USERPROFILE=str(self.base), LOCALAPPDATA=str(self.base / "local"),
                        APPDATA=str(self.base / "app"), CODEX_HOME=str(self.base / "codex"),
                        QUILT_LIBRARY_DIR=str(self.base / "library"), XDG_DATA_HOME=str(self.base / "data"),
                        TEMP=str(self.base), TMP=str(self.base))

    def powershell(self, script, statement, **values):
        """Evaluate one statement of a release script, found by its text, with the given variables."""
        values.update(releaseScript=script, releaseStatement=statement)
        code = "".join(f"${k} = '{str(v).replace(chr(39), chr(39) * 2)}'\n" for k, v in values.items()) + """
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$releaseTree = [Management.Automation.Language.Parser]::ParseFile($releaseScript, [ref]$null, [ref]$null)
$releaseFound = @($releaseTree.FindAll({ $args[0] -is [Management.Automation.Language.StatementAst] -and
    $args[0].Extent.Text.StartsWith($releaseStatement, [StringComparison]::Ordinal) }, $true))
# 'Name =' selects the value of a hashtable entry.
$releaseFound += @($releaseTree.FindAll({ $args[0] -is [Management.Automation.Language.HashtableAst] }, $true) |
    ForEach-Object { $_.KeyValuePairs } | Where-Object { "$($_.Item1) =" -ceq $releaseStatement } |
    ForEach-Object { $_.Item2 })
if ($releaseFound.Count -ne 1) { throw "Expected one statement, found $($releaseFound.Count)" }
Invoke-Expression $releaseFound[0].Extent.Text"""
        result = subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-EncodedCommand",
                                 base64.b64encode(code.encode("utf-16-le")).decode()],
                                env=self.env, cwd=self.base, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        return result.stdout.decode(errors="replace").strip()

    @unittest.skipUnless(POWERSHELL.is_file(), "Windows PowerShell required")
    def test_uninstall_entry_runs_under_restricted_execution_policy(self):
        folder = self.base / "Programs" / "Quilt"
        folder.mkdir(parents=True)
        probe = folder / "uninstall.ps1"
        probe.write_text("Set-Content -LiteralPath (Join-Path $PSScriptRoot 'ran.txt') -Value ok\n", "ascii")
        command = self.powershell(WINDOWS / "install.ps1", "UninstallString =", engine=POWERSHELL,
                                  uninstall=probe)
        # Settings runs this command line as is. Restricted is the Windows client default.
        restricted = {**self.env, "PSExecutionPolicyPreference": "Restricted"}
        blocked = subprocess.run(f'"{POWERSHELL}" -NoProfile -File "{probe}"', env=restricted,
                                 capture_output=True, timeout=60)
        if blocked.returncode == 0:
            self.skipTest("A group policy overrides the process execution policy")
        result = subprocess.run(command, env=restricted, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        self.assertTrue((folder / "ran.txt").is_file())

    @unittest.skipUnless(POWERSHELL.is_file(), "Windows PowerShell required")
    def test_icon_cleanup_removes_only_generated_icons_in_install_folder(self):
        folder = self.base / "Programs" / "Quilt"
        folder.mkdir(parents=True)
        def generated(data, where=folder):
            path = where / f"Quilt-{sha256(data).hexdigest()[:16].upper()}.ico"
            path.write_bytes(data)
            return path
        artwork = (WINDOWS / "Quilt.ico").read_bytes()
        outside = generated(b"artwork next to the install folder", folder.parent)
        (folder / "Quilt-0123456789ABCDEF.ico").write_bytes(b"name does not match contents")
        (folder / "Quilt-custom.ico").write_bytes(artwork)
        (folder / "Quilt-00000000000000000.ico").write_bytes(b"too long")
        (folder / "Quilt-FEDCBA9876543210.ico").mkdir()
        try:
            (folder / outside.name).symlink_to(outside)
        except OSError:
            pass  # Symbolic links need Developer Mode or elevation.
        kept = {p.name for p in folder.iterdir()}
        current = generated(artwork)
        for old in (b"previous artwork", b"artwork before that"):
            generated(old)
        self.powershell(WINDOWS / "install.ps1", "foreach ($old in", destination=folder, icon=current)
        self.assertEqual({p.name for p in folder.iterdir()}, kept | {current.name})
        self.assertTrue(outside.is_file())
        self.powershell(WINDOWS / "uninstall.ps1", "foreach ($icon in", expected=folder)
        self.assertEqual({p.name for p in folder.iterdir()}, kept)
        self.assertTrue(outside.is_file())

    @unittest.skipUnless(RELEASE_RUNTIME, "Release builds need x64 CPython 3.14 for Windows")
    def test_release_build_bypasses_execution_policy_for_build_script(self):
        portable = runpy.run_path(str(WINDOWS / "portable.py"))
        calls = []
        def stop(command, **options):
            calls.append(command)
            raise InterruptedError
        with (patch("subprocess.run", side_effect=stop),
              patch.object(sys, "argv", ["portable.py", "--out", str(self.base / "release")])):
            with self.assertRaises(InterruptedError):
                portable["main"]()
        command = calls[0]
        self.assertEqual(command[command.index("-ExecutionPolicy") + 1], "Bypass")
        self.assertLess(command.index("-ExecutionPolicy"), command.index("-File"))
        self.assertEqual(list((self.base / "release").iterdir()), [])

    @unittest.skipUnless(RELEASE_RUNTIME, "Release builds need x64 CPython 3.14 for Windows")
    def test_bundled_runtime_imports_packaged_standard_library(self):
        runtime = self.base / "bin"
        runtime.mkdir()
        runpy.run_path(str(WINDOWS / "portable.py"))["bundle_python"](runtime)
        system = Path(os.environ["SYSTEMROOT"])
        code = ("import asyncio, concurrent.futures, ctypes, decimal, multiprocessing.synchronize, sqlite3, "
                "ssl, tkinter, zoneinfo; asyncio.run(asyncio.sleep(0))")
        result = subprocess.run([str(runtime / "python.exe"), "-I", "-B", "-c", code], cwd=self.base,
                                env={**self.env, "PATH": str(system / "System32")}, capture_output=True,
                                timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_release_bundle_writes_no_bytecode_into_checkout(self):
        checkout = self.base / "checkout"
        shutil.copytree(SOURCE / "quilt", checkout / "quilt", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("install.py", "README.md", "windows/portable.py"):
            (checkout / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / name, checkout / name)
        target = self.base / "release" / "bin"
        target.mkdir(parents=True)
        code = ("import pathlib, runpy, sys; "
                "runpy.run_path(sys.argv[1])['bundle_quilt'](pathlib.Path(sys.argv[2]), sys.argv[3])")
        result = subprocess.run([sys.executable, "-I", "-c", code, str(checkout / "windows/portable.py"),
                                 str(target), __version__], cwd=self.base, env=self.env,
                                capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        self.assertTrue((target / "quilt.pyz").is_file())
        self.assertEqual([p for p in checkout.rglob("__pycache__")], [])
