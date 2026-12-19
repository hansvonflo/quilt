"""CLI commands shared by both storage modes."""
import json
from pathlib import Path

from . import dependencies, jobs, knowledge, settings

ACTIONS = ("read", "context", "status", "review", "template", "work", "link", "unlink", "dependencies")


def register(commands):
    jobs.add_parser(commands)
    for action, help_text in (
        ("read", "Read a published article or an explicitly approved Markdown guide"),
        ("context", "Select relevant passages for a task or source path"),
        ("status", "Local dashboard snapshot without wiki or handoff text"),
        ("review", "Inspect or confirm an exact page and source snapshot"),
        ("template", "Print a Markdown starter to use in a draft"),
        ("link", "Authorize read-only dependency detection in one other Quilt project"),
        ("unlink", "Remove a local project grant"),
        ("dependencies", "Inspect contract changes or acknowledge a reviewed snapshot"),
    ):
        p = commands.add_parser(action, help=help_text)
        p.add_argument("--folder", type=Path)
        p.add_argument("--json", action="store_true")
        if action == "read":
            p.add_argument("path")
        elif action == "context":
            p.add_argument("query")
            p.add_argument("--limit", type=int, default=4)
            p.add_argument("--budget", type=int, default=1800, help="Maximum excerpt characters")
        elif action == "status":
            p.add_argument("--schema", action="store_true", help="Print the local JSON Schema for status version 1")
        elif action == "template":
            p.add_argument("kind", choices=knowledge.TYPES)
            p.add_argument("--language", choices=["en", "de"])
        elif action == "review":
            p.add_argument("page")
            p.add_argument("--token")
            p.add_argument("--outcome", choices=("verified", "contradicted"))
            p.add_argument("--note")
        elif action in ("link", "unlink"):
            p.add_argument("alias")
            if action == "link":
                p.add_argument("provider", type=Path)
                p.add_argument("--contract", action="append", default=[], help="Provider path or glob, repeatable")
                p.add_argument("--consumer", action="append", default=[], help="Exact consuming file for manual or confirmed links")
                p.add_argument("--kind", choices=("auto", "manual", "confirmed"), default="auto")
                p.add_argument("--replace", action="store_true")
                p.add_argument("--dry-run", action="store_true")
        elif action == "dependencies":
            p.add_argument("--ack", nargs=2, metavar=("ALIAS", "TOKEN"))


def run(root, options):
    from . import context, status
    cmd = options.action
    if cmd == "work":
        return jobs.run(root, options)
    de = settings.load(root)["language"] == "de"
    if cmd == "read":
        from .core import read_page
        path = options.path.replace("\\", "/").removeprefix("./")
        result = {"path": path, "text": read_page(root, path)}
        if not options.json:
            print(result["text"], end="")
            return 0
    elif cmd == "context":
        result = context.select(root, options.query, options.limit, options.budget)
        if not options.json:
            for row in result["pages"]:
                print(" · ".join(filter(None, (row["path"], row["title"], row["section"]))))
                print(" ", row["excerpt"])
            if not result["pages"]:
                print("Keine passenden Seiten." if de else "No matching pages.")
            for edge in result["dependencies"]:
                print(edge["alias"], edge["kind"], edge["state"])
            return 0
    elif cmd == "template":
        result = {"text": knowledge.template(options.kind, options.language or ("de" if de else "en"))}
        if not options.json:
            print(result["text"], end="")
            return 0
    elif cmd == "status":
        if options.schema:
            print(json.dumps(status.schema(), indent=2))
            return 0
        result = status.summary(root)
        if not options.json:
            status.display(root, result)
            return 0
    elif cmd == "review":
        result = status.review_page(root, options.page, options.token, options.outcome, options.note)
    elif cmd == "link":
        result = dependencies.grant(root, options.alias, options.provider, options.kind, options.contract,
                                    consumer=options.consumer, dry_run=options.dry_run, replace=options.replace)
    elif cmd == "unlink":
        result = dependencies.change(root, options.alias)
    elif cmd == "dependencies":
        if options.ack:
            dependencies.change(root, *options.ack)
        result = dependencies.report(root)
    else:
        raise ValueError("Unknown command")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0
