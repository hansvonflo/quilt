# Where did the next session get its context?
<!-- quilt: quilt/session.py, tests/test_session.py -->
<!-- quilt-section: Agent context -->
<!-- quilt-credits: knowledge-architect, research-editor, technical-writer, visual-designer, quality-reviewer -->

Try `quilt session "Render an invoice" --json` from a configured Local project. The response pairs your task with up to three excerpts from that project's wiki.

```quilt-flow
Task | Selected Local folder
Wiki match | Up to three pages
Excerpt | Title and path
```

## Trace a result to the page

Each match in `wiki` includes a title, path and excerpt. Follow the path from the selected project root. The selector has a 1,200-character budget, so a short excerpt may cover only part of the explanation.

## Rule out a neighboring project

The session test creates two projects with the same name and different answers to the same task. Removing the matching page from the first wiki empties its result even though the source file still contains the answer. The other project continues to return its own page. The test also checks that no guide or dependency lookup supplies a substitute.

An empty `wiki` array can be a valid result. The unrelated task `Render an invoice` returns no excerpt in this example. Opening the parent folder instead of the configured project raises an error.

## Related articles

- [Why this passage came first](<why-this-passage-came-first.md>)
- [A festival schedule becomes a handoff](<a-festival-schedule-becomes-a-handoff.md>)

## Sources

- `quilt/session.py:41`
- `quilt/session.py:43`
- `quilt/session.py:45`
- `quilt/session.py:52`
- `tests/test_session.py:19`
- `tests/test_session.py:35`
- `tests/test_session.py:38`
- `tests/test_session.py:44`
- `tests/test_session.py:46`
