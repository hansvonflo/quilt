# Fix a broken link or an orphan page
<!-- quilt: quilt/quality.py, tests/test_quality.py -->
<!-- quilt-section: Organizing knowledge -->
<!-- quilt-credits: knowledge-architect, research-editor, technical-writer, visual-designer, quality-reviewer -->

A broken link points to a missing page. An orphan exists, but readers cannot reach it from the index. The location in the warning tells you where to begin.

```quilt-flow
Index | docs/index.md
Overview | a.md
Nested page | area/b.md
```

## Follow the working route

In the example handbook, `docs/index.md` links to `a.md`, which links to `area/b.md`. Both pages are reachable, even though only one appears in the index. A return link from `b.md` to `a.md` keeps the route intact.

## Repair the two warnings

- `docs/a.md:3` points to `gone.md`. Check where the page moved and correct the link on that line, or remove the obsolete reference.
- `docs/outside.md` exists but has no route from the index. Add a link from the index or a related page readers can already reach.

For a collection without an active index, Quilt skips this orphan check. Missing link targets can still surface.

## Related articles

- [Navigate a growing wiki](<navigate-a-growing-wiki.md>)
- [Find the right page before writing](<find-the-right-page-before-writing.md>)

## Sources

- `quilt/quality.py:191`
- `quilt/quality.py:195`
- `quilt/quality.py:227`
- `quilt/quality.py:234`
- `quilt/quality.py:240`
- `tests/test_quality.py:119`
- `tests/test_quality.py:125`
- `tests/test_quality.py:130`
- `tests/test_quality.py:134`
