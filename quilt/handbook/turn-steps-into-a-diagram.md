# Turn steps into a diagram
<!-- quilt: quilt/static/articles.js, quilt/static/articles.css, quilt/static/app.js, tests/articles_browser.py -->
<!-- quilt-section: Writing articles -->
<!-- quilt-credits: technical-writer, visual-designer, quality-reviewer -->

A fenced quilt-flow block turns two to six lines into an animated sequence. Use it when the order matters, such as a reader checking a claim.

```quilt-flow
Find | Open a page
Inspect | Follow its sources
Check | Verify the claim
```

## Reproduce the diagram

In **Edit**, start a new line with three tildes followed immediately by `quilt-flow`. Paste these three lines underneath, then close the block with three tildes on a line of their own.

```text
Find | Open a page
Inspect | Follow its sources
Check | Verify the claim
```

The vertical bar separates a short label from an optional detail. Open **Preview**. You should see three numbered steps. A single line, a seventh step or a second separator on one line leaves the block visible as code. Check the original lines before saving. Keep the labels short enough to scan in a narrow column.

## What readers see

Below 560 pixels of available diagram width, the same steps run down the page. A flow whose words would not fit side by side stacks earlier, or always. **Replay flow** repeats the sequence. With reduced motion enabled, Quilt displays the steps without animation and hides the replay control. The text remains available throughout.

## Related articles

- [Edit an article by hand](<edit-an-article-by-hand.md>)
- [Use a project image or recording](<use-a-project-image-or-recording.md>)

## Sources

- `quilt/static/articles.js:49`
- `quilt/static/articles.js:57`
- `quilt/static/articles.js:68`
- `quilt/static/articles.css:65`
- `quilt/static/articles.css:84`
- `quilt/static/articles.css:94`
- `quilt/static/app.js:456`
- `quilt/static/app.js:1198`
- `tests/articles_browser.py:60`
- `tests/articles_browser.py:71`
- `tests/articles_browser.py:85`
