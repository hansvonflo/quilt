# Where should the handbook live?
<!-- quilt: docs/setup.md, docs/index.md, Wiki starten.cmd, README.md -->
<!-- quilt-section: Project setup -->
<!-- quilt-credits: technical-writer, quality-reviewer -->

Use Local for a private wiki beside an existing project. Choose Classic when teammates should review handbook changes through Git.

| Need | Starting point | Pages |
| --- | --- | --- |
| A private project wiki | `quilt init --local` | `.quilt/wiki/` |
| A shared handbook | `quilt init --classic` | `docs/index.md` |
| A read-only reference | `--guide apps/android/README.md` | The named Markdown file |

## Keep an existing handbook

Plain `quilt init` selects Classic when the checkout already contains a wiki under `docs/`. An explicit switch keeps both trees in place. Switching back reveals the previous pages. A guide grants read access to that file alone.

## Read the checkout before setup

Run `quilt open` in the checkout. Quilt's own **Wiki starten.cmd** changes to its folder and runs `python -m quilt open`. Press **/** to search pages, headings and mapped files. Stop the browser server with Ctrl+C in the terminal.

## Related articles

- [Scope a project before connecting](<scope-a-project-before-connecting.md>)
- [Import a Confluence space](<import-a-confluence-space.md>)

## Sources

- `docs/setup.md:4`
- `docs/setup.md:14`
- `docs/setup.md:34`
- `docs/index.md:18`
- `docs/index.md:23`
- `Wiki starten.cmd:2`
- `Wiki starten.cmd:3`
- `README.md:60`
- `README.md:123`
