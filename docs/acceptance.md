# Local acceptance
<!-- quilt: tests/test_acceptance.py -->
<!-- quilt-record: delivery verified -->

This page is a historical internal record, not evidence for the current
build. Results for a current build are recorded with each release.

In that internal run, Quilt 1.2.0 passed local acceptance for a staged
Workspace rollout. It used the Quilt checkout and disposable fixtures
only. The active CLI remained at 1.1.0. No target project was configured.

## Acceptance criteria

Preserve existing data and client settings, connect only approved
projects and reject superseded evidence. Reproduce the following
checks from the source checkout before rolling out a changed build.

## Checklist

- [x] Both stores passed [setup and restore](setup.md), private path,
  Git exclusion and storage-switch tests.
- [x] German and English guidance, Codex alone, Claude compatibility
  and custom instructions passed in the setup and hook suites.
- [x] Codex CLI 0.177.1 called all 14 MCP tools of that build in both
  stores. The current probe covers all eighteen.
  Four simulated hook events per store passed with untrusted hooks
  in isolated Codex homes. No model request was needed.
- [x] [Review](review.md) rejected an old confirmation after a second
  source edit despite identical size and restored time. In a separate
  synthetic Git case, all 20 pages lacked mappings. All remained
  unreviewed despite 19 modified articles.
- [x] [Templates](decisions.md) worked in both languages. Missing
  current evidence reduced declared verification to implemented.
- [x] [Assignments](work.md) survived process changes. Concurrent saves,
  competing reviews, linked worktrees, merge conflicts and a separate
  checkout exercised conflict handling and unknown authorship.
- [x] German Classic consumer and Local provider tests covered imports,
  manifests, manual consumers, cycles, inaccessible roots and changed
  contracts. Provider files stayed unchanged during consumer operations.
- [x] Packaged CLI and MCP agreed on [status v1](project-status.md)
  after restart. In Chrome, search opened the selected Android guide.
  After a contract edit the Reader showed “Erneut prüfen”, the handoff
  and a reduced acceptance stage.
- [x] Windows x64 build and isolated CLI upgrade, rollback and reinstall
  passed. The project, drafts, history and library survived the round trip.

## Test references

`tests/test_acceptance.py`

## Result

PASS on Windows for that historical run. `python -m unittest -v` ran
217 tests with no skips at the time.
Rebuild with `.\windows\build.ps1 -OutputDir build\qa-1.2\windows`.
Install the isolated CLI with `python -I install.py --bin build/qa-1.2/cli`.
Run [both Codex probes](quilt-local.md#verify-the-windows-installation)
against that directory's `quilt.pyz`.

## As of

2026-12-15

## Search comparison

The acceptance fixture's `benchmark` uses the same German page index
for six tasks covering a source path, rationale, Android setup, schema,
consumer and tests. The expected first result appeared once with
`map` and six times with `context --limit 1 --budget 240`. Excerpts
totalled 234 characters. Reading the full expected article once per
task would supply 1,830 characters. This excludes metadata. Map itself
returns pointers. These figures measure this fixture only and make no
claim about token usage.

## Limits

The native installer, Start menu integration and desktop rollback were
not exercised on the active profile. Native setup controls ran hidden.
Review findings are local to the checkout. Inspect incomplete scans and
[dependency detection limits](workspace.md#watch-a-contract) explicitly.

## Staged Workspace rollout

1. After separate authorization, finish drafts, back up private data,
   close Quilt and preview `python -I install.py --dry-run` in Quilt.
   Apply `python -I install.py` for CLI only or use the
   [Windows installer](windows-build.md#install-or-update-from-source).
   Check that `quilt --version` on the agents' PATH returns the version
   you are rolling out.
2. In the approved checkout inventory existing rules and guides. For
   shared pages, preview the following command using only confirmed files.

```sh
quilt init --classic --language de --agent codex --register --guide apps/android/README.md --guide packages/contracts/README.md --dry-run
```

3. Check source scope, custom instructions and changes to other managed
   clients. Apply by omitting `--dry-run`. Keep the backup ID. Inspect
   Git for private data and review hook commands before a new session.
4. Use `quilt map`, fill missing mappings through [drafts](agents.md),
   then inspect sources and review each page. Authorize additional
   projects separately. Preview scoped [contract grants](workspace.md)
   in each consumer. Check `quilt check` and `quilt status --json`
   again after restart and after merging.
5. For setup recovery use `quilt restore BACKUP_ID` before later edits.
   Finish new drafts before downgrading. Preview
   `python -I install.py --rollback --dry-run` in Quilt, then omit
   `--dry-run` to restore the previous CLI and launchers. Recover the
   desktop separately with the matching installer.
