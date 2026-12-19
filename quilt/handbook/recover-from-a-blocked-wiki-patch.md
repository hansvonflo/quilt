# Recover from a blocked wiki patch
<!-- quilt: quilt/guard.py, tests/test_guard.py -->
<!-- quilt-section: Working together -->
<!-- quilt-credits: knowledge-architect, technical-writer, visual-designer, quality-reviewer -->

If a Codex patch touches both a source file and a protected wiki page, Quilt can reject the entire patch. Submit the code separately and revise the page through a draft.

```quilt-flow
Open draft | quilt edit
Edit copy | page.md
Publish | quilt save
```

## Update a published page

1. Run `quilt edit` with the intended wiki path. A Local article might be `.quilt/wiki/search.md`.
2. Read the returned draft. Apply the edit to that existing `page.md` inside the draft directory.
3. Run `quilt save` with the returned ID. Keep the draft if publication needs further review.

## When a move also fails

The guard checks both ends of a move, including a destination written as a bare filename. Moving a file into a protected wiki can trigger the same denial as editing it directly. The draft exception covers an update to an existing draft file. It excludes moves, deletions and local metadata edits.

## Related articles

- [Two writers changed the same page](<two-writers-changed-the-same-page.md>)
- [What goes into a cited article?](<what-goes-into-a-cited-article.md>)

## Sources

- `quilt/guard.py:14`
- `quilt/guard.py:72`
- `quilt/guard.py:92`
- `quilt/guard.py:102`
- `tests/test_guard.py:33`
- `tests/test_guard.py:79`
