# Decisions and acceptance
<!-- quilt: quilt/knowledge.py, quilt/context.py -->

Use one Markdown record per topic. Run `quilt template decision` or call
`quilt_template(kind="decision")`, then use the result in a
[private draft](agents.md#when-two-agents-edit-together). Choose
`project` for new work, `existing` for a repository with an established
architecture, or `delivery` for a focused acceptance record. Templates
follow the project language. The CLI accepts `--language de` or `en`.

Replace the sample paths. Explain the goal and ownership, architecture,
decision, rationale, rejected alternatives, failed attempts, risks and
remaining work where relevant. Link to existing explanations instead of
copying them. Keep the hidden record marker and the template's acceptance
headings. Ordinary pages need no marker.

```md
# Export order
<!-- quilt: src/export.ts, tests/export.ts -->
<!-- quilt-record: decision implemented -->

## Acceptance criteria

Records remain in input order.

## Test references

`tests/export.ts`

## Result

PASS on the sample fixture.

## As of

2026-12-15

## Limits

Large batches remain untested.
```

## How stages work

Change the marker from `planned` to `decided`, `implemented` or
`verified` as warranted. The first three stages express the writer's
declaration. The dashboard accepts `verified` only with a current
[page review](review.md), all five populated headings, a result beginning
with PASS, Passed or Bestanden and existing mapped test references in
backticks. Otherwise it reports `implemented` with the missing evidence.
Quilt does not run arbitrary tests from Markdown or infer their outcome.
See [Quilt's own acceptance record](acceptance.md).

## Locate an explanation

`quilt context "why merge concurrent edits" --limit 3 --budget 900`
selects passages using source ownership, titles, headings, matching
words, related terms in German and English, and consumer relationships.
Use `quilt_context` over MCP. The budget counts excerpt characters only.
Words of up to three letters match only as whole words, four-letter
words at a word start and longer words anywhere, so `Kürzel` still
finds `Tastenkürzel`. Common filler words are ignored. A why-question
takes its excerpt from the passage under a Decision, Entscheidung or
Rationale heading when the page has one.
Check the result's path, section and reasons. Read the full page and
source before making a decision. A short excerpt may omit exceptions.
