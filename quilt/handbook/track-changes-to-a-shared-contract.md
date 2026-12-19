# Track changes to a shared contract
<!-- quilt: docs/workspace.md -->
<!-- quilt-section: Across repositories -->
<!-- quilt-credits: technical-writer, visual-designer, quality-reviewer -->

Register a provider from the consuming project. Scope the grant to the contract files, inspect the detected relationship and acknowledge only the snapshot you reviewed.

```quilt-flow
Preview | Contract paths
Link | Consumer grant
Inspect | Affected pages
Acknowledge | Reviewed snapshot
```

## Preview an API grant

For an initialized API checkout next to the consumer, inspect the proposed scope first.

```sh
quilt link api ../api --contract "packages/contracts/**" --dry-run
```

Run the reviewed command without `--dry-run` to register it. The consumer stores the grant. Map the consuming file on its wiki page to make an affected article discoverable.

## Handle a generated client

Automatic matches start as `suspected`. If the scanner cannot see generated usage, specify `--kind manual --consumer src/Generated.ts` when linking. Without a matching file or page, the reader may show only a project warning.

Inspect `quilt dependencies --json`. Acknowledge the reviewed snapshot with `quilt dependencies --ack api TOKEN` using the current token. Review affected pages separately. To withdraw the grant, run `quilt unlink api`.

## Related articles

- [Search a web app and its API together](<search-a-web-app-and-its-api-together.md>)
- [Triage the Project status screen](<triage-the-project-status-screen.md>)

## Sources

- `docs/workspace.md:56`
- `docs/workspace.md:62`
- `docs/workspace.md:68`
- `docs/workspace.md:75`
- `docs/workspace.md:81`
- `docs/workspace.md:86`
- `docs/workspace.md:91`
