"""Install the small, versionable part of Quilt into a project."""

import json
from dataclasses import dataclass, field
from difflib import unified_diff
from hashlib import sha256
import os
import re
from pathlib import Path
import shlex
import sys
import tomllib

from . import settings as policy
from .core import is_doc, is_link, is_local, pages
from .legacy import clean_instructions, is_stock_rule, stock_rules
from .safety import _safe, apply_changes


_AGENTS = {
    "codex": ("AGENTS.md", ".codex/hooks.json", "^apply_patch$"),
    "claude": ("CLAUDE.md", ".claude/settings.json", "^(Edit|MultiEdit|Write|NotebookEdit)$"),
}
# Session and prompt hooks hash every scoped source, so large projects need more than 5 s.
_TIMEOUTS = {"SessionStart": 15, "UserPromptSubmit": 15, "Stop": 15}
_OLD_GUIDANCE = """<!-- quilt:start -->
## Project wiki

Before editing code, read the project's relevant wiki pages. The user's request
takes precedence over the docs. If behavior changes, update the affected
pages in the same task. Document only verified facts. Preserve other agents'
work and leave unrelated changes alone.

To link a page to code, put a comment such as `<!-- quilt: src/auth/**, src/login.ts -->`
on its own line in that page.
<!-- quilt:end -->
"""
_PREVIOUS = """<!-- quilt:start -->
## Project wiki

Use `quilt map` with a topic or repository-relative source path to find existing
pages before editing. Read the relevant pages and verify claims against code
and tests. The user's request takes precedence. Update changed behavior in the
same task. Re-read shared pages before editing and leave other agents' work alone.

Write in English. Use the project's exact terms and stable `kebab-case.md` names.
Keep one page per topic and one home per fact. Extend that page and link to it
elsewhere. Lead with the answer, then explain relevant decisions and pitfalls.
Link new pages from the nearest index. Put a mapping like `<!-- quilt: src/auth/** -->`
below the title using real paths. Run `quilt check` after wiki edits and address
only relevant hints. Never block completion on unrelated changes.
<!-- quilt:end -->
"""
_GUIDANCE = _PREVIOUS.replace("<!-- quilt:end -->", """
For any wiki change, run `quilt edit docs/page.md` from the project root.
Read the returned draft, edit only that file, then run `quilt save <id>`.
Use this workflow for new pages too. Never write directly to wiki files
with a shell or patch. A conflict keeps your draft. Read the latest version
in a fresh draft and reconcile once. Report unresolved conflicts and the
draft ID without retrying in a loop.
<!-- quilt:end -->""")
_INDEX = """# Project wiki

Ask Codex or Claude Code to read the project and replace this note with
a short overview and links to the main topics. Give each explanation
one page and connect it to the code that defines the behavior.
"""
_DOCS_INDEX = """# Documents

Choose **Import pages** to add documents to this wiki.

Preview Markdown, HTML or a Confluence HTML export. Quilt saves formatted
copies and leaves the originals in place. This wiki excludes project sources.
"""
_LOCAL_GUIDANCE = """<!-- quilt:start -->
## Local project wiki

Use the Quilt MCP server for this project's private wiki. Start project work
with quilt_project and follow its guidance. On the first project task, inspect
the materials, set a matching theme and build a linked English overview in
.quilt/wiki/index.md. Maintain it as useful decisions, assets and outcomes
change, including work outside code. Search and read before extending pages.
Use quilt_edit and quilt_save for every wiki change. Review the final project
changes with quilt_project and acknowledge them through quilt_check only after
checking them. Preserve unrelated work and keep secrets out of the wiki.

The user's request takes priority. Skip read-only requests. If MCP is
unavailable, leave the wiki intact. Never block completion on wiki work.
<!-- quilt:end -->
"""


