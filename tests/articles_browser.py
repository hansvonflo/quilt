"""Optional reader checks. Run python -m tests.articles_browser with Playwright and Edge."""
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Thread

from quilt import editor, settings, web
from quilt.setup import configure


ARTICLE = """# Preparing a demonstration
<!-- quilt-section: Guides -->
<!-- quilt-credits: technical-writer, visual-designer, quality-reviewer -->

Gather your materials and check each step before the presentation.

[Names](#names--labels)

## Names & labels

~~~quilt-flow
Prepare | Select a topic
Illustrate | Sketch the steps
Review | Check the sources
Present | Share the guide
~~~

~~~quilt-flow
One step only
~~~

~~~quilt-flow
First <b>label</b>
Second <img src="/invalid">
~~~
"""


def verify(page, url):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("requestfailed", lambda req: errors.append(req.url))
    page.set_default_timeout(8_000)
    page.goto(url)
    summary = page.locator("#pages summary").filter(has_text="Guides")
    summary.focus()
    page.keyboard.press("ArrowLeft")
    link = page.locator('#pages a[title=".quilt/wiki/demo.md"]')
    assert not link.is_visible()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowDown")
    assert link.evaluate("node => node === document.activeElement")
    page.keyboard.press("ArrowLeft")
    assert summary.evaluate("node => node === document.activeElement")
    page.keyboard.press("ArrowUp")
    assert page.locator("#search:focus").count() == 1
    link.click()
    roles = page.locator("#paper .byline-role")
    roles.first.wait_for()
    assert roles.all_text_contents() == ["Technical Writer", "Visual Designer", "Quality Reviewer"]
    page.locator("#paper").get_by_role("link", name="Names").click()
    page.locator("#section-names-labels:focus").wait_for()
    diagrams = page.locator("#paper .quilt-flow")
    assert diagrams.count() == 2
    assert page.locator("#paper pre").inner_text() == "One step only"
    assert "First <b>label</b>" in diagrams.last.inner_text()
    assert not page.locator("article img, article b").count()

    replay = diagrams.first.locator("button")
    moving = "node => node.getAnimations({subtree:true}).some(a => a.playState === 'running')"
    replay.click()
    assert diagrams.first.evaluate(moving)
    page.emulate_media(reduced_motion="reduce")
    replay.wait_for(state="hidden")
    assert not diagrams.first.evaluate(moving)
    page.locator("#edit-page").click()
    content = page.locator("#edit-text")
    assert "quilt-credits" not in content.input_value()
    content.fill(content.input_value() + "\nA human correction.\n")
    content.press("Control+s")
    roles.nth(3).wait_for()
    assert roles.nth(3).inner_text() == "Human editor"

    for width in [1920, 1270, 1180, 940, 821, 820, 560, 390, 320]:
        page.set_viewport_size({"width": width, "height": 800})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), width
        layout = diagrams.first.locator("ol").evaluate("node => getComputedStyle(node).display")
        if width == 1270:
            assert layout == "flex"
        elif width == 390:
            assert layout == "block"

    # Enter must not activate the menu button when the closing drawer restores focus.
    page.set_viewport_size({"width": 510, "height": 910})
    for title in ("Preparing a demonstration", "Topic 9"):
        page.keyboard.press("Control+k")
        page.locator("#search:focus").wait_for()
        page.keyboard.type(title)
        page.locator('#pages[aria-busy="false"] a').first.wait_for()
        page.keyboard.press("Enter")
        page.locator("#paper").get_by_role("heading", name=title, exact=True).wait_for()
        assert page.locator("#menu").get_attribute("aria-expanded") == "false"
        assert not page.locator("#search").input_value()
    # Escape in the open drawer returns focus to the menu button; the page behind stays inert.
    for start in ("#search", '#pages a[title=".quilt/wiki/topic-3.md"]'):
        page.locator("#menu").click()
        assert page.evaluate("document.querySelector('main').inert")
        if start != "#search":
            page.locator(start).focus()
        page.keyboard.press("Escape")
        assert page.evaluate("document.activeElement.id") == "menu", start
        assert not page.evaluate("document.querySelector('main').inert")
    assert not errors, errors


