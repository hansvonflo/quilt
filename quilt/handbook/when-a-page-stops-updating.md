# When a page stops updating
<!-- quilt: quilt/autowiki.py -->
<!-- quilt-section: Automatic updates -->
<!-- quilt-credits: research-editor, technical-writer, quality-reviewer -->

Check whether the entire watcher is off or just one article has been protected. Quilt can continue watching a project while leaving a hand-edited page alone.

## One page has changed

Before replacing an automatic page, Quilt compares the current page with the last version it wrote. A manual edit, restore or deletion can break that match. Quilt skips the replacement and reports that it kept your version. Review the new source yourself before folding it into the article.

## The project was paused

Disabling the watcher clears its file baseline. Enabling it again records what exists at that moment. Changes made during the pause become part of the new starting point. Make the next supported code change after watching resumes.

## A source is no longer visible

An automatic article can lose access to its source. Quilt leaves a notice and directs you to Page history. Check whether the file moved or left the selected scope before assuming someone deleted it.

## Related articles

- [Why an open page still shows old text](<why-an-open-page-still-shows-old-text.md>)
- [Edit an article by hand](<edit-an-article-by-hand.md>)

## Sources

- `quilt/autowiki.py:206`
- `quilt/autowiki.py:245`
- `quilt/autowiki.py:259`
- `quilt/autowiki.py:426`
- `quilt/autowiki.py:437`
- `quilt/autowiki.py:450`
