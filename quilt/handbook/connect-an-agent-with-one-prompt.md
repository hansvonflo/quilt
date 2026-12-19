# Connect an agent with one prompt
<!-- quilt: quilt/bootstrap.py, README.md, docs/windows-app.md, docs/index.md -->
<!-- quilt-section: Project setup -->
<!-- quilt-credits: onboarding-guide, visual-designer, quality-reviewer -->

Copy the setup prompt into a local agent running in the project folder. Quilt supplies the instructions, so you only need to choose the client and check the proposed changes.

```quilt-flow
Paste prompt | Project folder
Check preview | Client settings
Connect | Skills and watcher
Start work | Fresh session
```

## What the agent sees

The short prompt reads “Run `quilt setup` and follow the steps.” A portable copy can put its own launcher path in the prompt if a different installation is on PATH. Keep that launcher for the rest of the session.

## What to check before setup

For Codex, the agent previews `quilt setup --agent codex --dry-run`. Check the folder and listed files. Applying the same command without `--dry-run` exports the skills, starts the watcher and registers the project. Review the project hooks in Codex and start a fresh session.

Claude Code uses the `claude` option and needs the command on PATH. With another client, use `cli`. Keep the reader open and have the launcher pass each task through `quilt session`.

## Related articles

- [Where should the handbook live?](<where-should-the-handbook-live.md>)
- [See the first automatic update](<see-the-first-automatic-update.md>)

## Sources

- `quilt/bootstrap.py:20`
- `quilt/bootstrap.py:30`
- `quilt/bootstrap.py:36`
- `quilt/bootstrap.py:127`
- `quilt/bootstrap.py:132`
- `quilt/bootstrap.py:136`
- `README.md:49`
- `docs/windows-app.md:53`
- `docs/index.md:36`
