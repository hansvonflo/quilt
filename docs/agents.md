# Agent activity
<!-- quilt: quilt/hooks.py, quilt/changes.py, quilt/editor.py, quilt/guard.py, quilt/locking.py, tests/test_editor.py, tests/test_hooks.py, tests/test_guard.py, tests/test_locking.py -->
<!-- quilt-credits: maintenance-editor -->

[Changes](#changes) shows direct agent edits, local changes and recent
commits. [Quilt Local](quilt-local.md#keep-the-guide-current) adds files
awaiting review, including changes outside Git. Select **Page history**
to see one article's history.

## What an edit means

Quilt records the client, time and relative paths when a recognized
Codex or Claude Code editing tool succeeds. The latest 300 events stay
in `.quilt/local/activity/`. The timeline shows up to 60 events and
12 commits per repository.

Select a tracked file to inspect its diff. A current diff may include
later edits from other agents, a formatter or a person. Quilt leaves
shell writes and Git commits unattributed. Untracked files appear by
name until Git can compare them.

## When agents get a reminder

At session start, including after compaction, Quilt points agents to
the wiki. Around direct edits it suggests pages that cover the affected
files. The agent checks the behavior and updates the relevant page
within the same task.

In both modes Codex can be reminded about changes since the last
review. So can a client connected with `quilt setup --agent` while its
Local project is watched. Only Codex, which gets MCP, is pointed to
`quilt_project`. Other clients are told to use `quilt plan --json`, `quilt check --json` and
`quilt status` ([acknowledge changes](review.md#find-gaps)). The
connected client's Stop hook runs a final scan for
[automatic pages](quilt-local.md#automatic-pages) and never asks it to
continue.

## When two agents edit together

Both modes accept CLI or MCP drafts. Run `quilt edit docs/topic.md`
from the project root or use `.quilt/wiki/topic.md` for Local. Read and
edit only the returned `page.md`. Run `quilt save ID` with that draft's
ID. This works for new pages too. For a named assignment pass
[`--work`](work.md) when starting the draft.

Drafts hold no lock while people or agents work. Quilt briefly locks
the checkout at save time. It compares the original, the draft and the
latest file. Git can merge independent changes. Overlaps leave the
published file untouched and the draft available under
`.quilt/local/drafts/ID/page.md`. Read the current page with
`quilt edit docs/topic.md --resolve ID` and apply only the missing changes
in the fresh draft. Supply the original work ID if assigned. MCP returns
the old proposal alongside the fresh text when given `resolve`. If intent is unclear, stop
that edit and report the ID. Retrying the identical save cannot resolve it.

To rename a page use `quilt save ID --move-to docs/new-name.md`. To remove
an existing page use `quilt save ID --delete` with an unchanged draft.
Both operations check for concurrent changes. Update incoming links.
Every successful change produces a local backup. Use `quilt restore BACKUP_ID`
before the next edit to undo it.

## What protects the file?

A trusted Codex PreToolUse hook rejects direct wiki patches, including
mixed patches that also change code. Submit code separately. The activity
feed attributes a published CLI draft to Codex if its contents still
match a recorded direct edit. An MCP save identifies only the transport.
The write lock also covers migrations and
restores. The operating system releases it when the writer exits.

These are cooperating writers in **one checkout**. Shell redirection,
other editors, untrusted or failed hooks and clients writing directly
can bypass the workflow. Claude Code can use drafts voluntarily.
Changes in separate clones or worktrees still meet at Git integration.
An automatic merge only resolves text. Verify the resulting meaning.

## Reading while agents work

The visible wiki checks for page and navigation changes every 2.5 seconds
and on return to the tab. A missing or empty page leaves the last displayed
version available with a notice.

[Changes](#changes) and [Project status](project-status.md) show the
selected heading and a loading message while Quilt scans the project.
Selecting the same view again reuses the pending request, and the reader
[checks cached digests](review.md#status-views-use-a-display-cache) every
7.5 seconds while the view is visible. It skips the check during loading
and while a file diff is open.

## Review a change

A changed page can still need review after another code edit. Consult
[Review a page](review.md) for exact evidence and
[structural checks](pages.md#check-the-structure) for advisory hints.

## Remove the integration

`quilt remove` removes Quilt hooks, the managed MCP entry and
untouched instruction blocks.
It keeps the pages, local history and ignore rules.
