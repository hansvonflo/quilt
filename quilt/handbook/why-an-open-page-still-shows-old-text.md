# Why an open page still shows old text
<!-- quilt: quilt/static/app.js, quilt/web.py, tests/test_web.py -->
<!-- quilt-section: Automatic updates -->
<!-- quilt-credits: research-editor, technical-writer, visual-designer, quality-reviewer -->

The reader waits while you select text, edit a page, compare versions or import documents. Close the dialog or clear the selection to let updates resume.

```quilt-flow
Revision | Check file details
Index | Refresh page data
Article | Replace changed text
```

## A paragraph changed while you were reading

Return to the reader tab and clear any selection. With the page visible, Quilt normally checks the wiki revision every 2.5 seconds. A revision combines names, sizes, timestamps and file identities. An unchanged revision avoids fetching every page again.

If the revision changed, the reader refreshes the index and checks the open page. When a paragraph was inserted above you, Quilt tries to keep an unchanged block in view. You can also use **Refresh** to request a fresh index.

## When the last copy stays on screen

If the page moved, was deleted or became empty, Quilt can keep its previous contents visible with a warning. Editing is then unavailable. Look for its new title in the sidebar and reopen the current page before quoting it.

## Related articles

- [When a page stops updating](<when-a-page-stops-updating.md>)
- [Read a page history comparison](<read-a-page-history-comparison.md>)

## Sources

- `quilt/static/app.js:1405`
- `quilt/static/app.js:1440`
- `quilt/static/app.js:1447`
- `quilt/static/app.js:1457`
- `quilt/static/app.js:1471`
- `quilt/static/app.js:1482`
- `quilt/static/app.js:1601`
- `quilt/web.py:328`
- `quilt/web.py:339`
- `tests/test_web.py:102`
- `tests/test_web.py:126`
