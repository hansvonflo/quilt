# Which folder will Quilt use?
<!-- quilt: quilt/__init__.py, quilt/__main__.py, tests/test_core.py -->
<!-- quilt-section: Project setup -->
<!-- quilt-credits: research-editor, technical-writer, quality-reviewer -->

If a command picks up the wrong project, check for a closer Git checkout or project-specific agent settings. Run setup from the exact folder you intend to use.

## A nested checkout

Suppose you work in `studio/client/docs`. A Git checkout in `studio/client` gives Quilt a project root there. A project hook file under `client/.codex` or settings under `client/.claude` can also mark the boundary.

The root detection tests cover the reverse case. A Git checkout or global agent settings in your home folder do not claim an uninitialized project below it.

## Check the executable too

In this source checkout, `python -m quilt --version` enters the CLI and prints `Quilt 1.0.0`. Compare it with `quilt --version` if the installed command behaves differently.

## Related articles

- [Which project did I open?](<which-project-did-i-open.md>)
- [Update the CLI and keep a way back](<update-the-cli-and-keep-a-way-back.md>)

## Sources

- `quilt/__init__.py:3`
- `quilt/__main__.py:3`
- `tests/test_core.py:23`
- `tests/test_core.py:32`
- `tests/test_core.py:36`
- `tests/test_core.py:40`
