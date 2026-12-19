<h1 align="center">Quilt</h1>

<p align="center">
  <strong>Your agents write the code. And the wiki.</strong><br>
  Quilt keeps the decisions behind your code in a local Markdown wiki.<br>
  Start a fresh chat and your next coding agent can pick up where the last one left off.
</p>

<p align="center">
  <a href="https://github.com/hansvonflo/quilt/releases/download/v1.0.0/Quilt-1.0.0-windows-x64.zip"><strong>Download for Windows 11 x64</strong></a>
  &nbsp; · &nbsp;
  <a href="https://github.com/hansvonflo/quilt/releases/download/v1.0.0/Quilt-Trailer.mp4">75-second trailer</a>
  &nbsp; · &nbsp;
  <a href="https://github.com/hansvonflo/quilt/blob/main/quilt/handbook/index.md">Browse Quilt’s own wiki</a>
</p>

[![Quilt — A wiki that writes itself. Open the 75-second product film (MP4).](https://raw.githubusercontent.com/hansvonflo/quilt/main/media/Quilt-Thumbnail.jpg)](https://github.com/hansvonflo/quilt/releases/download/v1.0.0/Quilt-Trailer.mp4)

<p align="center">
  Free portable app &nbsp; · &nbsp; No Quilt account &nbsp; · &nbsp; No separate Python install
</p>

## Two chats. One shortcut.

The trailer follows a change to Quilt itself. In the first session, the task was **“Add Ctrl+K to Search. Keep / working.”** The resulting [wiki article](quilt/handbook/search-shortcut.md) explains how to use the shortcut, cites the [key handler](https://github.com/hansvonflo/quilt/blob/v1.0.0/quilt/static/app.js#L1583-L1593) and records why it exists.

> Keep both hands on the keyboard while reading.

Then a fresh session started with just **“Show the shortcut next to Search.”**

The prompt never named the keys. Quilt supplied the matching sentence from the project wiki. The new agent answered with `<kbd>Ctrl+K</kbd>`. You can use that very shortcut to find the article.

[![Quilt’s Search shortcut article in the reader, with the three steps from Ctrl+K to opening a result.](https://raw.githubusercontent.com/hansvonflo/quilt/main/quilt/handbook/assets/cab24aee066b4f4265d3fd15.png)](quilt/handbook/search-shortcut.md)

## Try it before connecting a project

1. [Download the portable ZIP](https://github.com/hansvonflo/quilt/releases/download/v1.0.0/Quilt-1.0.0-windows-x64.zip), extract the whole folder and open **Quilt.exe**. Keep **bin** beside it.
2. Select **Explore Quilt’s own wiki**. You get an editable copy with **60 articles, 13 topics and 37 animated diagrams**. You can try it without an agent or a project folder.
3. Press <kbd>Ctrl</kbd> + <kbd>K</kbd>, type `shortcut` and open **Search shortcut**. Try **Edit**, preview a change and save with <kbd>Ctrl</kbd> + <kbd>S</kbd>. **Page history** lets you compare and restore versions.

The example is your own copy. Your edits stay in it, and it reappears under **Projects** the next time you open Quilt. You can also [read the articles here on GitHub](quilt/handbook/index.md).

**Windows requirements** &nbsp; Windows 11 x64, .NET Framework 4.8 and the Microsoft Edge WebView2 Runtime. Git checkouts need Git for Windows to respect ignore rules. Plain folders work without Git. Quilt.exe is unsigned. If SmartScreen warns on first start, choose **More info** → **Run anyway**. Smart App Control blocks unsigned apps and has no per-app exception. If it blocks Quilt.exe, open **Quilt in Edge.cmd** from the same folder: it runs the same library in a Microsoft Edge [app window](docs/app-window.md) and works with Smart App Control on. [All releases](https://github.com/hansvonflo/quilt/releases) · [Build from source](docs/windows-build.md#build-a-portable-release)

**macOS and Linux** &nbsp; Install Python 3.11 or later (on Linux also `python3-tk` for the folder picker), download [quilt.pyz](https://github.com/hansvonflo/quilt/releases/download/v1.0.0/quilt-1.0.0.pyz) and run `python3 quilt-1.0.0.pyz app`. The library opens in a Chrome, Edge, Chromium or Brave app window, or in your default browser. To keep `quilt` on PATH for your agents, [install the CLI](#use-the-cli) instead and run `quilt app`.

## Give your next agent a starting point

Choose **Copy setup prompt** in Quilt. Paste it into the project chat of a local coding agent with shell access. Review the proposed files, source scope and client permissions. Restart the client if prompted.

Your agent reads the approved files and writes articles it can update as the code changes. Each structured article cites specific lines. Quilt checks the file revisions and line numbers before saving, and requires an exact source quote for a documented decision. You can [review the evidence](docs/review.md) yourself.

In a fresh task, connected hooks can pass relevant excerpts from the same project to Codex or Claude Code. Other clients can use [the CLI](#use-the-cli). Quilt makes no model requests. Your agent runs separately and follows its own data settings.

| If you want to… | Start here |
| --- | --- |
| Watch a folder without an agent | **Choose project folder** and keep the reader open. Once **Watching locally** appears, the next supported code edit creates a short [automatic article](docs/quilt-local.md#automatic-pages). |
| Import existing docs | Choose **Import docs** and a folder for the new docs-only wiki. **Import pages** then previews Markdown, HTML or a Confluence HTML export ZIP. [Format only](docs/quilt-local.md#import-and-edit) leaves the source files untouched. |
| Find outdated instructions | In a project with source access, choose **Check against project**. Quilt flags supported claims about versions, shortcuts and paths [separately from the imported text](quilt/handbook/check-an-imported-claim.md). |
| Share a handbook in Git | Choose **Advanced setup** and [Classic mode](docs/setup.md) to keep pages under `docs/`. Local wikis stay in `.quilt/wiki/`. |

<details>
<summary><strong>Try an automatic page in an empty folder</strong></summary>

Choose an empty project folder, wait for **Watching locally**, then save this as `search.js` in that folder.

```js
// Search shortcut: Press Ctrl+K to open Search from any page.
// Why: Keep both hands on the keyboard while reading.
document.addEventListener("keydown", event => {
  if (event.ctrlKey && event.key.toLowerCase() === "k") {
    event.preventDefault()
    document.querySelector("#search")?.focus()
  }
})
```

Open **Search shortcut**. The first comment supplies the title and explanation. The next one supplies the decision. Without an explicit reason, the watcher leaves that part out. A reference to a related test points to its source and says nothing about whether it passed.

The watcher uses local rules and keeps one automatic page per changed code file. A later change can update that page. A [manual edit](quilt/handbook/when-a-page-stops-updating.md) that differs from the last automatic revision protects your wording. Restoring that exact revision resumes updates.

</details>

## Use the CLI

From the portable folder, run `.\bin\quilt.cmd open --example` to explore Quilt’s own wiki in your browser. From a source checkout with Python 3.11 or later, use `python -m quilt open --example`. Press <kbd>Ctrl</kbd> + <kbd>C</kbd> to stop the reader.

The commands below assume an installed CLI or the portable `bin` folder on PATH. Run them from your project root.

```sh
quilt setup --agent codex --dry-run   # Preview the integration
quilt setup --agent codex             # Apply after reviewing the plan
quilt open                            # Read the wiki in your browser
```

Use `--agent claude` for Claude Code or `--agent cli` to leave client settings untouched. Review hooks in your client before trusting them. For the ten project skills, the 18 MCP tools and the article format, see [Connect a local agent](docs/quilt-local.md#connect-a-local-agent).

<details>
<summary><strong>See what a fresh session receives</strong></summary>

Run this in a configured Local project.

```sh
quilt session "Show the shortcut next to Search." --json
```

The result contains the task and up to three [matching wiki excerpts](quilt/handbook/where-did-the-next-session-get-its-context.md), each with its title and path. An unrelated task can return an empty list. A client without a prompt hook must pass this output to the agent. Treat the excerpts as reference material.

</details>

<details>
<summary><strong>Install, update or roll back the CLI</strong></summary>

In a source checkout with Python 3.11+, run `python install.py --dry-run` and review the plan before `python install.py`. Add `~/.local/bin` to PATH for your shell and agents. Repeat after pulling updates. Alternatively, use `pipx install .`.

Preview the last CLI checkpoint with `python install.py --rollback --dry-run`. Omit `--dry-run` to restore it. This covers one changed installation. The Windows app and project files have separate [recovery steps](docs/setup.md#recovery).

</details>

<details>
<summary><strong>Maintain a shared wiki with multiple agents</strong></summary>

Preview a shared handbook with `quilt init --classic --dry-run`. Add `--agent codex` or `--agent claude` for one client, `--language de` for German instructions and `--register` for the desktop library. Omit `--dry-run` after reviewing the plan.

- Use `quilt map src/cart.ts` to find the [page that covers a file](docs/pages.md). Extend it before creating another explanation.
- Run `quilt edit docs/checkout.md`, edit the private draft it prints and run `quilt save ID`. Independent edits can merge with Git. [Conflicts preserve both versions](docs/agents.md#when-two-agents-edit-together).
- Use `quilt check` for structural hints, `quilt review docs/checkout.md` for evidence and `quilt status --json` for [project status](docs/project-status.md).
- Coordinate [handoffs](docs/work.md), record [decisions](docs/decisions.md) and follow [cross-project changes](docs/workspace.md). For an existing Agent Gates wiki, see the [migration guide](docs/migration.md).

</details>

## What stays on disk

Quilt stores Local articles as Markdown in `.quilt/wiki/`. Private settings, drafts, backups and the SQLite search index live in `.quilt/local/`. Back up the entire `.quilt/` folder privately. `quilt remove` disconnects the managed integration and leaves the wiki and history in place.

The reader runs on `127.0.0.1`. Keep its URL private. Anyone with local access and that URL can see the pages and tracked diffs. Quilt has no telemetry. Keep secrets out of the selected sources and review what your separate coding client can access.

<details>
<summary><strong>Source limits, activity and local files</strong></summary>

The watcher reads supported UTF-8 code files up to 512 KiB each and 64 MiB total. It skips ignored, hidden, linked and recognized sensitive files. Filtering is best effort. To narrow the first scan, run `quilt watch enable --include src --exclude src/private --register` at the project root and open that entry in Quilt. **Pause** stops collection. Resuming takes a new baseline.

[Agent activity](docs/agents.md) records the tool, time and relative paths of recognized direct edits. It excludes prompts, transcripts, session IDs and patch bodies. Private drafts and backups contain full files. Shell edits and older commits do not identify a particular agent.

The Windows library stores pointers in `%LOCALAPPDATA%\Quilt\Projects`. WebView2 uses `%LOCALAPPDATA%\Quilt\WebView2`. The reader uses the bundled [Marked lexer](quilt/static/marked.LICENSE.md) and supports [local images, audio and video](docs/quilt-local.md#appearance-and-media).

</details>

---

[Contributor handbook](docs/index.md) · [Project setup](docs/setup.md) · [Windows guide](docs/windows-app.md) · [Quilt Local](docs/quilt-local.md) · [Releases](https://github.com/hansvonflo/quilt/releases)
