# Import a Confluence space
<!-- quilt: quilt/importer.py, tests/test_importer.py, README.md, docs/windows-app.md -->
<!-- quilt-section: Imports and migration -->
<!-- quilt-credits: knowledge-architect, technical-writer, visual-designer, quality-reviewer -->

Choose a Confluence HTML export ZIP in a writable Local wiki to make Markdown copies. Format-only import reads the selected documents without asking a model to rewrite them or inspecting project code.

```quilt-flow
HTML export | Select the ZIP
Preview | Check the copies
Imported | Open the pages
```

## What survives the move?

A budget page that says “The team must not approve more than €5,000” keeps that limit and the word **not**. Quilt converts lists, tables and code blocks, then redirects links between pages in the same import. The original ZIP stays unchanged.

Preview the pages together. Check warnings about merged cells, missing link targets and media. Keep the export for attachments, which stay outside the new pages.

## When a batch stops

Use UTF-8 HTML or Markdown. Split large exports into batches of up to 100 documents, 2 MiB per file and 8 MiB total. Each converted article must fit within 2 MB. The ZIP itself can be up to 12 MiB. If a target already exists, the whole batch stops. Rename the conflicting input in a copy of the export and preview again.

## Related articles

- [What does Import all include?](<what-does-import-all-include.md>)
- [Check an imported claim](<check-an-imported-claim.md>)

## Sources

- `quilt/importer.py:24`
- `quilt/importer.py:300`
- `quilt/importer.py:454`
- `quilt/importer.py:487`
- `tests/test_importer.py:70`
- `tests/test_importer.py:84`
- `README.md:58`
- `docs/windows-app.md:56`
