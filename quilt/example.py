"""An editable, per-library copy of the bundled Quilt handbook."""
from __future__ import annotations

from importlib.resources import files
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from . import library
from .bootstrap import documents
from .core import is_link
from .session import local_folder


def location() -> Path:
    return library._directory() / "Examples" / "Quilt"


def _seed(root: Path) -> None:
    documents(root)
    source = files("quilt") / "handbook"
    target = root / ".quilt"
    index = (source / "index.md").read_text(encoding="utf-8")
    # Only the articles linked from the shipped overview belong to this edition.
    names = set(re.findall(r"\(([a-z0-9-]+\.md)\)", index))
    if not names:
        raise ValueError("The bundled Quilt wiki has no articles.")
    for name in sorted(names | {"index.md"}):
        (target / "wiki" / name).write_bytes((source / name).read_bytes())
    (target / "theme.json").write_bytes((source / "theme.json").read_bytes())
    (target / "assets").mkdir(exist_ok=True)
    for image in (source / "assets").iterdir():
        if re.fullmatch(r"[a-f0-9]{24}\.png", image.name):
            (target / "assets" / image.name).write_bytes(image.read_bytes())
    (target / "local" / "example").write_bytes(b"quilt-handbook-v1\n")


def open_example() -> Path:
    """Publish a complete first copy in one rename. Never reseed over an edit."""
    root = location()
    parent = root.parent
    parent.mkdir(parents=True, exist_ok=True)
    local_folder(parent)
    if not root.exists() and not is_link(root):
        with TemporaryDirectory(dir=parent) as tmp:
            candidate = Path(tmp) / root.name
            candidate.mkdir()
            _seed(candidate)
            try:
                candidate.rename(root)
            except OSError:
                if not root.is_dir():
                    raise
                # A concurrent first open may have published the other copy.
    marker = root / ".quilt/local/example"
    if (not library._available(root) or is_link(marker.parent) or is_link(marker)
            or not marker.is_file() or marker.read_bytes() != b"quilt-handbook-v1\n"):
        raise ValueError("The example folder already exists or is incomplete. Your files are unchanged.")
    documents(root, dry_run=True)
    return root
