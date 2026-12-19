# What goes into a cited article?
<!-- quilt: quilt/authoring.py -->
<!-- quilt-section: Writing articles -->
<!-- quilt-credits: technical-writer, visual-designer, quality-reviewer -->

Start with a reader question and cite the current source for each important claim. Quilt checks that the cited lines exist in the expected file revision. A reviewer still needs to check what the lines mean.

```quilt-flow
Open draft | Current article
Cite lines | Path and hash
Check contributions | Roles and evidence
Publish | Saved Markdown
```

## Submit the article through its draft

Provide a title, section, short answer, Markdown body, source references and the roles that contributed. Include a technical writer or onboarding guide. Keep the title, sources and decision blocks out of the body. Quilt adds them when it assembles the page.

Use one to 24 citations. Each needs a relative path, a one-based line number and the current file hash. If the source changes, inspect the new revision and update the claim before citing it again.

## Credit work a reader can see

A visual designer contributes a flow of two to six steps. A decision historian supplies an exact quotation from a cited line that gives an explicit reason. Omit those fields and roles when the evidence does not support them.

## Related articles

- [What does a contributor credit mean?](<what-does-a-contributor-credit-mean.md>)
- [A festival schedule becomes a handoff](<a-festival-schedule-becomes-a-handoff.md>)

## Sources

- `quilt/authoring.py:26`
- `quilt/authoring.py:37`
- `quilt/authoring.py:62`
- `quilt/authoring.py:74`
- `quilt/authoring.py:78`
- `quilt/authoring.py:86`
- `quilt/authoring.py:106`
- `quilt/authoring.py:138`
