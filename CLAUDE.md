<!-- quilt:start -->
## Project wiki

Use `quilt map` with a topic or repository-relative source path to find existing
pages before editing. Read the relevant pages and verify claims against code
and tests. The user's request takes precedence. Update changed behavior in the
same task. Re-read shared pages before editing and leave other agents' work alone.

Write in English. Use the project's exact terms and stable `kebab-case.md` names.
Keep one page per topic and one home per fact. Extend that page and link to it
elsewhere. Lead with the answer, then explain relevant decisions and pitfalls.
Link new pages from the nearest index. Put a mapping like `<!-- quilt: src/auth/** -->`
below the title using real paths. Run `quilt check` after wiki edits and address
only relevant hints. Never block completion on unrelated changes.

For any wiki change, run `quilt edit docs/page.md` from the project root.
Read the returned draft, edit only that file, then run `quilt save <id>`.
Use this workflow for new pages too. Never write directly to wiki files
with a shell or patch. A conflict keeps your draft. Read the latest version
in a fresh draft and reconcile once. Report unresolved conflicts and the
draft ID without retrying in a loop.
<!-- quilt:end -->
