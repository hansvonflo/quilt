# Project setup
<!-- quilt: quilt/settings.py, quilt/setup.py, tests/test_setup.py, tests/test_settings.py -->

Choose Classic for a Git-shared handbook under `docs/` or Local for
private pages under `.quilt/wiki/`. Both use the same search, drafts,
review, handoffs, reader and MCP tools. Set language, clients, source
scope and permissions independently for each checkout.

```sh
quilt init --classic --agent codex --language de --guide apps/android/README.md --guide packages/contracts/README.md --dry-run
```

Omit `--dry-run` after inspecting the file list. Add `--register` to
include Classic in the Windows library. Local registers by default.
Use `--no-register` for an isolated setup. A fresh folder defaults to
Local. Existing wiki pages in docs select Classic. Explicit storage
switches retain both trees in place. Switching back shows the old pages.
No private article is copied to Git.

`quilt setup --agent` or `--docs-only`, and `quilt init` or `quilt remove`
without a folder, refuse to run in a subfolder of a configured project
and name its root. Run them from that root. For a deliberately nested
project, pass the folder explicitly, as in `quilt init FOLDER`.

## Policy and integration

- Select `--agent codex` alone, `--agent claude` alone, or repeat for both.
  New Classic projects default to both and Local to Codex. Reconfiguration
  remembers selected clients. `--language de` or `en` sets new guidance.
  Existing prose and customized instructions stay in place. Resolve any
  conflicting user rules explicitly.
- Repeat `--include src --include tests --exclude src/generated` to
  limit the source scan. Directory names and [globs](pages.md) work.
  Exclusions take priority. `--guide` grants read access to a single
  existing Markdown file, including its body in search. Neither its
  parent folder nor other files become editable.
- Use `--rule "Keep migration risks with the decision"` for private
  instructions. Values supplied for a list replace the prior list.
  Use `--clear guide` or `--clear rules` to remove a saved list.
- Repeat `--allow` for MCP capabilities. `read` is the prerequisite.
  `edit` publishes drafts, `review` records findings and acknowledgements,
  `jobs` grants access to full handoffs, and `theme` and `assets` control
  appearance and media. All are enabled by default. `--clear allow`
  disables MCP. These permissions govern Quilt tools, not the user's
  shell or editor. Without `edit` the reader is read-only too, in Local
  and Classic: it hides **Restore version** and refuses edits and restores.

The private policy lives in `.quilt/local/settings.json`. Classic MCP
requires explicit setup in every checkout. Existing Local markers work
without a policy file. A shared Codex configuration runs Quilt on PATH.
A newly installed private configuration can pin the installed archive.
Re-run setup if the installation moves. Review project hooks before
trusting them. A new Codex session can start with `quilt_project`.

Generated SessionStart, UserPromptSubmit and Stop hooks time out after
15 seconds, PreToolUse and PostToolUse after 5, for Codex and Claude
Code alike. Running setup again upgrades the earlier 5-second defaults
and keeps customized timeouts. [Agent activity](agents.md#when-agents-get-a-reminder)
explains what the hooks report.

## Recovery

Setup prints a backup ID when it changes files. Run
`quilt restore BACKUP_ID` in the checkout before further edits. Newer
changes prevent a destructive restore. Setup and removal rewrite
`.claude/settings.json` with two-space indentation and keep its content.
The restore brings back the original bytes. Back up the entire private
`.quilt/` folder outside Git. Keep its internal ignore rule ending in
`*`. If Git already tracks private files, stop and inspect the index.
An ignore rule cannot remove tracked history.

`quilt remove` detaches managed integration while keeping articles,
history and ignore rules. Removing a library pointer is a separate
[Windows action](windows-app.md).
