# What does Import all include?
<!-- quilt: quilt/static/index.html, quilt/static/app.js, quilt/web.py -->
<!-- quilt-section: Imports and migration -->
<!-- quilt-credits: research-editor, technical-writer, visual-designer, quality-reviewer -->

Import all saves every page in the preview, including those outside the current view. The page selector lets you inspect individual pages before committing the batch.

```quilt-flow
Preview | Inspect the batch
Select | Read each page
Import all | Save every page
```

## Read a multi-page preview

Suppose you selected three guides and one contains a conflicting shortcut. If you chose **Check against project**, Quilt opens the first page with a reported difference. In the page selector, **Differences** counts contradictory findings on that page. Unconfirmed claims remain visible in the findings.

Open **Import notes** if it appears. Look at the remaining pages in the selector before you confirm. Long previews can be shortened for display. Quilt imports the entire page.

## If you only want one guide

Go back and select just that file. A single-page preview offers **Import page**. For several pages, the number beside **Import all** tells you how many will be saved.

If Quilt reports that the preview changed, review a fresh preview. The server checks the project, mode and regenerated preview, including the findings, against what you saw before confirming.

## Related articles

- [Check an imported claim](<check-an-imported-claim.md>)
- [Import a Confluence space](<import-a-confluence-space.md>)

## Sources

- `quilt/static/index.html:109`
- `quilt/static/index.html:115`
- `quilt/static/app.js:981`
- `quilt/static/app.js:986`
- `quilt/static/app.js:1016`
- `quilt/static/app.js:1118`
- `quilt/static/app.js:1124`
- `quilt/static/app.js:1146`
- `quilt/web.py:294`
- `quilt/web.py:298`
