# How the desktop reader starts
<!-- quilt: windows/Quilt.cs -->
<!-- quilt-section: Desktop and CLI -->
<!-- quilt-credits: technical-writer, visual-designer, knowledge-architect, quality-reviewer -->

Quilt opens one desktop window per user in a Windows session. Launch it again to bring that window forward, even while the reader is still starting.

```quilt-flow
Launch | Quilt.exe
Resolve runtime | Installed or portable
Start reader | Loopback address
Show library | WebView2
```

A second launch signals the first window and exits. If the first window was minimized, Quilt restores it.

## Which Python does it run?

The host looks beside `Quilt.exe` for `runtime.txt`. An installed copy reads two absolute paths from that file. A portable copy uses `bin\python.exe` and `bin\quilt.pyz` beside the application. If the runtime is missing, extract the full archive or reinstall the app.

## Where did startup stop?

The host starts the Python desktop command and waits up to 15 seconds for the process to print the reader address. It expects HTTP on `127.0.0.1` with a dedicated path. WebView2 loads that address and the opening message disappears once navigation succeeds.

A missing WebView2 Runtime has a separate error. Install a current runtime and reopen Quilt. If the local reader exits unexpectedly, reopen Quilt to start a new one.

## Closing the window

The host closes its input pipe to the reader. If the reader has not exited after two seconds, the host stops that process.

## Related articles

- [Update the CLI and keep a way back](<update-the-cli-and-keep-a-way-back.md>)
- [Build the Windows shell and icon](<build-the-windows-shell-and-icon.md>)

## Sources

- `windows/Quilt.cs:40`
- `windows/Quilt.cs:126`
- `windows/Quilt.cs:139`
- `windows/Quilt.cs:149`
- `windows/Quilt.cs:167`
- `windows/Quilt.cs:172`
- `windows/Quilt.cs:227`
- `windows/Quilt.cs:242`
- `windows/Quilt.cs:327`
