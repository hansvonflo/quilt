"""Conservative recognition of untouched Agent Gates guidance for opt-in migration."""

from hashlib import sha256
from pathlib import Path
import re

from .core import is_link


# Agent Gates 327dcb7. Fingerprint whole instruction blocks (without the last
# line ending) and complete rule files. Never infer ownership from a name alone.
_BLOCKS = {
    "AGENTS.md": (14, "8381c10bb6f9ad2580bb81b354d5297b3af5458bf02a80ebceb1bfce27312d9a"),
    "CLAUDE.md": (13, "d04638043a12fb0779ef19bff274cb511022c81966440a948fc799732b172f3c"),
}
_BLANK_TEMPLATE = "6dae4a364d21caedfdce8da72a44265c5e8b611bc5025cf87bd8a8f006736acf"
_RULES = {
    "docs.md": "c35646df575f167610f68f16c6e6940e569f44b9fd3811188e6af6daa6d98319",
    "memory.md": "3c397211fb44c61c71a8d9201ba30dea90bf429bd9e2275cf0d2d8a80053ba66",
    "style.md": "aebdc9c089eca48f29800aef3b8a1320598b7bf61e4f6fb62ef389c58ab32071",
}


def _digest(text):
    return sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _active_lines(lines):
    """Leave examples inside Markdown fences and HTML comments alone."""
    fence = None
    comment = False
    for i, line in enumerate(lines):
        if fence:
            if re.fullmatch(re.escape(fence) + re.escape(fence[0]) + "*", line.strip()):
                fence = None
        elif comment:
            comment = "-->" not in line
        elif match := re.match(r"^ {0,3}(\x60{3,}|~{3,})", line):
            fence = match[1]
        elif "<!--" in line:
            comment = line.rfind("<!--") > line.rfind("-->")
        elif line.strip():
            yield i


def clean_instructions(rel: str, text: str) -> str:
    """Remove only complete stock sections, preserving unrelated lines verbatim."""
    if rel not in _BLOCKS:
        return text
    length, expected = _BLOCKS[rel]
    raw = text.removeprefix("\ufeff")
    lines = raw.splitlines(keepends=True)
    plain = [s.rstrip("\r\n") for s in lines]
    for i in _active_lines(plain):
        if _digest("\n".join(plain[i:i + length])) != expected:
            continue
        lines[i:i + length] = [""] * length
        if rel == "AGENTS.md" and plain[i-2:i] == ["# Agent instructions", ""]:
            lines[i-2:i] = ["", ""]
        if rel == "CLAUDE.md" and plain[i-2:i] == ["@docs/index.md", ""]:
            lines[i-2] = lines[i-2].replace("@docs/index.md", "[Project wiki](docs/index.md)")
            lines[i-1] = ""
            if i >= 12 and _digest("\n".join(plain[i-12:i-2])) == _BLANK_TEMPLATE:
                lines[i-12:i-2] = [""] * 10
    return text[:len(text) - len(raw)] + "".join(lines)


def is_stock_rule(rel: str, text: str) -> bool:
    return _digest(text) == _RULES.get(Path(rel).name)


def stock_rules(root: Path) -> list[str]:
    """List only exact, local copies. Customized or unreadable files stay put."""
    folder = root / ".claude" / "rules"
    if is_link(folder.parent) or is_link(folder):
        return []
    found = []
    for name, expected in _RULES.items():
        path = folder / name
        try:
            if is_link(path) or not path.is_file() or path.stat().st_size > 8192:
                continue
            if _digest(path.read_bytes().decode("utf-8-sig")) == expected:
                found.append(path.relative_to(root).as_posix())
        except (OSError, UnicodeError):
            continue
    return found