def verify_search(page, url):
    """The server cannot cancel a search, so the reader runs one per project at a time."""
    held, queries = [], []
    page.set_default_timeout(5000)
    page.goto(url)
    page.locator("#paper article").wait_for()
    page.route("**/api/search*", lambda route: (held.append(route), queries.append(route.request.url)))
    page.locator("#search").focus()
    for key in "Top":
        page.keyboard.type(key)
        page.wait_for_timeout(300)
    assert len(queries) == 1, queries
    held.pop().continue_()
    page.wait_for_timeout(300)
    assert len(queries) == 2 and queries[-1].endswith("q=Top"), queries
    held.pop().continue_()
    page.locator('#pages[aria-busy="false"] a').first.wait_for()
    # Enter before any full-text result still opens the best title match.
    page.locator("#search").fill("Topic 9")
    page.keyboard.press("Enter")
    page.locator("#paper").get_by_role("heading", name="Topic 9", exact=True).wait_for()
    page.wait_for_timeout(300)
    for route in held:
        route.continue_()


def verify_routes(page, url):
    """Routes like #changes must not scroll to or focus an element with the same id."""
    page.set_viewport_size({"width": 1280, "height": 360})
    page.goto(url)
    page.locator("#paper article").wait_for()
    assert page.evaluate("['changes', 'status', 'home'].every(id => !document.getElementById(id))")
    page.evaluate("document.getElementById('side').scrollTop = 0")
    page.locator("#nav-changes").click()
    page.locator("#paper h1").filter(has_text="Changes").wait_for()
    assert page.evaluate("document.getElementById('side').scrollTop") == 0


def verify_watch(page, url):
    """A hidden window must not rescan the project every 1.6 s."""
    calls, watch = [], {}
    page.goto(url)
    page.locator("#paper article").wait_for()
    page.route("**/api/watch", lambda route: (calls.append(route.request.post_data_json["action"]),
                                              route.fulfill(json=watch)))
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable: true, get: () => true})")
    watch.update(page.evaluate("""() => {
      const project = projects.find(p => p.name === selectedProject);
      project.watch = {...project.watch, enabled: true};
      return project.watch;
    }"""))
    page.evaluate("watchProject()")
    page.wait_for_timeout(1900)
    assert calls == [], calls
    with page.expect_request("**/api/watch", timeout=1000):
        page.evaluate("""Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});
          document.dispatchEvent(new Event('visibilitychange'))""")
    while not calls:
        page.wait_for_timeout(20)
    assert calls[0] == "poll", calls


def verify_refresh(page, url):
    """Refresh starts its own scan, and a background update keeps keyboard focus."""
    def commit(title, minute):
        return {"id": f"{minute:08x}" * 5, "title": title, "time": f"2026-12-19T10:{minute:02d}:00Z", "paths": []}

    def activity(*items):
        return [{"name": "sample", "edits": [], "agents": [], "history": list(items)}]

    pending = []
    page.set_default_timeout(5000)
    page.route("**/api/activity*", lambda route: pending.append(route))
    page.goto(url + "#changes")
    while not pending:
        page.wait_for_timeout(20)
    pending.pop().fulfill(json=[])
    page.locator("#paper .empty").wait_for()
    page.evaluate("void poll()")
    while not pending:
        page.wait_for_timeout(20)
    with page.expect_request("**/api/activity*", timeout=2000):
        page.locator("#refresh").click()
    while len(pending) < 2:
        page.wait_for_timeout(20)
    old, new = pending
    pending.clear()
    old.fulfill(json=activity(commit("OLD SCAN", 1)))
    new.fulfill(json=activity(commit("NEW SCAN", 2)))
    page.locator("#paper summary").filter(has_text="NEW SCAN").wait_for()
    page.wait_for_function("() => !busy")
    assert not page.locator("#paper").get_by_text("OLD SCAN").count()

    page.locator("#paper summary").filter(has_text="NEW SCAN").focus()
    page.evaluate("void poll()")
    while not pending:
        page.wait_for_timeout(20)
    pending.pop().fulfill(json=activity(commit("NEW SCAN", 2), commit("LATER", 3)))
    page.locator("#paper summary").filter(has_text="LATER").wait_for()
    assert "NEW SCAN" in page.evaluate("document.activeElement.matches('summary') && document.activeElement.textContent")

    page.unroute("**/api/activity*")
    page.goto(url + "#status")
    button = page.locator('.status-filters button[data-key="unreviewed"]')
    button.focus()
    data = page.evaluate("get('status', {repo: 'sample'})")
    data["review"]["counts"]["unreviewed"] += 1
    page.route("**/api/status*", lambda route: route.fulfill(json=data))
    page.evaluate("poll()")
    page.locator(".status-filters strong").first.filter(has_text=str(data["review"]["counts"]["unreviewed"])).wait_for()
    assert page.evaluate("document.activeElement.dataset.key") == "unreviewed"


