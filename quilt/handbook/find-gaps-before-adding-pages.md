# Find gaps before adding pages
<!-- quilt: quilt/discovery.py -->
<!-- quilt-section: Organizing knowledge -->
<!-- quilt-credits: knowledge-architect, technical-writer, visual-designer, quality-reviewer -->

Use the project plan to see which sources already have articles. An unmapped file is a place to investigate. Several files may answer the same reader question.

```quilt-flow
Inspect files | Project scope
Locate anchors | Headings or symbols
Check coverage | Existing pages
Group material | Reader questions
```

## Read one batch

Run `quilt plan --json`. Each entry gives you the relative path, current hash, type and line count. Look at `symbols` for useful starting lines and `pages` for existing explanations. A document might offer a heading where a code file offers a function.

The `unmapped` and `changed` totals cover the whole inventory. Continue at the returned `next` offset until it is null.

## Follow the evidence

A same-named test or an import can suggest a relationship. Inspect the files before treating the hint as a dependency. A file over 512 KiB is omitted. If the eligible set exceeds 64 MiB or the scan is incomplete, narrow the scope and try again.

## Related articles

- [Find the right page before writing](<find-the-right-page-before-writing.md>)
- [Scope a wiki to one folder and one guide](<scope-a-wiki-to-one-folder-and-one-guide.md>)

## Sources

- `quilt/discovery.py:56`
- `quilt/discovery.py:57`
- `quilt/discovery.py:100`
- `quilt/discovery.py:123`
- `quilt/discovery.py:159`
- `quilt/discovery.py:170`
- `quilt/discovery.py:173`