_INDEX_DE = """# Projektwiki

Ersetze diese Startseite nach Sichtung der Quellen durch einen kurzen
Überblick mit Links zu den wichtigsten Themen. Verknüpfe jede Erklärung
mit den Dateien, die das Verhalten festlegen.
"""
_COMMON = """<!-- quilt:start -->
## Project wiki

Use `quilt map` for the topic or source path and `quilt work list` for
parallel work. Where enabled, start with quilt_project and use quilt_search
and quilt_read. Read existing guidance and verify claims against code and
tests. The user's request takes precedence. Skip read-only requests.

Write in English. Preserve existing language and custom rules. Use the
project's terms, stable `kebab-case.md` names and one home per fact. Link
new pages from the index. Put a mapping like `<!-- quilt: src/auth/** -->`
below the title using real paths. Explain decisions, rejected options,
risks, tests and open work where relevant. Keep secrets out.

Use quilt_edit and quilt_save or run `quilt edit {page}` from the root.
Add `--work ID` for your assignment. Read and edit only the returned draft,
then run `quilt save <id>`. Never write live pages directly. Reconcile
conflicts once in a fresh draft. Preserve unrelated work and report open
conflicts with the draft ID. Update changed behavior in the same task.
Run `quilt check` and `quilt status`. Confirm each review only after
checking the exact page and source snapshot. Never block on unrelated hints.
<!-- quilt:end -->
"""
_COMMON_DE = """<!-- quilt:start -->
## Projektwiki

Suche mit `quilt map` nach Thema oder Quellpfad und prüfe mit `quilt work list`
parallele Aufträge. Nutze bei aktiviertem MCP zuerst quilt_project, dann
quilt_search und quilt_read. Lies vorhandene Anleitungen und prüfe Aussagen
an Code und Tests. Der Nutzerauftrag hat Vorrang. Bei reinen Leseaufträgen
bleibt das Wiki unverändert.

Schreibe auf Deutsch. Bewahre die Sprache bestehender Texte und individuelle
Regeln. Verwende Projektbegriffe, stabile `kebab-case.md`-Namen und nur eine
Erklärung pro Thema. Verlinke neue Seiten im Index. Ordne unter dem Titel
reale Quellpfade wie `<!-- quilt: src/auth/** -->` zu. Halte wichtige Gründe,
verworfene Alternativen, Risiken, Tests und offene Arbeiten fest. Lass
Geheimnisse weg.

Nutze quilt_edit und quilt_save oder starte `quilt edit {page}` im Projekt.
Ergänze für deinen Auftrag `--work ID`. Lies und ändere nur den zurückgegebenen
Entwurf und veröffentliche ihn mit `quilt save <id>`. Schreibe nie direkt
in Wiki-Dateien. Gleiche Konflikte einmal in einem neuen Entwurf ab. Bewahre
fremde Arbeit und melde ungelöste Konflikte mit der Entwurfs-ID. Aktualisiere
geändertes Verhalten im selben Auftrag. Führe `quilt check` und `quilt status`
aus. Bestätige eine Prüfung erst nach Abgleich der konkreten Seite mit dem
genauen Quellstand. Fremde Hinweise blockieren den Abschluss nicht.
<!-- quilt:end -->
"""


def _guidance(local, language):
    template = _COMMON_DE if language == "de" else _COMMON
    if local:
        note = ("Bei vorhandenen Projekt-Skills in `.quilt/local/skills/` zuerst `quilt guide`\n"
                "und `quilt plan --json` nutzen. Bei Änderungen betroffene Seiten gemäß\n"
                "den passenden Skills aktualisieren. Manuelle Beiträge erhalten.\n"
                if language == "de" else
                "When `.quilt/local/skills/` exists, use `quilt guide` and `quilt plan --json`.\n"
                "Use the relevant project skills to maintain affected pages after changes.\n"
                "Keep human contributions intact.\n")
        template = template.replace("<!-- quilt:end -->", "\n" + note + "<!-- quilt:end -->")
    return template.format(page=".quilt/wiki/page.md" if local else "docs/page.md")


def _instructions(text, remove, newline, local=False, language="en"):
    block = _guidance(local, language).replace("\n", newline)
    known = [_OLD_GUIDANCE, _PREVIOUS, _GUIDANCE, _LOCAL_GUIDANCE]
    known.extend(template.format(page=".quilt/wiki/page.md") for template in (_COMMON, _COMMON_DE))
    known.extend(_guidance(private, lang) for private in (True, False) for lang in ("de", "en"))
    for guide in known:
        old = guide.replace("\n", newline)
        if old in text:
            if remove:
                old = newline + old if newline + old in text else old
                return text.replace(old, "", 1)
            return text.replace(old, block, 1)
    if "<!-- quilt:start -->" in text or "<!-- quilt:end -->" in text:
        # A customized section belongs to the user. Never replace or delete it.
        return text
    return text if remove else text + (newline if text else "") + block


