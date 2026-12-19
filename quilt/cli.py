"""Command-line entry point for local project wikis and agent hooks."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from . import __version__
from .core import is_local


def project_root(here: Path) -> Path:
    here = here.resolve()
    home = Path.home().resolve()
    for folder in (here, *here.parents):
        # Global agent settings and a dotfiles checkout do not own projects
        # below the user's profile. Never climb out of it during discovery.
        if folder == home:
            break
        if (is_local(folder) or (folder / ".quilt/local/settings.json").is_file()
                or (folder / ".git").exists() or (folder / ".quilt.local.toml").is_file()):
            return folder
        if any((folder / f).is_file() for f in (".codex/hooks.json", ".claude/settings.json")):
            return folder
    return here


def _outside_root(here: Path, action: str):
    """A nested .quilt/ would silently take this folder out of the enclosing project's scope."""
    from . import settings
    here = here.resolve()
    root = project_root(here)
    if root != here and (is_local(root) or settings.configured(root)):
        de = settings.load(root)["language"] == "de"
        hint = f"quilt {'init' if action == 'setup' else action} " + ("ORDNER" if de else "FOLDER")
        raise ValueError(f"Dieser Ordner gehört zum Quilt-Projekt {root}. quilt {action} dort ausführen. "
                         f"Für ein eigenes, verschachteltes Projekt den Ordner ausdrücklich angeben: {hint}"
                         if de else f"This folder belongs to the Quilt project at {root}. Run quilt {action} "
                         f"from the project root. For a separate nested project, pass the folder explicitly: {hint}")


def _hook(agent, connected=False):
    payload = None
    try:
        from .hooks import run_hook

        payload = json.load(sys.stdin.buffer)
        cwd = Path(payload.get("cwd") or Path.cwd())
        root = (Path(os.environ["CLAUDE_PROJECT_DIR"]).resolve()
                if agent == "claude" and os.environ.get("CLAUDE_PROJECT_DIR")
                else project_root(cwd))
        result = run_hook(root, agent, payload, connected=connected)
        if result is not None:
            print(json.dumps(result, ensure_ascii=True))
    except Exception:
        if (agent == "codex" and isinstance(payload, dict) and payload.get("hook_event_name") == "PreToolUse"
                and payload.get("tool_name") == "apply_patch"):
            from .hooks import denial
            print(json.dumps(denial("Quilt could not check this patch. Keep the draft and inspect the project path.")))
        return 0
    return 0


def _inspect(root, options):
    from . import dependencies, evidence, pilot, settings
    from .changes import changes
    from .core import pages, review
    from .quality import find_pages, quality_issues
    from .web import workspace

    roots = workspace([root])
    combined = len(roots) != 1 or root not in roots.values()
    results, seen = {}, {}
    for alias, repo in roots.items():
        if not repo.is_dir():
            results[alias] = None
            print(f"{alias} · folder unavailable", file=sys.stderr)
            continue
        index = pages(repo)
        if options.action == "map":
            results[alias] = find_pages(repo, index, options.query)
        else:
            git = (repo / ".git").exists() or options.base is not None
            local = is_local(repo) and options.base is None
            state = pilot.snapshot(repo)
            if local:
                edits = pilot.changed(repo, state)
            else:
                edits = changes(repo, options.base) if git else []
            links = dependencies.report(repo, state)
            proof = evidence.report(repo, state, links=links)
            verified = {p["path"] for p in proof["pages"] if p["state"] == "verified"}
            wiki = [p for p in index if not p.get("guide")]
            # Hooks remind about content changes since the last acknowledgement, even in Classic.
            pending = edits if local else pilot.changed(repo, state)
            results[alias] = {
                "pages": len(wiki), "mapped": sum(bool(p["covers"]) for p in wiki),
                "evidence": proof,
                "dependencies": links,
                "files": len(edits) if git or local else None,
                "review": [r for r in review(wiki, edits) if r["doc"] not in verified],
                "issues": quality_issues(repo, index, alias=alias if combined else "", seen=seen),
                "changeCount": len(pending), "reviewToken": pilot.review_token(state),
                "reviewed": repo == root and options.reviewed is not None,
            }
    if options.json:
        print(json.dumps(results if combined else next(iter(results.values())), indent=2))
        return
    for alias, result in results.items():
        if result is None:
            continue
        if combined:
            print(f"[{alias}]")
        de = settings.load(roots[alias])["language"] == "de"
        if options.action == "map":
            for page in result:
                print(f"{page['path']} · {page['title']}")
                if page["covers"]:
                    print("  " + ", ".join(page["covers"]))
                if options.query and page.get("sections"):
                    print("  " + " · ".join(page["sections"]))
            if not result:
                print("Keine passenden Seiten." if de else "No matching pages.")
            continue
        comparison = f"{result['files']} changed files" if result["files"] is not None else "No Git comparison"
        if de:
            print(f"{result['pages']} Seiten · {result['mapped']} mit Zuordnung")
        else:
            print(f"{comparison} · {result['pages']} pages · {result['mapped']} with mappings")
        label = "Prüfen" if de else "Review"
        for item in result["review"]:
            print(f"{label} {item['doc']} · {', '.join(item['paths'])}")
        for issue in result["issues"]:
            print(label + " · " + issue)
        for edge in result["dependencies"]:
            if edge["state"] != "current" or edge["cycle"]:
                print(label + " · " + " · ".join([edge["alias"], edge["state"], *edge["pages"]]))
        if result["reviewed"]:
            print("Dateiänderungen als geprüft bestätigt." if de else "Acknowledged the reviewed file changes.")
        # Only the checked project accepts the token, and only with review permission.
        ack = (result["changeCount"] and roots[alias] == root and settings.enabled(root, "read")
               and settings.enabled(root, "review"))
        if ack:
            print(f"{result['changeCount']} ungeprüfte Dateiänderung(en). Nach der Prüfung bestätigen mit "
                  if de else f"{result['changeCount']} unreviewed file change(s). After reviewing, acknowledge with ",
                  "quilt check --reviewed ", result["reviewToken"], sep="")
        if result["evidence"]["partial"]:
            print("Unvollständige Erfassung" if de else "Incomplete scan")
        for page in result["evidence"]["pages"]:
            if page["state"] != "verified":
                print(" · ".join([label, page["path"], *[evidence.reason(key, "de" if de else "en")
                                for key in [page["state"], *page["reasons"]]]]))
        if not result["review"] and not result["issues"] and not result["evidence"]["pages"] and not ack:
            print("Keine weiteren Hinweise. Inhalt ungeprüft." if de else "No outstanding hints. Content was not verified.")


