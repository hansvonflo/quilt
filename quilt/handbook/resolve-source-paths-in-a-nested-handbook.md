# Resolve source paths in a nested handbook
<!-- quilt: quilt/registry.py, tests/test_registry.py -->
<!-- quilt-section: Imports and migration -->
<!-- quilt-credits: knowledge-architect, research-editor, technical-writer, quality-reviewer -->

A registry row uses two starting points. Resolve the owner page relative to the hub that contains the table and the source path relative to the project root.

## Trace a navigation entry

Take `apps/web/docs/index.md` as the hub. Its `nav.md` link resolves to `apps/web/docs/nav.md`. The two entries in the source cell are `apps/web/nav.ts` and `apps/web/ui/`. The first identifies one file. The trailing slash on the second expands to `apps/web/ui/**`.

## Keep a shared page in place

From the same hub, `../../../docs/auth.md#login` reaches the shared `docs/auth.md` page. The source `src/auth/` expands from the repository root. The converted link keeps the login fragment.

If a row remains in the table, check that the owner link resolves to a known page. Format each source as its own inline code span and separate them with commas. Mixed notes and ambiguous paths can prevent conversion.

## Related articles

- [Preview an Agent Gates migration](<preview-an-agent-gates-migration.md>)
- [Which article owns a file?](<which-article-owns-a-file.md>)

## Sources

- `quilt/registry.py:78`
- `quilt/registry.py:91`
- `quilt/registry.py:114`
- `quilt/registry.py:167`
- `quilt/registry.py:214`
- `tests/test_registry.py:46`
- `tests/test_registry.py:51`
- `tests/test_registry.py:56`
- `tests/test_registry.py:59`
- `tests/test_registry.py:101`
- `tests/test_registry.py:126`
