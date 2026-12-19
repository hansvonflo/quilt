# Navigate a growing wiki
<!-- quilt: quilt/static/app.js, quilt/static/articles.js, quilt/static/style.css, quilt/web.py, tests/test_reader_edit.py, tests/articles_browser.py -->
<!-- quilt-section: Reading the wiki -->
<!-- quilt-credits: knowledge-architect, technical-writer, quality-reviewer -->

Use the sidebar to move between topics and the page outline to jump between sections of one article. Larger wikis collapse related titles into named groups.

## Move between articles

A project with fewer than 14 pages shows group names above the titles. From 14 pages onward, grouped titles sit under expandable headings with a page count. The group containing the current page opens when you navigate to it.

With a group heading focused, press **Right** to expand it. Press **Right** again to focus its first page. **Left** returns from a page link to its heading and closes an expanded group when pressed on that heading. **Home** and **End** move to the first and last visible entries.

## Jump within an article

On a wide display, **On this page** appears when the article has at least two top-level sections. Select a heading to scroll to its text. On smaller screens the article gets the space normally used by this outline.

## If a page appears in the wrong group

Check the article’s section assignment first. An explicit assignment takes priority over a group derived from links in the overview. The overview still determines the initial order where it lists the pages.

## Related articles

- [Search shortcut](<search-shortcut.md>)
- [Fix a broken link or an orphan page](<fix-a-broken-link-or-an-orphan-page.md>)

## Sources

- `quilt/static/app.js:325`
- `quilt/static/app.js:346`
- `quilt/static/app.js:706`
- `quilt/static/articles.js:107`
- `quilt/static/articles.js:113`
- `quilt/static/style.css:130`
- `quilt/web.py:118`
- `quilt/web.py:129`
- `tests/test_reader_edit.py:188`
- `tests/articles_browser.py:49`
