# Edit an article by hand
<!-- quilt: quilt/static/index.html, quilt/static/app.js, quilt/web.py, tests/test_reader_edit.py, tests/articles_browser.py -->
<!-- quilt-section: Writing articles -->
<!-- quilt-credits: research-editor, technical-writer, visual-designer, quality-reviewer -->

Choose Edit on a Local wiki page, change the Markdown and save with Ctrl+S. Quilt keeps the article’s source mapping and adds Human editor to its existing credits.

```quilt-flow
Edit | Change the text
Preview | Check the layout
Save | Press Ctrl+S
```

## Correct an instruction

Suppose an instruction says “Choose a folder” and you want to specify which folder. Replace the sentence with “Choose the project root.” Keep the title on the first line, starting with a hash and a space. Select **Preview**, then **Write** if you need another pass. Previewing leaves the published page unchanged.

Press **Save** or **Ctrl+S** when the wording is right. Quilt keeps the previous text in **Page history**. Saving a correction to an automatically written article protects that page from automatic replacement.

## If an agent saves first

A changed page triggers a warning. Use **Copy draft** before you close the editor. Reopen the current article and apply the parts of your correction that still belong. Quilt checks the revision again at save time.

If **Edit** is missing, check that this is a configured Local wiki with editing allowed. The starter page, read-only guides and pages marked as produced by an external generator do not offer the same editor.

## Related articles

- [Read a page history comparison](<read-a-page-history-comparison.md>)
- [Turn steps into a diagram](<turn-steps-into-a-diagram.md>)

## Sources

- `quilt/static/index.html:119`
- `quilt/static/index.html:133`
- `quilt/static/app.js:1194`
- `quilt/static/app.js:1220`
- `quilt/static/app.js:1246`
- `quilt/static/app.js:1335`
- `quilt/web.py:143`
- `quilt/web.py:224`
- `quilt/web.py:233`
- `quilt/web.py:573`
- `tests/test_reader_edit.py:63`
- `tests/test_reader_edit.py:78`
- `tests/test_reader_edit.py:196`
- `tests/articles_browser.py:82`
