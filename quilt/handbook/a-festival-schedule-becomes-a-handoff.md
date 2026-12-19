# A festival schedule becomes a handoff
<!-- quilt: tests/test_authoring.py -->
<!-- quilt-section: Agent context -->
<!-- quilt-credits: research-editor, technical-writer, visual-designer, quality-reviewer -->

A new projectionist needs to know when to test the captions. Quilt's festival example shows how an agent turns a programme into an answer the next shift can retrieve.

```quilt-flow
Test captions | 17:45
Operator leaves | 18:00
Open doors | 18:15
```

## Put the time first

The source gives three facts. The caption check starts at **17:45**, its operator leaves at **18:00**, and doors open at **18:15**. The article leads with the two tasks and keeps the reason for the order beside its source.

An open question about music stays open. Taking a few words out of the line about music would reverse its meaning, so the example checks that Quilt rejects that quotation.

## Ask again in a fresh session

The next task asks when to test captions. The returned passage contains 17:45 and points to the opening-night page. A later human note about reserving an end seat is visible in the next draft. The editor carries it forward during maintenance.

## Related articles

- [Where did the next session get its context?](<where-did-the-next-session-get-its-context.md>)
- [What does a contributor credit mean?](<what-does-a-contributor-credit-mean.md>)

## Sources

- `tests/test_authoring.py:21`
- `tests/test_authoring.py:28`
- `tests/test_authoring.py:52`
- `tests/test_authoring.py:104`
- `tests/test_authoring.py:107`
- `tests/test_authoring.py:136`
- `tests/test_authoring.py:205`
