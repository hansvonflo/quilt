"""Write a small, source-backed local wiki when project code changes.

An explicit opt-in starts a checkout-specific baseline. No model, source
archive, conversation history or attribution to a particular editor is needed.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import stat
from time import time_ns

from . import editor, pilot, settings
from .changes import _SENSITIVE
from .core import LOCAL_WIKI, is_local, local_page, owners, pages
from .locking import project_lock
from .safety import _digest, _safe, commit_locked

WAITING = "# Project overview\n\nKeep this project open in Quilt to document the next source change.\n"
_STATE = ".quilt/local/autowiki.json"
_COMMON_LABELS = {pilot.fingerprint(name) for name in (
    "main", "init", "run", "start", "setup", "default", "index", "handler", "render", "app", "test")}
_TOO_MANY = "Too many sources for automatic updates. Narrow the project scope and try again."
_CODE = set("py js jsx ts tsx mjs cjs go rs rb java kt swift c h cpp hpp cs php vue svelte".split())
_PRIVATE = re.compile(
    r"(?:^|[./_-])(?:private|personal|local|confidential|auth|api[-_]?keys?|keys?|cookies?|"
    r"passwords?|secrets?|tokens?|credentials?|certs?|fixtures?|generated|min)(?:[./_-]|$)"
    r"|(?:[a-z0-9]{32,}|[0-9]{9,}|AKIA[A-Z0-9]{16}|Bearer\s+|gh[pousr]_|\bsk-|github_pat_)", re.I)
_VERIFY = 60 * 10**9  # Reread everything now and then. Some edits keep size and timestamps.
_seen = {}  # Per checkout: metadata of the last read of each source and the last ignore check.
_TEST = re.compile(r"(?:^|/)(?:tests?|specs?)/|(?:^|/)test_|[._-](test|spec)\.", re.I)
_NOTE = re.compile(r"^[ \t]*(?://+|#) +([A-Z][\w -]{1,54}): +(.{8,210})$", re.M)
_WHY = re.compile(r"[ \t]*(?://+|#) +(?:Why|Decision|Rationale): +(.{5,210})$")
_DEF = re.compile(r"^[ \t]*(?:(?:async|pub|export|public|private|static|default) +)*"
                  r"(?:(?:def|function|class|fn|func|struct|interface|enum) +([a-zA-Z_]\w{1,70})\b"
                  r"|(?:const|let) +([a-zA-Z_]\w{1,70})\s*=\s*(?:async +)?(?:\([^)\n]*\)|\w+) *=>)", re.M)
_PLAIN = re.compile(r"""[\w][\w .,?!/'"():+–—’\-]{1,209}""")


def _permitted(text):
    return not (_SENSITIVE.search(text) or _PRIVATE.search(text) or re.search(
        r"\b(?:tokens?|api[-_ ]?keys?|passwords?|secrets?|credentials?|private[-_ ]?keys?)\b", text, re.I))


def _read(root, name, *, skip_links=False):
    path = _safe(root, name)
    info = path.lstat()
    # On Windows, DirEntry.stat() can report zero links during discovery.
    if skip_links and info.st_nlink > 1:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 512 * 1024:
        raise ValueError("Source unavailable")
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError("Source replaced")
        raw = stream.read(info.st_size + 1)
        if (len(raw) != info.st_size or os.fstat(stream.fileno()).st_mtime_ns != info.st_mtime_ns
                or not os.path.samestat(info, path.lstat())):
            raise ValueError("Source changed during scan")
    return raw


def _sources(root, names, first):
    # Opening newly copied files dominates cold starts on Windows. Bound both
    # pending reads and resident bytes. Keep small, repeated polls sequential.
    def read(name):
        return name, _read(root, name, skip_links=True)

    if os.name == "nt" and (len(names) > 128 or (first and len(names) >= 32)):
        with ThreadPoolExecutor(max_workers=4) as readers:
            for start in range(0, len(names), 32):
                yield from readers.map(read, names[start:start + 32])
    else:
        yield from map(read, names)


def _ignore_inputs(root, candidates, stats):
    """Everything an ignore decision depends on, apart from rare global Git settings."""
    paths = [root / ".git", root / ".git/info/exclude", root / ".git/config"]
    try:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        paths += [Path.home() / ".gitconfig", config / "git/config", config / "git/ignore"]
    except RuntimeError:
        pass
    inputs = []
    for path in paths:
        try:
            info = path.stat()
            inputs.append(pilot.stamp(info) if stat.S_ISREG(info.st_mode) else "folder")
        except (OSError, ValueError):
            inputs.append(None)
    return pilot.fingerprint([sorted(candidates), inputs,
                              sorted((k, v) for k, v in stats.items() if k.rsplit("/", 1)[-1] == ".gitignore")])


def _scan(root, config, before):
    stats = {}
    candidates, _, partial = pilot._candidates(root, config, None, stats)
    candidates = {name: size for name, size in candidates.items()
                  if name.rsplit(".", 1)[-1].lower() in _CODE and size <= 512 * 1024
                  and re.fullmatch(r"[\w./ -]+", name) and _permitted(name)}
    # Polls read only sources whose metadata changed since this process last read them,
    # and reuse the ignore check while its inputs are unchanged. A new baseline and the
    # periodic verification read everything again.
    started, memo = time_ns(), _seen.get(str(root), {})
    full = not before or started - memo.get("verified", 0) >= _VERIFY
    key = None if partial else _ignore_inputs(root, candidates, stats)
    names = frozenset(candidates)
    if key and not full and key == memo["ignore"][0]:
        candidates = {name: size for name, size in candidates.items() if name not in memo["ignore"][1]}
    elif partial or not pilot._exclude_ignored(root, candidates):
        candidates = None
    if candidates is None or sum(candidates.values()) > 64 * 1024**2:
        raise ValueError("Incomplete source scan. Narrow the project scope and try again.")
    current, changes, seen, todo = {}, {}, {}, []
    for name in sorted(candidates):
        previous, last = before.get(name, {}), memo.get("files", {}).get(name)
        if (not full and last and last[0] == stats[name] and stats[name][1] < last[2] - pilot._RACY
                and last[1] == previous.get("hash")):
            current[name], seen[name] = previous, last
        else:
            todo.append(name)
    for name, raw in _sources(root, todo, not before):
        if raw is None:
            continue
        fingerprint = _digest(raw)
        seen[name] = stats[name], fingerprint, started
        previous = before.get(name, {})
        if previous.get("hash") == fingerprint:
            current[name] = previous
            continue
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeError:
            continue
        if "\0" in text or _SENSITIVE.search(text):
            continue
        notes, symbols = _extract(text)
        # Retain hashes, never snapshots of code, literals or comment bodies.
        current[name] = {"hash": fingerprint, "notes": list(notes), "symbols": list(symbols),
                         "labels": [pilot.fingerprint(label) for label, _ in symbols.values()]}
        changes[name] = (notes, symbols)
    _seen[str(root)] = {"verified": started if full else memo["verified"], "files": seen,
                        "ignore": (key, names - candidates.keys())}
    return {name: current[name] for name in sorted(current)}, changes


def _extract(text):
    text = text.replace("\r\n", "\n")
    notes, symbols = {}, {}
    for match in _NOTE.finditer(text):
        title, lead = match.groups()
        if (title.lower() in {"todo", "fixme", "note", "why", "decision", "rationale", "warning"}
                or not _PLAIN.fullmatch(lead) or not _permitted(match[0])):
            continue
        line = text[match.end() + 1:match.end() + 230].partition("\n")[0]
        reason = _WHY.fullmatch(line)
        why = reason[1] if reason and _PLAIN.fullmatch(reason[1]) and _permitted(line) else ""
        key = pilot.fingerprint([title, lead, why])
        notes[key] = (title, lead, why, text.count("\n", 0, match.start()) + 1)
        if len(notes) == 64:
            break
    definitions = list(_DEF.finditer(text))[:256]
    for i, match in enumerate(definitions):
        label = match[1] or match[2]
        if _permitted(label):
            end = definitions[i + 1].start() if i + 1 < len(definitions) else len(text)
            symbols[_digest(text[match.start():end].encode())] = (
                label, text.count("\n", 0, match.start()) + 1)
    return notes, symbols


def _load(root):
    path = _safe(root, _STATE)
    if not path.exists():
        return {}
    if not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > pilot._MAX_RECORD:
        raise ValueError("Invalid automatic wiki state")
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("Unsupported automatic wiki state")
    if data.get("root") != pilot.fingerprint(str(root)):
        # A moved or copied checkout needs a new opt-in and baseline. Keep the page
        # ownership so the next update reuses the same articles instead of duplicating them.
        return {key: data[key] for key in ("articles", "overview")
                if isinstance(data.get(key), dict if key == "articles" else str)}
    if (type(data.get("enabled")) is not bool
            or any(not isinstance(data.get(key), dict) for key in ("files", "articles", "last"))):
        raise ValueError("Invalid automatic wiki state")
    return data


def _store(root, data):
    pilot._atomic_json(root, _safe(root, _STATE), data, too_large=_TOO_MANY)


def _result(data):
    active = bool(data.get("enabled"))
    last = data.get("last", {}) if active else {}
    state = last.get("state", "watching" if active else "off")
    title = last.get("title")
    if state == "paused":
        message = "A page was edited or restored. Quilt kept your version."
    elif title:
        message = f"{state.capitalize()} · {title}"
    elif active:
        message = "Watching for code changes." if data["files"] else "Waiting for a source file."
    else:
        message = "Automatic updates are off."
    return dict(enabled=active, state=state, path=last.get("path"), title=title,
                revision=last.get("revision", 0), message=message, sources=len(data.get("files", {})))


def _resumed(root, data):
    """Pages restored to Quilt's last revision lift the pause without a source change."""
    last = data.get("last", {})
    paths = last.get("paths")
    if last.get("state") != "paused" or not isinstance(paths, list) or not paths:
        return False
    try:
        hashes = {article["path"]: article["hash"] for article in data["articles"].values()}
        return all(path in hashes and _digest(_page(root, path)) == hashes[path] for path in paths)
    except (OSError, ValueError, TypeError, KeyError):
        return False


def status(root: Path) -> dict:
    root = root.resolve(strict=True)
    data = _load(root) if is_local(root) and settings.configured(root) else {}
    return _result(dict(data, last={}) if _resumed(root, data) else data)


def enable(root: Path) -> dict:
    """Only explicit user action can start a baseline. Never scan on a passive status check."""
    root = root.resolve(strict=True)
    if not is_local(root) or not settings.configured(root):
        raise ValueError("Set up a Local wiki first.")
    with project_lock(root):
        settings.check_private(root)
        data = _load(root)
        if not data.get("enabled"):
            files, _ = _scan(root, settings.load(root), {})
            data.update(version=1, root=pilot.fingerprint(str(root)), enabled=True, files=files,
                        last={}, articles=data.get("articles", {}))
            _store(root, data)
        return _result(data)


def disable(root: Path) -> dict:
    root = root.resolve(strict=True)
    if not status(root)["enabled"]:
        return _result({})
    with project_lock(root):
        data = _load(root)
        if data.get("enabled"):
            data.update(enabled=False, files={}, last={})
            _store(root, data)
        return _result(data)


def _words(text):
    return set(re.findall(r"[a-z0-9]{3,}", text.casefold())) - {"the", "and", "test", "tests", "spec"}


def _matches(test, source, title):
    return _words(Path(test).stem) & (_words(Path(source).stem) | _words(title))


def _describe(name, old, article, evidence):
    notes, symbols = evidence
    for note in notes.values():
        if note[0] == article.get("title"):
            return note
    for key, note in notes.items():
        if key not in old.get("notes", ()):
            return note
    changed = [symbol for key, symbol in symbols.items() if key not in old.get("symbols", ())]
    added = [item for item in changed if pilot.fingerprint(item[0]) not in old.get("labels", ())]
    selected = added or changed
    if not selected and article and list(symbols) == old.get("symbols") and not article.get("note"):
        # Lines above the symbol may have moved it. Cite where it is now, or no line at all.
        found = re.match(r"(?:Added|Updated) `([^`]+)`", article["lead"])
        line = next((number for label, number in symbols.values() if found and label == found[1]), None)
        return article["title"], article["lead"], "", line
    label = selected[0][0] if len(selected) == 1 else Path(name).stem
    label = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label)
    title = re.sub(r"[._-]+", " ", label).strip().capitalize() or "Code changes"
    if selected:
        identifiers = ", ".join(f"`{label}`" for label, _ in selected[:3])
        verb = "Added" if added else "Updated"
        return title, f"{verb} {identifiers} in `{name}`.", "", selected[0][1]
    return title, f"{'Updated' if old else 'Added'} `{name}`.", "", None


