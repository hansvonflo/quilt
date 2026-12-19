# What needs another review?
<!-- quilt: docs/project-status.md, docs/review.md -->
<!-- quilt-section: Project review -->
<!-- quilt-credits: technical-writer, visual-designer, quality-reviewer -->

In **Project status**, select a review state to filter the page list. Open a stale page and compare its current wording with the mapped files before recording a new finding.

```quilt-flow
Filter | Stale pages
Inspect | Page and files
Record | Current finding
```

| Status | What to inspect |
| --- | --- |
| Unreviewed | Coverage and the first explicit finding |
| Verified | The exact page and source snapshot the reviewer confirmed |
| Stale | Changes since the previous finding |
| Contradicted | The conflict described in the review note |

## Review a changed export

Run `quilt review .quilt/wiki/export.md` and inspect the page, file hashes and relevant tests. A missing file, an empty pattern or a partial scan can prevent confirmation. Correct the mapping or scope first.

If the guide promises nullable values but the parser rejects them, record a contradiction with the current page token and a note describing the discrepancy. A competing review invalidates the old token even if the text is unchanged.

## Keep the two checks separate

Passing the project review token to `quilt_check` advances the pending-change baseline. A page finding requires its own inspection and token.

## Related articles

- [Why is the project asking for another review?](<why-is-the-project-asking-for-another-review.md>)
- [What qualifies as verified?](<what-qualifies-as-verified.md>)

## Sources

- `docs/project-status.md:57`
- `docs/review.md:4`
- `docs/review.md:11`
- `docs/review.md:17`
- `docs/review.md:23`
- `docs/review.md:28`
- `docs/review.md:45`
- `docs/review.md:48`
- `docs/review.md:55`
