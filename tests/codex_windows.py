r"""From PowerShell: python -I .\tests\codex_windows.py path\to\quilt.pyz [--classic]

Windows Codex app-server integration test. Only a disposable project is trusted.
No account, model turn, or hook approval. Local stdio transport only.
"""
import json
import os
from pathlib import Path
from queue import Queue
from shutil import which
import subprocess
import sys
import tempfile
import threading
import time


def check(package, base, *, classic=False):
    codex = which("codex.exe")
    if not codex:
        raise RuntimeError("Run from a terminal with codex.exe on PATH")
    project, home, scratch = base / "Film project", base / "codex home", base / "scratch"
    for folder in (project, home, scratch):
        folder.mkdir()
    keep = {"PATH", "SYSTEMROOT", "WINDIR", "PATHEXT", "COMSPEC", "SYSTEMDRIVE",
            "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROGRAMFILES",
            "PROGRAMFILES(X86)", "PROGRAMW6432", "PROGRAMDATA"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    offline = "http://127.0.0.1:0"
    env.update(HOME=str(base), USERPROFILE=str(base), CODEX_HOME=str(home),
               APPDATA=str(base / "appdata"), LOCALAPPDATA=str(base / "localappdata"),
               TEMP=str(scratch), TMP=str(scratch), NO_COLOR="1", QUILT_LIBRARY_DIR=str(base / "registry"),
               HTTP_PROXY=offline, HTTPS_PROXY=offline, ALL_PROXY=offline)
    if classic:
        # Only expose the isolated command to PATH lookup, never an older user installation.
        git = which("git")
        if not git or not (package.parent / "quilt.cmd").is_file():
            raise RuntimeError("Classic check requires Git and an installed quilt.cmd next to quilt.pyz")
        env["PATH"] = os.pathsep.join(map(str, (package.parent, Path(sys.executable).parent,
                                               Path(git).parent, Path(env["SYSTEMROOT"]) / "System32")))
        (project / ".codex").mkdir()
        (project / ".codex/config.toml").write_bytes(b"# Preserve this comment\n")
        (project / ".codex/hooks.json").write_bytes(b'{"hooks": {}}\n')
        for args in (["init", "-q"], ["add", ".codex"]):
            subprocess.run([git, *args], cwd=project, env=env, check=True, timeout=10)
    (project / "brief.md").write_bytes(b"# Sample film\n")
    (project / "docs").mkdir()
    (project / "docs" / "manual.md").write_bytes(b"# Manual\n")
    (project / "sample.gif").write_bytes(
        bytes.fromhex("47494638396101000100800000000000ffffff2c00000000010001000002024401003b"))
    (home / "config.toml").write_text(
        'check_for_update_on_startup = false\n'
        'model_provider = "offline"\n[model_providers.offline]\n'
        'name = "Offline test"\nbase_url = "http://127.0.0.1:0/v1"\n'
        '[analytics]\nenabled = false\n'
        f'[projects.{json.dumps(str(project))}]\ntrust_level = "trusted"\n', encoding="utf-8")
    mode = "--classic" if classic else "--local"
    page = "docs/index.md" if classic else ".quilt/wiki/index.md"
    subprocess.run([sys.executable, "-I", str(package), "init", mode, "--agent", "codex", "--register"],
                   check=True, cwd=project, env=env, stdout=subprocess.PIPE, timeout=15)
    rules = json.loads((project / ".codex/hooks.json").read_bytes())["hooks"]
    if classic:
        import tomllib
        server = tomllib.loads((project / ".codex/config.toml").read_text())["mcp_servers"]["quilt"]
        assert server == {"command": "quilt", "args": ["mcp", "--root", "."]}, server

    def simulate(event, target=None):
        # Exercise only the commands generated in the disposable project.
        command = rules[event][0]["hooks"][0]["command"]
        if classic:
            assert command == "quilt hook codex"
            command = [env["COMSPEC"], "/d", "/c", command]
        payload = {"cwd": str(project), "hook_event_name": event}
        if target:
            payload.update(tool_name="apply_patch", tool_input={"command": "*** Update File: " + target})
        result = subprocess.run(command, cwd=project, env=env, input=json.dumps(payload).encode(),
                                stdout=subprocess.PIPE, check=True, timeout=5)
        if result.stdout:
            return json.loads(result.stdout)["hookSpecificOutput"]

    assert "bootstrap" in simulate("SessionStart")["additionalContext"]
    assert simulate("PreToolUse", page)["permissionDecision"] == "deny"
    subprocess.run([codex, "--version"], check=True, env=env, cwd=project, timeout=15)
    proc = subprocess.Popen([codex, "app-server", "--stdio"], cwd=project, env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8")
    replies = Queue()

    def pump():
        for line in proc.stdout:
            replies.put(json.loads(line))
        replies.put(None)

    def send(method, key=None, **params):
        packet = {"jsonrpc": "2.0", "method": method, "params": params}
        if key is not None:
            packet["id"] = key
        proc.stdin.write(json.dumps(packet) + "\n")
        proc.stdin.flush()
        if key is None:
            return
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            reply = replies.get(timeout=max(0.1, deadline - time.monotonic()))
            if reply is None:
                raise RuntimeError("Codex exited early")
            if reply.get("id") == key:
                if "error" in reply:
                    raise RuntimeError(f"{method} error {reply['error']}")
                return reply["result"]
        raise TimeoutError(method)

    threading.Thread(target=pump, daemon=True).start()
    try:
        hello = send("initialize", 1, clientInfo={"name": "quilt-local-check", "version": "1.0.0"},
                     capabilities={"experimentalApi": True})
        assert Path(hello["codexHome"]).resolve() == home
        send("initialized")
        config = send("config/read", 2, cwd=str(project))
        assert "quilt" in config["config"]["mcp_servers"]
        hooks = send("hooks/list", 3, cwds=[str(project)])["data"][0]["hooks"]
        found = {h["eventName"]: h["trustStatus"] for h in hooks if h["source"] == "project"}
        print("Project hooks", found, flush=True)
        assert {"sessionStart", "userPromptSubmit", "preToolUse", "postToolUse"} <= found.keys()
        assert set(found.values()) == {"untrusted"}
        thread = send("thread/start", 4, cwd=str(project), ephemeral=True, sandbox="workspace-write")
        tid = thread["thread"]["id"]
        result = send("mcpServerStatus/list", 5, serverName="quilt", threadId=tid)
        server, = result["data"]
        if server.get("toolsError"):
            raise RuntimeError(server["toolsError"])
        print("Quilt tools", sorted(server["tools"]), flush=True)
        assert set(server["tools"]) == {"quilt_read", "quilt_theme", "quilt_assets", "quilt_check",
                                       "quilt_edit", "quilt_search", "quilt_save", "quilt_project",
                                       "quilt_status", "quilt_work", "quilt_template", "quilt_review",
                                       "quilt_dependencies", "quilt_context", "quilt_guide",
                                       "quilt_plan", "quilt_publish", "quilt_compare"}
        response = send("mcpServer/tool/call", 6, threadId=tid, server="quilt",
                        tool="quilt_project", arguments={})
        if response.get("isError"):
            raise RuntimeError(response)
        payload = json.loads(response["content"][0]["text"])
        assert payload["storage"] == mode.removeprefix("--")
        assert "brief.md" in [item["path"] for item in payload["changes"]]
        assert payload["review"] and payload["instructions"]
        def tool(key, name, **args):
            reply = send("mcpServer/tool/call", key, threadId=tid, server="quilt",
                         tool="quilt_" + name, arguments=args)
            if reply.get("isError"):
                raise RuntimeError(reply["content"][0]["text"])
            return json.loads(reply["content"][0]["text"])

        guide = tool(26, "guide")
        assert "quilt_publish" in guide["workflow"] and guide["roles"] and "sources" in guide["article"]
        assert tool(27, "guide", role="technical-writer")["skill"].startswith("---\nname: quilt-technical-writer")
        asset = tool(7, "assets", source="sample.gif")["path"]
        theme = tool(8, "theme", theme={"name": "Short film", "style": "editorial", "logo": asset})
        assert theme["logo"] == asset
        draft = tool(9, "edit", path=page)
        content = f"# Film\n<!-- quilt: brief.md -->\n\nOpening scene\n\n![Still]({asset})\n"
        if classic:
            content += "\n[Manual](manual.md)\n"
        tool(10, "save", draft=draft["draft"], text=content)
        assert tool(11, "read", path=page)["text"] == content
        assert tool(12, "search", query="scene")["pages"][0]["path"] == page
        report = tool(13, "check", reviewed=payload["review"])
        assert report["changeCount"] == 0 and not report["issues"], report
        assert simulate("UserPromptSubmit") is None
        (project / "brief.md").write_bytes(b"# Sample film\n\nNew ending.\n")
        assert "unreviewed" in simulate("UserPromptSubmit")["additionalContext"]
        assert page in simulate("PostToolUse", "brief.md")["additionalContext"]
        print("PASS. All four generated commands handled simulated hook events.")
        changed = tool(14, "project")
        assert changed["affectedPages"][0]["doc"] == page
        revision = tool(15, "edit", path=page)
        assert revision["text"] == content
        tool(16, "save", draft=revision["draft"], text=content.replace("Opening scene", "New ending"))
        assert tool(17, "search", query="ending")["total"] == 1
        assert tool(18, "check", reviewed=changed["review"])["changeCount"] == 0
        assert (project / "docs" / "manual.md").read_bytes() == b"# Manual\n"
        assert not (project / ".claude").exists()
        assert tool(19, "context", query="ending")["pages"][0]["path"] == page
        assert "quilt-record" in tool(20, "template", kind="decision")["text"]
        assert tool(21, "dependencies")["dependencies"] == []
        assert tool(22, "work")["jobs"] == []
        proof = tool(23, "review", path=page)
        assert tool(24, "review", path=page, token=proof["token"])["state"] == "verified"
        assert tool(25, "status")["review"]["counts"]["verified"] == 1
        sources = {item["path"]: item for item in tool(28, "plan")["files"]}
        assert sources["brief.md"]["lines"] == 3, sources
        article = page.replace("index.md", "ending.md")
        cited = {"title": "Ending", "section": "Story", "summary": "The film closes with a new ending.",
                 "body": "The brief describes the ending.", "roles": ["technical-writer"], "related": [page],
                 "sources": [{"path": "brief.md", "line": 3, "hash": sources["brief.md"]["hash"]}]}
        published = tool(29, "publish", draft=tool(30, "edit", path=article)["draft"], article=cited)
        assert published["path"] == article and published["citations"] == 1, published
        assert "- `brief.md:3`" in tool(31, "read", path=article)["text"]
        claims = {item["claim"]: item["status"] for item in tool(32, "compare", path=article)["claims"]}
        assert claims.get("brief.md:3") == "matched", claims
        print("PASS. All eighteen tools worked across initial setup, review, change, update and authoring.")
        test_reader(package, project, env, page, classic)
        test_library(package, project, env, page, mode)
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=6)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)
        time.sleep(1)  # Allow Windows to release helper handles before temp cleanup.