def _render(root, current, name, topic, tests, changes):
    title, lead, why, line = topic
    mapping = ", ".join([name, *tests])
    parts = [f"# {title}\n<!-- quilt: {mapping} -->", lead]
    if why:
        parts += ["## Decision", why]
    sources = [name + (f":{line}" if line else "")]
    test_names = []
    for test in tests:
        if test not in changes:
            raw = _read(root, test)
            if _digest(raw) != current[test]["hash"]:
                raise ValueError("Test changed during scan")
            changes[test] = _extract(raw.decode("utf-8-sig"))
        cases = [(label, number) for label, number in changes[test][1].values()
                 if label.startswith(("test", "Test"))]
        if cases:
            label, number = max(cases, key=lambda case: (
                case[0].startswith("test_"), len(_words(case[0]) & _words(title))))
            test_names.append(f"`{label}`")
            sources.append(f"{test}:{number}")
        else:
            sources.append(test)
    if test_names:
        parts += ["## Test" if len(test_names) == 1 else "## Tests", "\n".join(test_names)]
    parts += ["## Sources", "\n".join(f"- `{path}`" for path in sources)]
    proof = pilot.fingerprint([current[src]["hash"] for src in [name, *tests]])
    return ("\n\n".join(parts) + f"\n\n<!-- source snapshot {proof} -->\n").encode()


