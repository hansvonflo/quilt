# Scope a wiki to one folder and one guide
<!-- quilt: quilt/settings.py, tests/test_settings.py -->
<!-- quilt-section: Project setup -->
<!-- quilt-credits: knowledge-architect, research-editor, technical-writer, quality-reviewer -->

Use an include path for the working files and name any outside guide explicitly. An exclusion takes priority even when a file matches an include rule.

## A release team needs the Android guide

The release scripts live under `src`. The team also needs `apps/android/README.md` for reference. Preview the scope with `quilt init --local --agent codex --include src --exclude "src/hidden/**" --guide apps/android/README.md --dry-run`.

In the example project the scan returns two paths.

- `src/release.py` falls under the included folder.
- `apps/android/README.md` is the named, read-only guide.

## Check the boundaries

`src/hidden/private.py` matches the exclusion. `apps/android/other.md` sits beside the guide and stays outside the scope. Naming one guide grants no access to its neighbors. The filters also leave earlier checks for sensitive names, hidden paths, links and ignored files in force.

## Related articles

- [Scope a project before connecting](<scope-a-project-before-connecting.md>)
- [When a tracked file disappears from Changes](<when-a-tracked-file-disappears-from-changes.md>)

## Sources

- `quilt/settings.py:104`
- `quilt/settings.py:110`
- `quilt/settings.py:111`
- `quilt/settings.py:134`
- `tests/test_settings.py:58`
- `tests/test_settings.py:61`
- `tests/test_settings.py:70`
- `tests/test_settings.py:75`
