# Multiple repositories
<!-- quilt: quilt/web.py, quilt/cli.py, quilt/dependencies.py, tests/test_web.py -->

The [Windows project library](windows-app.md) opens individual projects.
Use `quilt open` to read related repositories together and see one
timeline. You can combine classic repositories and [Quilt Local](quilt-local.md)
folders, even without Git. Search spans the open projects. Switching
projects applies the selected project's theme. Each keeps its own
files and agent hooks.

```sh
quilt open ../web ../api
```

## Save the workspace

Create `.quilt.local.toml` in the parent folder. Use trusted local
paths and keep this file out of Git. Quilt rejects a tracked workspace
file at a Git root. The folder itself can be outside a Git checkout.

```toml
[repositories]
web = "./frontend"
api = "./backend"
```

Run `quilt open` there. Each project's [sidebar groups](pages.md#navigating-a-large-wiki)
come from its own index. The names on the left identify each project
even if its directory moves. Missing folders appear as unavailable.
Run `quilt init --local` or `quilt init --classic` separately in each
project where you want hooks.

For a folder without Git or project settings, run Quilt from that
folder. When Quilt looks for a project above it, the search stops
before your home directory. Global Codex and Claude settings stay
outside the project.

## Share an explanation

Document a shared behavior in the repository that defines it. For
example, the API can own the export format. The web guide describes
the download button and links to `[Export format](quilt:api/docs/export.md)`.
The link resolves in a shared wiki using that alias.

Run `quilt map "export"` in the workspace folder to find existing
pages across repositories. Run `quilt check` there to find repeated
paragraphs across the project. Code mappings and Git comparisons
remain local to each checkout.

Start and save each [wiki draft](agents.md#when-two-agents-edit-together)
in the repository that owns its page. Restoring a saved local version
affects only the selected project's page.

## Watch a contract

Opening a workspace does not register dependencies. From the consuming
project explicitly authorize one **separate, initialized** provider
per alias. Preview, register, inspect the detected relationship and
acknowledge only the snapshot you actually reviewed.

```sh
quilt link api ../api --contract "packages/contracts/**" --dry-run
quilt link api ../api --contract "packages/contracts/**"
quilt dependencies --json
quilt dependencies --ack api TOKEN
```

The consumer stores a private grant in `.quilt/local/dependencies.json`.
No files are written in the provider. Repeat `--contract` for multiple
paths. Without it the grant covers visible project sources. Narrow grants
still allow package manifests for discovery. An import or wiki link cannot
add another repository. Revoke with `quilt unlink api`. Use `--replace`
only to reset a grant and its baseline.

Quilt matches declared package names in package.json, pyproject.toml
and Cargo.toml to dependency entries, selected import forms and
`quilt:alias/` references. Automatic matches are `suspected`. Use
`--kind confirmed` after checking the relationship, or `--kind manual`
to record an explicit relationship without detectable usage. Map the
consuming file on its wiki page so the warning can point to it.
For generated clients, add `--kind manual --consumer src/Generated.ts`
to the link command. Repeat `--consumer` for each exact, in-scope file.
Confirmed links accept this option too. Without a matching file or
page, a manual grant can report only a project warning.

Compare `quilt dependencies` or MCP `quilt_dependencies` after a change.
The reader highlights affected pages. Consumer evidence, registered
scope and provider file hashes contribute to the snapshot. Old tokens
are rejected. [Review affected pages](review.md) separately.

The scanner never executes package code. Dynamic imports, generated clients
and unusual build formats can be missed. Source parsing is heuristic and
bounded to 500,000 bytes per input and a 16 million character budget per
scan. Look for unknown, unavailable or partial results. A cycle among
directly approved roots is reported without recursively expanding trust.
Only the registered consumer records the acknowledgement.
