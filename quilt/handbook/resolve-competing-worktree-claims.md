# Resolve competing worktree claims
<!-- quilt: docs/work.md, docs/agents.md, docs/review.md -->
<!-- quilt-section: Across repositories -->
<!-- quilt-credits: technical-writer, quality-reviewer -->

Use `quilt work conflicts` to identify overlapping responsibilities. Linked Git worktrees compare claims only when both assignments opt in.

## Check before editing

Start each assignment in its own checkout. Use `--share` on both assignments when their source files or shared pages can overlap. Quilt compares exact path hashes from opted-in peers. Private Local pages stay separate. Revoke sharing with `--no-share` on update.

## After a branch switch

Resolve Git conflicts in Git and review the merged result. Inspect the current work revision before running `quilt work update ID --revision N --rebind`. Rebinding moves the assignment to the new checkout state. Page evidence still needs review.

Independent clones meet during Git integration. An overlap warning cannot stop a shell command from writing the same file.

## Related articles

- [Hand work to the next session](<hand-work-to-the-next-session.md>)
- [Two writers changed the same page](<two-writers-changed-the-same-page.md>)

## Sources

- `docs/work.md:4`
- `docs/work.md:40`
- `docs/work.md:43`
- `docs/work.md:46`
- `docs/work.md:49`
- `docs/agents.md:71`
- `docs/review.md:30`
