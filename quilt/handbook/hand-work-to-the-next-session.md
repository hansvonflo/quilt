# Hand work to the next session
<!-- quilt: quilt/jobs.py, tests/test_jobs.py, docs/work.md -->
<!-- quilt-section: Working together -->
<!-- quilt-credits: knowledge-architect, technical-writer, visual-designer, quality-reviewer -->

Give the next contributor the work ID. They can recover the goal, progress, outstanding checks and next action even after the original process has closed.

```quilt-flow
Record scope | Goal and paths
Save progress | Current revision
Resume | Work ID
```

## Leave a useful checkpoint

Start a task with `quilt work start --goal "Review parser changes" --file parser.py`. Use `quilt work show` with its ID to read the current revision. To pass the work on, use `quilt work update ID --revision N --progress "Parser updated" --next "Check empty input"`. Replace `ID` and `N` with the values you read. If another contributor updated the handoff first, read it again and reconcile the notes.

## Two tasks claim the same file

Run `quilt work conflicts` to see which paths overlap. A changed file in a snapshot has an unknown author, even when the assignment names a contributor. Check the actual edits before assigning credit.

An assignment belongs to its current checkout. In linked Git worktrees, both sides can opt into comparing claim hashes with `--share`. Local wiki pages stay out of those shared claims.

## Related articles

- [Resolve competing worktree claims](<resolve-competing-worktree-claims.md>)
- [What does the activity timeline prove?](<what-does-the-activity-timeline-prove.md>)

## Sources

- `quilt/jobs.py:235`
- `quilt/jobs.py:403`
- `quilt/jobs.py:440`
- `quilt/jobs.py:450`
- `tests/test_jobs.py:32`
- `tests/test_jobs.py:58`
- `tests/test_jobs.py:238`
- `tests/test_jobs.py:270`
- `docs/work.md:4`
