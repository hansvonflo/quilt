# See the first automatic update
<!-- quilt: README.md, docs/windows-app.md -->
<!-- quilt-section: Automatic updates -->
<!-- quilt-credits: onboarding-guide, visual-designer, quality-reviewer -->

Choose an empty folder and leave its reader open. Once Quilt displays **Watching locally**, save a source file to see the first article appear without connecting an agent.

```quilt-flow
Watch | Empty folder
Save | search.js
Read | Search shortcut
Compare | Page history
```

## Give the change a name

Create `search.js` in the selected folder. These opening lines describe a keyboard binding and the intent recorded in the sample.

```js
// Search shortcut: Press Ctrl+K to open Search from any page.
// Why: Keep both hands on the keyboard while reading.
```

The example in the README continues with a keydown listener. Look for **Search shortcut** and its reference to `search.js`. Edit the same file again and compare the two versions in **Page history**.

## Know what the watcher can infer

A changed symbol can identify a topic. A descriptive comment supplies a specific explanation. Quilt only adds the rationale when the next comment states one. A related test name is a pointer to a check, never proof of its result.

If nothing appears, check the selected folder, watch state and source limits. The watcher accepts supported UTF-8 code files up to 512 KiB each and 64 MiB total. Resuming after **Pause** establishes a new baseline. Make the next change after resuming.

## Related articles

- [How a test updates the same article](<how-a-test-updates-the-same-article.md>)
- [Can Quilt work with the window closed?](<can-quilt-work-with-the-window-closed.md>)

## Sources

- `README.md:27`
- `README.md:57`
- `README.md:65`
- `README.md:78`
- `README.md:80`
- `README.md:141`
- `docs/windows-app.md:59`