def _page(root, path):
    page = editor._path(root, path)
    return editor._bytes(page) if page.exists() else None


def _overview(root, data, plan):
    from .setup import _INDEX, _INDEX_DE

    before = _page(root, pilot.INDEX)
    if "overview" in data:
        if _digest(before) != data["overview"]:
            return
    elif before is None or before.decode("utf-8-sig").strip() not in {
            starter.strip() for starter in (WAITING, pilot.STARTER, pilot.STARTER_DE, _INDEX, _INDEX_DE)}:
        return
    lines = ["# Project overview", "", "## Recent changes", ""]
    for item in reversed(data["articles"].values()):
        filename = item["path"].removeprefix(LOCAL_WIKI)
        if local_page(item["path"]):
            lines.append(f"- [{item['title']}]({filename}) · {item['lead']}")
    after = ("\n".join(lines) + "\n").encode()
    if len(after) > editor.MAX_PAGE:
        raise ValueError("Project overview is too large. Narrow the project scope.")
    if after != before:
        plan[pilot.INDEX] = before, after, 0o600
        data["overview"] = _digest(after)


def _renames(before, current, articles, changes):
    """Pair a vanished article source with one new file by content, notes or symbol names."""
    gone = [name for name in articles if name not in current and name in before]
    new = [name for name in changes if name not in before and name not in articles and not _TEST.search(name)]
    moved = {}
    for key in ("hash", "notes", "labels"):
        def value(entry):
            return entry.get(key) if key == "hash" else sorted(entry.get(key, []))
        for old in gone:
            wanted = value(before[old])
            if old in moved.values() or not wanted:
                continue
            # A single common name such as `main` cannot identify a renamed file.
            same = [name for name in new if name not in moved and value(current[name]) == wanted
                    and (key != "labels" or (Path(name).suffix == Path(old).suffix and (
                        len(wanted) > 1 or wanted[0] not in _COMMON_LABELS)))]
            twins = [name for name in gone if name not in moved.values() and value(before[name]) == wanted]
            if len(same) == 1 and len(twins) == 1:
                moved[same[0]] = old
    return moved


