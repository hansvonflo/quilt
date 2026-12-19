# Preview an Agent Gates migration
<!-- quilt: quilt/migration.py, tests/test_migration.py, docs/migration.md -->
<!-- quilt-section: Imports and migration -->
<!-- quilt-credits: knowledge-architect, research-editor, technical-writer, quality-reviewer -->

Run `quilt init --migrate --dry-run` in the project root to inspect how the existing handbook will change. Check the proposed headings, links and source mappings before applying it.

## Inspect a real conversion

In the import example, the preview shows a new Batch size heading. After `quilt init --migrate`, `docs/ingest.md` carries the mapping for `src/ingest.py` directly below its title. The link to the validation page, the test reference and the original Windows line endings survive. The root README stays unchanged.

## If the registry stays intact

Check for a missing page title or an unusually large block before the title. Quilt verifies the replacement mapping within the first 65,536 characters it inspects. A 66,000-character comment in the example pushes the mapping out of reach, canceling the operation.

Preview again after correcting the page. Once applied, keep the `quilt restore` command printed by setup. Further edits can prevent a full restore.

## Related articles

- [Keep custom Agent Gates rules](<keep-custom-agent-gates-rules.md>)
- [Resolve source paths in a nested handbook](<resolve-source-paths-in-a-nested-handbook.md>)

## Sources

- `quilt/migration.py:171`
- `quilt/migration.py:205`
- `quilt/migration.py:206`
- `quilt/migration.py:209`
- `quilt/migration.py:223`
- `tests/test_migration.py:82`
- `tests/test_migration.py:89`
- `tests/test_migration.py:95`
- `tests/test_migration.py:101`
- `tests/test_migration.py:108`
- `tests/test_migration.py:128`
- `tests/test_migration.py:151`
- `docs/migration.md:4`
