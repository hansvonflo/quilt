# Writing wiki pages
<!-- quilt: quilt/core.py, quilt/quality.py, quilt/static/**, tests/test_core.py, tests/test_quality.py -->
<!-- quilt-credits: maintenance-editor -->

Give each fact one home. When a second page needs the same explanation,
link to the first one and describe only what changes in the new context.

## Find the right page

Run `quilt map` for a compact list of titles and source mappings.
Use `quilt map "retry policy"` to find a topic, or pass a file such as
`quilt map src/worker.py`. If a mapping covers the file, the result
contains only the matching pages. Otherwise Quilt searches titles,
paths, headings and text in that order. If the exact phrase finds
nothing, a topic of several words matches pages containing all of them
in any order. Matching ignores case and Unicode composition. For task descriptions try
[focused context](decisions.md#locate-an-explanation).
Run `quilt read docs/job-retries.md` with the returned path to read the
whole page. The same command accepts an approved guide. Add `--json`
for the structured result returned by MCP `quilt_read`.

Use [a private draft](agents.md#when-two-agents-edit-together) to edit the
page, including when you need to change a shared index.

## Name the behavior

Use short titles in the project language and the same terms as the code
and UI. Preserve existing languages. Pick
stable lowercase filenames with hyphens, such as `job-retries.md`.
Keep the filename when a class moves. When renaming a page, update
the index and all incoming links in the same change.

Start with the answer someone needs before they edit the code. Give
decisions, exceptions and past failures their own headings only where
they add information. Keep the current behavior in the wiki and the
history of the change in Git or [local backups](quilt-local.md#files-and-recovery).

```md
# Job retries
<!-- quilt: src/worker.py -->

Workers retry temporary failures up to five times. A permanent
failure sends the job straight to the [dead letter queue](queue.md).

## Why retries stop

Retrying an invalid payload would keep the worker busy without
changing the outcome.

## Code references

- Retry delay — `src/worker.py`
- Attempt limit — `tests/test_worker.py`
```

## Map code to a page

Place the hidden comment below the title. Separate repository-relative
paths with commas. A single `*` matches within one folder and `**` can
cross folders. Map the files that define behavior. Mention supporting
files and tests under **Code references**, which the wiki displays as
a collapsed **Code and tests** section. A **Sources** heading folds the
same way. Text that follows the reference list stays visible.

## Check the structure

`quilt check` flags naming issues, missing or repeated titles, shared
mappings, broken relative links to wiki files and pages unreachable from
a working index. Both modes also flag missing Quilt media and articles
exceeding 700 words of visible text. Local checks unlinked pages even
when the index is empty. Long articles can be useful. Split one only
when its topics stand on their own.

Quilt compares substantial paragraphs after normalizing case, punctuation
and spacing. Read both locations before consolidating.
Paraphrases, conflicting claims and the accuracy of translations need
human or agent review. Section anchors and external links are outside this check.

## Navigating a large wiki

In Quilt Local the sidebar groups links by second-level headings in
`.quilt/wiki/index.md`. Classic mode groups links from `docs/index.md`
once there are 14 pages. A linked folder index brings its remaining
pages into the same group. Search looks across groups, including collapsed
ones. The active page's group opens when you follow a link.

For a heading such as `Names & labels`, a GitHub link can end in
`#names--labels`. The reader tries that exact anchor first. If it is
missing, Quilt also checks `#names-labels`.

## Where pages live

For a [private wiki](quilt-local.md), only `.quilt/wiki/` holds pages.
For a classic wiki, start at `docs/index.md`. Quilt also reads
`<area>/docs/` and package docs under `apps/`, `packages/`, `services/`
and `libs/`. Before setup, a folder without wiki pages falls back to
the README. Use [explicit guides](setup.md) for additional read-only
Markdown, including package READMEs. Each page can be up to 2 MB.
Titles, source mappings and up to 80 section headings come from the
first 65,536 characters.
