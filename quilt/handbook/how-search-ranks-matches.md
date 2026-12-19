# How search ranks matches
<!-- quilt: quilt/static/app.js, quilt/web.py -->
<!-- quilt-section: Reading the wiki -->
<!-- quilt-credits: research-editor, technical-writer, visual-designer, quality-reviewer -->

The first results come from page titles, paths and headings. After a short pause, Quilt folds in matches from the text of the articles.

```quilt-flow
Page index | Titles and headings
Body search | Article text
Merged list | Ranked matches
```

## Find a phrase inside a page

Suppose you remember the words “both hands” but cannot recall the article title. Type `both hands` and wait for the results to settle. The words appear in the explanation of the search shortcut. A matching excerpt can surface that page even though the phrase is absent from its title.

The first pass uses the in-memory page list. It also checks project names, groups and mapped source paths. If the term appears in a heading and misses the title, the result can jump straight to that heading.

## When the list changes

After 220 milliseconds without new input, the reader requests body matches for each open project with pages. Each project runs one body search at a time. A newer query replaces a waiting one, and superseded answers are discarded. Within each project the returned order takes precedence over the first pass. Pressing Enter very early may therefore open a different page.

If **Full-text search unavailable** appears, try part of the title or source filename. The reader can still match those from the page list.

## Related articles

- [Search shortcut](<search-shortcut.md>)
- [Which project am I searching?](<which-project-am-i-searching.md>)

## Sources

- `quilt/static/app.js:253`
- `quilt/static/app.js:236`
- `quilt/static/app.js:271`
- `quilt/static/app.js:289`
- `quilt/static/app.js:300`
- `quilt/static/app.js:310`
- `quilt/static/app.js:354`
- `quilt/web.py:563`