GERMAN = """# Überweisungsfreigabe
<!-- quilt-section: Abläufe -->

Diese Seite beschreibt die Freigabe.

![Fehlt](assets/fehlt.png)

~~~quilt-flow
Erfassung | Sammelauftrag mit Verwendungszweck
Prüfung | Plausibilitätsprüfung gegen Kreditorenstammdaten
Freigabe | Zweite Person bestätigt
Übermittlung | Versand an die Hausbank
Abstimmung | Kontoauszug wird zugeordnet
Archivierung | Revisionssichere Ablage
~~~

## Quellen

- `src/freigabe.py`

Ein später angehängter Satz.
"""


def verify_german(page, url, readonly):
    """A German project shows German reader texts, and text after the sources stays visible."""
    page.set_default_timeout(5000)
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(url)
    page.locator("#paper article").wait_for()
    assert page.locator(".search kbd").inner_text() == "Strg+K"
    page.locator("#paper .sub").filter(has_text="Fehlt · Medium nicht verfügbar").wait_for()
    assert page.get_by_text("Ein später angehängter Satz.").is_visible()
    assert page.locator(".quilt-flow").get_attribute("data-fit") == "stack"
    assert page.locator(".quilt-flow ol").evaluate("node => getComputedStyle(node).display") == "block"
    # The server cuts excerpts after removing comments. Arrows in the text must survive.
    excerpt = page.evaluate("snippet('…build --> test, dann Freigabe <!-- quilt-section: X -->prüfen…', 'freigabe').textContent")
    assert excerpt == "…build --> test, dann Freigabe prüfen…", excerpt

    page.locator("#versions").click()
    page.locator("#comparison .legend").wait_for()
    assert page.locator("#comparison .legend").inner_text().split("\n") == ["− Gesicherte Version", "+ Aktuelle Version"]
    option = page.locator("#comparison option").first.inner_text()
    assert option.endswith(" · Lokale Sicherung") and re.search(r"\.\d{4}, \d\d:\d\d:\d\d", option), option
    page.route("**/api/restore", lambda route: route.fulfill(status=409, json={"error": "changed"}))
    page.locator("#restore-version").click()
    page.locator("#restore-version").click()
    page.locator("#restore-status").filter(has_text="Die Seite hat sich geändert").wait_for()
    page.locator("#close").click()

    assert not page.evaluate("quiltHasUnsavedChanges()")
    page.locator("#edit-page").click()
    page.locator("#edit-text").press("End")
    page.locator("#edit-text").type(" Entwurf")
    assert page.evaluate("quiltHasUnsavedChanges()")
    page.locator("#discard-page").click()
    assert not page.evaluate("quiltHasUnsavedChanges()")

    page.route("**/api/watch", lambda route: route.fulfill(
        status=409, json={"error": "Incomplete source scan. Narrow the project scope and try again."}))
    page.locator("#watch-toggle").click()
    note = page.locator("#watch-note")
    note.filter(has_text="Quellen unvollständig erfasst").wait_for()
    assert "Neuer Versuch" not in note.inner_text()

    # A failed first load replaces the placeholder instead of standing beside the error.
    fresh = page.context.browser.new_page()
    fresh.route("**/api/page*", lambda route: route.abort())
    fresh.goto(url)
    fresh.locator("#alert").wait_for()
    assert not fresh.locator("#paper").inner_text().strip()
    fresh.close()

    # The server refuses restore without the edit permission. Do not offer it.
    readonly()
    page.reload()
    page.locator("#paper article").wait_for()
    assert not page.evaluate("reading.edit || projects[0].canImport")
    page.locator("#versions").click()
    page.locator("#comparison .legend").wait_for()
    assert page.locator("#restore").is_hidden()


