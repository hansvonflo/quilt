"""Private work assignments and handoffs. A claim is never proof of authorship."""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from secrets import token_hex
from tempfile import NamedTemporaryFile

from . import pilot, settings
from .changes import _git
from .core import is_link, is_local, local_page
from .locking import project_lock
from .safety import _safe


_DIR = ".quilt/local/work"
_KEY = re.compile("[0-9a-f]{16}")
_HASH = re.compile("[0-9a-f]{64}")
_STATES = ("active", "paused", "done")
_LISTS = {"decisions": "decision", "checks": "check", "risks": "risk", "next": "next",
          "files": "file", "pages": "page", "people": "person", "agents": "agent"}
_LIMIT = 2_000_000
DATA_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "state": {"type": "string", "enum": list(_STATES)},
        "goal": {"type": "string"}, "progress": {"type": "string"},
        **{k: {"type": "array", "items": {"type": "string"}} for k in _LISTS},
    },
}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _tag(label):
    return sha256(os.path.normcase(label).encode("utf-8")).hexdigest()


def checkout(root):
    """Keep actual branch labels private. Never retain a filesystem path."""
    head, branch = pilot.checkout(root)
    return {"worktree": _tag(str(root))[:16], "branch": branch, "head": head}


def _message(root, en, de):
    return de if settings.load(root)["language"] == "de" else en


def _path(root, work, *, shared=False):
    if not isinstance(work, str) or not _KEY.fullmatch(work):
        raise ValueError("Invalid work ID")
    path = _safe(root, _DIR + ("/claims/" if shared else "/") + work + ".json")
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1
                          or path.stat().st_size > _LIMIT):
        raise ValueError("Invalid work record")
    return path


def _atomic(path, content):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
    try:
        temp.write_bytes(content)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _persist(root, job):
    """Write under project_lock. Only opt-in claim hashes can cross worktrees."""
    settings.check_private(root)
    job["revision"] += 1
    job["updated"] = _now()
    data = json.dumps(job, ensure_ascii=False).encode()
    if len(data) > _LIMIT:
        raise ValueError("Handoff too large. Start a new work assignment.")
    path = _path(root, job["id"])
    claims = _path(root, job["id"], shared=True)
    if (root / ".git").exists():
        exposed = {p.relative_to(root).as_posix(): None for p in (path, claims)}
        if not pilot._exclude_ignored(root, exposed) or exposed:
            raise ValueError("Check Git ignores before recording private work")
    elif job["share"]:
        raise ValueError(_message(root, "Sharing requires linked Git worktrees",
                                  "Freigabe erfordert verknüpfte Git-Worktrees"))
    before = claims.read_bytes() if claims.exists() else None
    shared = (json.dumps(sorted(k for k, p in _claims(job).items() if not local_page(p))).encode()
              if job["share"] and job["state"] != "done" else None)
    if shared != before:
        if shared is None:
            claims.unlink()
        else:
            _atomic(claims, shared)
    try:
        _atomic(path, data)
    except BaseException:
        if shared != before:
            if before is None:
                claims.unlink(missing_ok=True)
            else:
                _atomic(claims, before)
        raise


def _validate(data):
    if not isinstance(data, dict) or data.keys() - DATA_SCHEMA["properties"].keys():
        raise ValueError("Unknown handoff field")
    for key, value in data.items():
        items = value if key in _LISTS else [value]
        if (not isinstance(items, list) or len(items) > 256 or
                any(not isinstance(s, str) or not s.strip() or "\0" in s or len(s) > 8192 for s in items)):
            raise ValueError(f"Invalid handoff field {key}")
        if len(set(items)) != len(items):
            raise ValueError(f"Repeated value in {key}")
    if data.get("state", "active") not in _STATES:
        raise ValueError("Expected active, paused or done")


def _read(root, work):
    path = _path(root, work)
    if not path.exists():
        raise ValueError(_message(root, "Unknown work ID in this checkout", "Unbekannter Auftrag in diesem Checkout"))
    try:
        job = json.loads(path.read_bytes())
        fields = {k: job[k] for k in DATA_SCHEMA["properties"] if k != "progress" or k in job}
        _validate(fields)
        if (job["id"] != work or type(job["revision"]) is not int or job["revision"] < 1
                or not _KEY.fullmatch(job["worktree"]) or type(job["share"]) is not bool
                or not all(job[k] is None or isinstance(job[k], str) for k in ("head", "branch"))
                or not isinstance(job["baseline"], dict) or set(job["baseline"]) != set(job["files"])
                or not all(h is None or _HASH.fullmatch(h) for h in job["baseline"].values())
                or not isinstance(job["events"], list) or not all(isinstance(e, dict) for e in job["events"])):
            raise ValueError
        if "closed" in job:
            closed = job["closed"]
            if (not isinstance(closed, dict) or not isinstance(closed["changes"], list)
                    or not all(isinstance(p, str) for p in closed["changes"]) or type(closed["partial"]) is not bool):
                raise ValueError
        return job
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise ValueError("Invalid work record") from exc


