# Migrate an existing wiki
<!-- quilt: quilt/migration.py, quilt/registry.py, quilt/legacy.py, tests/test_migration.py, tests/test_registry.py, tests/test_legacy.py -->

Classic mode converts recognized Agent Gates pages in place. For a
separate private wiki, use [Quilt Local](quilt-local.md) instead.
Migration and local setup cannot run together. Have Codex or
Claude Code finish the migration by checking the content against your
project. Preserve existing languages and apply the [project language](setup.md)
to new material.

## Give the agent one task

> Migrate this checkout to Quilt. Preview with `quilt init --migrate --dry-run`.
> Review the diff, then run `quilt init --migrate`. Follow the editorial
> instructions it prints. Verify each topic against source and tests, merge
> overlapping explanations and replace duplicates with links. Use the same
> terms as the project. Preserve the reasons behind important decisions.
> Run `quilt check` and report unresolved claims and the backup ID.

Review the result in `quilt open` and your Git diff. For a project with
several repos, migrate each checkout separately.

## What the command changes

The preview lists affected files and shows wiki diffs without writing.
The migration replaces recognized hook commands, including the old Stop
hook. Quilt recognizes both the combined gate and older Claude setups
with separate scripts for reading, tracking and stopping. It removes
unchanged Agent Gates instructions and standard rules
where safe. Custom commands containing the old gate require review before
Quilt writes anything. If the old edit guard enforced protected paths,
review those rules before migrating. Quilt's [draft protection](agents.md#what-protects-the-file)
covers wiki edits. Other write restrictions need their own guard.

The old registry becomes a list of topics. Code paths move to the
responsible pages. Detailed headings replace generic sections. The old
files table becomes a list of code and test references. Pages marked as
generated in their header comments are skipped. Unrecognized content stays
in place. Check custom instructions for old obligations. If Claude imports
`AGENTS.md` directly, the shared instructions only need to appear once.

The command runs locally. It cannot verify behavior or translate arbitrary
prose by itself. The agent running the task handles that part. See
[Writing wiki pages](pages.md) for the target format.

## Undo a conversion

Each migration that changes files prints a backup ID. Before further
edits, run `quilt restore BACKUP_ID` from the same project root. If
any affected file has changed, Quilt cancels the entire restore so
newer work survives. See [Safe writes and restore](safe-writes.md) for
how backups are made.

After further edits, compare the affected files with the originals in
`.quilt/local/backups/BACKUP_ID/originals/` and recover only what you
need. Keep this local backup private. It can contain project settings.