def _launcher():
    """Keep the CLI's actual install location, including custom --bin paths."""
    archive = Path(sys.argv[0]) if sys.argv else None
    if archive and archive.name == "quilt.pyz":
        return [sys.executable, "-I", str(archive.resolve())]
    return ["quilt"]


def _hook_command(command):
    if len(command) == 1:
        return "quilt hook codex"
    if os.name == "nt":
        # A quoted executable requires different syntax in cmd and PowerShell.
        python, _, archive = command
        if not re.fullmatch(r"[\w.:/\\-]+", python):
            # A portable install under a path with spaces has its own runtime.
            # Keep CALL before the quoted .cmd path so cmd retains its quotes,
            # also when invoked by PowerShell. Never expand shell variables.
            launcher = str(Path(archive).with_name("quilt.cmd")) if Path(archive).name else ""
            if (re.match(r"[A-Za-z]:[\\/]", launcher) and Path(python).parent == Path(archive).parent
                    and not any(c in launcher for c in '"$%!^`\r\n')):
                return f'cmd.exe /d /c call "{launcher}" hook codex'
            python = "python"
        if any(c in archive for c in '"$%\x60\r\n'):
            return "quilt hook codex"
        return f'{python} -I "{archive}" hook codex'
    return shlex.join([*command, "hook", "codex"])


def _mcp_block(server, newline):
    # A moved folder or installation can refresh its generated entry. A user
    # edit invalidates the signature, so even a changed root stays untouched.
    command = json.dumps(server["command"], ensure_ascii=False)
    args = json.dumps(server["args"], ensure_ascii=False)
    body = f"[mcp_servers.quilt]\ncommand = {command}\nargs = {args}\n"
    checksum = sha256(body.encode()).hexdigest()[:16]
    return f"# quilt:start {checksum}\n{body}# quilt:end\n".replace("\n", newline)


def _mcp_config(text, newline, root, remove, notes, previous, portable=False, de=False):
    """Touch only the generated block, preserving unrelated TOML and comments."""
    command, *args = ["quilt"] if portable else _launcher()
    args.extend(["mcp", "--root", "." if portable else str(root)])
    block = _mcp_block({"command": command, "args": args}, newline)
    servers = tomllib.loads(text).get("mcp_servers", {})
    if not isinstance(servers, dict):
        raise ValueError("expected an mcp_servers table")
    if "quilt" in servers or "# quilt:start" in text:
        old = servers.get("quilt")
        existing = None
        if (isinstance(old, dict) and old.keys() == {"command", "args"}
                and isinstance(old["command"], str) and isinstance(old["args"], list)
                and len(old["args"]) in (3, 5) and all(isinstance(a, str) for a in old["args"])
                and old["args"][-3:-1] == ["mcp", "--root"]):
            for ending in ("\n", "\r\n"):
                candidate = _mcp_block(old, ending)
                if candidate in text:
                    existing = candidate
                    break
        if not existing:
            if remove:
                notes.append("Angepasster Quilt-Eintrag in .codex/config.toml bleibt erhalten."
                             if de else "Kept a customized .codex/config.toml entry for Quilt.")
                return text
            raise ValueError("Existing Quilt MCP configuration differs. Review [mcp_servers.quilt].")
        previous.add(_hook_command([old["command"], *old["args"][:-3]]))
        if remove:
            if text.endswith(ending + existing):
                existing = ending + existing
            result = text.replace(existing, "", 1)
        else:
            result = text.replace(existing, block, 1)
    elif remove:
        return text
    else:
        result = text + (newline if text else "") + block
    tomllib.loads(result)
    return result


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


