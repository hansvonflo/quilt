# What changes belong in a branch review?
<!-- quilt: quilt/cli.py, quilt/changes.py -->
<!-- quilt-section: Project review -->
<!-- quilt-credits: research-editor, technical-writer, visual-designer, quality-reviewer -->

Use `quilt check --base main` in a Git checkout to compare the working tree with its common ancestor with main. Local edits and eligible untracked files can affect the result.

```quilt-flow
Find ancestor | Branch and HEAD
Compare files | Working tree
Trace rename | Both paths
Inspect articles | Affected topics
```

## Trace a rename

Moving a file from `old/` to `new/` may affect two articles. When Git identifies a rename, Quilt retains both eligible paths. Review the description at the old location and the one at the destination, even if only one file appears in your working tree.

## If a patch is missing

The file list can include an untracked file before a tracked diff exists. A binary change, a link or a patch containing likely credentials can also leave the diff viewer empty. Check the source locally before deciding that a page is current.

If Git cannot find a common ancestor, check that the branch name resolves in this checkout.

## Related articles

- [What does the activity timeline prove?](<what-does-the-activity-timeline-prove.md>)
- [What needs another review?](<what-needs-another-review.md>)

## Sources

- `quilt/cli.py:86`
- `quilt/cli.py:91`
- `quilt/cli.py:246`
- `quilt/changes.py:69`
- `quilt/changes.py:98`
- `quilt/changes.py:123`
- `quilt/changes.py:192`
- `quilt/changes.py:200`
