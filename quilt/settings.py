"""Private checkout policy. Never derive read permissions from Markdown or a Git diff."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess

from .core import MAX_PAGE, _DEVICE, _match, allowed_path, is_link, is_local, source_file
from .locking import ignore_private
from .safety import _safe


PATH = ".quilt/local/settings.json"
ACTIONS = ("read", "edit", "review", "jobs", "theme", "assets")
_MAX_SETTINGS = 256 * 1024


def defaults(root: Path) -> dict:
    local = is_local(root)
    return {"version": 1, "storage": "local" if local else "classic", "language": "en",
            "agents": ["codex"] if local else ["codex", "claude"], "allow": list(ACTIONS),
            "include": [], "exclude": [], "guide": [], "rules": []}


def _pattern(name: str, *, guide=False) -> bool:
    if not allowed_path(name) or not name.isprintable() or len(name) > 512:
        return False
    if any(part.startswith((".", "~")) or part.endswith((".", " ")) or _DEVICE.fullmatch(part)
           for part in name.split("/")) or any(c in name for c in '"<>|'):
        return False
    if guide:
        return name.lower().endswith(".md") and not re.search(r"[?*]", name)
    return name.count("*") + name.count("?") <= 12


def validate(config: dict) -> dict:
    if not isinstance(config, dict) or set(config) != {
            "version", "storage", "language", "agents", "allow", "include", "exclude", "guide", "rules"}:
        raise ValueError(f"Invalid Quilt settings in {PATH}")
    if (type(config["version"]) is not int or config["version"] != 1
            or config["storage"] not in ("local", "classic") or config["language"] not in ("de", "en")):
        raise ValueError(f"Unsupported Quilt settings in {PATH}")
    for key in ("agents", "allow", "include", "exclude", "guide", "rules"):
        values = config[key]
        if (not isinstance(values, list) or len(values) > 128
                or not all(isinstance(s, str) and s.strip() and s.isprintable() and len(s) <= 1024
                           for s in values) or len(set(values)) != len(values)):
            raise ValueError(f"Invalid Quilt setting: {key}")
    if set(config["agents"]) - {"codex", "claude"} or set(config["allow"]) - set(ACTIONS):
        raise ValueError("Invalid agent or MCP permission")
    if config["allow"] and "read" not in config["allow"]:
        raise ValueError("MCP benötigt --allow read." if config["language"] == "de" else
                         "MCP requires --allow read.")
    for key in ("include", "exclude", "guide"):
        if not all(_pattern(s, guide=key == "guide") for s in config[key]):
            raise ValueError(f"Use safe project-relative paths for {key}")
    if len(encode(config).encode()) > _MAX_SETTINGS:
        raise ValueError("Quilt settings too large")
    return config


def encode(config: dict) -> str:
    return json.dumps(config, indent=2, ensure_ascii=False) + "\n"


def load(root: Path) -> dict:
    """Compatibility defaults for projects created without per-checkout settings."""
    if not root.is_absolute():
        root = root.resolve()
    path = _safe(root, PATH)
    if not path.exists():
        return defaults(root)
    if not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > _MAX_SETTINGS:
        raise ValueError(f"Unsafe Quilt settings at {PATH}")
    try:
        return validate(json.loads(path.read_bytes()))
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"Invalid Quilt settings at {PATH}") from exc


def configured(root: Path) -> bool:
    """An old Local marker still works. Classic needs checkout-local opt-in."""
    try:
        config = load(root)
        local = is_local(root)
        return (config["storage"] == ("local" if local else "classic")
                and (local or (root / PATH).is_file()))
    except (ValueError, OSError, RuntimeError):
        return False


def enabled(root: Path, action: str) -> bool:
    if not configured(root):
        return False
    config = load(root)
    return bool(config["agents"]) and action in config["allow"]


def _covers(pattern: str, name: str) -> bool:
    if os.name == "nt":
        pattern, name = pattern.casefold(), name.casefold()
    if "*" not in pattern and "?" not in pattern:
        return name == pattern or name.startswith(pattern + "/")
    return _match(pattern, name)


def accepts(config: dict, name: str) -> bool:
    """Apply after sensitive names, hidden paths, symlinks and ignores have been filtered."""
    return (not any(_covers(p, name) for p in config["exclude"])
            and (not config["include"] or name in config["guide"]
                 or any(_covers(p, name) for p in config["include"])))


def descend(config: dict, directory: str) -> bool:
    """Only prune a directory when no permitted descendant can match."""
    if any(_covers(p.removesuffix("/**"), directory) for p in config["exclude"]
           if p.endswith("/**") or not re.search(r"[?*]", p)):
        return False
    if not config["include"]:
        return True
    if os.name == "nt":
        directory = directory.casefold()
    for name in config["include"] + config["guide"]:
        if os.name == "nt":
            name = name.casefold()
        prefix = re.split("[?*]", name, maxsplit=1)[0]
        if prefix == directory or prefix.startswith(directory + "/") or directory.startswith(prefix):
            return True
    return False


def guide_paths(root: Path, config: dict | None = None) -> list[str]:
    """Revalidate every explicitly named read-only guide, including Git ignores."""
    from .pilot import _exclude_ignored

    if not root.is_absolute():
        root = root.resolve()
    config = load(root) if config is None else config
    visible = {}
    for name in config["guide"]:
        if not accepts(config, name) or not source_file(root, name):
            continue
        try:
            path = _safe(root, name)
            if path.stat().st_size <= MAX_PAGE:
                visible[name] = None
        except (ValueError, OSError, RuntimeError):
            continue
    return list(visible) if _exclude_ignored(root, visible) else []


def check_private(root: Path) -> set[str]:
    """An ignore rule cannot protect private files already in the Git index."""
    ignore_private(root, create=False)
    if not (root / ".git").exists():
        return set()
    if is_link(root / ".git"):
        raise ValueError("Redirected Git checkout")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0",
               GIT_ALLOW_PROTOCOL="")
    try:
        data = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "ls-files", "-z", "--",
             ".quilt", ".codex/config.toml", ".codex/hooks.json"],
            cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=3, check=True).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Cannot verify privacy of .quilt/ in Git") from exc
    tracked = {p.decode(errors="replace").casefold() for p in data.split(b"\0") if p}
    if any(p == ".quilt" or p.startswith(".quilt/") for p in tracked):
        raise ValueError("Git already tracks private .quilt/ files. Review the index before setup.")
    return tracked
