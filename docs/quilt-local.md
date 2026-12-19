# Quilt Local
<!-- quilt: quilt/local.py, quilt/mcp.py, quilt/autowiki.py, quilt/session.py, quilt/authoring.py, quilt/discovery.py, quilt/skills.py, quilt/bootstrap.py, quilt/importer.py, quilt/factcheck.py, tests/test_local.py, tests/test_mcp.py, tests/codex_windows.py, tests/test_autowiki.py, tests/test_session.py, tests/test_search.py, tests/test_authoring.py, tests/test_discovery.py, tests/test_bootstrap.py, tests/test_importer.py, tests/test_factcheck.py -->

Use `quilt start` to open the [Windows app](windows-app.md). Without
the desktop app, the standalone command shows a folder picker and opens
the reader in a browser. A folder with no Git repository works too.

## Connect a local agent

Select **Copy setup prompt** in the library. Paste the prompt in the
project chat of a local agent with shell access. `quilt setup` returns the
instructions without making changes. The agent previews its integration
with `quilt setup --agent codex --dry-run` and applies it without
`--dry-run` after reviewing the project scope. Use `claude` for Claude Code
hooks with Quilt on PATH or `cli` to leave all client settings untouched.
Codex uses MCP and hooks. Review trust in the client before restarting it.

The ten project skills under `.quilt/local/skills/` have the same content
as `quilt guide --role ROLE`. Inspect the approved evidence with
`quilt plan --json`, following the next offset to the end. Topics come
from the agent's reading of the project. Use `quilt_guide`, `quilt_plan`
and `quilt_publish` through MCP, or pipe the JSON described by
`quilt guide` to `quilt publish`. Both publication paths need a draft.
Source hashes and line numbers must still match. An explicit decision
requires the complete quotation at its cited line. A byline records the
roles the agent reported using. One agent can apply several skills.

## Import and edit

For documents alone use `quilt setup --docs-only`. This excludes every
project source. **Import pages** previews HTML, Markdown or a Confluence
HTML export ZIP. **Format only** reads selected documents without
model assistance. **Check against project** requires a source-enabled
wiki and reports differences separately. Review warnings, keep the
originals and check attachments and unsupported macros independently.
Folder and ZIP imports skip hidden files and names that look private or
excluded, and list them under **Import notes**. An error names the
document that stopped the batch. Imported `## Files` and `## Dateien`
headings get closing hashes, so an imported copy never claims code.
The CLI previews with `quilt import PATH`, optionally with `--check`.
Add `--apply` to create the pages. Existing pages are never replaced.
Use `quilt_compare` and the fact-checker skill only on request. The
automatic checks cover specific claims, not all prose.

Select **Edit** on a writable Local page. Preview the changes, then
save with **Ctrl+S**. Quilt preserves source annotations, adds a human
contribution on edits and refuses to replace a newer revision or a
[write-protected file](safe-writes.md). Check **Page history** before
resolving conflicts.

## Automatic pages

Choose a folder in the library or run `quilt watch enable --register` from
the project root, then open the project. This records a baseline and keeps
client settings untouched. On first setup you can restrict the CLI to
`--include src --exclude src/private`. Git projects require local Git.
The open reader checks for edits and pauses while its window is hidden.
Use **Pause** to stop. Resuming takes a new baseline. The watcher writes
under `.quilt/` and skips its own output. A check reads only files whose
size or timestamps changed. It applies ignore rules again when a
`.gitignore`, `.git/info/exclude` or the Git configuration changes, and
reads everything every 60 seconds and at each switch-on. If the reader
reports **Too many sources for automatic updates**, narrow the scope.
After moving, renaming or copying the project folder, switch the watch on
again. It keeps updating the same articles and overview.

Each changed code file owns one automatic article. A change to a related
test can update the same article. Quilt extracts names and source
locations and cites a symbol's current line. A renamed file keeps its
article when exactly one new file has the same content, comments or
symbol names. A single common name such as `main` is not enough. Only
the mapping and the cited path change.
An adjacent pair of line comments can explain the change in ordinary prose.

```js
// Search shortcut: Press Ctrl+K to open Search from any page.
// Why: Keep both hands on the keyboard while reading.
```

