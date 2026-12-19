# Use a project image or recording
<!-- quilt: quilt/static/app.js, quilt/static/style.css, tests/test_mcp.py, tests/test_scope.py -->
<!-- quilt-section: Writing articles -->
<!-- quilt-credits: research-editor, technical-writer, quality-reviewer -->

Import an image, recording or video as a project asset, then use its returned path in the article. Quilt chooses the player from the file extension.

![The Search shortcut article in Quilt, with three steps from Ctrl+K to opening a result.](assets/cab24aee066b4f4265d3fd15.png)

## Match the medium to the explanation

For a diagram, supply a PNG, JPEG, GIF or WebP. For a demonstration, use MP4 or WebM. MP3, WAV and OGG appear as audio players. In a configured project, the reader loads images on demand and gives recordings playback controls.

A local agent can call `quilt_assets` with a project-relative source. Ask it to use the returned asset path in the Markdown image syntax and give the media a meaningful description. The reader uses that description as the image’s alternative text or as the player’s accessible name.

## Give the project a recognizable identity

For a cover image such as `cover.png`, use the returned asset path as the `logo` value inside the `theme` object passed to `quilt_theme`. Set the project name and choose a reading style. **Editorial** uses serif headings. **Classic** also sets body text in a serif face. If a logo fails to load, the first letter of the project name appears instead.

## If the asset is missing

Check the imported asset list and verify the path. A path into a separate nested project can fail the import. Clearing a logo from the theme keeps the asset in the list.

## Related articles

- [Turn steps into a diagram](<turn-steps-into-a-diagram.md>)
- [Which project did I open?](<which-project-did-i-open.md>)

## Sources

- `quilt/static/app.js:154`
- `quilt/static/app.js:210`
- `quilt/static/app.js:214`
- `quilt/static/app.js:402`
- `quilt/static/app.js:411`
- `quilt/static/app.js:416`
- `quilt/static/style.css:22`
- `quilt/static/style.css:24`
- `quilt/static/style.css:145`
- `tests/test_mcp.py:32`
- `tests/test_mcp.py:162`
- `tests/test_mcp.py:171`
- `tests/test_mcp.py:180`
- `tests/test_scope.py:50`