def test_reader(package, project, env, page, classic):
    from urllib.parse import urlencode
    from urllib.request import build_opener, ProxyHandler

    opener = build_opener(ProxyHandler({}))
    reader = subprocess.Popen([sys.executable, "-I", str(package), "open", "--no-browser"],
                              cwd=project, env=env, stdout=subprocess.PIPE, encoding="utf-8")
    try:
        url = reader.stdout.readline().strip().split()[-1]
        assert url.startswith("http://127.0.0.1:")
        with opener.open(url, timeout=5) as response:
            assert b"app.js" in response.read()

        def endpoint(name, **args):
            location = url + "api/" + name + "?" + urlencode({"repo": project.name, **args})
            with opener.open(location, timeout=5) as response:
                return json.load(response)

        assert endpoint("index")[0]["theme"]["style"] == "editorial"
        assert "New ending" in endpoint("page", path=page)["text"]
        assert "Opening scene" in endpoint("history", path=page)["versions"][0]["text"]
        if not classic:
            assert not endpoint("activity")[0]["pending"]
        assert endpoint("status")["review"]["counts"]["verified"] == 1
        print("PASS. Installed reader serves the MCP wiki and its previous version.")
    finally:
        reader.terminate()
        reader.wait(timeout=5)


def test_library(package, project, env, page, mode):
    from urllib.request import build_opener, ProxyHandler, Request
    from urllib.parse import urlsplit, urlencode

    client = build_opener(ProxyHandler({}))
    proc = subprocess.Popen([sys.executable, "-I", "-B", str(package), "desktop"],
                            cwd=project, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        url = proc.stdout.readline().decode().strip()
        assert url.startswith("http://127.0.0.1:")
        origin = "http://" + urlsplit(url).netloc

        def request(path, action=None, **args):
            req = Request(url + path)
            if action:
                req.add_header("Origin", origin)
                req.add_header("Content-Type", "application/json")
                req.add_header("X-Quilt-Action", action)
                req.data = json.dumps(args).encode()
            with client.open(req, timeout=5) as response:
                return json.load(response)

        entry, = request("api/projects")["projects"]
        assert Path(entry["path"]) == project
        assert entry["name"] == "Short film" and entry["available"]
        relative = request("api/open", "open", id=entry["id"])["url"]
        assert request(relative + "api/index")[0]["library"] == "../../"
        article = request(relative + "api/page?" + urlencode({"repo": project.name, "path": page}))
        assert "New ending" in article["text"]
        request("api/forget", "forget", id=entry["id"])
        assert not request("api/projects")["projects"]
        assert (project / page).exists()
        subprocess.run([sys.executable, "-I", str(package), "init", mode, "--register"],
                       check=True, cwd=project, env=env, stdout=subprocess.PIPE, timeout=15)
        assert request("api/projects")["projects"][0]["id"] == entry["id"]
    finally:
        proc.stdin.close()
        try:
            assert proc.wait(timeout=5) == 0
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)
            raise
    print("PASS. Installed desktop library opens the MCP wiki, forgets only its pointer, detects "
          "the next registration and shuts down with the window.")


if __name__ == "__main__":
    if len(sys.argv) != 2 and not (len(sys.argv) == 3 and sys.argv[2] == "--classic"):
        raise SystemExit(__doc__)
    archive = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="Quilt MCP ") as tmp:
        check(archive, Path(tmp).resolve(), classic="--classic" in sys.argv[2:])
