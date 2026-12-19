# Which article owns a file?
<!-- quilt: quilt/core.py -->
<!-- quilt-section: Organizing knowledge -->
<!-- quilt-credits: technical-writer, quality-reviewer -->

A source mapping connects a page to the files it explains. When two articles cover different aspects of the same file, a single change can put both up for review.

## Choose the narrowest useful pattern

For a single directory, `api/*.py` covers `api/auth.py`. Files deeper in the tree need a recursive pattern. For example, `src/**/login?.ts` matches both `src/login1.ts` and `src/a/b/login2.ts`. The question mark matches one character.

## If an expected owner is missing

Place the mapping below the page title. A mapping inside a fenced example stays an example. An external guide can supply background reading but cannot claim ownership through an embedded mapping.

Local wikis can point to an existing handbook as source material. Classic wikis treat their own documentation as pages, so editing a handbook page alone does not count as a change to the code it describes.

## Related articles

- [Find gaps before adding pages](<find-gaps-before-adding-pages.md>)
- [What needs another review?](<what-needs-another-review.md>)

## Sources

- `quilt/core.py:184`
- `quilt/core.py:276`
- `quilt/core.py:328`
- `quilt/core.py:352`
- `quilt/core.py:367`