def verify_feeds(page, url):
    """Hold the scan open so fast computers exercise slow navigation too."""
    pending = []
    page.route("**/api/activity*", lambda route: pending.append(route))
    page.route("**/api/status*", lambda route: pending.append(route))
    page.set_default_timeout(5000)
    page.goto(url)
    page.locator("#paper article").wait_for()
    loading = page.locator("#paper [role=status]")
    for link, title in [("#nav-changes", "Changes"), ("#dashboard", "Project status")]:
        with page.expect_request("**/api/" + ("activity*" if link == "#nav-changes" else "status*")):
            page.locator(link).click()
        loading.wait_for()
        assert page.locator("#paper h1").inner_text() == title
        assert page.title() == title + " · Quilt"
        assert not page.locator("#paper article").count()
        page.locator(link).click()
        page.evaluate("poll()")
        assert len(pending) == 1
        if link == "#nav-changes":
            pending.pop().fulfill(json=[])
            page.locator("#paper .empty").wait_for()
        else:
            pending.pop().fulfill(status=503, json={})
            page.locator("#alert").wait_for()
        assert not loading.count()
    # A failed load can recover on the next poll.
    page.unroute("**/api/status*")
    page.evaluate("poll()")
    page.locator("#paper .status-filters").wait_for()
    assert not page.locator("#alert").is_visible()
    # Leaving a slow request must not let it replace the next page.
    with page.expect_request("**/api/activity*"):
        page.locator("#nav-changes").click()
    loading.wait_for()
    page.locator("#project-home").click()
    page.locator("#paper article").wait_for()
    with page.expect_response("**/api/activity*"):
        pending.pop().fulfill(json=[])
    page.wait_for_load_state("networkidle")
    assert page.locator("#paper article").is_visible()


def read_only(root):
    config = settings.load(root)
    (root / settings.PATH).write_text(settings.encode({**config, "allow": ["read"]}), encoding="utf-8")


def main():
    from playwright.sync_api import sync_playwright

    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        root, german = Path(tmp, "sample").resolve(), Path(tmp, "beispiel").resolve()
        root.mkdir()
        german.mkdir()
        configure(root, standalone=True, local=True)
        editor.save(root, editor.edit(root, ".quilt/wiki/demo.md"), text=ARTICLE)
        for i in range(13):
            draft = editor.edit(root, f".quilt/wiki/topic-{i}.md")
            editor.save(root, draft, text=f"# Topic {i}\n<!-- quilt-section: Examples -->\n")
        configure(german, standalone=True, local=True, language="de")
        for text in (GERMAN.replace("Ein später angehängter Satz.\n", ""), GERMAN):
            editor.save(german, editor.edit(german, ".quilt/wiki/freigabe.md"), text=text)
        servers = [web.make_server({"sample": root}), web.make_server({"beispiel": german})]
        threads = [Thread(target=server.serve_forever, args=(.05,), daemon=True) for server, _ in servers]
        for thread in threads:
            thread.start()
        url, german_url = (address for _, address in servers)
        german_url += "#page?repo=beispiel&path=.quilt%2Fwiki%2Ffreigabe.md&anchor="
        try:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                verify(browser.new_page(reduced_motion="no-preference"), url)
                for check in (verify_feeds, verify_search, verify_routes, verify_watch, verify_refresh):
                    check(browser.new_page(reduced_motion="reduce"), url)
                verify_german(browser.new_page(reduced_motion="reduce"), german_url,
                              lambda: read_only(german))
            finally:
                browser.close()
        finally:
            for (server, _), thread in zip(servers, threads):
                server.shutdown()
                server.server_close()
                thread.join(2)


if __name__ == "__main__":
    main()
