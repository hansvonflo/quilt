# Why this passage came first
<!-- quilt: quilt/context.py, quilt/commands.py -->
<!-- quilt-section: Agent context -->
<!-- quilt-credits: research-editor, technical-writer, visual-designer, quality-reviewer -->

Give Quilt an exact source path when you know it. A page mapped to that path receives the strongest ranking signal. With a topic alone, the best matching paragraph matters more.

```quilt-flow
Query | Path or topic
Rank pages | Owners and matches
Choose passage | Strongest paragraph
Trim excerpt | Shared budget
```

## Compare two questions

Try `quilt context "parallel edits" --limit 2 --json`. Quilt groups related words, so a paragraph about concurrent editing can match. Inspect each result's `reasons` to see whether its title, section or text contributed.

Now use a source path as the query. A direct owner receives a large score boost, and the result identifies it with `owner`. Use `quilt read` with the returned page path when you need the full explanation.

## Keep the handoff short

The context command defaults to four pages and a shared budget of 1,800 excerpt characters. Each excerpt is limited to 600 characters. A smaller budget can leave room for fewer results.

## Related articles

- [Which article owns a file?](<which-article-owns-a-file.md>)
- [How search ranks matches](<how-search-ranks-matches.md>)

## Sources

- `quilt/context.py:16`
- `quilt/context.py:144`
- `quilt/context.py:150`
- `quilt/context.py:152`
- `quilt/context.py:165`
- `quilt/commands.py:29`
- `quilt/commands.py:63`
