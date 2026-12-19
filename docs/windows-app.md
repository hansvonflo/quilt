# Quilt for Windows
<!-- quilt: windows/Quilt.cs, quilt/example.py, quilt/handbook/**, quilt/desktop.py, quilt/library.py, quilt/launcher.py, tests/test_launcher.py, tests/test_desktop.py, tests/test_library.py -->
<!-- quilt-credits: maintenance-editor -->

Extract the full portable ZIP and open **Quilt.exe**. For installed
builds, search for **Quilt** in the Start menu or run `quilt start`.
The app opens your project library in its own window. Launching it
again brings the same window forward.

Quilt.exe is unsigned. A SmartScreen warning offers **More info** →
**Run anyway**. Smart App Control has no exception for a single app and
blocks Quilt.exe while it is on. Open **Quilt in Edge.cmd** from the same
folder instead. It starts the signed Python in `bin` and shows the same
library in an [app window](app-window.md), so Smart App Control can stay
on. To use Quilt.exe itself, turn Smart App Control off in **Windows
Security** → **App & browser control** → **Smart App Control settings**.
That applies to the whole device, and managed devices may forbid it.

The window starts its own loopback reader and closes it on exit. If the
editor has unsaved changes, closing the window asks first, with **No** as
the default. The shell asks the reader through
`window.quiltHasUnsavedChanges()`. Shutdown, logoff and a failing check
close without asking. A page that cannot answer within 1.5 seconds, for
example behind its own open dialog, gets a second question instead.

## Explore Quilt’s own wiki

Select **Explore Quilt’s own wiki** to try the reader before connecting a
project. Press **Ctrl+K**, type `shortcut` and press **Enter** to read the
documented change. The 60 articles and overview live in a separate,
editable copy under `%LOCALAPPDATA%\Quilt\Projects\Examples\Quilt` by
default. The copy has no agent integration or source monitoring.

Return to **Projects** and choose **Quilt** to reopen your copy. Removing
the entry from the list keeps edits. Selecting **Explore Quilt’s own wiki**
again reopens those same files. In the portable folder the command
`.\bin\quilt.cmd open --example` opens that wiki in a browser.

When using a downloaded source ZIP on Windows, extract it, install
Python 3.11 or later and double-click **Wiki starten.cmd**. In a Git
checkout that launcher keeps opening the contributor handbook. Use
`python -m quilt open --example` for the bundled wiki there.

## Add a project

An empty library offers four labelled starts: **Try Quilt first**
(**Explore Quilt’s own wiki**), **Connect a project with your agent**
(**Copy setup prompt**), **Watch a folder without an agent** (**Choose
project folder**) and **Import existing docs** (**Import docs**).
**Advanced setup** follows below them. Once projects exist, these buttons
move into the toolbar above the list.

For an agent-maintained handbook, use **Copy setup prompt** in the
library. Paste the result in a local agent's project chat. Follow the
[setup and review steps](quilt-local.md#connect-a-local-agent).
For archived documents, use **Import docs**. It creates a docs-only wiki
that excludes the entire source tree and keeps agents disconnected.

Select **Choose project folder**, pick one local checkout and confirm.
The [automatic Local wiki](quilt-local.md#automatic-pages) needs no
client configuration. Leave the project open to follow edits.

For manual integrations, choose **Advanced setup**. Review storage, project language
and clients in **Project**. A new folder defaults to English unless it
already has German agent guidance. **Sources and rules** accepts source patterns,
exclusions, exact Markdown guides and documentation rules. **MCP** lets you
select permitted tool actions. Review the preview before applying. See
[Project setup](setup.md) for the corresponding CLI options. If setup
reports **Project path is too long for Windows**, see
[long paths](safe-writes.md#long-paths-on-windows).

**Custom prompts** offers optional tasks for separately configured clients.
Use only clients configured for local inference when handling private code.

## Find or remove a project

Press **Ctrl+K** to search the library by project name, description or
path. Projects with the same name show enough of their parent folders to
tell them apart. Open a row to read that project's wiki. **Back to projects** returns
to the library. Each folder keeps its own wiki, theme and history.
Select [Project status](project-status.md) for pending reviews, contracts,
conflicts and handoffs.

**Remove from list** removes only the pointer. To disconnect hooks
and MCP as well, run `quilt remove` at the project root. Add a moved
folder again to refresh the generated paths, then remove its old entry.

The list stores paths and access times in `%LOCALAPPDATA%\Quilt\Projects`.
The app reads titles, icons and page counts from the projects. It
refreshes the list every 4 seconds while visible and at once when you
return to it. Page counts update after a docs folder or ignore file
changes, and at least once a minute. A sandbox
may allow setup in the project yet prevent writing to the user library.
If registration fails, add the folder in the app or repeat `quilt init
--register` with access to the library. Existing wiki pages are preserved.

## Install, build or remove

To install from source, build the portable ZIP or prepare a new version,
see [Build and install Quilt for Windows](windows-build.md). Removing the
desktop app through Windows keeps the CLI, library, project files and
Codex integrations.