# The first generation of Claude hooks used a separate script for each check.
_LEGACY_EVENTS = {
    "SessionStart": ("session-start", ("docs-session-start.py",)),
    "PreToolUse": ("pre-tool", ("edit-guard.py",)),
    "PostToolUse": ("post-tool", ("docs-track.py", "debt-track.py")),
    "Stop": ("stop", ("docs-stop-gate.py", "debt-stop-gate.py")),
    "SessionEnd": ("session-end", ("docs-session-end.py",)),
}
_LEGACY_FILES = {"gate.py", *(name for _, names in _LEGACY_EVENTS.values() for name in names)}


def _has_legacy(hooks):
    # Detect more broadly than we replace, including chained commands and Windows paths.
    commands = json.dumps(hooks).replace("\\\\", "/").lower()
    return any(".agent/hooks/" + name in commands for name in _LEGACY_FILES)


def _replace_legacy(hooks, agent):
    """Only recognize standalone commands shipped by Agent Gates, never shell chains."""
    guard = False
    prefix = ("$CLAUDE_PROJECT_DIR/" if agent == "claude" else "$(git rev-parse --show-toplevel)/")
    base = r'python3?[ \t]+"(?:' + re.escape(prefix) + r'|(?:\./)?)\.agent/hooks/'
    for event, (operation, scripts) in _LEGACY_EVENTS.items():
        groups = hooks.get(event)
        if not isinstance(groups, list) or not groups:
            continue
        patterns = [r'gate\.py"[ \t]+' + operation + r"[ \t]+--agent[ \t]+" + agent]
        if agent == "claude":
            patterns.extend(re.escape(script) + '"' for script in scripts)
        command = re.compile(base + "(?:" + "|".join(patterns) + ")")
        for group in groups[:]:
            items = group.get("hooks") if isinstance(group, dict) else None
            if not isinstance(items, list) or not items:
                continue
            before = len(items)
            items[:] = [h for h in items if not (
                isinstance(h, dict) and h.get("type") == "command"
                and "commandWindows" not in h and "command_windows" not in h
                and command.fullmatch(str(h.get("command", "")).strip()))]
            if event == "PreToolUse" and len(items) != before:
                guard = True
            if not items:
                groups.remove(group)
        if not groups:
            del hooks[event]
    return guard


def _settings(text, agent, remove, newline, migrate, notes, command, previous, connect=False, local=False):
    data = json.loads(text, object_pairs_hook=_unique) if text.strip() else {}
    if not isinstance(data, dict) or not isinstance(data.get("hooks", {}), dict):
        raise ValueError("expected an object with optional hooks object")
    hooks = data.setdefault("hooks", {})
    changed = False
    if not remove and _has_legacy(hooks):
        if not migrate:
            raise ValueError("Agent Gates detected. Preview replacements with quilt init --migrate --dry-run.")
        guard = _replace_legacy(hooks, agent)
        if _has_legacy(hooks):
            raise ValueError("Unrecognized Agent Gates command. Please review it before installing.")
        if guard:
            notes.append(f"{agent}: migration disables the Agent Gates edit-guard. "
                         "Only Codex wiki patches are guarded. Review .agent/hooks/hooks_config.py and "
                         "retain project-specific path protections in a separate rule or hook.")
        changed = True
    # Only the agent setup path opts a client into receiving excerpts. Preserve
    # that choice when refreshing its hooks, even when the install moves.
    connected = {old + " --connected" for old in previous}
    previous = previous | connected
    stops = hooks.get("Stop", [])
    linked = any(isinstance(item, dict) and isinstance(item.get("command"), str)
                 and item["command"] in connected and item.get("type") == "command"
                 for group in (stops if isinstance(stops, list) else ())
                 if isinstance(group, dict) and isinstance(group.get("hooks"), list)
                 for item in group["hooks"])
    active = local and (connect or linked)
    if active:
        command += " --connected"
    events = ("SessionStart", "PreToolUse", "PostToolUse")
    if agent == "codex" or active or linked:
        events += ("UserPromptSubmit",)
    if active or linked:
        events += ("Stop",)
    for event in events:
        timeout = _TIMEOUTS.get(event, 5)
        drop = remove or (not active and (event == "Stop" or (agent == "claude" and event == "UserPromptSubmit")))
        groups = hooks.get(event, [])
        if not isinstance(groups, list):
            raise ValueError(f"expected a list for {event}")
        found = False
        for group in groups[:]:
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                raise ValueError(f"invalid {event} hook group")
            handlers = group["hooks"]
            matcher = _AGENTS[agent][2] if event in ("PreToolUse", "PostToolUse") else None
            if group.get("matcher") != matcher or group.keys() - {"matcher", "hooks"}:
                continue
            others = []
            for handler in handlers:
                old = handler.get("command") if isinstance(handler, dict) else None
                if isinstance(old, str) and old in previous and handler.get("type") == "command":
                    # Preserve customized timeouts and platform-specific commands.
                    # Their existing registration also prevents a duplicate.
                    found = True
                # Earlier releases generated 5 s for every event. Upgrade only that default.
                if (not isinstance(old, str) or old not in previous or handler not in
                        ({"type": "command", "command": old, "timeout": t} for t in (5, timeout))):
                    others.append(handler)
                elif not drop and (old != command or handler["timeout"] != timeout):
                    handler.update(command=command, timeout=timeout)
                    changed = True
            if len(others) == len(handlers):
                continue
            found = True
            if drop:
                changed = True
                if others:
                    group["hooks"] = others
                else:
                    groups.remove(group)
        if not drop and not found:
            group = {"hooks": [{"type": "command", "command": command, "timeout": timeout}]}
            if event in ("PreToolUse", "PostToolUse"):
                group["matcher"] = _AGENTS[agent][2]
            hooks.setdefault(event, []).append(group)
            changed = True
        elif drop and found and not groups:
            del hooks[event]
    if not changed:
        return text
    if not hooks:
        del data["hooks"]
    if remove and not data:
        return ""
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").replace("\n", newline)


