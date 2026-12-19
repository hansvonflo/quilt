# Scope a project before connecting
<!-- quilt: quilt/launcher.py, tests/test_launcher.py -->
<!-- quilt-section: Project setup -->
<!-- quilt-credits: knowledge-architect, technical-writer, visual-designer, quality-reviewer -->

Use Advanced setup when only part of a repository belongs in the wiki. Preview the storage, language, clients and source rules together before applying them.

```quilt-flow
Project | Storage and clients
Sources and rules | Choose paths
MCP | Set permissions
Preview | Check changes
```

## An existing handbook

If a project already has a handbook, the setup dialog can suggest **Classic** storage in `docs/`. Choose **Local** to keep a separate wiki under `.quilt/wiki/`. Switching keeps the two trees separate. Check the client selection as well. It replaces the prior Quilt integrations for that project.

## Include just the working set

Under **Sources and rules**, put `src/**` and `tests` on separate lines in **Include**. Enter project-relative exclusions, Markdown guides and private rules in their own fields. Empty source lists include all permitted sources.

Under **MCP**, choose which actions to allow. Turning off read access disables the other MCP permissions. Select **Preview** and inspect the proposed file changes. Cancel if the scope is too broad.

## Related articles

- [Scope a wiki to one folder and one guide](<scope-a-wiki-to-one-folder-and-one-guide.md>)
- [Connect a second agent and keep the first](<connect-a-second-agent-and-keep-the-first.md>)

## Sources

- `quilt/launcher.py:90`
- `quilt/launcher.py:100`
- `quilt/launcher.py:105`
- `quilt/launcher.py:217`
- `tests/test_launcher.py:48`
- `tests/test_launcher.py:168`
