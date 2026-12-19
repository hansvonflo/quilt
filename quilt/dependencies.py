"""Read-only contract scans across explicit, checkout-local project grants."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import tomllib

from . import pilot, settings
from .core import _match, is_link, owners, pages, visible_lines
from .locking import project_lock
from .safety import _safe

_STORE = ".quilt/local/dependencies.json"
_ALIAS = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")
_SOURCE = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".kt", ".java", ".py", ".rs", ".go", ".md"}
_LIMIT = 500_000


def _digest(obj):
    return sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def _validate(alias, item):
    if (not _ALIAS.fullmatch(alias) or not isinstance(item, dict)
            or item.keys() - {"consumer"} != {"root", "scope", "kind", "accepted"}
            or not isinstance(item["root"], str) or not isinstance(item["scope"], list)
            or len(item["scope"]) > 64 or item["kind"] not in ("auto", "manual", "confirmed")
            or not all(isinstance(p, str) and settings._pattern(p) and pilot.visible_source(p) for p in item["scope"])
            or not isinstance(item.get("consumer", []), list) or len(item.get("consumer", [])) > 64
            or not all(isinstance(p, str) and pilot.visible_source(p) and not re.search(r"[*?]", p)
                       for p in item.get("consumer", []))
            or not isinstance(item["accepted"], str)):
        raise ValueError("Invalid dependency grant")
    path = Path(item["root"])
    if (not path.is_absolute() or ".." in path.parts or path.anchor == str(path)
            or (os.name == "nt" and not re.fullmatch(r"[a-zA-Z]:", path.drive))):
        raise ValueError("Expected an absolute local project folder")
    return path


def _load(root):
    path = _safe(root, _STORE)
    if not path.exists():
        return {}
    settings.check_private(root)
    if not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > 256_000:
        raise ValueError("Unsafe dependency registry")
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or len(data) > 32:
        raise ValueError("Invalid dependency registry")
    for alias, item in data.items():
        _validate(alias, item)
    return data


def _save(root, data):
    settings.check_private(root)
    names = {_STORE: None}
    if (root / ".git").exists() and (not pilot._exclude_ignored(root, names) or names):
        raise ValueError("Check Git ignores before recording private grants")
    dest = _safe(root, _STORE)
    payload = json.dumps(data, ensure_ascii=False, indent=2).encode()
    if len(payload) > 256_000 or len(data) > 32:
        raise ValueError("Too many dependency grants")
    with NamedTemporaryFile(dir=dest.parent, delete=False) as out:
        out.write(payload)
    try:
        Path(out.name).replace(dest)
    finally:
        Path(out.name).unlink(missing_ok=True)


def _project(path):
    if (path == Path.home() or is_link(path) or not path.is_dir()
            or path.resolve(strict=True) != path or not settings.configured(path)):
        raise ValueError("Choose an initialized Quilt project without redirects")


def _text(root, name, digest):
    path = _safe(root, name)
    if not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > _LIMIT:
        raise ValueError("Not a readable source")
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("Source changed during scan")
    return data.decode("utf-8-sig")


def _manifest(name, text):
    if name == "package.json":
        data = json.loads(text)
        fields = ["dependencies", "devDependencies", "peerDependencies", "optionalDependencies"]
        if not all(isinstance(data.get(key, {}), dict) for key in fields):
            raise ValueError("Invalid dependency table")
        return data.get("name"), {dep for group in fields for dep in data.get(group, {})}
    data = tomllib.loads(text)
    if name == "pyproject.toml":
        project = data.get("project", {})
        if not isinstance(project.get("dependencies", []), list):
            raise ValueError("Invalid project dependencies")
        return project.get("name"), {re.split(r"[\[<>=!~; @]", dep)[0]
                                     for dep in project.get("dependencies", [])}
    if not isinstance(data.get("dependencies", {}), dict):
        raise ValueError("Invalid crate dependencies")
    return data.get("package", {}).get("name"), set(data.get("dependencies", {}))


def _scan(root, snapshot, *, consumer=False):
    """Never follow a path or URL from a manifest or an import."""
    names, imports, deps, links = {}, {}, {}, {}
    partial = snapshot["partial"]
    budget = 16_000_000
    for name, digest in sorted(snapshot["files"].items()):
        path = Path(name)
        manifest = path.name in pilot.MANIFESTS
        if not manifest and (not consumer or path.suffix.lower() not in _SOURCE):
            continue
        if budget <= 0:
            partial = True
            break
        try:
            text = _text(root, name, digest)
            budget -= len(text)
            if manifest:
                package, uses = _manifest(path.name, text)
                if isinstance(package, str) and package:
                    names.setdefault(package, set()).add(name)
                for dep in uses:
                    if isinstance(dep, str):
                        deps.setdefault(dep, set()).add(name)
            else:
                if path.suffix.lower() == ".md":
                    text = "\n".join(line for line in visible_lines(text.splitlines()) if line)
                    for alias in re.findall(r"\bquilt:([A-Za-z0-9_.-]+)/", text):
                        links.setdefault(alias, set()).add(name)
                    continue
                text = re.sub(r"(?ms)/\*.*?\*/|^[ \t]*(?://|#)[^\n]*", "", text)
                for ref in re.findall(
                        r"""(?:\b(?:from|import|require)\s*\(?\s*["']([^"'\s]+)|"""
                        r"""^\s*(?:from|import)\s+([\w.]+))""", text, re.M):
                    imports.setdefault(ref[0] or ref[1], set()).add(name)
        except (ValueError, OSError, TypeError, AttributeError, RecursionError):
            partial = True
    return names, deps, imports, links, partial


def _cycle(root, target, grants):
    # Only follow edges within the original allowlist. Do not expand another project's trust.
    approved = {Path(item["root"]) for item in grants.values()}
    queue, seen = [(target, ())], set()
    while queue:
        node, ancestors = queue.pop()
        if node == root or node in ancestors:
            return True
        if node in seen:
            continue
        seen.add(node)
        _project(node)
        for edge in _load(node).values():
            child = Path(edge["root"])
            if child == root or child in approved:
                queue.append((child, (*ancestors, node)))
    return False


def report(root, state=None):
    try:
        grants = _load(root)
    except (ValueError, OSError, RuntimeError):
        return [dict(alias="unavailable", kind="unknown", state="unavailable", partial=True, cycle=False,
                     signals=[], consumers=[], pages=[], files=0)]
    if not grants:
        return []
    state = state or pilot.snapshot(root)
    _, deps, imports, links, incomplete = _scan(root, state, consumer=True)
    index = pages(root)
    for page in index:
        if page.get("guide"):
            continue
        from .quality import _read
        try:
            body = _read(root, page["path"])
        except OSError:
            body = None
        if body is None:
            incomplete = True
            continue
        prose = "\n".join(line for line in visible_lines(body.splitlines()) if line)
        for alias in re.findall(r"\bquilt:([A-Za-z0-9_.-]+)/", prose):
            links.setdefault(alias, set()).add(page["path"])
    result = []
    for alias, item in sorted(grants.items()):
        target = _validate(alias, item)
        row = dict(alias=alias, kind=item["kind"], state="unavailable", partial=True, cycle=False,
                   signals=[], consumers=[], pages=[], files=0)
        result.append(row)
        scope = item["scope"] or ["**"]
        try:
            if root.is_relative_to(target) or target.is_relative_to(root):
                raise ValueError("Not a separate project")
            _project(target)
            other = pilot.snapshot(target, contracts=scope)
            packages, _, _, _, partial = _scan(target, other)
            row["cycle"] = _cycle(root, target, grants)
        except (ValueError, OSError, RuntimeError):
            continue
        consumers, signals = set(), set()
        for name in item.get("consumer", []):
            if name in state["files"]:
                consumers.add(name)
                signals.add("manual")
            else:
                partial = True
        for package, manifests in packages.items():
            if len(manifests) > 1:
                partial = True
            if package in deps:
                consumers.update(deps[package])
                signals.add("manifest")
            for ref, locations in imports.items():
                if ref == package or ref.startswith(package + "/") or ref.split(".")[0] == package.replace("-", "_"):
                    consumers.update(locations)
                    signals.add("import")
        if alias in links:
            signals.add("reference")
            consumers.update(links[alias])
        if item["kind"] == "auto":
            row["kind"] = "suspected" if signals else "unknown"
        hashes = {p: h for p, h in other["files"].items() if any(_match(pat, p) for pat in scope)}
        missing = any(not any(_match(pat, p) for p in hashes) for pat in scope)
        partial = partial or incomplete or missing or row["kind"] == "unknown"
        affected = {page["path"] for name in consumers for page in owners(index, name)}
        affected.update(p["path"] for p in index if p["path"] in consumers)
        consumer_hashes = {p: state["files"].get(p) or state["pages"].get(p, {}).get("pageHash")
                           for p in consumers | affected}
        fingerprint = _digest([scope, hashes, sorted(signals), consumer_hashes, state["scope"], other["scope"]])
        token = _digest([alias, item, fingerprint])
        status = ("unavailable" if not hashes else "unreviewed" if not item["accepted"] else
                  "changed" if fingerprint != item["accepted"] else "current")
        if partial and status == "current":
            status = "incomplete"
        row.update(state=status, consumers=sorted(consumers), files=len(hashes), signals=sorted(signals),
                   pages=sorted(affected), partial=partial, token=token, fingerprint=fingerprint)
    return result


def grant(root, alias, folder, kind="auto", scope=(), *, consumer=(), dry_run=False, replace=False):
    _project(root)
    # Do not resolve a link silently and turn it into a grant.
    target = Path(os.path.abspath(folder))
    item = dict(root=str(target), kind=kind, scope=list(scope), consumer=list(consumer), accepted="")
    _validate(alias, item)
    if consumer:
        if kind == "auto" or set(consumer) - pilot.snapshot(root)["files"].keys():
            raise ValueError("Choose manual or confirmed and specify existing in-scope consumer files")
    _project(target)
    if root.is_relative_to(target) or target.is_relative_to(root):
        raise ValueError("Choose a separate project")
    def plan():
        data = _load(root)
        if alias in data and not replace:
            raise ValueError("Alias exists. Use --replace to reset this grant.")
        data[alias] = item
        return data
    if dry_run:
        plan()
    else:
        with project_lock(root):
            _save(root, plan())
    return dict(alias=alias, kind=kind, scope=list(scope), consumer=list(consumer), preview=dry_run)


def change(root, alias, token=None):
    with project_lock(root):
        data = _load(root)
        if alias not in data:
            raise ValueError("Unknown dependency")
        if token is None:
            del data[alias]
        else:
            row = next(r for r in report(root) if r["alias"] == alias)
            if row["partial"] or row.get("token") != token:
                raise ValueError("Incomplete or changed dependency. Inspect it again.")
            data[alias]["accepted"] = row["fingerprint"]
        _save(root, data)
    return dict(alias=alias, removed=token is None)