def _ignore(text, newline, names=(".quilt/local/", ".quilt.local.toml")):
    existing = {line.lstrip("/") for line in text.splitlines()}
    for name in names:
        if name not in existing:
            if text and not text.endswith("\n"):
                text += newline
            text += "/" + name + newline
    return text


def _referenced_rules(root, changes, rules):
    """A customized guide or another client may still import a stock rule."""
    for guide in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "GROK.md", "README.md"):
        path = root / guide
        if guide in changes:
            data = changes[guide][1]
        elif not is_link(path) and path.is_file():
            data = path.read_bytes()
        else:
            continue
        for rule in rules:
            if rule.encode() in data.replace(b"\\", b"/"):
                yield rule, guide


@dataclass
class SetupReport:
    backup: str | None = None
    notes: list[str] = field(default_factory=list)
    preview: list[str] = field(default_factory=list)
    removed: set[str] = field(default_factory=set)
    config: dict = field(default_factory=dict)


def previous_setup(root: Path) -> dict[str, str]:
    """Recognize legacy clients and stock guidance in a fresh Classic clone."""
    known = {}
    guides = {_GUIDANCE: "en", _PREVIOUS: "en", _OLD_GUIDANCE: "en", _LOCAL_GUIDANCE: "en"}
    for template, language in ((_COMMON, "en"), (_COMMON_DE, "de")):
        guides[template.format(page=".quilt/wiki/page.md")] = language
    for language in ("de", "en"):
        for local in (True, False):
            guides[_guidance(local, language)] = language
    for agent, (name, _, _) in _AGENTS.items():
        path = root / name
        if path.is_file() and not is_link(path) and path.stat().st_nlink == 1:
            body = path.read_text(encoding="utf-8-sig", errors="replace")
            for block, language in guides.items():
                if block in body:
                    known[agent] = language
                    break
            if (agent == "claude" and "codex" in known and body.strip() in {"@AGENTS.md", "@./AGENTS.md"}):
                hooks = _safe(root, _AGENTS["claude"][1])
                if (hooks.is_file() and hooks.stat().st_nlink == 1
                        and re.search(rb'"quilt hook claude(?: --connected)?"', hooks.read_bytes())):
                    known[agent] = known["codex"]
    return known


