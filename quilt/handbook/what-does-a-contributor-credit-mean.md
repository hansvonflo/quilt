# What does a contributor credit mean?
<!-- quilt: quilt/skills.py -->
<!-- quilt-section: Writing articles -->
<!-- quilt-credits: knowledge-architect, research-editor, technical-writer, visual-designer, quality-reviewer -->

A credit names work performed on the article. One agent can research a topic, write the explanation and check it against the evidence.

```quilt-flow
Reader question | Group related evidence
Source trace | Inspect the example
Working draft | Explain the outcome
Review | Verify each claim
```

## From a reader's question to a draft

The knowledge architect groups evidence by the task a reader needs to perform. A research editor traces an input to its result and records the relevant source lines. The technical writer turns that example into an explanation. To inspect the writing standard directly, run `quilt guide --role technical-writer`.

A visual designer contributes when a sequence helps explain the behavior. A decision historian needs an explicit reason in the evidence. A passing test alone cannot establish the author's intent.

## Keep the page current

The agent reads the draft returned by `quilt_edit` before sending its ID and the structured article to `quilt_publish`. A quality reviewer checks commands, limits and diagrams against the cited version. On a later change, the maintenance editor revises the existing page and preserves human edits. If a conflict remains unresolved, publication stops.

## Related articles

- [What goes into a cited article?](<what-goes-into-a-cited-article.md>)
- [Edit an article by hand](<edit-an-article-by-hand.md>)

## Sources

- `quilt/skills.py:24`
- `quilt/skills.py:32`
- `quilt/skills.py:38`
- `quilt/skills.py:45`
- `quilt/skills.py:50`
- `quilt/skills.py:65`
- `quilt/skills.py:72`
- `quilt/skills.py:83`
- `quilt/skills.py:90`
