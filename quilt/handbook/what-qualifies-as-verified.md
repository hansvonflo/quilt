# What qualifies as verified?
<!-- quilt: quilt/knowledge.py, docs/decisions.md, docs/project-status.md, docs/acceptance.md -->
<!-- quilt-section: Project review -->
<!-- quilt-credits: knowledge-architect, technical-writer, visual-designer, quality-reviewer -->

A delivery record can say “verified” while its effective stage remains “implemented”. Check the recorded result, mapped tests and independent page review.

```quilt-flow
Delivery record | Declared stage
Test evidence | Result and paths
Page review | Current evidence
Effective stage | Check gaps
```

## Read the acceptance record

A delivery template includes a goal, responsibility, risks, acceptance criteria, test references, result, date and limits. Use one record per article. Keep its stage marker outside example code and retain the template headings.

## Find the missing evidence

Suppose the result begins with `PASS` and names a test in prose. The test reference still needs its own path in backticks under **Test references**. That path must appear in the current file snapshot and match the article’s source mapping.

If the missing item is `review`, check the page against the current evidence. A successful result alone cannot satisfy that requirement. A page changed since the snapshot may be absent from the acceptance list altogether.

## Related articles

- [What needs another review?](<what-needs-another-review.md>)
- [Test the ZIP from a clean profile](<test-the-zip-from-a-clean-profile.md>)

## Sources

- `quilt/knowledge.py:33`
- `quilt/knowledge.py:45`
- `quilt/knowledge.py:52`
- `quilt/knowledge.py:85`
- `quilt/knowledge.py:93`
- `quilt/knowledge.py:102`
- `docs/decisions.md:4`
- `docs/project-status.md:54`
- `docs/acceptance.md:5`
