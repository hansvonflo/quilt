# What does the activity timeline prove?
<!-- quilt: docs/agents.md, README.md -->
<!-- quilt-section: Working together -->
<!-- quilt-credits: technical-writer, quality-reviewer -->

A direct edit event records the client, time and relative paths observed by Quilt. A current file diff can also contain changes by another agent, a formatter or a person.

## Read a mixed change

Suppose Codex edits a tracked file and a formatter rewrites it afterward. In **Changes**, select the file to inspect its current diff. The direct edit identifies the observed client. The event alone cannot establish who wrote each line.

Untracked files appear by name until Git can compare them. Shell writes and Git commits remain unattributed. An MCP event identifies the transport.

## Choose the right history

Use **Page history** for one article. The project timeline shows up to 60 events and 12 commits per repository. Quilt retains the latest 300 events locally. Close an expanded file diff to resume activity polling.

## Related articles

- [When a tracked file disappears from Changes](<when-a-tracked-file-disappears-from-changes.md>)
- [Hand work to the next session](<hand-work-to-the-next-session.md>)

## Sources

- `docs/agents.md:5`
- `docs/agents.md:12`
- `docs/agents.md:17`
- `docs/agents.md:65`
- `docs/agents.md:87`
- `README.md:143`
