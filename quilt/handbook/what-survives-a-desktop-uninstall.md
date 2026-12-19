# What survives a desktop uninstall?
<!-- quilt: windows/install.ps1, windows/uninstall.ps1 -->
<!-- quilt-section: Desktop and CLI -->
<!-- quilt-credits: knowledge-architect, technical-writer, research-editor, quality-reviewer -->

Removing the installed Windows app leaves the command-line tools, project wikis and settings in place. You can reinstall the desktop shell for the same Windows account.

## Identify the installed copy

A source installation uses `windows/install.ps1`. It checks for Python 3.11 or later with Tcl/Tk, builds the shell and installs the CLI. The shell lives in `%LOCALAPPDATA%\Programs\Quilt`. A two-line `runtime.txt` records the interpreter and the CLI archive. Windows also gets a Start menu shortcut and a per-user uninstall entry.

## Remove just the shell

Close Quilt and select its uninstall entry in Windows. The uninstaller checks the program folder and ownership marker against the registered location, then asks for confirmation. Declining leaves the installation intact.

After confirmation it removes the matching shortcut, the registered entry and the named desktop files. It removes the program directory only when empty. Finding your project files or an available `quilt` command afterward is expected.

If installation stops on an unrelated shortcut or folder, inspect the conflicting location before retrying. The installer will not take ownership of an unknown installation.

## Related articles

- [Remove a project or disconnect its agent?](<remove-a-project-or-disconnect-its-agent.md>)
- [Update the CLI and keep a way back](<update-the-cli-and-keep-a-way-back.md>)

## Sources

- `windows/install.ps1:9`
- `windows/install.ps1:18`
- `windows/install.ps1:39`
- `windows/install.ps1:50`
- `windows/install.ps1:80`
- `windows/uninstall.ps1:1`
- `windows/uninstall.ps1:7`
- `windows/uninstall.ps1:21`
- `windows/uninstall.ps1:41`
- `windows/uninstall.ps1:48`
