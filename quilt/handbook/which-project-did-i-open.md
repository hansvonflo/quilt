# Which project did I open?
<!-- quilt: quilt/library.py, quilt/static/library.js, quilt/static/library.css, tests/test_library.py, quilt/desktop.py, tests/test_desktop.py -->
<!-- quilt-section: Reading the wiki -->
<!-- quilt-credits: knowledge-architect, research-editor, technical-writer, quality-reviewer -->

Two projects named Film can sit side by side in the library. Quilt remembers each by its folder, so opening one updates only that entry.

## Find the right copy

Type `Film` and part of the parent folder name into the library filter. Every term has to match somewhere in the project details, including the full path. On a narrow window the details sit below the project name. Check the path before pressing Enter, which opens the first available match.

## When a folder moves

The old entry can become unavailable even when another Film project still opens. Quilt checks the folder again on open. If the move was temporary, restore the original location. If the entry is obsolete, choose **Remove from list**. That removes the library record and leaves the project and its wiki on disk.

## Related articles

- [Which project am I searching?](<which-project-am-i-searching.md>)
- [Remove a project or disconnect its agent?](<remove-a-project-or-disconnect-its-agent.md>)

## Sources

- `quilt/library.py:62`
- `quilt/library.py:123`
- `quilt/library.py:138`
- `quilt/library.py:148`
- `quilt/static/library.js:117`
- `quilt/static/library.js:162`
- `quilt/static/library.js:259`
- `quilt/static/library.js:302`
- `quilt/static/library.css:194`
- `tests/test_library.py:73`
- `tests/test_library.py:85`
- `tests/test_library.py:140`
- `quilt/desktop.py:97`
- `tests/test_desktop.py:104`
