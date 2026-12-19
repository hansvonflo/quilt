# When a new task gets context
<!-- quilt: quilt/hooks.py, tests/test_hooks.py -->
<!-- quilt-section: Agent context -->
<!-- quilt-credits: knowledge-architect, technical-writer, visual-designer, quality-reviewer -->

An explicitly connected agent can receive matching wiki passages when you submit a task. The hook looks inside the current project and marks the excerpts as reference material.

```quilt-flow
Submit task | Name the feature
Find passages | Current wiki
Read context | Before editing
```

## If a task starts without an excerpt

Check whether the client is selected for this project, the Local wiki is configured, read permission is enabled and watching is active. The hook uses the first 512 characters of the request. Put the feature name near the start. If no article matches, there may still be a general reminder.

## What the activity record means

After a recognized, successful edit, Quilt can record the tool’s agent, time and relative paths. For example, a file move can point the agent to pages covering both the old and new locations.

A final scan can also pick up changes made through a shell. Those changes alone identify no author. The activity log omits prompts, patch bodies and session IDs.

## Related articles

- [Where did the next session get its context?](<where-did-the-next-session-get-its-context.md>)
- [Can Quilt work with the window closed?](<can-quilt-work-with-the-window-closed.md>)

## Sources

- `quilt/hooks.py:120`
- `quilt/hooks.py:202`
- `quilt/hooks.py:206`
- `quilt/hooks.py:214`
- `tests/test_hooks.py:52`
- `tests/test_hooks.py:78`
