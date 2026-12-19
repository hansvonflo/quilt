# Two writers changed the same page
<!-- quilt: quilt/editor.py, tests/test_editor.py, README.md, docs/agents.md -->
<!-- quilt-section: Working together -->
<!-- quilt-credits: research-editor, technical-writer, visual-designer, quality-reviewer -->

Keep the draft ID if a save reports a conflict. The published page and the competing proposal are both available, so you can reconcile them without reconstructing either edit.

```quilt-flow
Draft separately | Shared starting page
Compare edits | Current and proposed
Resolve overlap | Fresh draft
Save once | Reconciled text
```

## When the edits fit together

Each writer starts with a separate copy of the page and the version it came from. If someone publishes first, Quilt can ask Git to compare that base, the current page and your draft. Independent changes to separate paragraphs can merge automatically.

## When both writers change the title

One title may already be live. The other remains in its draft. Start a fresh edit of the same page with `--resolve` and the conflicting draft ID. Include the same work ID if the draft belongs to an assignment.

Read both versions, combine the changes once and save the new draft. If another conflict occurs, keep the IDs for review. A resolved original remains available for comparison.

## Related articles

- [Another Quilt writer is busy](<another-quilt-writer-is-busy.md>)
- [Edit an article by hand](<edit-an-article-by-hand.md>)

## Sources

- `quilt/editor.py:98`
- `quilt/editor.py:135`
- `quilt/editor.py:175`
- `quilt/editor.py:183`
- `quilt/editor.py:232`
- `tests/test_editor.py:56`
- `tests/test_editor.py:61`
- `tests/test_editor.py:70`
- `README.md:126`
- `docs/agents.md:40`
