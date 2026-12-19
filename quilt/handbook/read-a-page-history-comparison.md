# Read a page history comparison
<!-- quilt: quilt/static/app.js, quilt/static/index.html, tests/test_reader_edit.py -->
<!-- quilt-section: History and recovery -->
<!-- quilt-credits: research-editor, technical-writer, quality-reviewer -->

Open Page history and choose a saved version to compare it with the current article. Minus lines come from the earlier copy. Plus lines belong to the current one.

## Read the comparison

If a sentence disappeared, look for it on the **− Saved version** line. An edited sentence can appear twice, once in each color. If the two copies are identical, Quilt says they match and hides the restore action. A project that does not allow editing never shows it.

For a large page you may see two complete texts instead. This happens when either copy exceeds 1,500 lines or multiplying their line counts gives more than one million. Two 1,100-line copies already exceed that second limit.

## Separate page history from activity

**Saved versions** shows earlier copies of the page. Where available, **Git & activity** filters the activity timeline to that page’s path. A direct agent edit can appear alongside a current diff that includes later work by others.

If there is no earlier copy yet, save a change through Quilt and open the history again. To replace the page with a different version, choose **Restore version**, review the confirmation and select **Confirm restore**.

## Related articles

- [Restore a single article](<restore-a-single-article.md>)
- [What does the activity timeline prove?](<what-does-the-activity-timeline-prove.md>)

## Sources

- `quilt/static/app.js:735`
- `quilt/static/app.js:738`
- `quilt/static/app.js:747`
- `quilt/static/app.js:771`
- `quilt/static/app.js:795`
- `quilt/static/app.js:803`
- `quilt/static/app.js:951`
- `quilt/static/app.js:966`
- `quilt/static/app.js:627`
- `quilt/static/index.html:65`
- `tests/test_reader_edit.py:69`
