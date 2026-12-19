# Project status
<!-- quilt: quilt/status.py, quilt/commands.py -->
<!-- quilt-credits: maintenance-editor -->

Use `quilt status --json` in the checkout or call `quilt_status` without
arguments over its stdio MCP connection. Both produce the same version 1
object for the same state. For the complete machine-readable contract,
run `quilt status --schema`. The Reader uses the same projection at its
private loopback endpoint. Keep its temporary URL private. An external
dashboard should run the local CLI directly or use MCP.

## Minimal example

A Classic checkout with no pages or assignments can return this result.

```json
{
  "schemaVersion": 1,
  "storage": "classic",
  "partial": false,
  "missingGuides": 0,
  "review": {
    "counts": {"unreviewed": 0, "verified": 0, "stale": 0, "contradicted": 0},
    "ignored": 0,
    "areas": []
  },
  "jobs": [],
  "conflicts": [],
  "dependencies": [],
  "acceptance": []
}
```

Check the CLI exit code and parse stdout as UTF-8. Over MCP, check
`isError` and decode the JSON in `content[0].text`. Reject unsupported
major versions and tolerate added fields. Missing, partial and failed
observations never imply that the project passed review. Poll on demand.
A concurrent write can move the checkout between observations.

## Interpreting a populated project

- `review.areas` contains an opaque page ID, source count, [state and reasons](review.md).
  Match `acceptance[].id` and `dependencies[].areas` against these IDs
  within the same checkout where available. A dependency can also affect
  a read-only guide without a review entry. Page and dependency IDs are the first 16
  lowercase hex digits of SHA-256 over a relative page path or approved
  alias in UTF-8. Renames change IDs. Never grant access based on an ID.
- `jobs` reports IDs, revisions, checkout changes, participant counts,
  handoff presence and unknown changes. `conflicts` covers overlapping
  claims, worktree collisions, branch changes, draft conflicts and Git merges.
  Use [work commands](work.md) locally for details.
- [Dependencies](workspace.md) report relation type, contract state,
  cyclic or incomplete discovery, and the number of referring files.
- [Acceptance](decisions.md) reports declared and effective stage and
  missing evidence. A task marked done cannot certify the page.

Select [Project status](#status) in the reader. While Quilt
[checks the files](agents.md#reading-while-agents-work), you can open a
different page without losing your place to a late result. Select a state
to filter the page list and select it again to clear the filter. Follow
a page link or use the displayed work ID to resume locally.

The projection contains no full paths, article text, prompts, diffs,
review notes, tokens, branch labels or handoff narrative. Other commands
such as `check`, `review`, `work show` and `context` intentionally contain
private details. Keep budget, identity and approval policy in the consuming
application. Quilt supplies observations only.
