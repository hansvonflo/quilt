# When a tracked file disappears from Changes
<!-- quilt: tests/test_scope.py, quilt/web.py, quilt/static/app.js -->
<!-- quilt-section: Project review -->
<!-- quilt-credits: research-editor, technical-writer, quality-reviewer -->

Check the current source boundaries before concluding a file was deleted. A new ignore rule can hide a previously tracked path from Changes, including its older diffs.

## A path vanished after a configuration change

Consider a tracked file at `client/draft.py`. A later rule ignoring `client/` can remove the file from the source snapshot and its path from commit details. The associated commit can still appear with a redacted title. Neither the live nor the historical diff exposes the excluded path.

A similar change happens if a subfolder becomes its own Quilt project. A guide that used to belong to the parent can disappear from that parent’s list along with activity inside the subfolder.

## Check the active project

Look at the project name and the file’s current location. Check the folder’s own ignore rules as well as the project root. On Windows, hidden files and mixed-case paths under an excluded directory can also be absent. If the file belongs to a nested project, open that project to investigate it.

## Related articles

- [Scope a wiki to one folder and one guide](<scope-a-wiki-to-one-folder-and-one-guide.md>)
- [What changes belong in a branch review?](<what-changes-belong-in-a-branch-review.md>)

## Sources

- `tests/test_scope.py:50`
- `tests/test_scope.py:85`
- `tests/test_scope.py:102`
- `tests/test_scope.py:135`
- `tests/test_scope.py:147`
- `quilt/web.py:365`
- `quilt/web.py:379`
- `quilt/static/app.js:603`
- `quilt/static/app.js:613`
- `quilt/static/app.js:634`
