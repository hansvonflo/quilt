# Read status from a dashboard
<!-- quilt: docs/project-status.md, docs/work.md -->
<!-- quilt-section: Project review -->
<!-- quilt-credits: technical-writer, quality-reviewer -->

Use `quilt status --json` or call `quilt_status` over MCP to obtain the same versioned project summary. A partial observation leaves the review outcome unresolved.

## Decode one observation

Check the CLI exit code and parse standard output as UTF-8. Over MCP, inspect `isError` before decoding `content[0].text`. Read `schemaVersion` and use `quilt status --schema` for the contract. Reject unsupported major versions and tolerate extra fields.

## Join evidence within one checkout

Match `acceptance[].id` and `dependencies[].areas` to the corresponding `review.areas` IDs where available. Renaming a page changes its identifier. A read-only guide can be affected by a dependency without having a review entry.

The summary reports handoff availability and conflicts. Keep detailed investigation local with `quilt work show ID`. A later observation may already reflect a concurrent write.

## Related articles

- [Triage the Project status screen](<triage-the-project-status-screen.md>)
- [What qualifies as verified?](<what-qualifies-as-verified.md>)

## Sources

- `docs/project-status.md:5`
- `docs/project-status.md:34`
- `docs/project-status.md:42`
- `docs/project-status.md:48`
- `docs/project-status.md:63`
- `docs/work.md:11`