def _private(root, job, state):
    """Expose declarations separately from observed tool calls and changed bytes."""
    participants = [{"kind": kind, "name": label, "source": "declared"}
                    for kind, field in (("person", "people"), ("agent", "agents")) for label in job[field]]
    observed = _observations(root, job, state)
    return {k: v for k, v in job.items() if k not in ("baseline", "closed")} | {
        "participants": participants,
        "observed": [{"path": p, "author": "unknown", "source": "snapshot"} for p in observed["changes"]],
        "partial": observed["partial"],
    }


def _observations(root, job, state):
    # Even a recorded patch is no evidence about later edits to the same file.
    if "closed" in job:
        return job["closed"]
    changes, partial = [], bool(state["partial"])
    for path, digest in job["baseline"].items():
        if path not in state["files"]:
            # A filtered path cannot prove deletion.
            try:
                if state["partial"] or not pilot.visible_source(path) or _safe(root, path).exists():
                    partial = True
                    continue
            except (ValueError, OSError):
                partial = True
                continue
        if state["files"].get(path) != digest:
            changes.append(path)
    return {"changes": changes, "partial": partial}


def _apply(root, job, data, state):
    from .editor import _path as wiki_path

    for name in data.get("pages", []):
        wiki_path(root, name)
    if "files" in data:
        config = settings.load(root)
        for name in data["files"]:
            if (not pilot.visible_source(name) or not settings.accepts(config, name)
                    or any(c in name for c in '*?"<>|')):
                raise ValueError("Use exact project source paths")
            path = _safe(root, name)
            for parent in path.parents:
                if parent == root:
                    break
                if (parent / ".git").exists():
                    raise ValueError("Work belongs to another checkout")
            if path.exists() and name not in state["files"]:
                raise ValueError("Source outside the current scan")
        allowed = dict.fromkeys(data["files"])
        if not pilot._exclude_ignored(root, allowed) or len(allowed) != len(data["files"]):
            raise ValueError("Use non-ignored project sources")
        job["baseline"] = {p: job["baseline"].get(p, state["files"].get(p)) for p in data["files"]}
    job.update(data)
    if job["state"] != "done":
        job.pop("closed", None)
    elif "closed" not in job:
        job["closed"] = _observations(root, job, state)
    _persist(root, job)
    return _private(root, job, state)


def create(root: Path, data: dict, *, share=False):
    _validate(data)
    if not data.get("goal"):
        raise ValueError(_message(root, "Provide a goal", "Ziel angeben"))
    root = root.resolve(strict=True)
    with project_lock(root):
        work = token_hex(8)
        if _path(root, work).exists():
            raise ValueError("Work ID collision")
        job = {"id": work, "revision": 0, "created": _now(), **checkout(root),
               **{k: [] for k in _LISTS}, "state": "active", "baseline": {},
               "events": [], "share": share}
        return _apply(root, job, data, pilot.snapshot(root))


def update(root: Path, work: str, revision: int, data: dict, *, share=None, rebind=False):
    _validate(data)
    root = root.resolve(strict=True)
    with project_lock(root):
        job = _read(root, work)
        if type(revision) is not int or job["revision"] != revision:
            raise ValueError(_message(root, "Handoff changed. Read quilt work show again before updating.",
                                      "Übergabe geändert. Vor dem Aktualisieren erneut quilt work show lesen."))
        current = checkout(root)
        if rebind:
            job["events"].append({"source": "rebind", "time": _now(),
                                  "previous": {k: job[k] for k in current}})
            job.update(current)
        if share is not None:
            job["share"] = share
        return _apply(root, job, data, pilot.snapshot(root))


def get(root: Path, work: str):
    root = root.resolve(strict=True)
    return _private(root, _read(root, work), pilot.snapshot(root))


def active(root, work, current):
    job = _read(root, work)
    if job["state"] != "active":
        raise ValueError(_message(root, "Work assignment inactive", "Auftrag ist nicht aktiv"))
    if any(job[k] != current[k] for k in ("worktree", "branch")):
        raise ValueError(_message(root, "Checkout changed. Check branch before quilt work update --rebind.",
                                  "Checkout gewechselt. Branch vor quilt work update --rebind prüfen."))
    return job


