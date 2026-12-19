# Safe writes and restore
<!-- quilt: quilt/safety.py, quilt/history.py, tests/test_safety.py, tests/test_history.py -->

Quilt never overwrites a newer copy or a write-protected file. Reader
edits, restores, setup, migration, imports and automatic pages all write
through the same checked path, and every change that keeps a backup can
be undone with **Restore version** or `quilt restore BACKUP_ID`.

## How a write happens

Each file is first written to a temporary `.quilt-write-*.tmp` file in
its folder. Quilt checks the target again just before moving the new
file into place, so a file changed in the meantime stays untouched. If
one file of a batch fails, Quilt restores the files it already wrote.
When every file is back in its saved state, the backup made for that
attempt is removed. If the rollback fails, the backup stays.

A crash can leave a temporary file behind. Page lists and search ignore
it, and the next successful write in that folder removes it. Until then
Git shows it as untracked.

## Write-protected files

Quilt refuses files without write permission on Windows and POSIX alike.
The write stops with `PAGE is read-only. Remove the write protection and
try again.` before any temporary file or backup exists. A failed write
adds no history entry.

## Long paths on Windows

Without Windows long path support a path can have at most 259
characters. Backups and temporary files sit deeper than the page, so a
project folder of roughly 200 characters can already fail with
**Project path is too long for Windows**. The desktop setup shows the
same message. Move the project to a shorter folder or enable long paths
(`LongPathsEnabled`).

## Line endings

A reader save keeps a byte order mark, and it keeps CRLF when the whole
page uses CRLF. A page with mixed line endings is saved with LF only. The
original stays in the backup.

## Page history and restore

In both stores **Page history** compares the current page with verified
local backups. Its entries carry `"kind": "backup"`. **Restore version**
asks for confirmation and refuses to overwrite a page changed since the
preview. A restore makes another backup.

Restore follows the [project permissions](setup.md#policy-and-integration).
Without `edit` the reader hides the button and refuses the restore, in
Local and Classic. The reader reports a failed save or restore as
`readonly` for that policy or a write-protected page or folder, `changed`
for a page changed since it was opened, and `unavailable` for a missing
or unverifiable backup. A privacy problem, such as Git tracking private
files, appears with its own message.
