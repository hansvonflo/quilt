"""Install Quilt for one user from this checkout, using Python's standard library."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED
import zlib

SOURCE = Path(__file__).resolve().parent
MARKER = b"quilt-wiki: local install"
PACKAGE = "quilt.pyz"
CHECKPOINT = ".quilt-install.zip"
ENTRY = b"from quilt.cli import main\nraise SystemExit(main())\n"
LIMIT = 64 * 1024 * 1024


def _scripts():
    python = "python" if os.name == "nt" else "python3"
    scripts = {
        "quilt": '#!/bin/sh\n# quilt-wiki: local install\n'
                 f'exec {python} -I "$(dirname "$0")/quilt.pyz" "$@"\n'
    }
    if os.name == "nt":
        scripts["quilt.cmd"] = ('@echo off\r\n@rem quilt-wiki: local install\r\n'
                                'python -I "%~dp0quilt.pyz" %*\r\n')
        scripts["Quilt Local.cmd"] = ('@echo off\r\n@rem quilt-wiki: local install\r\n'
                                      'python -I "%~dp0quilt.pyz" start\r\nif errorlevel 1 pause\r\n')
    return {name: text.encode() for name, text in scripts.items()}


def _redirected(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _read(path):
    if _redirected(path):
        raise ValueError(f"Redirected file at {path}")
    if not path.exists():
        return None
    info = path.stat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > LIMIT
            or stat.S_IMODE(info.st_mode) > 0o777):
        raise ValueError(f"Unsafe installation file at {path}")
    return path.read_bytes(), stat.S_IMODE(info.st_mode)


def _build():
    # Stable timestamps make a repeat install a no-op, preserving the rollback.
    archive = BytesIO()
    with ZipFile(archive, "w") as z:
        z.comment = MARKER
        z.writestr(ZipInfo("__main__.py"), ENTRY)
        for pattern in ("quilt/*.py", "quilt/static/*", "quilt/handbook/*.md",
                        "quilt/handbook/theme.json", "quilt/handbook/assets/*.png"):
            for path in sorted(SOURCE.glob(pattern)):
                if path.is_file() and not _redirected(path):
                    z.writestr(ZipInfo(path.relative_to(SOURCE).as_posix()), path.read_bytes(), ZIP_DEFLATED)
    return {PACKAGE: (archive.getvalue(), 0o644),
            **{name: (data, 0o755) for name, data in _scripts().items()}}


def _version(files):
    scripts = _scripts()
    if set(files) != {PACKAGE, *scripts} or any(files[k][0] != v for k, v in scripts.items()):
        raise ValueError("Incomplete installation or another command exists. Keep it and choose a different --bin.")
    body = files[PACKAGE][0]
    with ZipFile(BytesIO(body)) as package:
        if (package.comment != MARKER or not body.endswith(MARKER) or "quilt/cli.py" not in package.namelist()
                or sum(item.file_size for item in package.infolist()) > LIMIT
                or package.read("__main__.py") != ENTRY or package.testzip()):
            raise ValueError("Another or damaged package exists. Choose a different --bin.")
        match = re.search(rb'^__version__ = "([0-9.]+)"', package.read("quilt/__init__.py"), re.M)
        if not match:
            raise ValueError("Unrecognized Quilt package")
        return match[1].decode()


def _fingerprints(files):
    # Windows chmod only controls the writable flag.
    return {name: [sha256(data).hexdigest(), mode & stat.S_IWRITE if os.name == "nt" else mode]
            for name, (data, mode) in files.items()}


def _checkpoint(current, previous):
    manifest = {"current": _fingerprints(current), "previous": _fingerprints(previous),
                "modes": {k: mode for k, (_, mode) in previous.items()}}
    data = BytesIO()
    with ZipFile(data, "w") as out:
        out.comment = MARKER + b" v1"
        out.writestr("manifest.json", json.dumps(manifest))
        for name, (body, _) in previous.items():
            out.writestr(name, body)
    if data.tell() > LIMIT:
        raise ValueError("Previous installation too large for rollback")
    return data.getvalue(), 0o600


def _previous(current, checkpoint):
    # Never extract paths from a manifest. Read only the fixed launcher set.
    with ZipFile(BytesIO(checkpoint[0])) as z:
        if (z.comment != MARKER + b" v1" or not checkpoint[0].endswith(z.comment)
                or sum(i.file_size for i in z.infolist()) > LIMIT):
            raise ValueError("Unrecognized installation checkpoint")
        record = json.loads(z.read("manifest.json"))
        if record["current"] != _fingerprints(current) or not current:
            raise ValueError("Installed commands changed. Refusing to replace them.")
        keys = set(current) if record["previous"] else set()
        if set(z.namelist()) != {"manifest.json", *keys} or set(record["modes"]) != keys:
            raise ValueError("Invalid installation checkpoint")
        previous = {k: (z.read(k), record["modes"][k]) for k in keys}
        if (_fingerprints(previous) != record["previous"] or
                any(type(mode) is not int or not 0 <= mode <= 0o777 for _, mode in previous.values())):
            raise ValueError("Damaged installation checkpoint")
        if previous:
            _version(previous)
        return previous


def _replace(path, before, after):
    """Recheck each target after staging and refuse collisions on first install."""
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        if after is not None:
            staged.write_bytes(after[0])
            staged.chmod(after[1])
            after = (after[0], stat.S_IMODE(staged.stat().st_mode))
        if _read(path) != before:
            raise ValueError(f"{path} changed while installing")
        if after is None:
            path.unlink()
        elif before is not None:
            staged.replace(path)
        elif os.name == "nt":
            staged.rename(path)
        else:
            os.link(staged, path)
    return after


def _inspect(directory):
    if any(_redirected(p) for p in (directory, *directory.parents)):
        raise ValueError(f"Redirected installation directory at {directory}")
    for name in ("quilt.exe", "quilt.ps1"):
        if _read(directory / name) is not None:
            raise ValueError(f"Another command exists at {directory / name}")
    current = {name: entry for name in (PACKAGE, *_scripts()) if (entry := _read(directory / name))}
    return current, _read(directory / CHECKPOINT)


def _apply(directory, changes, expected):
    directory.mkdir(parents=True, exist_ok=True)
    lock = directory / ".quilt-install.lock"
    lock.mkdir(mode=0o700)
    applied = []
    try:
        if _inspect(directory) != expected:
            raise ValueError("CLI files changed during installation")
        for name, (old, new) in changes.items():
            path = directory / name
            applied.append((path, old, _replace(path, old, new)))
    except BaseException as exc:
        conflicts = []
        for path, old, new in reversed(applied):
            try:
                _replace(path, new, old)
            except (OSError, ValueError):
                conflicts.append(path.name)
        if conflicts:
            raise ValueError("Could not undo concurrent changes to " + ", ".join(conflicts)) from exc
        raise
    finally:
        lock.rmdir()


def install(directory: Path, *, dry_run=False, rollback=False):
    directory = Path(os.path.abspath(directory.expanduser()))
    if (directory.exists() and not directory.is_dir()) or (directory / ".quilt-install.lock").exists():
        raise ValueError(f"Invalid or busy installation directory at {directory}")
    current, checkpoint = _inspect(directory)
    old_version = _version(current) if current else "none"
    previous = _previous(current, checkpoint) if checkpoint else {}
    if rollback and not previous:
        raise ValueError("No previous CLI installation to restore")
    target = previous if rollback else _build()
    new_version = _version(target)
    if _fingerprints(target) == _fingerprints(current):
        print(f"Quilt {old_version} already installed in {directory}. Nothing to change.")
        return
    was, desired = _fingerprints(current), _fingerprints(target)
    changes = {name: (current.get(name), value) for name, value in target.items()
               if was.get(name) != desired[name]}
    changes[CHECKPOINT] = (checkpoint, None if rollback else _checkpoint(target, current))
    print("Preview" if dry_run else "Quilt", "rollback" if rollback else "install",
          old_version, "->", new_version, "in", directory)
    for name in changes:
        print(" ", name)
    if dry_run:
        return
    _apply(directory, changes, (current, checkpoint))
    print(f"Installed Quilt in {directory}")
    if directory not in [Path(x) for x in os.get_exec_path()]:
        print("Add this folder to PATH before starting your coding agent.")
    print("Use quilt start to open the app or quilt init --local to register a project.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, default=Path.home() / ".local" / "bin")
    parser.add_argument("--dry-run", action="store_true", help="Preview without writing any files")
    parser.add_argument("--rollback", action="store_true", help="Restore the previous CLI package and launchers")
    args = parser.parse_args()
    try:
        install(args.bin, dry_run=args.dry_run, rollback=args.rollback)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, BadZipFile, zlib.error) as exc:
        parser.exit(1, f"Quilt installation failed. {exc}\n")