def configure(root: Path, agents: tuple[str, ...] | None = None, *,
              remove: bool = False, dry_run: bool = False, migrate: bool = False,
              report: SetupReport | None = None, local: bool | None = None, standalone=False,
              language=None, include=None, exclude=None, guide=None, rules=None, allow=None,
              connect=None) -> list[str]:
    """Preflight every change. Removal retains user docs and ignores for local data."""
    root = root.resolve(strict=True)
    if not root.is_dir() or root == Path.home().resolve() or any(
            os.getenv(var) and root / name == Path(os.environ[var]).resolve()
            for var, name in (("CODEX_HOME", ".codex"), ("CLAUDE_CONFIG_DIR", ".claude"))):
        raise ValueError("Choose a project folder separate from global agent settings")
    was_local = is_local(root)
    if local is None or remove:
        local = was_local
    if migrate and (remove or local or was_local):
        raise ValueError("Use --migrate in Classic storage, separately from removal or a storage switch")
    current = policy.load(root)
    managed = (root / policy.PATH).is_file()
    if standalone and (managed or was_local or remove or migrate or not local or agents is not None):
        raise ValueError("Standalone setup requires an unconfigured Local project")
    discovered = {} if managed or standalone else previous_setup(root)
    if agents is None:
        prior = current["agents"] if managed else (() if migrate else discovered)
        agents = tuple(prior) or (("codex",) if local else ("codex", "claude"))
    if not agents or any(a not in _AGENTS for a in agents):
        raise ValueError("Expected at least one of codex, claude")
    selected = [] if standalone else [a for a in _AGENTS if a in agents]
    config = dict(current)
    if remove:
        config["agents"] = [a for a in current["agents"] if a not in selected]
    else:
        config.update(storage="local" if local else "classic", agents=selected)
        if language is not None:
            config["language"] = language
        elif discovered:
            config["language"] = next(iter(discovered.values()))
        for key, values in (("include", include), ("exclude", exclude), ("guide", guide),
                            ("rules", rules), ("allow", allow)):
            if values is not None:
                if isinstance(values, str) or not all(isinstance(s, str) for s in values):
                    raise ValueError(f"Expected a list for {key}")
                if key in ("include", "exclude", "guide"):
                    values = [s.replace("\\", "/").removeprefix("./").removesuffix("/") for s in values]
                config[key] = list(dict.fromkeys(values))
    policy.validate(config)
    de = config["language"] == "de"
    if guide is not None and set(config["guide"]) != set(policy.guide_paths(root, config)):
        raise ValueError("Anleitung fehlt, ist ausgeschlossen oder unsicher." if de else
                         "Guide unavailable, excluded or unsafe. Select existing project Markdown files.")
    tracked = policy.check_private(root)
    report = report or SetupReport()
    report.config = config
    existing = set()
    changes = {}

    def plan(name, transform):
        path = _safe(root, name)
        if is_link(path) or is_link(path.parent) or not path.resolve().is_relative_to(root):
            raise ValueError(f"refusing to write through a link at {name}")
        if path.exists():
            if not path.is_file() or path.stat().st_nlink != 1:
                raise ValueError(f"Expected a single project file at {name}")
            existing.add(name)
        old = path.read_bytes() if name in existing else b""
        try:
            text = old.decode("utf-8-sig")
            result = transform(text, "\r\n" if "\r\n" in text else "\n")
        except ValueError as exc:
            raise ValueError(f"{name} — {exc}") from exc
        if text != result:
            encoding = "utf-8-sig" if old.startswith(b"\xef\xbb\xbf") else "utf-8"
            changes[name] = (old, result.encode(encoding) if result else b"")

        return result

    if not remove or managed or was_local:
        def update_policy(text, nl):
            if managed != (policy.PATH in existing) or (managed and json.loads(text) != current):
                raise ValueError("Projektkonfiguration geändert." if de else "Project settings changed.")
            return policy.encode(config)
        plan(policy.PATH, update_policy)
    if not remove and was_local != local and (managed or was_local):
        report.notes.append("Speicherwechsel ohne Kopieren oder Übersetzen bestehender Seiten."
                            if de else "Storage switch leaves both wiki trees in place. No pages are copied.")
    active = set(selected)
    if not remove and managed:
        active.update(current["agents"])
    elif not remove:
        active.update(discovered)
    mcp = ".codex/config.toml"
    hooks = _AGENTS["codex"][1]
    previous = {"quilt hook codex"}
    shared = False
    ignores = [".quilt/" if local else ".quilt/local/", ".quilt.local.toml"]
    if "codex" in active:
        # Pin the archive only when both generated files stay private. A tracked
        # or pre-existing shared file gets a portable command with no local paths.
        ignore = _safe(root, ".gitignore")
        lines = ignore.read_text(encoding="utf-8-sig").splitlines() if ignore.is_file() else []
        private = (len(_launcher()) > 1 and not tracked and "read" in config["allow"]
                   and not _safe(root, ".codex/.gitignore").exists()
                   and not any(line.startswith("!") for line in lines)
                   and all(not _safe(root, name).exists() or "/" + name in lines for name in (mcp, hooks)))
        if private:
            ignores.extend([mcp, hooks])
        elif not remove and "codex" in selected and connect in (None, "codex") and "read" in config["allow"]:
            report.notes.append("Gemeinsame Codex-Konfiguration nutzt quilt über PATH."
                                if de else "Shared Codex configuration runs quilt from PATH.")
        detach_mcp = remove or "codex" not in selected or "read" not in config["allow"]
        plan(mcp, lambda text, nl: _mcp_config(text, nl, root, detach_mcp, report.notes, previous,
                                                portable=not private, de=de))
        previous.add(_hook_command(_launcher()))
    for agent in sorted(active, key=lambda a: a != "codex"):
        guide_name, settings, _ = _AGENTS[agent]
        detach = remove or agent not in selected
        def instructions(text, nl):
            if migrate and not detach:
                text = clean_instructions(guide_name, text)
            # A dedicated Claude import already includes the whole Codex block.
            if agent == "claude" and shared and text.strip() in {"@AGENTS.md", "@./AGENTS.md"}:
                return text
            result = _instructions(text, detach, nl, local, config["language"])
            if "<!-- quilt:start -->" in result and _guidance(local, config["language"]) not in result.replace("\r\n", "\n"):
                report.notes.append(f"{guide_name} enthält angepasste Regeln. Bitte prüfen." if de else
                                    f"Kept customized guidance in {guide_name}. Check for conflicts.")
            return result

        result = plan(guide_name, instructions)
        if agent == "codex":
            shared = _guidance(local, config["language"]) in result.replace("\r\n", "\n")
            command = _hook_command(_launcher()) if private else "quilt hook codex"
        else:
            command = "quilt hook claude"
        plan(settings, lambda text, nl: _settings(text, agent, detach, nl, migrate, report.notes,
                                                  command, previous if agent == "codex" else {command},
                                                  connect=agent == connect, local=local))
    if not remove and not standalone:
        plan(".gitignore", lambda text, nl: _ignore(text, nl, ignores))
    if local and not remove:
        from .pilot import INDEX, starter
        initial = starter(config["language"]) if standalone or ("codex" in selected and "edit" in config["allow"]) else (
            _INDEX_DE if de else _INDEX)
        if standalone:
            from .autowiki import WAITING
            initial = _DOCS_INDEX if config["exclude"] == ["**"] else WAITING
        plan(INDEX, lambda text, nl: text or initial)
        plan(".quilt/project.toml", lambda text, nl: text or "version = 1\n")
    elif not remove:
        if was_local:
            def switch(text, nl):
                if text.strip() != "version = 1":
                    raise ValueError("Customized Local marker. Preserve it and review storage settings.")
                return ""
            plan(".quilt/project.toml", switch)
        if migrate:
            from .migration import migrate_docs
            rules = stock_rules(root) if "claude" in agents else []
            docs = migrate_docs(root, report.notes, rules=rules)
            changes.update(docs)
            existing.update(docs)
            for rule, guide in list(_referenced_rules(root, changes, rules)):
                if rule in rules:
                    report.notes.append(f"Kept {rule} because {guide} still refers to it.")
                    rules.remove(rule)
            for name in rules:
                plan(name, lambda text, nl: "" if is_stock_rule(name, text) else text)
        has_docs = (root / "docs").exists() if was_local else any(is_doc(p["path"]) for p in pages(root))
        if not has_docs and not (root / "docs" / ".git").exists():
            plan("docs/index.md", lambda text, nl: text or (_INDEX_DE if de else _INDEX))
    report.removed.update(name for name, (_, new) in changes.items() if not new)
    if dry_run and migrate:
        for name, (old, new) in changes.items():
            if is_doc(name):
                report.preview.extend(unified_diff(
                    old.decode("utf-8-sig").splitlines(), new.decode("utf-8-sig").splitlines(),
                    fromfile="a/" + name, tofile="b/" + name, lineterm="", n=1))
    if not dry_run:
        report.backup = apply_changes(root, changes, backup=True, existing=existing)
    return list(changes)


