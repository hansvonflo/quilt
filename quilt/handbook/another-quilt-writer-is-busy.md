# Another Quilt writer is busy
<!-- quilt: quilt/locking.py, tests/test_locking.py -->
<!-- quilt-section: Working together -->
<!-- quilt-credits: knowledge-architect, research-editor, technical-writer, quality-reviewer -->

Wait for the other write to finish, then retry. Leave `.quilt/local/write.lock` in place. The file can stay on disk while no writer holds the lock.

## What happens during a save

Writers that share the project lock take turns. A second writer retries for about two seconds before returning the busy message. Once the first writer closes its handle or its process exits, the operating system releases the lock.

## After an interrupted operation

A lock file can remain after a failed write or an abrupt exit. The recovery tests acquire the lock again using the same file. Deleting it mid-write could leave two writers locking different files. If you see the busy message repeatedly, check whether another Quilt operation is still running in this project before you retry.

## Related articles

- [Two writers changed the same page](<two-writers-changed-the-same-page.md>)
- [When can a batch of edits be restored?](<when-can-a-batch-of-edits-be-restored.md>)

## Sources

- `quilt/locking.py:60`
- `quilt/locking.py:86`
- `quilt/locking.py:102`
- `quilt/locking.py:116`
- `quilt/locking.py:122`
- `tests/test_locking.py:61`
- `tests/test_locking.py:74`
- `tests/test_locking.py:78`