def claim(root, work, current, page):
    """Register intended pages while the editor holds the checkout lock."""
    job = active(root, work, current)
    if page not in job["pages"]:
        job["pages"].append(page)
        _validate({"pages": job["pages"]})
        _persist(root, job)


def published(root, job, current, action, paths, source):
    """Run last in the wiki transaction. Failure rolls back the wiki write."""
    for page in paths:
        if page not in job["pages"]:
            job["pages"].append(page)
    _validate({"pages": job["pages"]})
    job["events"].append({"time": _now(), "source": source, "action": action,
                          "paths": paths, "head": current["head"],
                          "agent": "codex" if source == "codex-hook" else "unknown"})
    _persist(root, job)


def note_tool(root, work, agent, paths):
    """An explicitly selected job can receive observed successful hook events."""
    try:
        with project_lock(root):
            job = active(root, work, checkout(root))
            tracked = [path for path in paths if path in job["files"]]
            if tracked and agent in ("codex", "claude"):
                job["events"].append({"source": "hook", "agent": agent,
                                      "paths": tracked, "time": _now()})
                _persist(root, job)
    except (ValueError, OSError, RuntimeError):
        pass  # An optional observation never blocks the editing tool.


def _claims(job):
    return {_tag(p): p for p in job["files"] + job["pages"]}


def _worktrees(root):
    """Only registered, reciprocal Git worktrees. Never open another job or page."""
    common = ("rev-parse", "--path-format=absolute", "--git-common-dir")
    shared = Path(_git(root, *common).strip()).resolve(strict=True)
    for field in _git(root, "worktree", "list", "--porcelain", "-z").split("\0"):
        if not field.startswith("worktree "):
            continue
        path = Path(field.removeprefix("worktree "))
        if path == root:
            continue
        try:
            if (not path.is_absolute() or path.drive.startswith("\\\\") or is_link(path)
                    or path.resolve(strict=True) != path
                    or Path(_git(path, *common).strip()).resolve(strict=True) != shared):
                raise ValueError("Worktree unavailable")
            for key in _keys(path, _DIR + "/claims"):
                try:
                    claims = json.loads(_path(path, key, shared=True).read_bytes())
                    if (not isinstance(claims, list) or len(claims) > 512
                            or not all(isinstance(s, str) and _HASH.fullmatch(s) for s in claims)):
                        raise ValueError("Invalid worktree claims")
                    yield key, set(claims)
                except (OSError, ValueError, RuntimeError):
                    yield None, set()
        except (OSError, ValueError, RuntimeError):
            yield None, set()  # A missing peer must leave the other worktrees visible.


def _keys(root, directory):
    folder = _safe(root, directory)
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            if _KEY.fullmatch(path.stem):
                yield path.stem


def _draft_conflicts(root):
    from .editor import _bytes, _draft, _path as wiki_path

    folder = _safe(root, ".quilt/local/drafts")
    if folder.is_dir():
        for path in sorted(folder.iterdir()):
            key = path.name
            if (not _KEY.fullmatch(key) or not _draft(root, key, "conflict").is_file()
                    or _draft(root, key, "resolved").exists()):
                continue
            meta = json.loads(_bytes(_draft(root, key, "meta.json")))
            if local_page(meta["path"]) != is_local(root):
                continue
            wiki_path(root, meta["path"])
            work = meta.get("work")
            if work is not None and not _KEY.fullmatch(work):
                raise ValueError("Invalid draft assignment")
            yield {"kind": "draft", "jobs": [work] if work else [], "count": 1,
                   "paths": [meta["path"]], "draft": key}


