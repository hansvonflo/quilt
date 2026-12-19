# Update the CLI and keep a way back
<!-- quilt: install.py, tests/test_install.py, pyproject.toml -->
<!-- quilt-section: Desktop and CLI -->
<!-- quilt-credits: onboarding-guide, technical-writer, knowledge-architect, visual-designer, quality-reviewer -->

Preview a command-line update before replacing any files. Quilt keeps one previous set of launchers and the Python archive, even if you run the same installer twice.

```quilt-flow
Preview | Target directory
Install | Archive and launchers
Check version | quilt --version
```

## Which copy will your agent use?

From the source checkout, run `python install.py --dry-run` with Python 3.11 or later. Check the destination and the old and new versions. The default destination is `~/.local/bin`. For a separate copy, append `--bin PATH` to each installer command.

Run `python install.py` to apply the previewed change. Add the destination to the agent's PATH and check `quilt --version` in the same environment. The command starts the code in `quilt.pyz` with your Python interpreter.

## Undo an update

Preview `python install.py --rollback --dry-run`. If it names the version you want, repeat with just `--rollback`. A first installation has no previous version to restore.

If someone modified a launcher after the update, Quilt refuses to overwrite it. Keep that copy and choose a different installation directory. The checkpoint covers the CLI files. Project pages and pending drafts have their own history.

## Related articles

- [Which folder will Quilt use?](<which-folder-will-quilt-use.md>)
- [What survives a desktop uninstall?](<what-survives-a-desktop-uninstall.md>)

## Sources

- `install.py:58`
- `install.py:114`
- `install.py:185`
- `install.py:195`
- `install.py:217`
- `tests/test_install.py:104`
- `tests/test_install.py:144`
- `tests/test_install.py:161`
- `pyproject.toml:10`
- `pyproject.toml:14`
