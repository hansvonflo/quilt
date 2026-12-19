# Remove a project or disconnect its agent?
<!-- quilt: docs/windows-app.md, docs/agents.md, README.md -->
<!-- quilt-section: Project setup -->
<!-- quilt-credits: technical-writer, quality-reviewer -->

Choose **Remove from list** to hide a project in the library. Run `quilt remove` in its checkout to detach managed hooks and MCP while keeping the wiki and local history.

## If a project moved

Add the folder at its new location, then remove the old entry. The library stores paths and access times in `%LOCALAPPDATA%\Quilt\Projects`. Titles, icons and page counts come from the projects.

## If you are switching machines

Back up the complete `.quilt/` folder privately. It contains the Local articles, settings, drafts, backups and search index. Copying a library pointer alone does not move that material.

## If you are removing the desktop app

Uninstalling the installed Windows app leaves the CLI, library, project files and Codex integrations in place. Detach project integrations separately where needed.

## Related articles

- [Connect a second agent and keep the first](<connect-a-second-agent-and-keep-the-first.md>)
- [What survives a desktop uninstall?](<what-survives-a-desktop-uninstall.md>)

## Sources

- `docs/windows-app.md:84`
- `docs/windows-app.md:88`
- `docs/windows-app.md:100`
- `docs/windows-app.md:101`
- `docs/agents.md:98`
- `README.md:134`
