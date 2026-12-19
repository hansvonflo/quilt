# Test the ZIP from a clean profile
<!-- quilt: tests/portable_windows.py -->
<!-- quilt-section: Windows releases -->
<!-- quilt-credits: technical-writer, research-editor, visual-designer, quality-reviewer -->

The portable smoke test checks whether the extracted package can document a change and supply that information to a fresh task without borrowing a system Python installation.

```quilt-flow
Clean profile | Temporary project
Edit source | Export shortcut
Add test | Same article
Start task | Wiki excerpt
```

## Use the release file as built

Run `python tests/portable_windows.py release/Quilt-1.0.0-windows-x64.zip` from the checkout with a trusted local build. Leave Python assertions enabled. Keep the release filename intact. The test compares the version in the filename with the bundled CLI.

The harness extracts into a temporary directory, redirects the user profile and library, and limits the child process PATH to Windows System32. It rejects a package that carries installed runtime paths or an existing project wiki.

## Follow one change through the test

The test starts with `export.js`. It previews CLI-only setup and confirms that the preview created no files. After setup, it checks the skill directory, project plan and watcher. It opens the local server and requests the application assets.

An edit adds the export shortcut. A new test file must update the same article. Another poll must leave the revision at two. After shutting down the server, the harness asks a fresh session about the export format and checks the returned article path and shortcut.

A passing run covers the packaged CLI and server. Native window startup and actual model behavior need separate checks.

## Related articles

- [Package a portable Windows release](<package-a-portable-windows-release.md>)
- [See the first automatic update](<see-the-first-automatic-update.md>)

## Sources

- `tests/portable_windows.py:22`
- `tests/portable_windows.py:31`
- `tests/portable_windows.py:40`
- `tests/portable_windows.py:64`
- `tests/portable_windows.py:72`
- `tests/portable_windows.py:98`
- `tests/portable_windows.py:106`
- `tests/portable_windows.py:128`
- `tests/portable_windows.py:133`
