# Triage the Project status screen
<!-- quilt: quilt/static/app.js, quilt/status.py, tests/test_work_contract.py -->
<!-- quilt-section: Project review -->
<!-- quilt-credits: knowledge-architect, technical-writer, quality-reviewer -->

Start with Contradiction for disputed pages or Review again for changed evidence. Select the same filter a second time to see the full list.

## Follow one review item

Open **Project status** and choose **Review again**. Each row gives the source count and the available reasons, such as **Sources changed** or **Page changed**. Open a title and inspect the mapped files before confirming a review. A low count can be misleading if the screen also says **Incomplete scan**.

The missing-guide count explains only one possible gap. Quilt also flags partial evidence, incomplete work scans and partial dependency reports. Even zero missing guides can appear beside an incomplete scan.

## Find the next action

- **Conflicts** shows the type, count and affected work IDs. Use `quilt work conflicts` for the individual conflicts.
- **Work and handoffs** shows whether a handoff exists. Use the displayed `quilt work show` command to read it.
- **Dependencies** lists linked projects, reference counts and related pages.
- **Acceptance** flags missing evidence such as tests or a result.

The dashboard omits handoff prose. If you hand the review to a teammate, give them the work ID so they can open the same record.

## Related articles

- [What needs another review?](<what-needs-another-review.md>)
- [Read status from a dashboard](<read-status-from-a-dashboard.md>)

## Sources

- `quilt/static/app.js:854`
- `quilt/static/app.js:887`
- `quilt/static/app.js:895`
- `quilt/static/app.js:906`
- `quilt/static/app.js:914`
- `quilt/static/app.js:919`
- `quilt/static/app.js:929`
- `quilt/static/app.js:938`
- `quilt/status.py:52`
- `quilt/status.py:64`
- `quilt/status.py:75`
- `tests/test_work_contract.py:69`
- `tests/test_work_contract.py:73`
