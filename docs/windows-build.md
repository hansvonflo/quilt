# Build and install Quilt for Windows
<!-- quilt: windows/build.ps1, windows/install.ps1, windows/uninstall.ps1, windows/portable.py, windows/package-icon.ps1, windows/Quilt.ico, windows/Quilt.manifest, tests/portable_windows.py -->

Build the portable ZIP with `windows/portable.py`, or install the desktop
app for the current user with `windows/install.ps1`. Both need x64
Windows. For using the app, see [Quilt for Windows](windows-app.md).

## Build a portable release

On x64 Windows use the full Python 3.14 installation with Tk and the local
WebView2 SDK listed below. Run `python -I -B windows/portable.py --out build/release`
with a fresh destination. Check the ZIP with
`python -I -B tests/portable_windows.py build/release/Quilt-1.0.0-windows-x64.zip`.
The recipient needs the WebView2 Runtime and .NET Framework 4.8.
The bundled runtime includes the `_asyncio`, `_overlapped` and
`_multiprocessing` modules, so `asyncio` and `multiprocessing` import.

For a new version, change `pyproject.toml`, `quilt/__init__.py`, the
manifest and the three assembly versions in `windows/Quilt.cs`
(`X.Y.Z.0` twice and `X.Y.Z` once) together.
`test_package_version_matches_cli_and_windows` checks that they agree.
Windows **Installed apps** shows `X.Y.Z`.

## Install or update from source

Close Quilt. In PowerShell, run `.\windows\install.ps1` from this checkout.
If a Restricted local policy or the download mark blocks the script, run
`powershell -NoProfile -ExecutionPolicy Bypass -File .\windows\install.ps1`.
The bypass applies to that process only. A policy set by Group Policy
still wins. Leave it in place.
The build requires x64 Windows, Python 3.11+ with Tk, the .NET Framework
4.x compiler, the WebView2 Runtime and the Microsoft.Web.WebView2 SDK
in the local NuGet cache at version `1.0.4370.26`. An extracted SDK can
also be supplied with `-WebViewSdkDirectory`. The compiled app uses the
installed Python archive and WebView2. Keep the Python interpreter and
archive at their installed paths.

The installer adds `%LOCALAPPDATA%\Programs\Quilt\Quilt.exe`, a Start menu
shortcut and an entry in Windows **Installed apps** for the current user.
Both entries use a copy of `windows/Quilt.ico` beside the executable.
Its filename includes a hash of the icon so Windows sees a new path when
the artwork changes. The executable also embeds the icon. An update
removes earlier `Quilt-<hash>.ico` copies whose name matches their
content hash. A locked copy stays until uninstall. The uninstall entry
runs `uninstall.ps1` with a process-scoped `-ExecutionPolicy Bypass`,
so a Restricted local policy or the download mark does not stop it.
A Group Policy setting still applies. A locked icon copy stays behind
without stopping the uninstall.