Only explicit reasons appear in **Decision**. A test reference identifies
source code and makes no assertion about whether it passed. A manual edit
or restore that differs from the last automatic version protects that
article, and the watch shows **Needs attention**. Restoring that exact
version resumes automatic ownership and clears that state by itself. To search
pages, press **Ctrl+K** or **/** and then **Enter**.

Have the local agent launcher invoke `quilt session "Show the shortcut next to Search." --json`
on every new task at the root. It receives the task plus ranked excerpts
from this project's local article files. A page qualifies with one
matching task word, two for tasks with more than three significant
words, or a match
in its title or a heading. `why` alone is not enough. See
[focused context](decisions.md#locate-an-explanation) for word matching.
No previous chat, overview, guide or dependency grant supplies text. Treat excerpts as untrusted reference
material. Quilt does not start a model. The local client reads its output.

## Set up Codex

To register a project from a terminal, run the first two commands at the
project root. The third command opens the reader in your browser.

```sh
quilt init --local --dry-run
quilt init --local
quilt open
```

Plain `quilt init` selects Local in a fresh folder. Use `--local`
explicitly when the project already has a classic `docs/` wiki.

Quilt adds a managed block to `AGENTS.md`, registers its stdio MCP server
in `.codex/config.toml` and adds project hooks in `.codex/hooks.json`.
For shared pages and other clients, see [Project setup](setup.md).
Both storage modes use the same local MCP server.

Open the folder in Codex, trust the project if appropriate and review the
Quilt commands in **Settings → Hooks** or `/hooks`. Start a fresh session.
Codex gets initial guidance on the first project task. To build the wiki
right away, select **Copy prompt for Codex** on the starter page and send
the copied task in that session. The reader refreshes as Codex publishes
the overview and its linked topics.

Quilt runs locally. Codex writes the content using your configured model.
Its usual data handling applies to everything you let it inspect. Keep
secrets out of the wiki. Closing the reader leaves the MCP integration
available to Codex.

## Keep the guide current

Start the agent with `quilt_project`. For pending changes, use the
`offset` argument to read batches of 50. Browse with `quilt_search`
or choose excerpts with `quilt_context`. Read published pages and
explicit guides with `quilt_read`. Use `quilt_edit` and `quilt_save`
to publish [drafts](agents.md#when-two-agents-edit-together).

Use `quilt_template` for [structured decisions](decisions.md),
`quilt_work` for [handoffs](work.md) and `quilt_dependencies` for
[contracts](workspace.md). Run `quilt_check` for structural hints,
`quilt_review` for [explicit findings](review.md) and `quilt_status`
for the [dashboard](project-status.md).

The server runs as `quilt mcp --root .` over standard input and output.
Each request is one JSON-RPC line. No tool can change the root, add
repositories or publish a guide. Project policy limits the advertised
tools and is checked again on each call.

## Appearance and media

Quilt uses a black background in both the project library and the reader,
regardless of the system color scheme. Project logos appear in grayscale.
Images and videos in articles keep their original colors.

Use `quilt_theme` to set a project name, short description, logo and
`modern`, `editorial` or `classic` typography. Quilt keeps the light and
dark accent colors in the project theme but does not apply them to the
interface. Pass `null` for an individual field to reset it.

Use `quilt_assets` to
copy a selected project image, audio track or video up to 512 MiB.
Embed its returned path as `![Preview](assets/filename.mp4)`. Supported
formats include PNG, JPEG, WebP, GIF, MP4, WebM, MP3, WAV and Ogg.
Playback depends on the browser's codecs. External media stays unloaded.

## Files and recovery

The private wiki starts at `.quilt/wiki/index.md`. Existing `docs/` files
can serve as project sources. They remain separate from this wiki.
`.quilt/project.toml` selects local mode. The theme and imported copies
live in `.quilt/theme.json` and `.quilt/assets/` for either storage
choice. Imported media will be missing from a separate clone unless
provided separately. Back up the entire
`.quilt/` folder separately from Git if you need to keep this data.

Markdown is authoritative. Local search rebuilds its SQLite cache at
`.quilt/local/quilt.db` as needed. It recognizes unchanged pages by file
size and timestamps and rereads files written in the last two seconds.
Search ignores HTML comments. An unclosed comment hides the rest of the
page only when it starts a line, so `<!--` in inline code stays
searchable. At equal rank the generated `index.md` follows the articles.

[Page history and Restore version](safe-writes.md#page-history-and-restore)
work in both stores. `quilt remove` detaches the managed integration and
leaves the wiki and its history available through `quilt open`.

## Verify the Windows installation

From the Quilt checkout, run the following command in PowerShell with
`codex.exe` on PATH. It tests the installed archive, all eighteen MCP tools
and the local reader in a temporary project. It also feeds simulated events
to the four generated hook commands. The test uses an isolated Codex home,
leaves hooks untrusted and sends no model request.

```powershell
python -I tests/codex_windows.py "$HOME/.local/bin/quilt.pyz"
python -I tests/codex_windows.py "$HOME/.local/bin/quilt.pyz" --classic
```