def _publish(root, data, current, changes):
    before = data["files"]
    articles = data["articles"]
    moved = _renames(before, current, articles, changes)
    for name, old in moved.items():
        # A renamed source keeps its page. Only the mapping and the cited path change.
        article = articles.pop(old)
        articles[name] = dict(article, lead=article["lead"].replace(f"`{old}`", f"`{name}`"))
    tests = [name for name in current if _TEST.search(name)]
    sources = [name for name in changes if not _TEST.search(name)]
    for name, article in articles.items():
        if name not in current:
            if name in before:
                sources.append(name)
            continue
        if name in changes:
            continue
        if any(test in changes and _matches(test, name, article["title"]) for test in tests) or (
                set(article["tests"]) - current.keys()):
            raw = _read(root, name)
            if _digest(raw) != current[name]["hash"]:
                raise ValueError("Source changed during scan")
            changes[name] = _extract(raw.decode("utf-8-sig"))
            sources.append(name)

    plan = {}
    paused = []
    # A curated explanation can cover several files. Leave it to the agent's
    # maintenance workflow instead of publishing a second page per file.
    curated = [p for p in pages(root) if p.get("credits") and not p.get("guide")] if sources else []
    for name in sources:
        article = articles.get(name, {})
        if not article and owners(curated, name):
            continue
        if name in current:
            topic = _describe(name, before.get(moved.get(name, name), {}), article, changes[name])
        else:
            topic = (article["title"], "This source is no longer visible to Quilt.", "", None)
        title, lead, *_ = topic
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80] or "changes"
        path = article.get("path", LOCAL_WIKI + slug + ".md")
        if not article and not local_page(path):
            path = LOCAL_WIKI + "change-" + pilot.fingerprint(name)[:8] + ".md"
        if not article and (path == pilot.INDEX or path in plan or _page(root, path) is not None):
            path = LOCAL_WIKI + slug + "-" + pilot.fingerprint(name)[:8] + ".md"
        if path == pilot.INDEX or not local_page(path):
            raise ValueError("Invalid automatic page")
        old = _page(root, path)
        if _digest(old) != article.get("hash"):
            # Restored, hand-edited or removed. Never take ownership again implicitly.
            paused.append(path)
            continue
        if name in current:
            related = [test for test in tests if _matches(test, name, title)][:3]
            body = _render(root, current, name, topic, related, changes)
        else:
            # Drop out-of-scope claims without guessing whether a file was
            # removed, excluded or made private. History retains the old page.
            related = []
            body = f"# {title}\n\n{lead} See Page history for the previous version.\n".encode()
        if body == old:
            continue
        plan[path] = old, body, 0o600
        revision = article.get("revision", 0) + 1
        articles.pop(name, None)
        articles[name] = dict(path=path, title=title, lead=lead, hash=_digest(body),
                              revision=revision, tests=related, line=topic[3],
                              note=name in current and topic in changes[name][0].values())
        data["last"] = dict(path=path, title=title, revision=revision, state="updated" if old else "created")
    if plan:
        _overview(root, data, plan)
    data["files"] = current
    if paused:
        data["last"] = {"state": "paused", "path": paused[0], "paths": paused}
    settings.check_private(root)
    commit_locked(root, plan, backup=bool(plan),
                  on_applied=lambda: _store(root, data))
    return _result(data)


def poll(root: Path) -> dict:
    """Scan only opted-in projects. Retry partial or concurrent scans on the next tick."""
    root = root.resolve(strict=True)
    if not is_local(root) or not settings.configured(root):
        return _result({})
    data = _load(root)
    if not data.get("enabled"):
        return _result(data)
    if _resumed(root, data):
        with project_lock(root):
            if _load(root) == data:
                data["last"] = {}
                _store(root, data)
    config = settings.load(root)
    current, changes = _scan(root, config, data["files"])
    if current == data["files"]:
        return _result(data)
    with project_lock(root):
        latest = _load(root)
        if latest != data or not is_local(root) or settings.load(root) != config:
            return _result(latest)
        return _publish(root, data, current, changes)
