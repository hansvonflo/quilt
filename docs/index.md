# Getting started
<!-- quilt: install.py, tests/test_install.py, pyproject.toml, quilt/__init__.py -->

Use [Quilt Local](quilt-local.md) for a private project wiki maintained
by Codex. Classic mode reads the Markdown in your checkout, including this
handbook. Select [Changes](#changes) to see recent work.

## Try the included wiki

Select [Explore Quilt’s own wiki](windows-app.md#explore-quilts-own-wiki)
on the home screen, or run `python -m quilt open --example` in the source
checkout. After installing the CLI, use `quilt open --example` anywhere.
The browser and desktop use the same editable example. Open it separately
from your projects.

## Open a project

On Windows, open [Quilt](windows-app.md) from the Start menu and
select a project. On macOS and Linux, or where Windows blocks Quilt.exe,
run `quilt app` to use the same library in an [app window](app-window.md). To install the CLI alone, run `python install.py` in
the Quilt checkout with Python 3.11 or later. Preview an update with
`python install.py --dry-run`. Use `python install.py --rollback` for the
previous CLI package. Finish active drafts before downgrading. Keep `~/.local/bin` on
PATH. To open an existing wiki in a browser from its project folder, run
the following command.

```sh
quilt open
```

Press **/** to search text, sections and mapped files. Press **Ctrl+C**
in the terminal to stop the server.

## Connect agents

For a new Local wiki, use **Copy setup prompt** in Quilt and send it
to the local agent working in your project. See [Connect a local
agent](quilt-local.md#connect-a-local-agent) for setup and skills.
For existing exports, [import your pages](quilt-local.md#import-and-edit).

Already using Agent Gates? Follow [Migrate an existing wiki](migration.md).

Follow [Project setup](setup.md) for private or shared pages, language,
Codex alone or multiple clients. Preview the changes first.
Review the project hooks and start a new session. In Codex, review the commands under **Settings →
Hooks** or `/hooks`. Then give the agent this first task.

> Look through the code, tests and existing docs. Write a short
> guide to the main workflows. Give each topic one page, link it from the
> index and map it to the code that defines the behavior. Flag anything
> you can't verify.

## Working with Quilt

- [Review a page](review.md) explains what makes a finding current.
- [Decisions and acceptance](decisions.md) covers templates and focused search.
- [Work and handoffs](work.md) explains how to resume a parallel task.
- [Project status](project-status.md) defines the dashboard contract.
- [Writing wiki pages](pages.md) covers naming, structure and duplicate checks.
- [Agent activity](agents.md) explains what appears in the history.
- [Safe writes and restore](safe-writes.md) covers backups, page history and write protection.
- [Build and install Quilt for Windows](windows-build.md) covers the portable ZIP, source installs and versions.
- [Multiple repositories](workspace.md) shows how to share a topic across repos.
- [Local acceptance](acceptance.md) keeps a historical acceptance record and the rollout steps.
