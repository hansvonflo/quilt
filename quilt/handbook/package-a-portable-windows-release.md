# Package a portable Windows release
<!-- quilt: windows/portable.py -->
<!-- quilt-section: Windows releases -->
<!-- quilt-credits: knowledge-architect, technical-writer, visual-designer, quality-reviewer -->

Build the release ZIP with a full x64 CPython 3.14 installation on Windows. The package carries its own interpreter, Tcl/Tk and Quilt code, so a recipient can run it without installing Python.

```quilt-flow
Check versions | Package and host
Stage files | Shell and runtime
Inspect contents | Modules and assets
Write ZIP | SHA-256 digest
```

## Keep the versions aligned

The release version comes from `pyproject.toml`. For version 1.0.0, the Windows host and manifest must contain `1.0.0.0`, and the CLI archive must report `1.0.0`. Resolve a mismatch before rebuilding.

## Make the archive

From the checkout, use `python windows/portable.py --out release`. The output for this version is `Quilt-1.0.0-windows-x64.zip`. If the archive already exists, choose another output directory. Quilt prints the path and SHA-256 digest after writing the file.

## Investigate a rejected file

The packager compares the archive contents with explicit lists of modules and static assets. If an intentional feature adds a script or stylesheet, inspect the reported difference and update the appropriate list. Keep unrelated files out of the release.

The ZIP includes a `bin/quilt.cmd` launcher. The runtime uses `python314._pth` to restrict imports to the packaged standard library, runtime directory and Quilt archive.

## Related articles

- [Test the ZIP from a clean profile](<test-the-zip-from-a-clean-profile.md>)
- [Build the Windows shell and icon](<build-the-windows-shell-and-icon.md>)

## Sources

- `windows/portable.py:18`
- `windows/portable.py:34`
- `windows/portable.py:53`
- `windows/portable.py:71`
- `windows/portable.py:75`
- `windows/portable.py:81`
- `windows/portable.py:108`
- `windows/portable.py:111`
- `windows/portable.py:116`
- `windows/portable.py:137`