def _acknowledge(root, token):
    """Mirror quilt_check reviewed for clients without MCP."""
    from . import pilot, settings
    if not (settings.enabled(root, "read") and settings.enabled(root, "review")):
        raise ValueError("Review unavailable")
    try:
        pilot.mark_reviewed(root, token)
    except ValueError as exc:
        raise ValueError(str(exc).replace("Check quilt_project", "Run quilt check --json")
                         .replace("quilt_project", "quilt check --json")) from None


def main(args=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    cli = argparse.ArgumentParser(prog="quilt", description="A local wiki for your projects and coding agents.")
    cli.add_argument("--version", action="version", version=f"Quilt {__version__}")
    commands = cli.add_subparsers(dest="action", required=True)
    from . import commands as extra
    extra.register(commands)
    from . import bootstrap, skills
    bootstrap.register(commands)
    skills.register(commands)
    for name in ("init", "remove"):
        p = commands.add_parser(name, help="Set up project guidance and hooks" if name == "init"
                                else "Remove Quilt integration, keeping all wiki pages")
        p.add_argument("folder", nargs="?", type=Path, help="Project folder (default: current folder)")
        p.add_argument("--agent", action="append", choices=("codex", "claude"),
                       help="Select one client or repeat for both. Preserves prior selection by default.")
        p.add_argument("--dry-run", action="store_true", help="List affected files without writing")
        if name == "init":
            from .settings import ACTIONS
            storage = p.add_mutually_exclusive_group()
            storage.add_argument("--local", action="store_true", help="Private Markdown under .quilt/wiki/")
            storage.add_argument("--classic", action="store_true", help="Use repository Markdown in docs/")
            p.add_argument("--language", choices=("de", "en"), help="Project guidance and new wiki text")
            p.add_argument("--include", action="append", metavar="PATH", help="Source path or glob (repeatable)")
            p.add_argument("--exclude", action="append", metavar="PATH", help="Omit source path or glob (repeatable)")
            p.add_argument("--guide", action="append", metavar="FILE", help="Read-only Markdown guide (repeatable)")
            p.add_argument("--rule", dest="rules", action="append", help="Private documentation rule (repeatable)")
            p.add_argument("--allow", action="append", choices=ACTIONS, help="Permitted MCP operations (repeatable)")
            p.add_argument("--clear", action="append", choices=("include", "exclude", "guide", "rules", "allow"),
                           help="Clear a saved list before applying new values")
            p.add_argument("--register", action=argparse.BooleanOptionalAction,
                           help="Register in the desktop library (default for Local)")
            p.add_argument("--migrate", action="store_true", help="Convert Agent Gates pages, guidance and hooks")
    p = commands.add_parser("mcp", help="Start a local project MCP server over stdio")
    p.add_argument("--root", type=Path, help="Explicit initialized project root")
    commands.add_parser("start", help="Open the installed Quilt app or the standalone folder picker")
    commands.add_parser("app", help="Open the project library in a browser app window (Windows, macOS, Linux)")
    p = commands.add_parser("desktop", help="Internal: serve the desktop window while stdin is open")
    p.add_argument("--pick", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--quick", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--documents", action="store_true", help=argparse.SUPPRESS)
    p = commands.add_parser("watch", help="Manage automatic notes in a Local project")
    p.add_argument("operation", choices=("enable", "disable", "status"))
    p.add_argument("--folder", type=Path, default=Path.cwd())
    p.add_argument("--register", action="store_true", help="Add this folder to the desktop library")
    p.add_argument("--include", action="append", help="Initial source scope (repeatable)")
    p.add_argument("--exclude", action="append", help="Initial source exclusions (repeatable)")
    p = commands.add_parser("session", help="Prepare a new local agent task using only this folder's wiki")
    p.add_argument("task")
    p.add_argument("--folder", type=Path, default=Path.cwd())
    p.add_argument("--json", action="store_true")
    p = commands.add_parser("restore", help="Undo a save or migration if its files have not changed since")
    p.add_argument("backup_id")
    p.add_argument("folder", nargs="?", type=Path, default=Path.cwd())
    p = commands.add_parser("edit", help="Start a private draft from the current wiki page")
    p.add_argument("page", help="Repository-relative Markdown page, e.g. docs/intro.md")
    p.add_argument("--work", help="Assign this draft to an active work ID")
    p.add_argument("--resolve", help="Reconcile a conflicting draft against the latest page")
    p = commands.add_parser("save", help="Publish a draft after checking concurrent edits")
    p.add_argument("draft", help="ID returned by quilt edit")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--delete", action="store_true", help="Delete only an unchanged original")
    mode.add_argument("--move-to", help="Move to an unused wiki path if the original is unchanged")
    p = commands.add_parser("map", help="Find wiki pages by topic or source path")
    p.add_argument("query", nargs="?", default="")
    p.add_argument("--folder", type=Path)
    p.add_argument("--json", action="store_true")
    p = commands.add_parser("open", help="Open the local wiki in a browser")
    p.add_argument("folders", nargs="*", type=Path, help="Explicit project folders (default: current project)")
    p.add_argument("--example", action="store_true", help="Explore a separate, editable copy of Quilt's own wiki")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--port", type=int, default=0, help="Local port (default: automatically selected)")
    p = commands.add_parser("check", help="Check wiki structure and show pages affected by code edits")
    p.add_argument("folder", nargs="?", type=Path)
    p.add_argument("--base", help="Compare against the merge base of HEAD and this branch")
    p.add_argument("--reviewed", metavar="TOKEN",
                   help="After reviewing file changes, acknowledge them with the reviewToken from check --json")
    p.add_argument("--json", action="store_true")
    p = commands.add_parser("hook", help="Internal: receive an agent event via stdin")
    p.add_argument("agent", choices=("codex", "claude"))
    p.add_argument("--connected", action="store_true", help=argparse.SUPPRESS)
    options = cli.parse_args(args)
    if options.action == "hook":
        return _hook(options.agent, options.connected)
    try:
        if options.action == "setup":
            if options.agent or options.docs_only:
                _outside_root(Path.cwd(), "setup")
            return bootstrap.run(options, Path.cwd().resolve())
        if options.action in ("guide", "skills", "plan", "publish", "import"):
            return skills.run(options, project_root(Path.cwd()))
        if options.action in extra.ACTIONS:
            folder = getattr(options, "folder", None)
            return extra.run(folder.resolve(strict=True) if folder else project_root(Path.cwd()), options)
        if options.action == "mcp":
            from .mcp import run_server
            return run_server(options.root or project_root(Path.cwd()))
        if options.action == "start":
            from .desktop import start
            return start()
        if options.action == "app":
            from .desktop import app
            return app()
        if options.action == "desktop":
            from .desktop import run
            return run(options.pick, quick=options.quick, documents=options.documents)
        if options.action in ("watch", "session"):
            from .session import run
            return run(options)
        if options.action in ("edit", "save"):
            from .editor import edit, save
            root = project_root(Path.cwd())
            if options.action == "edit":
                key = edit(root, options.page, work=options.work, resolve=options.resolve)
                from .settings import load
                de = load(root)["language"] == "de"
                print("Nur diesen Entwurf lesen und bearbeiten" if de else "Read and edit only",
                      f".quilt/local/drafts/{key}/page.md")
                print("Hier veröffentlichen mit" if de else "Publish from this checkout with", "quilt save", key)
            else:
                print(save(root, options.draft, delete=options.delete, move=options.move_to))
            return 0
        if options.action in ("init", "remove"):
            if options.folder is None:
                _outside_root(Path.cwd(), options.action)
                options.folder = Path.cwd()
            from .setup import setup_command
            return setup_command(options)
        if options.action == "restore":
            from .safety import restore_backup
            restored = restore_backup(options.folder, options.backup_id)
            print(f"Restored {len(restored)} files to their previous state.")
            return 0
        if options.action == "open":
            from .web import serve
            if not 0 <= options.port <= 65535:
                raise ValueError("Invalid port")
            if options.example:
                if options.folders:
                    raise ValueError("Use --example without a project folder.")
                from .example import open_example
                options.folders = [open_example()]
            serve(options.folders or [project_root(Path.cwd())], options.port, not options.no_browser)
            return 0
        root = options.folder.resolve() if options.folder else project_root(Path.cwd())
        if getattr(options, "reviewed", None) is not None:
            _acknowledge(root, options.reviewed)
        _inspect(root, options)
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Quilt: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
