# Review a page
<!-- quilt: quilt/evidence.py, quilt/pilot.py, tests/test_evidence.py, tests/test_pilot.py -->

Run `quilt review docs/export.md` before verifying a page. For Local use
`.quilt/wiki/export.md`. Read the article, the mapped source and the tests.
Check the returned hashes and resolve missing coverage. Only then submit
that page's token from the same checkout.

```sh
quilt review docs/export.md --token TOKEN --outcome verified
quilt review docs/export.md --token TOKEN --outcome contradicted --note "Spec allows null but parser rejects it"
```

Choose one outcome. A contradiction requires evidence in the note. Run
`quilt review` with the path again to see the last finding and private note.
The equivalent MCP tool is `quilt_review(path, token?, outcome?, note?)`.
A competing finding invalidates the old token even for identical content.

## What counts as evidence

| State | Meaning |
| --- | --- |
| unreviewed | No usable explicit finding for this page |
| verified | A reviewer confirmed this exact page and source snapshot |
| stale | A previous finding needs another review |
| contradicted | A reviewer documented a conflict for this snapshot |

The record in `.quilt/local/evidence/` binds SHA-256 hashes of the complete
page and every matched file, applicable [contracts](workspace.md),
scope, checkout, branch and Git HEAD when available. While this checkout's HEAD
differs from the recorded revision, including after a merge, review again.
Returning to the identical snapshot can restore the finding. Provider
commits alone do not change a contract. After a conflict, inspect again.
An unrelated uncommitted source edit outside the mapping can leave the
finding current. A passed test, recent timestamp or co-edited page cannot
certify a claim. A reviewer can still make a mistake.

## Find gaps

Run `quilt check --json` for structural hints and page evidence, or see
[Project status](project-status.md). A page without a mapping cannot
be verified. It starts as unreviewed. Removing a verified mapping makes
the previous finding stale. Add repository-relative patterns through a draft.
A rename or deletion changes the captured set. Repair obsolete paths.
A missing exact file or an empty glob blocks verification. New untracked
files matching a pattern also change its digest set.

The source scan stops at 30,000 directory entries or 256 MiB of file
contents. Check `partial` before confirming. Unreadable sources,
unresolved Git conflicts and incomplete dependency coverage can prevent
confirmation. Narrow the scope in [setup](setup.md). Sensitive names,
hidden paths, ignored files, nested repositories and redirected files are
outside normal discovery. Map only sources Quilt can actually inspect.

`quilt_project` also returns a project review token. After checking pending
file changes, pass it to `quilt_check` as `reviewed`. Without MCP, run
`quilt check --json`, which returns `changeCount`, `reviewToken` and
`reviewed`, then `quilt check --reviewed TOKEN`. Both paths need the `read`
and `review` permissions and refuse a stale token or a partial scan.
This advances the local change baseline only. On upgrade, old size and
time tuples require a fresh scan. For a branch comparison use
`quilt check --base main`.

## Status views use a display cache

The reader's Changes and Project status views, `quilt status`,
`quilt_status` and hook reminders reuse source digests from
`.quilt/local/digests.json` while a file's size, timestamps and inode stay
unchanged. Files changed less than two seconds before hashing are hashed
again, and each call rechecks up to 256 entries older than ten minutes.
Review tokens, `quilt_project`, `quilt_check`, `quilt check` and
`quilt review` always hash every file. The cache holds no content and is
safe to delete.
