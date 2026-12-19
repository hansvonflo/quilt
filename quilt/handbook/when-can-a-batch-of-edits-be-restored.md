# When can a batch of edits be restored?
<!-- quilt: quilt/safety.py, tests/test_safety.py -->
<!-- quilt-section: History and recovery -->
<!-- quilt-credits: knowledge-architect, research-editor, technical-writer, visual-designer, quality-reviewer -->

A backup can be restored while every affected file still matches the saved result and each original is intact. One later change can cancel the entire restore.

```quilt-flow
Current files | Check saved results
Originals | Verify backup hashes
Restore | Apply the full plan
```

## One file has newer work

A batch changes `a.md` and `b.md`. Another session then edits `b.md`. When you try to restore the batch, Quilt compares the current contents against the recorded hashes. The change to `b.md` stops the restore before `a.md` is touched.

Keep the newer work. Compare it with the original in `.quilt/local/backups/` under the backup ID. Each backup has a `manifest.json` and an `originals` directory for files that existed before the change. A damaged original also cancels the restore.

## If the write itself fails

Quilt works backward through changes already applied. If someone has edited `a.md` while the write to `b.md` fails, the rollback preserves that intervening edit. Inspect both files before trying the batch again.

## Related articles

- [Restore a single article](<restore-a-single-article.md>)
- [Preview an Agent Gates migration](<preview-an-agent-gates-migration.md>)

## Sources

- `quilt/safety.py:127`
- `quilt/safety.py:150`
- `quilt/safety.py:220`
- `quilt/safety.py:232`
- `quilt/safety.py:236`
- `quilt/safety.py:240`
- `tests/test_safety.py:48`
- `tests/test_safety.py:55`
- `tests/test_safety.py:60`
- `tests/test_safety.py:73`
