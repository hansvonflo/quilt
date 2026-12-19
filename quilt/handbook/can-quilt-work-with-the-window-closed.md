# Can Quilt work with the window closed?
<!-- quilt: tests/test_bootstrap.py -->
<!-- quilt-section: Automatic updates -->
<!-- quilt-credits: research-editor, technical-writer, visual-designer, quality-reviewer -->

A connected Codex hook can create an automatic note at the end of a task and supply its contents to the next relevant prompt, even with no reader open.

```quilt-flow
Edit source | During a task
Stop | Connected hook
Save note | Local article
Next prompt | Wiki excerpt
```

## Follow one change

The connection test adds a search binding to `search.js`. A regular Stop event leaves the wiki untouched. A connected Stop event creates the note. On the next prompt, the connected hook supplies both the path to the page and the shortcut stated there.

## If the next task has no context

Check that the project has the connected hooks and that watching is enabled. In the same test, a prompt from outside the project receives no project context. Disabling the watcher also stops that connected prompt from receiving the shortcut.

## Related articles

- [Connect an agent with one prompt](<connect-an-agent-with-one-prompt.md>)
- [When a new task gets context](<when-a-new-task-gets-context.md>)

## Sources

- `tests/test_bootstrap.py:70`
- `tests/test_bootstrap.py:84`
- `tests/test_bootstrap.py:87`
- `tests/test_bootstrap.py:89`
- `tests/test_bootstrap.py:97`
- `tests/test_bootstrap.py:99`
