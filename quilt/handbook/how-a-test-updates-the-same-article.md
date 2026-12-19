# How a test updates the same article
<!-- quilt: tests/test_autowiki.py -->
<!-- quilt-section: Automatic updates -->
<!-- quilt-credits: research-editor, technical-writer, visual-designer, quality-reviewer -->

Adding a test for an existing feature can give its article a second revision. The original explanation stays in place and the new revision points to the test.

```quilt-flow
Export code | First revision
Add test | test_export_csv
Same article | Second revision
```

## An export in two steps

The example in Quilt's writer tests adds CSV export to `src/export.js`. A comment describes the shortcut and the line below records the spreadsheet requirement. The first page cites the change in the JavaScript file.

Next, `tests/test_export.py` introduces `test_export_csv`. Revision 2 appears at the same path with an extra reference to line 2 of the test file. Readers can compare the first revision in history.

## What the reference means

The link identifies the check to inspect. To find out whether the current build passes, run the test. Three subsequent polls without edits produce no further writes in this example.

## Related articles

- [Read a page history comparison](<read-a-page-history-comparison.md>)
- [When a page stops updating](<when-a-page-stops-updating.md>)

## Sources

- `tests/test_autowiki.py:29`
- `tests/test_autowiki.py:52`
- `tests/test_autowiki.py:59`
- `tests/test_autowiki.py:63`
- `tests/test_autowiki.py:65`
- `tests/test_autowiki.py:68`
- `tests/test_autowiki.py:75`
