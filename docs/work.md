# Work and handoffs
<!-- quilt: quilt/jobs.py, tests/test_jobs.py, tests/test_work_contract.py -->

Start an assignment in its own checkout. Use the returned ID across
sessions. Declare exact files and pages, repeating each option as needed.

```sh
quilt work start --goal "Explain export ordering" --file src/export.ts --page docs/export.md --agent Codex
quilt work list
quilt edit docs/export.md --work ID
quilt work show ID
```

[Publish the draft](agents.md#when-two-agents-edit-together) with its
**draft ID**. The assignment ID is separate. Saves, new claims and hook
events can advance the work revision. Read the latest revision before
changing the handoff.

```sh
quilt work update ID --revision 2 --state paused --progress "Parser checked" --decision "Keep stable order" --check "Export test passed" --risk "Unknown older clients" --next "Check consumer"
quilt work update ID --revision 3 --state active
```

Use the actual revision returned by Quilt. Each supplied list replaces
that field. Omitted fields survive. Mark the assignment `done` to release
its claims and freeze observed changes. Paused assignments retain claims.
The full handoff lives in `.quilt/local/work/`. Keep secrets out.

## What can be attributed

`--person` and `--agent` record declared participants. The checkout and
branch describe the assignment. Neither proves who authored a change.
Set `QUILT_WORK_ID` in the relevant session for direct hook events on
assigned files. The record distinguishes direct tool observations,
draft publications and unattributed source changes. MCP is a transport.
A Git diff or a shell write cannot identify an author.

## Conflicts and worktrees

Use `quilt work conflicts` for the private paths and draft IDs. Compare
responsibilities before changing shared code. Resolve Git conflicts in
Git, then review the merged result. After checking a branch switch, use
`quilt work update ID --revision N --rebind` to move the assignment to
the new checkout state. This does not renew page evidence.

For linked Git worktrees opt in with `--share` on both assignments.
Quilt compares exact path hashes for source and shared pages. It reads
only the opted-in claim data in registered peers. Private Local pages
stay separate. Revoke with `--no-share` on update. Independent clones
meet at Git integration. Overlap warnings cannot stop shell writes.

## MCP

`quilt_work()` lists assignments. Provide `data` with `goal` to create
one, `work` to read it, or `work`, `revision` and `data` to update.
Use `progress`, `state` and lists of `decisions`, `checks`, `risks`,
`next`, `files`, `pages`, `people` and `agents`. Use `conflicts: true`
alone for private details. Pass `work` to `quilt_edit` when assigned.
Cross-worktree sharing is a local CLI choice.
