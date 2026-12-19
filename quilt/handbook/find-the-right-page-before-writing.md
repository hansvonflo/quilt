# Find the right page before writing
<!-- quilt: docs/pages.md, README.md -->
<!-- quilt-section: Organizing knowledge -->
<!-- quilt-credits: technical-writer, visual-designer, quality-reviewer -->

Search for the file that defines the behavior. If an article already covers it, update that page and link to it from the other workflows.

```quilt-flow
Map | Source file
Read | Owning page
Update | One explanation
Check | Links and coverage
```

## Start with the changed file

Run `quilt map src/worker.py`. A direct source match narrows the results to the owning pages. Otherwise Quilt looks through titles, paths, headings and text. Try `quilt map "retry policy"` when you know only the concept.

Read the full result with `quilt read` and its returned path. A retry limit belongs with the explanation of retry behavior. A queue article can refer readers there and explain only what happens after that limit.

## Keep navigation stable

Use a name such as `job-retries.md` even when the implementing class moves. Put a mapping to the defining file below the title. In path patterns, `*` stays within a folder and `**` crosses folders.

Link a new topic from the index. Run `quilt check` and inspect repeated titles, broken links, duplicate passages and unreachable pages. A length warning above 700 visible words is a prompt to consider separate reader questions.

## Related articles

- [Which article owns a file?](<which-article-owns-a-file.md>)
- [What goes into a cited article?](<what-goes-into-a-cited-article.md>)

## Sources

- `docs/pages.md:5`
- `docs/pages.md:11`
- `docs/pages.md:18`
- `docs/pages.md:29`
- `docs/pages.md:58`
- `docs/pages.md:67`
- `docs/pages.md:74`
- `README.md:125`
