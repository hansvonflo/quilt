# Restore a single article
<!-- quilt: quilt/history.py -->
<!-- quilt-section: History and recovery -->
<!-- quilt-credits: knowledge-architect, technical-writer, visual-designer, quality-reviewer -->

Compare the current page with a saved version before restoring. Quilt checks both copies and backs up the current one when the content changes.

```quilt-flow
Compare versions | Choose a copy
Recheck page | Detect new edits
Restore | One article
```

## A change arrived during preview

Suppose you opened an older explanation while someone else corrected a figure on the live page. A restore using your old preview stops with “The page changed.” Refresh the page, compare the figure again and decide which version to keep.

## A version is missing

The history list includes earlier copies of the published article that match their backup manifests. Unreadable, empty or inconsistent copies are skipped. The list starts with the newest backups and stops after 100 versions or when the returned content reaches 8,000,000 bytes.

Restoring a page changes only that article. Other files from the original backup stay as they are.

## Related articles

- [Read a page history comparison](<read-a-page-history-comparison.md>)
- [When can a batch of edits be restored?](<when-can-a-batch-of-edits-be-restored.md>)

## Sources

- `quilt/history.py:17`
- `quilt/history.py:28`
- `quilt/history.py:60`
- `quilt/history.py:66`
- `quilt/history.py:70`
- `quilt/history.py:74`
