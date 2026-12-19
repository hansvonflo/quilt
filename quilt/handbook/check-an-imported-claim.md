# Check an imported claim
<!-- quilt: quilt/factcheck.py, tests/test_reader_import.py -->
<!-- quilt-section: Imports and migration -->
<!-- quilt-credits: knowledge-architect, technical-writer, visual-designer, quality-reviewer -->

A source check can flag a stale version while leaving the imported sentence intact. Open the cited file and line before deciding what to change.

```quilt-flow
Imported claim | Version 1.3.0
Manifest | Version 1.0.0
Contradiction | Review the line
```

## A version and a shortcut

Suppose a guide names version 1.3.0 and says Ctrl+K opens Search. The project manifest declares 1.0.0, while the search binding still says Ctrl+K. The review separates these findings.

| Finding | What to do next |
| --- | --- |
| Contradicted | Compare the guide’s version with the manifest line. Check which release the guide describes. |
| Matched | The binding agrees with the guide. Try it in the running app before claiming it works. |
| Unconfirmed | Look for missing or competing declarations. Keep the claim open. |

## Where the check ends

Quilt compares up to 16 recognized claims per page, including supported settings and file references. Review other prose yourself. A change to the findings invalidates the reader’s preview. Preview again before saving. A documents-only wiki excludes project sources and offers formatting alone.

## Related articles

- [Edit an article by hand](<edit-an-article-by-hand.md>)
- [What does Import all include?](<what-does-import-all-include.md>)

## Sources

- `quilt/factcheck.py:84`
- `quilt/factcheck.py:201`
- `quilt/factcheck.py:245`
- `quilt/factcheck.py:257`
- `tests/test_reader_import.py:77`
- `tests/test_reader_import.py:92`