def status(root: Path, state=None, *, private=False):
    """Project only fixed labels, counts and opaque IDs to the reader."""
    root = root.resolve(strict=True)
    rows, conflicts = [], []
    partial = False
    active_jobs = {}
    errors = (ValueError, OSError, RuntimeError, TypeError, KeyError, AttributeError)
    try:
        conflicts.extend(_draft_conflicts(root))
    except errors:
        partial = True
    try:
        keys = list(_keys(root, _DIR))
        if state is None and (keys or (root / ".git").exists()):
            state = pilot.snapshot(root)
        if state:
            partial |= bool(state["partial"])
            if state.get("unmerged"):
                conflicts.append({"kind": "merge", "jobs": [], "count": state["unmerged"]})
        if keys:
            current = checkout(root)
        for key in keys:
            try:
                job = _read(root, key)
                branch_changed = any(job[k] != current[k] for k in ("worktree", "branch"))
                observations = _observations(root, job, state)
                changed = observations["changes"]
                if job["state"] != "done":
                    partial |= bool(observations["partial"])
                rows.append({"id": key, "revision": job["revision"], "state": job["state"],
                             "worktree": job["worktree"], "branchChanged": branch_changed,
                             "headChanged": job["head"] != current["head"], "handoff": bool(job.get("progress")),
                             "people": len(job["people"]), "agents": len(job["agents"]),
                             "unknown": len(changed), "files": len(job["files"]), "pages": len(job["pages"]),
                             "saves": sum("action" in e for e in job["events"])})
                if job["state"] != "done":
                    if branch_changed:
                        conflicts.append({"kind": "checkout", "jobs": [key], "count": 1})
                    mine = _claims(job)
                    touched = {_tag(p) for p in changed}
                    touched.update(_tag(p) for event in job["events"] for p in event.get("paths", []))
                    for other, (prior, seen, _) in active_jobs.items():
                        overlap = mine.keys() & prior.keys()
                        if overlap:
                            conflicts.append({"kind": "overlap", "jobs": [other, key], "count": len(overlap),
                                              "paths": sorted(mine[k] for k in overlap),
                                              "changed": len((seen | touched) & overlap)})
                    active_jobs[key] = (mine, touched, job["share"])
            except errors:
                partial = True
        if any(shared for _, _, shared in active_jobs.values()):
            for other, claimed in _worktrees(root):
                if other is None:
                    partial = True
                    continue
                for key, (mine, _, shared) in active_jobs.items():
                    if shared and (matches := mine.keys() & claimed):
                        conflicts.append({"kind": "worktree", "jobs": [key, other], "count": len(matches),
                                          "paths": sorted(mine[k] for k in matches)})
    except errors:
        partial = True
    if not private:
        conflicts = [{k: v for k, v in c.items() if k in {"kind", "jobs", "count", "changed"}}
                     for c in conflicts]
    return {"jobs": rows, "conflicts": conflicts, "partial": partial}


def call(root, args):
    if not args:
        return status(root)
    if args == {"conflicts": True}:
        return status(root, private=True)
    if args.keys() == {"work"}:
        return get(root, args["work"])
    if args.keys() == {"data"}:
        return create(root, args["data"])
    if args.keys() == {"work", "revision", "data"}:
        return update(root, args["work"], args["revision"], args["data"])
    raise ValueError("Supply work, data, or work with revision and data")


def add_parser(commands):
    parser = commands.add_parser("work", help="Coordinate assignments and private handoffs")
    actions = parser.add_subparsers(dest="operation", required=True)
    for operation in ("start", "show", "update", "list", "conflicts"):
        sub = actions.add_parser(operation)
        sub.add_argument("--json", action="store_true")
        if operation in ("show", "update"):
            sub.add_argument("work")
        if operation == "update":
            sub.add_argument("--revision", type=int, required=True, help="Last read work revision")
            sub.add_argument("--rebind", action="store_true", help="Accept current checkout after inspection")
        if operation in ("start", "update"):
            sub.add_argument("--goal", required=operation == "start")
            sub.add_argument("--progress")
            sub.add_argument("--state", choices=_STATES)
            for key, option in _LISTS.items():
                sub.add_argument("--" + option, dest=key, action="append", help=f"Repeat to set {key}")
            sharing = sub.add_mutually_exclusive_group()
            sharing.add_argument("--share", action="store_true", default=None,
                                 help="Compare claim hashes with opted-in jobs in linked worktrees")
            sharing.add_argument("--no-share", dest="share", action="store_false", default=None)


def run(root, options):
    operation = options.operation
    if operation in ("start", "update"):
        data = {k: v for k in DATA_SCHEMA["properties"] if (v := getattr(options, k)) is not None}
        if operation == "start":
            result = create(root, data, share=bool(options.share))
        else:
            result = update(root, options.work, options.revision, data,
                            share=options.share, rebind=options.rebind)
    elif operation == "show":
        result = get(root, options.work)
    else:
        result = status(root, private=operation == "conflicts")
    if not options.json and operation == "list":
        for row in result["jobs"]:
            print(f"{row['id']}  r{row['revision']}  {row['state']}")
        print(_message(root, "Conflicts", "Konflikte"), len(result["conflicts"]))
        if result["partial"]:
            print(_message(root, "Incomplete scan", "Unvollständige Prüfung"))
    else:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0
