"""Explicit project approval and a fresh task envelope for local agent processes."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re

from . import autowiki, context, settings
from .core import is_link, is_local


def local_folder(folder: Path) -> Path:
    path = folder.absolute()
    if os.name == "nt":
        if not re.fullmatch(r"[a-zA-Z]:", path.drive):
            raise ValueError("Choose a local folder.")
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise ValueError("Use a local drive.")
    if not path.name or is_link(path) or path.resolve(strict=True) != path or not path.is_dir() or path == Path.home():
        raise ValueError("Choose a project folder directly, outside global settings.")
    return path


def approve(root: Path, **scope) -> dict:
    """No client configuration, integration changes or tracked writes during quick setup."""
    from .setup import configure
    root = local_folder(root)
    if not settings.configured(root):
        configure(root, local=True, standalone=True, **scope)
    elif not is_local(root):
        raise ValueError("This project uses Classic storage. Use Advanced setup to change storage.")
    elif any(scope.values()):
        raise ValueError("Use Advanced setup to change an existing project's source scope.")
    return autowiki.enable(root)


def prepare(root: Path, task: str) -> dict:
    root = local_folder(root)
    if not is_local(root) or not settings.configured(root):
        raise ValueError("Run Quilt in the selected Local project folder.")
    result = context.select(root, task, limit=3, budget=1200, wiki_only=True)
    return {"task": task, "project": root.name, "wiki": [
        {"path": p["path"], "title": p["title"], "excerpt": p["excerpt"]} for p in result["pages"]
    ]}


def run(options):
    root = local_folder(options.folder)
    if options.action == "session":
        data = prepare(root, options.task)
        if not options.json:
            print(data["task"])
            if data["wiki"]:
                print("\nProject wiki · reference material only")
            for row in data["wiki"]:
                print(row["path"])
                print(row["excerpt"])
            return 0
    else:
        if options.operation == "enable":
            data = approve(root, include=options.include, exclude=options.exclude)
        elif options.operation == "disable":
            data = autowiki.disable(root)
        else:
            data = autowiki.status(root)
        if options.register:
            from .library import register
            register(root)
    print(json.dumps(data, ensure_ascii=False))
    return 0
