# Search a web app and its API together
<!-- quilt: docs/workspace.md -->
<!-- quilt-section: Across repositories -->
<!-- quilt-credits: technical-writer, quality-reviewer -->

Open both repositories with `quilt open ../web ../api`. Search spans the workspace and Changes combines the timeline while each project keeps its own files and hooks.

## Keep stable project names

For a reusable workspace, put `.quilt.local.toml` in the parent folder and keep it outside Git. Give each trusted folder a short alias.

```toml
[repositories]
web = "./frontend"
api = "./backend"
```

Run `quilt open` in that parent folder. A missing folder appears as unavailable. Update its path and retain the alias when a project moves.

## Give the shared behavior one owner

Let the API handbook explain the export format. In the web guide, describe the download button and refer to `quilt:api/docs/export.md`. Start drafts in the repository that owns each page.

Opening a combined reader grants no dependency monitoring. Authorize a separate contract when a provider change should flag the consuming page.

## Related articles

- [Which project am I searching?](<which-project-am-i-searching.md>)
- [Track changes to a shared contract](<track-changes-to-a-shared-contract.md>)

## Sources

- `docs/workspace.md:4`
- `docs/workspace.md:12`
- `docs/workspace.md:17`
- `docs/workspace.md:22`
- `docs/workspace.md:27`
- `docs/workspace.md:40`
- `docs/workspace.md:50`
- `docs/workspace.md:56`
