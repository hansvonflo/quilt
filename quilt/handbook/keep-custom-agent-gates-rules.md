# Keep custom Agent Gates rules
<!-- quilt: quilt/legacy.py, tests/test_legacy.py -->
<!-- quilt-section: Imports and migration -->
<!-- quilt-credits: knowledge-architect, technical-writer, quality-reviewer -->

An old rule can have a familiar filename and still contain your team’s instructions. Quilt compares complete blocks or rule files against known fingerprints before treating them as stock.

## What happens to a local edit?

If someone replaced one step in the old instructions with a team-specific obligation, that block stays in place. An unchanged block elsewhere can still be removed. Fenced examples and HTML comments are left alone.

For a matching Claude block, a preceding active `@docs/index.md` import can become an ordinary Project wiki link. Check that the surrounding project description still reads correctly.

## A rule that stays behind

In `.claude/rules/`, only recognized filenames with matching content qualify. A customized `style.md` or renamed copy stays put. Compare that file with the new guidance before deciding whether any old instruction should still apply.

## Related articles

- [Preview an Agent Gates migration](<preview-an-agent-gates-migration.md>)
- [Recover from a blocked wiki patch](<recover-from-a-blocked-wiki-patch.md>)

## Sources

- `quilt/legacy.py:10`
- `quilt/legacy.py:46`
- `quilt/legacy.py:72`
- `tests/test_legacy.py:28`
- `tests/test_legacy.py:37`
- `tests/test_legacy.py:42`
