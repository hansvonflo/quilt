# Why is the project asking for another review?
<!-- quilt: quilt/pilot.py -->
<!-- quilt-section: Project review -->
<!-- quilt-credits: knowledge-architect, research-editor, technical-writer, visual-designer, quality-reviewer -->

Quilt tracks source changes since the last acknowledged scan. If another edit lands during review, the earlier review can no longer clear the new changes.

```quilt-flow
First scan | File changes
Review | Another edit lands
Fresh scan | Token differs
Recheck | Inspect latest content
```

## Two edits to the same file

Suppose a reviewer checks a modified file. A teammate then edits that file again before the review is recorded. Quilt takes a fresh snapshot while holding the project lock. When the review token has changed, it asks for another `quilt_project` call. Inspect the new version before acknowledging it.

## When a path disappears

The comparison includes eligible untracked work. A missing path counts as deleted only after a complete scan confirms that it is gone, still within scope and outside ignore rules. An incomplete scan cannot clear the review. Narrow the scope and inspect the results again.

The review token excludes wiki pages. Acknowledging a source snapshot says which files were reviewed. The accuracy of each article still needs a separate check.

## Related articles

- [What needs another review?](<what-needs-another-review.md>)
- [When a tracked file disappears from Changes](<when-a-tracked-file-disappears-from-changes.md>)

## Sources

- `quilt/pilot.py:364`
- `quilt/pilot.py:416`
- `quilt/pilot.py:435`
- `quilt/pilot.py:440`
- `quilt/pilot.py:447`
- `quilt/pilot.py:453`
- `quilt/pilot.py:482`
- `quilt/pilot.py:489`
