# Build the Windows shell and icon
<!-- quilt: windows/build.ps1, windows/package-icon.ps1 -->
<!-- quilt-section: Windows releases -->
<!-- quilt-credits: technical-writer, research-editor, visual-designer, quality-reviewer -->

The Windows build produces the x64 desktop host and its WebView2 support files. Use this stage to diagnose compiler, icon or SDK problems before packaging the runtime.

```quilt-flow
Logo | PNG artwork
Icon | Ten resolutions
Compiler | x64 Windows host
```

## Check the build inputs

From the source root, run `.\windows\build.ps1 -OutputDir .\build\windows`. It expects the .NET Framework 64-bit C# compiler, `Quilt.cs`, the application manifest and `Quilt.ico`.

The default WebView2 SDK version is `1.0.4370.26`. Quilt looks in the NuGet package cache. If the SDK is stored elsewhere, supply its extracted directory with `-WebViewSdkDirectory`. A missing-file error identifies the required path.

## When the logo changes

Run `.\windows\package-icon.ps1` before rebuilding. It replaces `windows\Quilt.ico` with ten PNG frames derived from `quilt/static/logo.png`, ranging from 16 to 256 pixels. The compiler embeds that icon and the manifest in the executable.

## Inspect the output

Look for `Quilt.exe`, both WebView2 managed assemblies, the x64 loader, the license and the notice. This stage leaves the Python runtime to the installer or portable packager.

## Related articles

- [Package a portable Windows release](<package-a-portable-windows-release.md>)
- [How the desktop reader starts](<how-the-desktop-reader-starts.md>)

## Sources

- `windows/build.ps1:10`
- `windows/build.ps1:15`
- `windows/build.ps1:28`
- `windows/build.ps1:31`
- `windows/package-icon.ps1:4`
- `windows/package-icon.ps1:5`
- `windows/package-icon.ps1:27`
