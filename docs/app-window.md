# Open Quilt in an app window
<!-- quilt: quilt/desktop.py, quilt/cli.py, windows/portable.py, tests/test_desktop.py, tests/portable_windows.py -->

Run `quilt app` on Windows, macOS or Linux. It serves the project library
on `127.0.0.1` and opens it in an app window of Microsoft Edge, Google
Chrome, Chromium or Brave, in that order. Without one of them it uses
your default browser. The library, reader, editor and folder picker work
as in the [Windows app](windows-app.md).

| System | Start |
| --- | --- |
| Windows portable | Open **Quilt in Edge.cmd** next to Quilt.exe |
| Windows, macOS, Linux with Python 3.11+ | `python3 quilt.pyz app`, or `quilt app` after [installing the CLI](index.md#open-a-project) |

The window uses its own browser profile next to the
[library](windows-app.md#find-or-remove-a-project), so your normal
browser keeps its tabs, sign-ins and extensions. On Windows that is
`%LOCALAPPDATA%\Quilt\app`, elsewhere `~/.local/share/quilt/app`. A
second `quilt app` opens another window of the running instance.

## When Quilt stops

Closing the window stops the local server on Windows and Linux. macOS
keeps a browser running without windows, so there and with a default
browser the server stops 10 minutes after the last open page reported in.
Each open page reports every 30 seconds, also while minimized. Press
**Ctrl+C** in the terminal to stop it at once.

## Pitfalls

- The folder picker needs Tk. On Linux, install your distribution's
  `python3-tk` package.
- A Snap browser keeps its profile under `~/snap/<name>/common`, because
  Snap confinement blocks hidden folders.
- `quilt app` has no unsaved-changes prompt of its own. The browser asks
  before closing a page with unsaved edits.
