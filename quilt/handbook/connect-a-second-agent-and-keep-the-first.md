# Connect a second agent and keep the first
<!-- quilt: quilt/setup.py, tests/test_setup.py -->
<!-- quilt-section: Project setup -->
<!-- quilt-credits: knowledge-architect, research-editor, technical-writer, quality-reviewer -->

On a project already configured for Codex, include both Codex and Claude Code when you add Claude Code. An explicit agent list replaces the current selection.

## Preview the change

From the project root, run `quilt init --agent codex --agent claude --dry-run`. Check the storage mode, language, selected agents and proposed file changes. Run the same command without `--dry-run` when the preview matches your intent. When updating other settings, omit `--agent` to keep the current clients.

## Remove just one integration

Use `quilt remove --agent claude` to disconnect Claude Code while keeping Codex. The setup test exercises a project with an existing Stop hook and a custom action alongside Quilt's own hook. The custom actions and the Codex hook survive the removal.

Leave the storage mode unchanged when switching clients. A storage switch leaves the existing wiki files in place and does not copy them into the newly selected tree.

## Related articles

- [Connect an agent with one prompt](<connect-an-agent-with-one-prompt.md>)
- [Remove a project or disconnect its agent?](<remove-a-project-or-disconnect-its-agent.md>)

## Sources

- `quilt/setup.py:488`
- `quilt/setup.py:496`
- `quilt/setup.py:548`
- `quilt/setup.py:652`
- `quilt/setup.py:670`
- `quilt/setup.py:679`
- `tests/test_setup.py:84`
- `tests/test_setup.py:93`
- `tests/test_setup.py:97`