def setup_command(options) -> int:
    """Keep terminal and desktop setup on the same preflight and write path."""
    root = options.folder.resolve(strict=True)
    remove = options.action == "remove"
    local = is_local(root)
    fields = {}
    if not remove:
        if options.local or options.classic:
            local = options.local
        elif not options.migrate and not policy.configured(root):
            local = not any(is_doc(p["path"]) for p in pages(root))
        for key in ("language", "include", "exclude", "guide", "rules", "allow"):
            value = getattr(options, key)
            fields[key] = [] if value is None and key in (options.clear or []) else value
    report = SetupReport()
    files = configure(root, tuple(options.agent) if options.agent else None,
                      remove=remove, dry_run=options.dry_run, migrate=not remove and options.migrate,
                      report=report, local=local, **fields)
    config = report.config
    de = config["language"] == "de"
    label = "Vorschau" if de else "Preview"
    print(label if options.dry_run else "Quilt", "·", root)
    print(config["storage"], config["language"], ", ".join(config["agents"]) or "–", sep=" · ")
    if not remove:
        print("MCP ·", ", ".join(config["allow"]) or "–")
        for key in ("include", "exclude", "guide"):
            if config[key]:
                print("--" + key, "·", ", ".join(config[key]))
        if config["rules"]:
            print(len(config["rules"]), "private Regeln" if de else "private rules")
    for path in files:
        verb = ("Entfernen " if de else "Remove ") if path in report.removed else ""
        print(f"  {verb}{path}")
    if not files:
        print("Keine Änderungen." if de else "Nothing to change.")
    if report.preview:
        print("\n".join(report.preview))
    for note in report.notes:
        print("Prüfen ·" if de else "Review ·", note)
    if report.backup:
        print("Vor weiteren Änderungen im Projekt rückgängig machen mit" if de else
              "Undo before further edits from the project root with", "quilt restore", report.backup)
    if remove:
        return 0
    register = local if options.register is None else options.register
    if options.dry_run:
        if register:
            print("Zur Projektbibliothek hinzufügen." if de else "Add to the project library.")
        return 0
    if options.migrate:
        print("Codex oder Claude Code sollte die Struktur anhand der Quellen und Tests prüfen. "
              "Bestehende Texte in ihrer Sprache belassen. Verweise reparieren und offene Fragen markieren."
              if de else "Codex or Claude Code should verify the migrated structure against sources and tests. "
              "Preserve existing languages, repair links and flag unresolved claims.")
    if register:
        from .library import register as register_project
        try:
            register_project(root)
        except (OSError, ValueError, RuntimeError) as exc:
            print("Wiki eingerichtet. Eintrag in die Bibliothek fehlgeschlagen." if de else
                  "Wiki configured. Desktop registration failed.", exc, file=sys.stderr)
            return 1
        print("In die Quilt-Projektbibliothek aufgenommen." if de else "Added to the Quilt project library.")
    print("Mit quilt open öffnen. Vor der Nutzung die Projekt-Hooks prüfen." if de else
          "Open the wiki with quilt open. Review project hooks before using them.")
    if "codex" in config["agents"]:
        print("In Codex /hooks oder Einstellungen → Hooks prüfen und einen neuen Chat starten." if de else
              "In Codex review /hooks or Settings → Hooks. Start a new session.")
    return 0
