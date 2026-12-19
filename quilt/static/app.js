"use strict";

const $ = selector => document.querySelector(selector);
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const paper = $("#paper");
const query = $("#search");
const historyDialog = $("#history");
const pageEditor = $("#page-editor");
const importDialog = $("#import-dialog");
let projects = [], generation = 0, lastFeed = "", busy = false;
let reading = null, syncing = false;
let selectedProject, searchTimer, searchRequest = 0;
let german = false, focusState = "";
const t = (en, de) => german ? de : en;

async function get(name, data = {}) {
  const response = await fetch("api/" + name + "?" + new URLSearchParams(data), {cache: "no-store"});
  if (!response.ok) throw Error("Unavailable");
  return response.json();
}
// Share only in-flight scans. A completed scan cannot certify a later revision.
// Refresh starts its own scan: one already running may predate the click.
const scans = new Map();
function feed(repo = null, fresh = false) {
  if (fresh || !scans.has(repo)) {
    const request = (repo === null ? get("activity") : get("status", {repo})).finally(() => {
      if (scans.get(repo) === request) scans.delete(repo);
    });
    scans.set(repo, request);
  }
  return scans.get(repo);
}
function message(text = "") {
  $("#alert").hidden = !text;
  $("#alert").textContent = text;
}
function liveStatus(text = "") {
  let label = $("#live-status");
  if (!label && text) {
    label = el("span");
    label.id = "live-status";
    label.setAttribute("role", "status");
    $("#refresh").before(label);
  }
  if (label) {
    label.hidden = !text;
    label.textContent = text;
  }
}
const narrow = matchMedia("(max-width:820px)");
function toggleMenu(on) {
  document.body.classList.toggle("menu", on);
  $("#shade").hidden = !on;
  $("#menu").setAttribute("aria-expanded", String(on));
  // Keep Tab inside the open drawer. The shade stays reachable as its close button.
  $("main").inert = on && narrow.matches;
  if (on) query.focus();
  else if ($("#side").contains(document.activeElement) && narrow.matches) $("#menu").focus();
}
narrow.addEventListener("change", () => { if (!narrow.matches) toggleMenu(false); });
let scanId = 0, scanning = false;
function watchDisplay(project, path) {
  const box = $("#watch"), info = project?.watch, tag = $("#publication");
  tag.hidden = true;
  box.hidden = !info;
  if (!info) return;
  const paused = info.state === "paused", on = info.enabled;
  box.dataset.state = paused ? "paused" : on ? "active" : "off";
  $("#watch-label").textContent = paused ? t("Needs attention","Bitte prüfen") :
    on ? t("Watching locally","Lokal aktiv") : t("Auto updates off","Automatik aus");
  $("#watch-note").textContent = paused ? info.message || t("Check project settings.","Einstellungen prüfen.") :
    on ? info.sources + t(" source files"," Quelldateien") : t("Pages stay on this device.","Seiten bleiben auf diesem Gerät.");
  const control = $("#watch-toggle");
  control.textContent = on ? t("Pause","Anhalten") : t("Watch","Starten");
  control.title = on ? t("Pause automatic updates","Automatische Updates anhalten") :
    t("Track changes to this project and write local pages","Änderungen in diesem Projekt lokal dokumentieren");
  if (info.path && (path === info.path || path === ".quilt/wiki/index.md") && !paused &&
      !pageIn(project.name,path)?.credits?.includes("human")) {
    tag.textContent = info.revision > 1 ? t("Auto-updated","Aktualisiert") + " · v" + info.revision :
      t("Auto-written","Automatisch erstellt");
    tag.hidden = false;
  }
}
async function watchProject(action = "poll") {
  const project = projects.find(p => p.name === selectedProject);
  // A hidden window skips polls. visibilitychange runs one as soon as it shows again.
  if (!project?.watch || (action === "poll" &&
      (scanning || document.hidden || importDialog.open || !project.watch.enabled))) return;
  if (action === "enable" && !window.confirm(t("Watch this project's source files and write changes to its Local wiki?",
    "Quelldateien dieses Projekts beobachten und Änderungen ins lokale Wiki schreiben?"))) return;
  // A deliberate Pause must win even when a background scan is in flight.
  const request = ++scanId;
  scanning = true;
  const button = $("#watch-toggle");
  if (action !== "poll") button.disabled = true;
  try {
    const response = await fetch("api/watch", {method:"POST",
      headers:{"Content-Type":"application/json","X-Quilt-Action":"watch"},
      body:JSON.stringify({repo:project.name,action})});
    if (!response.ok) throw {reason: (await response.json().catch(() => ({}))).error};
    const next = await response.json();
    if (request !== scanId || selectedProject !== project.name || !projects.includes(project)) return;
    if (JSON.stringify(project.watch) === JSON.stringify(next)) return;
    const toggled = project.watch.enabled !== next.enabled;
    project.watch = next;
    watchDisplay(project,reading?.path);
    if (toggled && reading?.starter) await show(true);
    else await syncWiki();
  } catch (error) {
    if (request === scanId && selectedProject === project.name) {
      // Only an enabled project keeps polling, so only then is there a retry to promise.
      const known = {
        "Check folder access and project settings.":t("Check folder access and project settings.","Ordnerzugriff und Projekteinstellungen prüfen."),
        "Incomplete source scan. Narrow the project scope and try again.":t("Incomplete source scan. Narrow the project scope and try again.",
          "Quellen unvollständig erfasst. Projektumfang eingrenzen und erneut versuchen."),
        "Project overview is too large. Narrow the project scope.":t("Project overview is too large. Narrow the project scope.",
          "Projektübersicht zu groß. Projektumfang eingrenzen."),
        "Set up a Local wiki first.":t("Set up a Local wiki first.","Zuerst ein lokales Wiki einrichten."),
        "Git already tracks private .quilt/ files. Review the index before setup.":t(
          "Git already tracks private .quilt/ files. Review the index before setup.",
          "Git verfolgt bereits private .quilt/-Dateien. Index vor der Einrichtung prüfen."),
        "Select a Local project.":t("Select a Local project.","Ein lokales Projekt auswählen.")
      };
      const reason = typeof error?.reason === "string" && error.reason ? known[error.reason] || error.reason :
        t("Check folder access.","Zugriff prüfen.");
      const retry = project.watch.enabled ? " " + t("Retrying…","Neuer Versuch …") : "";
      project.watch = {...project.watch,state:"paused",message:reason + retry};
      watchDisplay(project);
    }
  } finally {
    if (request === scanId) { scanning = false; button.disabled = false; }
  }
}
$("#watch-toggle").onclick = () => watchProject(
  projects.find(p => p.name === selectedProject)?.watch?.enabled ? "disable" : "enable");
const route = (repo, path, anchor = "") => "#page?" + new URLSearchParams({repo, path, anchor});
const pageIn = (name, path) => projects.find(r => r.name === name)?.pages.find(p => p.path === path);
function pageLink(repo, path, title) {
  const a = el("a", title ?? pageIn(repo, path)?.title ?? path);
  a.href = route(repo, path);
  return a;
}
const projectName = p => p?.theme?.name || p?.name || "Quilt";
const homePage = p => p?.pages.find(page => page.path === ".quilt/wiki/index.md") ?? p?.pages[0];
function assetPath(value) {
  let path;
  try { path = decodeURIComponent(value); } catch { return ""; }
  path = path.replace(/^\.\//, "");
  if (!/^(?:\.quilt\/)?assets\/[^/\\:?#]+\.(?:png|jpe?g|webp|gif|mp4|webm|mp3|wav|ogg)$/i.test(path)) return "";
  return path;
}
const assetURL = (repo, path) => "api/asset?" + new URLSearchParams({repo, path});

function appearance(repo) {
  const project = projects.find(p => p.name === repo) ?? projects.find(p => p.name === selectedProject)
    ?? projects.find(p => p.pages.length) ?? projects[0];
  if (!project) return;
  selectedProject = project.name;
  german = project.language === "de";
  $("#import-pages").hidden = !project.canImport;
  $("#dashboard").hidden = !!project.docsOnly;
  $("#nav-changes").hidden = !!project.docsOnly;
  watchDisplay(project,reading?.repo === project.name ? reading.path : undefined);
  document.documentElement.lang = german ? "de" : "en";
  for (const [selector,en,de] of [
    ["#dashboard","Project status","Projektstatus"],["#nav-changes","Changes","Änderungen"],
    ["#import-pages","Import pages","Seiten importieren"],
    ["#library","Back to projects","Zur Projektliste"],["#overview","Overview","Übersicht"],
    ["#versions span","Page history","Seitenverlauf"],["#history-title","Page history","Seitenverlauf"],
    ["#snapshots","Saved versions","Gesicherte Versionen"],["#commits","Git & activity","Git und Aktivität"],
    ["#cancel","Cancel","Abbrechen"],["#edit-page span","Edit","Bearbeiten"],
    ["#edit-title","Edit page","Seite bearbeiten"],["#save-page","Save","Speichern"],
    ["#discard-page","Cancel","Abbrechen"],["#edit-copy","Copy draft","Entwurf kopieren"]
  ]) $(selector).lastChild.textContent = t(en,de);
  query.placeholder = t("Search pages","Seiten durchsuchen");
  query.setAttribute("aria-label",query.placeholder);
  $(".search kbd").textContent = t("Ctrl+K","Strg+K");
  if ($("#loading")) $("#loading").textContent = t("Loading pages…","Seiten werden geladen …");
  $("#projects").setAttribute("aria-label",t("Switch project","Projekt wechseln"));
  $("#pages").setAttribute("aria-label",t("Wiki pages","Wiki-Seiten"));
  $("#outline").setAttribute("aria-label",t("On this page","Auf dieser Seite"));
  $("#refresh").title = t("Refresh","Aktualisieren");
  $("#versions").title = t("Page history","Seitenverlauf");
  $("#edit-page").title = t("Edit page","Seite bearbeiten");
  for (const id of ["#versions","#refresh","#edit-page"]) $(id).setAttribute("aria-label",$(id).title);
  $(".brand").lastChild.textContent = "Quilt · " + (project.local ? "Local" : "Classic");
  $("#library").hidden = project.library !== "../../";
  const selector = $("#projects"), theme = project.theme || {}, name = projectName(project);
  selector.replaceChildren(...projects.map(p => {
    const alias = projectName(p) === p.name ? "" : " (" + p.name + ")";
    const label = projectName(p) + alias + (p.missing ? t(" · unavailable"," · nicht verfügbar") : "");
    return new Option(label, p.name, false, p === project);
  }));
  $("#switch").hidden = projects.length < 2;
  $("#project").classList.toggle("multiple",projects.length > 1);
  $("#project-home").tabIndex = projects.length > 1 ? -1 : 0;
  $("#project-name").textContent = name;
  // A smaller font lets long compounds like "Zahlungsverkehrsabstimmung" fit the rail more often.
  $("#project-home").classList.toggle("long", name.split(/\s+/).some(word => word.length > 17));
  $("#project-home").href = route(project.name, homePage(project)?.path || "");
  $("#project-home").title = name;
  $("#description").textContent = theme.description || "";
  $("#description").hidden = !theme.description;
  const logo = $("#logo"), mark = $("#monogram"), path = assetPath(theme.logo);
  mark.textContent = Array.from(name.trim())[0]?.toUpperCase() || "Q";
  logo.hidden = !path;
  mark.hidden = !!path;
  if (path) {
    logo.onerror = () => { logo.hidden = true; mark.hidden = false; };
    const url = assetURL(project.name, path);
    if (logo.getAttribute("src") !== url) logo.src = url;
  } else logo.removeAttribute("src");
  document.body.dataset.style = ["editorial","classic"].includes(theme.style) ? theme.style : "modern";
}

function snippet(text, term) {
  const label = el("small", undefined, "snippet");
  // The server removes comments before it cuts an excerpt. Arrows such as "a --> b" are text.
  text = text.replace(/<!--[\s\S]*?-->/g,"").replace(/^(…?)\s*#+\s+/,"$1").trim();
  const index = text.toLowerCase().indexOf(term);
  if (index < 0) label.textContent = text;
  else label.append(text.slice(0,index), el("mark", text.slice(index,index+term.length)), text.slice(index+term.length));
  return label;
}

// The server cannot cancel a search. Run one per project and let the newest query wait.
const lanes = new Map();
function searchIn(repo, q) {
  let lane = lanes.get(repo);
  if (!lane) lanes.set(repo, lane = {});
  lane.waiting?.(null);
  const result = new Promise(resolve => { lane.waiting = resolve; lane.q = q; });
  if (!lane.running) (async () => {
    lane.running = true;
    while (lane.waiting) {
      const resolve = lane.waiting, params = new URLSearchParams({repo, q:lane.q});
      lane.waiting = null;
      try {
        const response = await fetch("api/search?" + params, {cache:"no-store"});
        resolve(response.ok ? new Map((await response.json()).results.map(item => [item.path, item.snippet])) : null);
      } catch { resolve(null); /* Older readers keep index search. */ }
    }
    lane.running = false;
  })();
  return result;
}

// Show index matches immediately, then merge in body matches from the local reader.
function sidebar(current, path, results = null) {
  const term = query.value.trim(), search = term.toLowerCase();
  const nav = $("#pages");
  const focused = nav.contains(document.activeElement) && document.activeElement.href;
  nav.replaceChildren();
  nav.setAttribute("aria-busy", String(!!search && !results));
  if (!results) {
    clearTimeout(searchTimer);
    const ticket = ++searchRequest;
    if (search) {
      searchTimer = setTimeout(async () => {
        const found = new Map();
        await Promise.all(projects.filter(p => p.pages.length).map(async p => {
          const body = await searchIn(p.name, term);
          if (body) found.set(p.name, body);
        }));
        if (ticket === searchRequest) sidebar(current, path, found);
      }, 220);
    }
  }
  if (location.hash === "#changes") $("#nav-changes").setAttribute("aria-current","page");
  else $("#nav-changes").removeAttribute("aria-current");
  if (location.hash === "#status") $("#dashboard").setAttribute("aria-current","page");
  else $("#dashboard").removeAttribute("aria-current");
  const active = projects.find(p => p.name === selectedProject);
  const home = active?.local && active.pages.find(p => p.path === ".quilt/wiki/index.md");
  const overview = $("#overview");
  overview.hidden = !home || !!search;
  if (home) overview.href = route(active.name, home.path);
  if (home && home.path === path && active.name === current) overview.setAttribute("aria-current","page");
  else overview.removeAttribute("aria-current");
  for (const project of projects) {
    if (!search && project.name !== selectedProject) continue;
    const body = results?.get(project.name);
    let matches = project.pages.filter(p => body?.has(p.path) ||
      [p.title, p.path, project.name, projectName(project), p.group, ...p.covers, ...(p.sections ?? [])]
        .join(" ").toLowerCase().includes(search));
    if (home && !search) {
      matches = matches.filter(p => p !== home);
      if (!matches.length) continue;
    }
    if (search && !body) {
      // Enter can arrive before full-text search finishes.
      matches.sort((a,b) => Number(b.title.toLowerCase().includes(search)) - Number(a.title.toLowerCase().includes(search)));
    }
    if (body) {
      const rank = new Map(Array.from(body.keys(),(key,i)=>[key,i]));
      matches.sort((a,b)=>(rank.get(a.path)??body.size)-(rank.get(b.path)??body.size));
    }
    if (search && !matches.length) continue;
    if (search || !matches[0]?.group) nav.append(el("h2", search ? projectName(project) : t("Pages","Seiten")));
    if (project.missing) nav.append(el("div", t("Folder unavailable","Ordner nicht verfügbar"), "sub"));
    else if (!matches.length) nav.append(el("div", t("No pages yet","Noch keine Seiten"), "sub"));
    const groups = new Map();
    for (const page of matches) {
      const row = pageLink(project.name, page.path, page.title);
      const section = search && page.sections?.find(s => s.toLowerCase().includes(search));
      if (section && !page.title.toLowerCase().includes(search)) {
        row.textContent += " › " + section;
        row.href = route(project.name, page.path, slug(section));
      }
      row.className = "side-link";
      if (body?.get(page.path)) {
        const text = el("span",row.textContent);
        text.append(snippet(body.get(page.path), search));
        row.replaceChildren(text);
      }
      row.prepend($("#file-icon").content.cloneNode(true));
      row.title = page.path;
      const active = current === project.name && page.path === path;
      if (active) row.setAttribute("aria-current", "page");
      if (!search && page.group && project.pages.length < 14) {
        if (!groups.has(page.group)) {
          groups.set(page.group, null);
          nav.append(el("h2", page.group));
        }
        nav.append(row);
        continue;
      }
      if (search || !page.group) {
        nav.append(row);
        continue;
      }
      if (!groups.has(page.group)) {
        const group = el("details"), summary = el("summary");
        group.dataset.key = JSON.stringify([project.name, page.group]);
        summary.append(el("span", page.group));
        group.append(summary);
        groups.set(page.group, group);
        nav.append(group);
      }
      const group = groups.get(page.group);
      if (active) group.open = true;
      group.append(row);
    }
    for (const group of groups.values()) {
      if (group) group.firstElementChild.append(el("small", group.childElementCount - 1));
    }
  }
  if (!nav.childNodes.length && (search || !home)) nav.append(el("div", search && !results ? t("Searching…","Suche läuft …") :
    results && !results.size && projects.some(p => p.pages.length) ? t("Full-text search unavailable.","Volltextsuche nicht verfügbar.") :
    t("No matching pages","Keine passenden Seiten"), "sub"));
  QuiltArticles.navigation(nav, !!search);
  if (focused && results) [...nav.querySelectorAll("a")].find(a => a.href === focused)?.focus();
}
function target() {
  const first = projects.find(r => r.pages.length) ?? projects[0];
  if (location.hash === "#changes" || location.hash === "#status") return {};
  if (!location.hash.startsWith("#page?")) {
    if (reading?.hash === location.hash) return {repo:reading.repo, path:reading.path};
    return {repo:first?.name, path:homePage(first)?.path};
  }
  const dest = Object.fromEntries(new URLSearchParams(location.hash.slice(6)));
  if (!dest.path) dest.path = homePage(projects.find(r => r.name === dest.repo))?.path;
  return dest;
}
function breadcrumb(...parts) {
  $("#crumb").replaceChildren(...parts.map(s => el("span", s)));
}
function pageCrumb(project, page) {
  const overview = project.local && page.path === ".quilt/wiki/index.md";
  breadcrumb(page.group || projectName(project),overview ? t("Overview","Übersicht") : page.title);
}
function slug(s) {
  return s.toLowerCase().trim().replace(/[^\p{L}\d _-]/gu, "").replace(/\s+/g, "-");
}
function internalLink(href, repo, path) {
  if (href === "#changes" || href === "#status") return href;
  const [ref, anchor] = href.split("#");
  let dest = path;
  try {
    if (ref.startsWith("quilt:")) {
      const parts = decodeURIComponent(ref.slice(6)).split("/");
      repo = parts.shift();
      dest = parts.join("/");
    } else if (ref) {
      const parts = ref.startsWith("/") || ref.startsWith(".quilt/wiki/") ? [] : path.split("/").slice(0, -1);
      for (const part of decodeURIComponent(ref).split("/")) {
        if (part === "..") parts.pop();
        else if (part && part !== ".") parts.push(part);
      }
      dest = parts.join("/");
    }
    if (pageIn(repo, dest)) return route(repo, dest, anchor ? decodeURIComponent(anchor) : "");
  } catch { /* malformed link, render as plain text */ }
  return "";
}

function media(token, repo) {
  const path = assetPath(token.href);
  if (!path || !projects.find(p => p.name === repo)?.configured) return el("span", token.text || t("Image","Bild"));
  const tag = /\.(mp4|webm)$/i.test(path) ? "video" : /\.(mp3|wav|ogg)$/i.test(path) ? "audio" : "img";
  const item = el(tag, undefined, "asset");
  if (tag === "img") {
    item.alt = token.text;
    item.loading = "lazy";
  } else {
    item.controls = true;
    item.preload = "metadata";
    item.setAttribute("aria-label", token.text || path);
  }
  if (token.title) item.title = token.title;
  item.onerror = () => item.replaceWith(el("span", (token.text || path) + " · " + t("Media unavailable","Medium nicht verfügbar"), "sub"));
  item.src = assetURL(repo, path);
  return item;
}

// Only consume Marked's tokens. Never evaluate embedded HTML, CSS, or remote images.
function renderMarkdown(raw, repo, path) {
  const article = el("article");
  const headings = new Map();
  function write(parent, tokens) {
    for (const t of tokens || []) {
      const add = (kind, text) => {
        const node = el(kind, text);
        parent.append(node);
        return node;
      };
      const rich = kind => {
        const node = add(kind);
        if (t.tokens) write(node, t.tokens);
        else node.textContent = t.text || "";
        return node;
      };
      switch (t.type) {
        case "space": break;
        case "heading": {
          const h = rich("h" + t.depth);
          const base = slug(h.textContent);
          const n = headings.get(base) || 0;
          headings.set(base, n + 1);
          h.id = "section-" + base + (n ? "-" + n : "");
          break;
        }
        case "paragraph": rich("p"); break;
        case "blockquote": case "strong": case "em": case "del": rich(t.type); break;
        case "hr": case "br": add(t.type); break;
        case "text": case "escape":
          if (t.tokens) write(parent, t.tokens);
          else parent.append(document.createTextNode(t.text));
          break;
        case "code": {
          const flow = t.lang === "quilt-flow" && QuiltArticles.flow(t.text);
          if (flow) parent.append(flow);
          else add("pre", t.text);
          break;
        }
        case "codespan": add("code",t.text); break;
        case "link": {
          const ext = /^https?:\/\//i.test(t.href);
          const asset = projects.find(p => p.name === repo)?.configured && assetPath(t.href);
          const url = ext ? "" : asset ? assetURL(repo, asset) : internalLink(t.href,repo,path);
          const node = rich(url ? "a" : "span");
          if (url) node.href = url;
          if (asset) { node.target = "_blank"; node.rel = "noopener noreferrer"; }
          if (!url) node.title = t.href;
          break;
        }
        case "image": parent.append(media(t, repo)); break;
        case "list": {
          const list = add(t.ordered ? "ol" : "ul");
          if (t.ordered) list.start = t.start;
          for (const item of t.items) {
            const li = el("li");
            list.append(li);
            write(li, item.tokens);
          }
          break;
        }
        case "checkbox": parent.append(document.createTextNode(t.checked ? "☑ " : "☐ ")); break;
        case "table": {
          const frame = add("div");
          frame.className = "table";
          const table = el("table");
          frame.append(table);
          for (const [i,row] of [t.header,...t.rows].entries()) {
            const tr = el("tr");
            table.append(tr);
            for (const item of row) {
              const cell = el(i ? "td" : "th");
              write(cell,item.tokens);
              tr.append(cell);
            }
          }
          break;
        }
        case "html": break;
        default: parent.append(document.createTextNode(t.text || ""));
      }
    }
  }
  write(article, marked.lexer(raw.replace(/^\uFEFF/, "")));

  // Keep the original heading IDs so links in existing Markdown still work.
  let sources;
  for (const heading of article.querySelectorAll(":scope > h2")) {
    const code = /^(code references|code and tests|im code)$/i.test(heading.textContent.trim());
    if (!code && !/^(sources|quellen)$/i.test(heading.textContent.trim())) continue;
    const refs = el("details", undefined, "references");
    const summary = el("summary");
    heading.replaceWith(refs);
    if (code) heading.textContent = t("Code and tests","Code und Tests");
    else sources = refs;
    summary.append(heading);
    refs.append(summary);
    // Text added after the reference list stays visible instead of folding into it.
    let listed = false;
    for (let next; (next = refs.nextSibling) && !next.matches?.("h1,h2");) {
      const list = !!next.matches?.("ul,ol");
      if (listed && !list) break;
      listed ||= list;
      refs.append(next);
    }
  }
  const paths = pageIn(repo, path)?.covers || [];
  if (paths.length) {
    const refs = sources || el("details", undefined, "references");
    if (!sources) {
      const summary = el("summary");
      summary.append(el("span", t("Sources","Quellen")), el("small", paths.length));
      refs.append(summary);
      article.append(refs);
    }
    for (const source of paths) {
      if (!sources || !sources.textContent.includes(source)) refs.append(el("span", source, "source"));
    }
  }
  return article;
}

const timeFormat = lang => new Intl.DateTimeFormat(lang, {
  day:"2-digit", month:"short", hour:"2-digit", minute:"2-digit"
});
const timeOf = value => timeFormat(t("en-GB","de-DE")).format(new Date(value));
const statusNames = {added:"Added", deleted:"Deleted", modified:"Modified", renamed:"Renamed", untracked:"Untracked"};
const statusNamesDe = {added:"Hinzugefügt", deleted:"Gelöscht", modified:"Geändert", renamed:"Umbenannt", untracked:"Unversioniert"};
function diffView(repo, path, commit, caption) {
  const detail = el("details",undefined,"file");
  const summary = el("summary");
  summary.append(el("span",path),el("small",caption));
  detail.append(summary);
  const target = el("div",undefined,"sub");
  detail.append(target);
  detail.addEventListener("toggle",async ()=>{
    if (!detail.open) return;
    target.textContent = t("Loading…","Wird geladen …");
    try {
      const {text} = await get("diff", {repo,path,...(commit ? {commit} : {})});
      if (!text) {
        target.textContent = t("No text preview available for this file.","Keine Textvorschau verfügbar.");
        return;
      }
      const code = el("pre",undefined,"diff");
      for (const line of text.split("\n")) {
        if (line.startsWith("diff --git") || line.startsWith("index ")) continue;
        code.append(el("span", line || " ", line.startsWith("+") ? "plus" :
          line.startsWith("-") ? "minus" : line.startsWith("@@") ? "hunk" : ""));
      }
      target.replaceChildren(code);
    } catch { target.textContent = t("Diff unavailable.","Vergleich nicht verfügbar."); }
  });
  return detail;
}
function hints(parent, repo, list) {
  if (!list?.length) return;
  const note = el("p",t("Review pages · ","Seiten prüfen · "),"note");
  for (const [n,hint] of list.entries()) {
    if (n) note.append(" · ");
    const a = pageLink(repo,hint.doc,hint.title);
    a.title = hint.paths.join(", ");
    note.append(a);
  }
  parent.append(note);
}
function row(title, stamp, key) {
  const entry = el("details"), summary = el("summary"), detail = el("div",undefined,"detail");
  entry.dataset.key = key;
  summary.append(el("span",title),el("small",stamp));
  entry.append(summary,detail);
  return {entry, detail};
}
function timeline(data, onlyPage = null) {
  const holder = el("div"), events = [];
  const multiple = data.length > 1;
  for (const project of data) {
    const {name,edits,agents,history,pending} = project;
    const prefix = multiple ? name + " · " : "";
    const select = p => !onlyPage || onlyPage === p;
    const files = (edits || []).filter(f=>select(f.path));
    if (!onlyPage && pending?.length) {
      const count = pending.length;
      const {entry,detail} = row(prefix+t("Files since the last review","Dateien seit der letzten Prüfung"), count+(count===1?t(" file"," Datei"):t(" files"," Dateien")),"pending:"+name);
      entry.open = count <= 6;
      hints(detail,name,project.review);
      detail.append(el("pre",pending.join("\n"),"pending"));
      holder.append(entry);
    }
    if (!onlyPage && edits === null && !pending) holder.append(el("p", prefix+t("Git diff unavailable.","Git-Vergleich nicht verfügbar."),"note"));
    if (files.length) {
      const {entry,detail}=row(prefix+t("Local changes","Lokale Änderungen"), files.length+" "+(files.length===1?t("file","Datei"):t("files","Dateien")),"edits:"+name);
      entry.open = files.length <= 6;
      if (!onlyPage && !pending) hints(detail,name,project.review);
      for (const f of files) detail.append(diffView(name,f.path,null,t(statusNames,statusNamesDe)[f.status]));
      holder.append(entry);
    }
    for (const item of [...agents,...history]) {
      const paths = item.paths.filter(select);
      if (onlyPage && !paths.length) continue;
      const label = {codex:"Codex", claude:"Claude Code", mcp:"MCP"}[item.agent] || t("Unknown","Unbekannt");
      const title = item.agent ? label+" · "+paths[0]+(paths.length>1 ? " +"+(paths.length-1) : "") :
          item.title || "Commit";
      const {entry,detail} = row(title,prefix+timeOf(item.time),JSON.stringify([name,item.id||item.agent,item.time,paths]));
      if (item.agent) {
        detail.append(el("p",t("Direct agent edit. The current diff may include other changes.","Direkte Bearbeitung. Der aktuelle Vergleich kann weitere Änderungen enthalten."),"sub"));
      } else {
        detail.append(el("p","Commit "+item.id.slice(0,8),"sub"));
        if (!onlyPage) hints(detail,name,item.review);
      }
      for (const path of paths) {
        const live = (edits || []).find(f=>f.path===path);
        if (item.id || live) detail.append(diffView(name,path,item.id,item.id?t("Commit diff","Commit-Vergleich"):t("Current diff","Aktueller Vergleich")));
        else detail.append(el("p",path,"sub"));
        if (!onlyPage && pageIn(name,path)) detail.append(pageLink(name,path,t("Open page","Seite öffnen")));
      }
      events.push({time:Date.parse(item.time),entry});
    }
  }
  events.sort((a,b)=>b.time-a.time);
  if (events.length) {
    if (holder.childNodes.length) holder.append(el("h2",t("History","Verlauf")));
    holder.append(...events.map(e=>e.entry));
  }
  if (!holder.childNodes.length) holder.append(el("p",onlyPage?t("No history for this page yet.","Noch kein Seitenverlauf."):
    t("No changes yet. Project edits and recent commits will appear here.","Noch keine Änderungen. Hier erscheinen Projektänderungen und die letzten Commits."),"empty"));
  return holder;
}

function article(text, repo, path, title, starter) {
  const project = projects.find(p => p.name === repo);
  if (starter && (project?.watch?.enabled || project?.standalone)) {
    const waiting = el("article",undefined,"waiting");
    const enabled = project.watch?.enabled;
    waiting.append(el("h1",t("Project overview","Projektübersicht")),
      el("p",enabled ? t("Waiting for the first code change","Warten auf die erste Codeänderung") :
        t("Automatic updates are paused","Automatische Updates sind angehalten"),"waiting-title"),
      el("p",enabled ? t("Keep this project open and edit a source file. Quilt will write a page here and link it to the code.",
        "Projekt geöffnet lassen und eine Quelldatei bearbeiten. Quilt erstellt hier eine Seite mit Quellenangabe.") :
        t("Choose Watch to follow new edits.","Mit Starten neue Änderungen erfassen."),"lead"));
    return waiting;
  }
  const doc = renderMarkdown(text, repo, path);
  if (!doc.querySelector("h1")) doc.prepend(el("h1", title));
  const intro = doc.querySelector(":scope > h1 + p");
  if (intro && intro.textContent.length <= 420) intro.classList.add("lead");
  if (/<!-- source snapshot [0-9a-f]+ -->/.test(text)) {
    doc.classList.add("automatic");
    const refs = doc.querySelector(".references");
    if (refs) refs.open = true;
    if (intro?.childNodes.length === 1 && intro.firstChild.nodeType === Node.TEXT_NODE) {
      const keys = intro.textContent.split(/\b((?:Ctrl|Alt|Cmd|Shift)(?:\+\w+)+)\b/g);
      if (keys.length > 1) intro.replaceChildren(...keys.map((v,i)=>i%2 ? el("kbd",v) : v));
    }
  }
  if (project?.watch?.enabled && path === ".quilt/wiki/index.md") doc.classList.add("overview");
  const prompt = starter && doc.querySelector(":scope > blockquote");
  if (prompt) {
    const copy = el("button",t("Copy prompt for Codex","Auftrag für Codex kopieren"),"primary");
    const note = el("span", "", "sub");
    note.setAttribute("role","status");
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(prompt.textContent.trim().replace(/\s+/g," "));
        note.textContent = t("Copied","Kopiert");
      } catch {
        const range = document.createRange();
        range.selectNodeContents(prompt);
        window.getSelection().removeAllRanges();
        window.getSelection().addRange(range);
        note.textContent = t("Press Ctrl+C or ⌘C to copy","Mit Strg+C oder ⌘C kopieren");
      }
    };
    const actions = el("div", undefined, "first-task");
    actions.append(copy,note);
    prompt.after(actions);
  }
  QuiltArticles.decorate(doc, pageIn(repo, path)?.credits);
  return doc;
}

function outline(doc, repo, path) {
  const nav = $("#outline");
  const headings = doc?.querySelectorAll(":scope > h2") || [];
  nav.hidden = headings.length < 2;
  nav.replaceChildren();
  if (nav.hidden) return;
  nav.append(el("h2",t("On this page","Auf dieser Seite")));
  for (const heading of headings) {
    const link = el("a", heading.textContent);
    link.href = route(repo, path, heading.id.slice("section-".length));
    nav.append(link);
  }
  trackSection();
}

function trackSection() {
  const nav = $("#outline");
  if (nav.hidden || !nav.offsetWidth) return;
  const headings = paper.querySelectorAll("article > h2");
  const links = nav.querySelectorAll("a");
  let current = -1;
  headings.forEach((h,i) => { if (h.getBoundingClientRect().top <= 110) current = i; });
  if (window.scrollY > 0 && window.innerHeight + window.scrollY >= document.body.scrollHeight - 2)
    current = headings.length - 1;
  links.forEach((link,i) => {
    if (i === current) link.setAttribute("aria-current","location");
    else link.removeAttribute("aria-current");
  });
}

// Bound both the LCS matrix and the number of DOM nodes for unusually large pages.
function compare(saved, current) {
  const limit = 1500;
  const a = saved.split("\n",limit+1), b = current.split("\n",limit+1);
  const area = el("div", undefined, "compare");
  if (a.length > limit || b.length > limit || a.length * b.length > 1000000) {
    area.append(el("h3",t("Saved version","Gesicherte Version")),el("pre",saved),el("h3",t("Current version","Aktuelle Version")),el("pre",current));
    return area;
  }
  const same = Array.from({length:a.length+1}, () => new Uint16Array(b.length+1));
  for (let i=a.length-1;i>=0;i--)
    for (let j=b.length-1;j>=0;j--)
      same[i][j] = a[i] === b[j] ? 1 + same[i+1][j+1] : Math.max(same[i+1][j], same[i][j+1]);
  const legend = el("div", undefined, "legend");
  legend.append(el("span","− " + t("Saved version","Gesicherte Version"),"minus"),
    el("span","+ " + t("Current version","Aktuelle Version"),"plus"));
  const lines = el("pre", undefined, "diff");
  let i=0, j=0;
  while (i<a.length || j<b.length) {
    if (i<a.length && j<b.length && a[i] === b[j]) {
      lines.append(el("span","  " + a[i++]));
      j++;
    } else if (j===b.length || (i<a.length && same[i+1][j] >= same[i][j+1])) {
      lines.append(el("span","− " + a[i++],"minus"));
    } else lines.append(el("span","+ " + b[j++],"plus"));
  }
  area.append(legend,lines);
  return area;
}

function versions(items, {repo,path,text,edit}, allowed) {
  const panel = $("#comparison"), actions = $("#restore"), restore = $("#restore-version");
  const cancel = $("#cancel"), status = $("#restore-status");
  // Mirror the server: without the edit permission restore is refused. Older servers send no restore flag.
  const project = projects.find(p => p.name === repo);
  const writable = typeof allowed === "boolean" ? allowed :
    project?.canRestore ?? (!!edit || !project?.local || !!project.canImport);
  if (!items.length) {
    panel.textContent = t("No previous versions yet. Earlier copies appear after Quilt saves a change.","Noch keine früheren Versionen. Sie erscheinen nach dem Speichern einer Änderung.");
    return;
  }
  const select = el("select");
  select.setAttribute("aria-label",t("Saved version","Gesicherte Version"));
  const stamp = new Intl.DateTimeFormat(t("en-GB","de-DE"), {dateStyle:"medium", timeStyle:"medium"});
  for (const item of items) {
    const agent = item.agent === "Local backup" ? t("Local backup","Lokale Sicherung") : item.agent;
    select.add(new Option(stamp.format(new Date(item.time * 1000)) + (agent ? " · " + agent : ""), item.id));
  }
  const view = el("div");
  panel.replaceChildren(select,view);
  function reset() {
    cancel.hidden = true;
    cancel.disabled = false;
    restore.hidden = false;
    status.textContent = "";
    restore.textContent = t("Restore version","Version wiederherstellen");
    restore.disabled = false;
  }
  cancel.onclick = reset;
  select.onchange = () => {
    reset();
    const item = items[select.selectedIndex];
    actions.hidden = item.text === text || !writable;
    view.replaceChildren(item.text === text ? el("p",t("This version matches the current page.","Diese Version entspricht der aktuellen Seite."),"note") :
      compare(item.text, text));
    panel.scrollTop = 0;
  };
  select.onchange();
  restore.onclick = async () => {
    if (cancel.hidden) {
      status.textContent = t("Replace the current page with this saved version?","Aktuelle Seite durch diese gesicherte Version ersetzen?");
      cancel.hidden = false;
      restore.textContent = t("Confirm restore","Wiederherstellung bestätigen");
      cancel.focus();
      return;
    }
    const id = items[select.selectedIndex].id;
    const active = () => historyDialog.open && panel.contains(select);
    select.disabled = restore.disabled = cancel.disabled = true;
    status.textContent = t("Restoring…","Wiederherstellung läuft …");
    try {
      const response = await fetch("api/restore", {
        method:"POST", headers:{"Content-Type":"application/json","X-Quilt-Action":"restore"},
        body:JSON.stringify({repo,path,id,current:text})
      });
      const result = await response.json();
      if (!active()) return;
      if (!response.ok || !result.ok) {
        const errors = {
          changed:t("This page changed. Reopen page history and compare again.",
            "Die Seite hat sich geändert. Verlauf erneut öffnen und neu vergleichen."),
          readonly:t("This project is read-only.","Dieses Projekt ist schreibgeschützt."),
          protected:t("This page is write-protected. Remove the read-only attribute and try again.",
            "Diese Seite ist schreibgeschützt. Schreibschutz der Datei aufheben und erneut versuchen."),
          unavailable:t("This version is unavailable. Reopen page history and try again.",
            "Diese Version ist nicht verfügbar. Verlauf erneut öffnen und erneut versuchen."),
          "The page changed or this version is unavailable. Refresh and retry.":
            t("The page changed or this version is unavailable. Refresh and retry.",
              "Die Seite hat sich geändert oder die Version ist nicht verfügbar. Aktualisieren und erneut versuchen.")
        };
        status.textContent = errors[result.error] || result.error ||
          t("Restore failed. Reopen page history and try again.","Wiederherstellung fehlgeschlagen. Verlauf erneut öffnen.");
        return;
      }
      historyDialog.close();
      await show(true);
      if (reading?.path === path && reading.repo === repo) liveStatus(t("Version restored.","Version wiederhergestellt."));
    } catch {
      if (active()) status.textContent = t("Could not verify the restore. Refresh the page to check.","Wiederherstellung ungewiss. Seite zur Prüfung aktualisieren.");
    } finally {
      if (active()) {
        cancel.hidden = true;
        restore.hidden = true;
      }
    }
  };
}

function statusView(project, data) {
  const view = el("div",undefined,"dashboard");
  const labels = {
    verified:t("Verified","Geprüft"), stale:t("Review again","Erneut prüfen"),
    contradicted:t("Contradiction","Widerspruch"), unreviewed:t("Unreviewed","Ungeprüft"),
    unmapped:t("No mapping","Keine Zuordnung"), unmatched:t("Source missing","Quelle fehlt"),
    blocked:t("Excluded source","Quelle ausgeschlossen"), partial:t("Incomplete scan","Erfassung unvollständig"),
    damaged:t("Damaged evidence","Nachweis beschädigt"), page_changed:t("Page changed","Seite geändert"),
    sources_changed:t("Sources changed","Quellen geändert"), revision_changed:t("New revision","Neue Revision"),
    dependencies_changed:t("Contract changed","Vertrag geändert"), dependency_incomplete:t("Incomplete dependency","Abhängigkeit unvollständig"),
    checkout_changed:t("Checkout changed","Checkout gewechselt"), scope_changed:t("Scope changed","Umfang geändert"),
    draft:t("Draft conflict","Entwurfskonflikt"), overlap:t("Overlapping work","Überschneidung"),
    checkout:t("Checkout changed","Checkout gewechselt"), worktree:"Worktree", merge:t("Merge conflict","Merge-Konflikt"),
    active:t("Active","Aktiv"), done:t("Done","Erledigt"), paused:t("Paused","Pausiert"),
    planned:t("Planned","Geplant"), decided:t("Decided","Beschlossen"), implemented:t("Implemented","Umgesetzt"),
    changed:t("Changed","Geändert"), unavailable:t("Unavailable","Nicht verfügbar"), current:t("Current","Aktuell"),
    confirmed:t("Confirmed","Bestätigt"), suspected:t("Suspected","Vermutet"), manual:t("Manual","Manuell"),
    unknown:t("Unknown","Unbekannt"), incomplete:t("Incomplete","Unvollständig"),
    criteria:t("Criteria","Kriterien"), tests:t("Tests","Tests"), result:t("Result","Ergebnis"),
    limits:t("Limits","Grenzen"), asof:t("As of","Stand"), pass:t("Passing result","Erfolg"),
    mappedTests:t("Mapped tests","Zugeordnete Tests"), review:t("Review","Seitenprüfung")
  };
  const label = key => labels[key] ?? key;
  const page = id => {
    const path = project.areas[id];
    return path ? pageLink(project.name,path) : el("code",id);
  };
  const line = (left,right,sub,kind) => {
    const entry = el("div",undefined,"status-row"), detail = el("div");
    detail.append(left);
    if (sub) detail.append(el("small",sub));
    entry.append(detail,el("span",right,"badge "+(kind||"")));
    return entry;
  };
  const heading = (en,de,n) => view.append(el("h2",t(en,de)+" · "+n));
  view.append(el("h1",t("Project status","Projektstatus")));
  if (data.partial) view.append(el("p",label("partial")+" · "+t("Missing guides","Fehlende Anleitungen")+
    " "+data.missingGuides,"warning"));
  const filters = el("div",undefined,"status-filters"), list = el("div");
  const counts = data.review.counts;
  function filter(key) {
    focusState = key;
    for (const button of filters.children) button.setAttribute("aria-pressed",String(key===button.dataset.key));
    list.replaceChildren();
    const order = ["contradicted","stale","unreviewed","verified"];
    const rows = data.review.areas.filter(r => !key || r.state===key)
      .sort((a,b)=>order.indexOf(a.state)-order.indexOf(b.state));
    for (const r of rows) list.append(line(page(r.id),label(r.state),
      [r.sources+(r.sources===1?t(" source"," Quelle"):t(" sources"," Quellen")), ...r.reasons.map(label)].join(" · "),r.state));
    if (!rows.length) list.append(el("p",t("No pages in this view.","Keine Seiten in dieser Ansicht."),"note"));
  }
  for (const key of ["unreviewed","stale","contradicted","verified"]) {
    const button = el("button");
    button.append(el("strong",counts[key]),el("span",label(key)));
    button.dataset.key = key;
    button.onclick = () => filter(focusState===key?"":key);
    filters.append(button);
  }
  filter(focusState);
  view.append(filters);
  if (data.conflicts.length) {
    heading("Conflicts","Konflikte",data.conflicts.length);
    for (const c of data.conflicts) view.append(line(label(c.kind),String(c.count),c.jobs.join(" · "),"contradicted"));
    view.append(el("code","quilt work conflicts"));
  }
  heading("Page review","Seitenprüfung",data.review.areas.length);
  view.append(list,el("p",t("Inspect the page and mapped files before confirming with quilt review.",
    "Seite und zugeordnete Dateien vor der Bestätigung mit quilt review prüfen."),"note"));
  heading("Work and handoffs","Aufträge und Übergaben",data.jobs.length);
  for (const job of data.jobs) {
    const parts = [job.handoff?t("Handoff available","Übergabe vorhanden"):t("No handoff","Keine Übergabe"),
      job.files+(job.files===1?t(" file"," Datei"):t(" files"," Dateien")),
      job.pages+(job.pages===1?t(" page"," Seite"):t(" pages"," Seiten")),
      job.unknown+t(" unattributed"," ohne Zuordnung")];
    if (job.headChanged || job.branchChanged) parts.push(t("Check revision","Revision prüfen"));
    view.append(line(el("code","quilt work show "+job.id),label(job.state),parts.join(" · ")));
  }
  if (!data.jobs.length) view.append(el("code","quilt work start --help"));
  heading("Dependencies","Abhängigkeiten",data.dependencies.length);
  for (const edge of data.dependencies) {
    const details = [label(edge.kind),edge.consumers+(edge.consumers===1?t(" reference"," Verweis"):t(" references"," Verweise"))];
    if (edge.cycle) details.push(t("Cycle","Zyklus"));
    if (edge.partial) details.push(label("partial"));
    view.append(line(project.aliases[edge.id] || edge.id,label(edge.state),details.join(" · "),edge.state));
    for (const id of edge.areas) view.append(page(id)," ");
  }
  if (!data.dependencies.length) view.append(el("code","quilt link --help"));
  heading("Acceptance","Abnahme",data.acceptance.length);
  for (const item of data.acceptance) {
    const missing = item.missing.map(label);
    view.append(line(page(item.id),label(item.stage),missing.length?t("Check ","Prüfen · ")+missing.join(", "):"",item.stage));
  }
  if (!data.acceptance.length) view.append(el("code","quilt template delivery"));
  return view;
}

function pageHistory() {
  if (!reading) return;
  // Capture the exact page being compared so the server can reject a stale restore.
  const page = {...reading}, {repo,path} = page;
  const local = projects.find(p => p.name === repo)?.configured && !pageIn(repo,path)?.guide;
  const panel = $("#comparison"), saved = $("#snapshots"), git = $("#commits");
  $("#history-name").textContent = path;
  $("#history-views").hidden = !local || projects.find(p => p.name === repo)?.docsOnly;
  historyDialog.showModal();
  async function load(snapshots) {
    saved.setAttribute("aria-pressed", String(snapshots));
    git.setAttribute("aria-pressed", String(!snapshots));
    $("#restore").hidden = true;
    const loading = el("div",t("Loading…","Wird geladen …"),"sub");
    panel.replaceChildren(loading);
    try {
      const data = await (snapshots ? get("history",{repo,path}) : feed());
      if (!loading.isConnected || !historyDialog.open) return;
      if (snapshots) versions(data.versions, page, data.restore);
      else panel.replaceChildren(timeline(data.filter(r => r.name===repo),path));
    } catch { loading.textContent = t("Page history unavailable.","Seitenverlauf nicht verfügbar."); }
  }
  saved.onclick = () => load(true);
  git.onclick = () => load(false);
  load(!!local);
}

// Only the selected files travel to the local reader. Preview never opens a link or media.
function showImportPage(preview) {
  const pick = $("#import-article"), view = $("#import-content");
  const page = preview.pages[pick.selectedIndex];
  view.replaceChildren();
  if (preview.warnings.length) {
    const notes = el("details");
    notes.append(el("summary", t("Import notes","Importhinweise") + " · " + preview.warnings.length));
    for (const warning of preview.warnings) notes.append(el("p",warning,"sub"));
    view.append(notes);
  }
  if (preview.findings) {
    const findings = preview.findings.filter(f => f.path === page.path);
    const labels = {matched:t("Match","Übereinstimmung"),contradicted:t("Difference","Abweichung"),
      unconfirmed:t("Unconfirmed","Unbestätigt")};
    const section = el("div",undefined,"import-review");
    section.append(el("strong", t("Project check","Projektabgleich") + " · " + findings.length),
      el("p",findings.length ? t("Only the claims below were checked. Review the rest yourself.",
        "Nur die folgenden Angaben wurden abgeglichen. Prüfe den übrigen Text selbst.") :
        t("No comparable claims found. Review this page yourself.",
          "Keine vergleichbaren Angaben gefunden. Bitte prüfe die Seite selbst."),"sub"));
    for (const finding of findings) {
      const row = el("details");
      row.open = finding.status === "contradicted" || findings.length === 1;
      const heading = el("summary");
      heading.append(el("span",finding.claim),el("small",labels[finding.status],finding.status));
      row.append(heading,el("p",finding.detail));
      for (const src of finding.evidence) {
        row.append(el("code",src.path + ":" + src.line + (src.value ? " · " + src.value : "")));
      }
      section.append(row);
    }
    view.append(section);
  }
  const source = el("p",page.name,"sub import-source");
  view.append(source);
  const excerpt = page.text.slice(0,80000);
  // Use no project context here so a selected file cannot cause an asset lookup.
  const article = renderMarkdown(excerpt, null, page.path);
  for (const link of article.querySelectorAll("a")) link.removeAttribute("href");
  for (const heading of article.querySelectorAll("[id]")) heading.removeAttribute("id");
  view.append(article);
  if (page.text.length > excerpt.length) view.append(el("p",t("Preview shortened. The full page will be imported.",
    "Gekürzte Vorschau. Die ganze Seite wird importiert."),"sub"));
  view.scrollTop = 0;
}

function importPages() {
  const project = projects.find(p => p.name === selectedProject);
  if (!project?.canImport || importDialog.open) return;
  const repo = project.name, input = $("#import-files"), pick = $("#import-article");
  const status = $("#import-status"), select = $("#import-selection"), back = $("#import-back");
  const close = $("#import-close"), preview = $("#import-preview"), save = $("#import-save");
  const format = $("#import-format"), check = $("#import-check");
  const cancel = t("Cancel","Abbrechen");
  let request, result, waiting = false;
  for (const [selector,en,de] of [
    ["#import-types","Markdown, HTML or a Confluence HTML export ZIP","Markdown, HTML oder ein Confluence-HTML-Export als ZIP"],
    ["#import-limits","Up to 100 files · 2 MiB each · 8 MiB total · ZIP up to 12 MiB","Bis zu 100 Dateien · je 2 MiB · insgesamt 8 MiB · ZIP bis 12 MiB"],
    ["#import-method","How should Quilt handle the text?","Wie soll Quilt den Text übernehmen?"],
    ["#format-label","Format only","Nur formatieren"],
    ["#format-detail","Keep the wording. Format the pages without reading project files.","Den Wortlaut beibehalten, ohne Projektdateien zu lesen."],
    ["#check-label","Check against project","Mit Projekt abgleichen"],
    ["#check-detail","Flag differences in versions, shortcuts and references. Keep the text unchanged.",
      "Versionen, Tastenkürzel und Verweise prüfen. Der Text bleibt unverändert."],
    ["#import-preview","Preview","Vorschau"]
  ]) $(selector).textContent=t(en,de);
  $("#import-project").textContent=projectName(project);
  if (project.docsOnly) $("#check-detail").textContent=t("Sources are excluded. Use Advanced setup to change the scope.",
    "Quellen sind ausgeschlossen. Ändere die Auswahl in der erweiterten Einrichtung.");
  close.setAttribute("aria-label",cancel);
  pick.setAttribute("aria-label",t("Preview page","Vorschauseite"));
  input.setAttribute("aria-label",t("Choose files","Dateien auswählen"));
  function note(text,error=false) {
    status.textContent=text;
    status.classList.toggle("problem",error);
  }
  function stage(showResults) {
    $("#import-options").hidden=showResults;
    $("#import-results").hidden=!showResults;
    $("#import-title").textContent=showResults ? t("Review pages","Seiten prüfen") : t("Import pages","Seiten importieren");
    preview.hidden=showResults;
    save.hidden=!showResults;
    back.textContent=showResults ? t("Back","Zurück") : cancel;
    if (!showResults) {
      request=result=null;
      pick.replaceChildren();
      $("#import-content").replaceChildren();
    }
    note(showResults ? t("The text stays as shown. You can edit it after import.",
      "Der Text bleibt wie angezeigt. Du kannst ihn nach dem Import bearbeiten.") :
      t("Your original files stay untouched.","Die Originaldateien bleiben unverändert."));
  }
  function working(on) {
    waiting=close.disabled=back.disabled=input.disabled=format.disabled=save.disabled=on;
    check.disabled=on || !!project.docsOnly;
    preview.disabled=on || !input.files.length;
  }
  function encode(file) {
    return new Promise((resolve,reject) => {
      const reader = new FileReader();
      reader.onload=()=>resolve({name:file.name,content:reader.result.split(",")[1]});
      reader.onerror=()=>reject(Error(t("Could not read the file.","Datei nicht lesbar.")));
      reader.readAsDataURL(file);
    });
  }
  async function submit(confirm) {
    if (waiting) return;
    working(true);
    note(confirm ? t("Importing…","Import läuft …") :
      check.checked ? t("Checking sources…","Quellen werden geprüft …") : t("Formatting…","Wird formatiert …"));
    try {
      if (!confirm) {
        const files = [...input.files], zip = files.some(f=>/\.zip$/i.test(f.name));
        if (zip ? files.length!==1 || files[0].size>12*1024**2 : files.length>100 ||
            files.some(f=>f.size>2*1024**2) || files.reduce((total,f)=>total+f.size,0)>8*1024**2) {
          throw Error(t("Check file sizes or choose one ZIP on its own.","Dateigrößen prüfen oder genau eine ZIP-Datei auswählen."));
        }
        request={repo,mode:check.checked?"check":"format",files:await Promise.all(files.map(encode))};
      }
      const response=await fetch("api/import",{method:"POST",
        headers:{"Content-Type":"application/json","X-Quilt-Action":"import"},
        body:JSON.stringify(confirm ? {...request,action:"save",confirmation:result.confirmation} : {...request,action:"preview"})});
      const data=await response.json();
      if (!response.ok) {
        const errors={changed:t("The preview changed. Go back and preview again.","Geänderte Inhalte. Zurückgehen und Vorschau neu laden."),
          encoding:t("Choose UTF-8 files.","Bitte UTF-8-Dateien wählen."),
          readonly:t("This project is read-only.","Dieses Projekt ist schreibgeschützt."),
          docsOnly:t("This wiki excludes project sources.","Dieses Wiki schließt Projektquellen aus.")};
        throw Error(errors[data.error] || data.detail || t("Check project access and try again.","Projektzugriff prüfen und erneut versuchen."));
      }
      if (confirm) {
        const path = result.pages[pick.selectedIndex].path;
        importDialog.close();
        toggleMenu(false);
        query.value="";
        history.replaceState(null,"",route(repo,path));
        window.scrollTo(0,0);
        await show(true);
        liveStatus(t("Imported","Importiert") + " · " + data.saved.length);
        return;
      }
      result=data;
      const counts=new Map();
      for (const f of result.findings || []) {
        if (f.status==="contradicted") counts.set(f.path,(counts.get(f.path)||0)+1);
      }
      pick.replaceChildren(...result.pages.map(p=>new Option(p.title + (counts.has(p.path) ?
        " · " + t("Differences","Abweichungen") + " " + counts.get(p.path) : ""))));
      pick.hidden=result.pages.length===1;
      pick.selectedIndex=Math.max(0,result.pages.findIndex(p=>counts.has(p.path)));
      save.textContent=result.pages.length===1 ? t("Import page","Seite importieren") :
        t("Import all","Alle importieren") + " · " + result.pages.length;
      showImportPage(result);
      stage(true);
      (pick.hidden ? $("#import-content") : pick).focus();
    } catch (error) {
      note(error.message || t("Import failed.","Import fehlgeschlagen."),true);
    } finally { working(false); }
  }
  pick.onchange=()=>showImportPage(result);
  input.onchange=()=>{
    const n=input.files.length;
    select.textContent=!n ? input.getAttribute("aria-label") : n===1 ? input.files[0].name : n+t(" files"," Dateien");
    working(false);
    stage(false);
  };
  input.value="";
  format.checked=true;
  input.onchange();
  close.onclick=()=>importDialog.close();
  back.onclick=()=>{
    if (save.hidden) return importDialog.close();
    stage(false);
    input.focus();
  };
  preview.onclick=()=>submit(false);
  save.onclick=()=>submit(true);
  importDialog.onkeydown=ev=>ev.stopPropagation();
  importDialog.oncancel=ev=>{ if (waiting) ev.preventDefault(); };
  importDialog.onclose=()=>{
    input.value="";
    stage(false);
    syncWiki();
  };
  importDialog.showModal();
}

// The desktop shell asks this before closing its window, which may skip beforeunload.
let unsaved = () => false;
window.quiltHasUnsavedChanges = () => pageEditor.open && unsaved();
window.addEventListener("beforeunload", ev => {
  if (window.quiltHasUnsavedChanges()) { ev.preventDefault(); ev.returnValue = true; }
});

// Keep the exact revision open even if a background writer publishes another version.
function editPage() {
  if (!reading?.edit || pageEditor.open) return;
  const {repo,path,edit,text} = reading;
  const input = $("#edit-text"), preview = $("#edit-preview"), output = $("#edit-output");
  const save = $("#save-page"), cancel = $("#discard-page"), copy = $("#edit-copy"), status = $("#edit-status");
  const title = pageIn(repo,path).title;
  const dirty = () => input.value !== edit.text;
  const tracked = text.includes("<!-- source snapshot ") || path === ".quilt/wiki/index.md";
  const hint = tracked ? t("Saving protects this page from automatic replacement.",
    "Speichern schützt diese Seite vor automatischem Ersetzen.") :
    t("Markdown · Ctrl+S to save","Markdown · Strg+S zum Speichern");
  let saving = false;
  $("#edit-name").textContent = title;
  input.value = edit.text;
  input.scrollTop = input.selectionStart = input.selectionEnd = 0;
  function note(message,problem=false) {
    status.textContent = message;
    status.classList.toggle("problem",problem);
  }
  function check() {
    const empty = !input.value.trim();
    save.disabled = saving || empty || !dirty();
    if (!saving && copy.hidden) note(empty ? t("Write some text before saving.","Vor dem Speichern Text eingeben.") : hint,empty);
  }
  function view(show) {
    output.replaceChildren();
    if (show) {
      try {
        const doc = article(input.value,repo,path,title,false);
        for (const heading of doc.querySelectorAll("[id]")) heading.removeAttribute("id");
        for (const link of doc.querySelectorAll("a")) link.removeAttribute("href");
        output.append(doc);
      } catch {
        note(t("Preview unavailable. Your draft is intact.","Vorschau nicht verfügbar. Dein Entwurf bleibt erhalten."),true);
        return;
      }
    }
    preview.setAttribute("aria-pressed",String(show));
    preview.textContent = show ? t("Write","Schreiben") : t("Preview","Vorschau");
    output.hidden = !show;
    input.hidden = show;
    if (pageEditor.open) (show ? output : input).focus();
  }
  function discard() {
    if (!saving && (!dirty() || window.confirm(t("Discard your unsaved changes?","Ungespeicherte Änderungen verwerfen?")))) pageEditor.close();
  }
  cancel.onclick = discard;
  pageEditor.oncancel = ev => { ev.preventDefault(); discard(); };
  pageEditor.onkeydown = ev => {
    ev.stopPropagation();
    if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && !ev.isComposing && ev.key.toLowerCase() === "s") {
      ev.preventDefault();
      save.click();
    }
  };
  preview.onclick = () => view(output.hidden);
  input.oninput = check;
  copy.hidden = true;
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(input.value);
      note(t("Draft copied. Reopen this page to review the latest version.",
        "Entwurf kopiert. Öffne die Seite erneut für die aktuelle Version."));
    } catch { view(false); input.select(); note(t("Press Ctrl+C to copy.","Mit Strg+C kopieren.")); }
  };
  save.onclick = async () => {
    if (saving || save.disabled) return;
    saving = save.disabled = cancel.disabled = preview.disabled = input.readOnly = true;
    note(t("Saving…","Wird gespeichert …"));
    try {
      const response = await fetch("api/edit", {method:"POST",
        headers:{"Content-Type":"application/json","X-Quilt-Action":"edit"},
        body:JSON.stringify({repo,path,version:edit.version,text:input.value})});
      const result = await response.json();
      if (!response.ok || !result.ok) {
        const errors = {
          title:t("Keep the page title on the first line, starting with #.","Die erste Zeile braucht einen Titel mit #."),
          changed:t("This page changed. Copy your draft and reopen the page to compare.",
            "Die Seite hat sich geändert. Entwurf kopieren und Seite zum Vergleichen neu öffnen."),
          invalid:t("Remove reserved Quilt annotations before saving.","Entferne reservierte Quilt-Kommentare."),
          readonly:t("This project is read-only. Copy your draft to keep it.","Dieses Projekt ist schreibgeschützt. Entwurf kopieren, um ihn zu behalten."),
          protected:t("This page is write-protected. Remove the read-only attribute, then save again. Copy your draft to keep it.",
            "Diese Seite ist schreibgeschützt. Schreibschutz der Datei aufheben und erneut speichern. Entwurf kopieren, um ihn zu behalten."),
          size:t("Page exceeds 2 MB. Shorten it before saving.","Seite über 2 MB. Kürze sie vor dem Speichern.")
        };
        copy.hidden = !["changed","readonly","protected"].includes(result.error);
        note(errors[result.error] || t("Could not save. Check project access.","Speichern fehlgeschlagen. Projektzugriff prüfen."),true);
        return;
      }
      pageEditor.close();
    } catch {
      note(t("Save not confirmed. Your draft is still here.","Speichern nicht bestätigt. Dein Entwurf ist noch hier."),true);
      copy.hidden = false;
      return;
    } finally {
      saving = cancel.disabled = preview.disabled = input.readOnly = false;
      save.disabled = !dirty();
    }
    await show(true);
    if (!$("#edit-page").hidden) { $("#edit-page").focus({preventScroll:true}); liveStatus(t("Saved","Gespeichert")); }
  };
  pageEditor.onclose = () => {
    unsaved = () => false;
    input.value = "";
    output.replaceChildren();
    syncWiki();
  };
  unsaved = dirty;
  view(false);
  check();
  pageEditor.showModal();
}

async function show(refresh=false) {
  const id = ++generation;
  if (historyDialog.open) historyDialog.close();
  $("#versions").hidden = true;
  $("#edit-page").hidden = true;
  $("#refresh").classList.add("busy");
  try {
    const next = refresh || !projects.length ? await get("index") : projects;
    if (id !== generation) return;
    projects = next;
    liveStatus();
    const activeProject = projects.find(p=>p.name===selectedProject) ?? projects[0];
    if (activeProject?.docsOnly && ["#changes","#status"].includes(location.hash)) {
      history.replaceState(null,"",route(activeProject.name,homePage(activeProject)?.path || ""));
    }
    const {repo,path,anchor}=target();
    appearance(repo);
    sidebar(repo,path);
    const project = projects.find(p => p.name === repo);
    const status = location.hash === "#status";
    if (status || location.hash === "#changes") {
      reading = null;
      lastFeed = "";
      const active = projects.find(p => p.name === selectedProject);
      const title = status ? t("Project status","Projektstatus") : t("Changes","Änderungen");
      breadcrumb(status ? projectName(active) : "Quilt", title);
      document.title = title + " · Quilt";
      message();
      const loading = el("p", status ? t("Checking project files…","Projektdateien werden geprüft …")
        : t("Loading changes…","Änderungen werden geladen …"), "note");
      loading.setAttribute("role","status");
      paper.replaceChildren(el("h1", title), loading);
      outline();
      if (!refresh) window.scrollTo(0,0);
      try {
        const data = await feed(status ? active.name : null, refresh);
        if (id !== generation) return;
        if (status) paper.replaceChildren(statusView(active, data));
        else loading.replaceWith(timeline(data));
        lastFeed = JSON.stringify(data);
      } finally {
        loading.remove();
      }
    } else if (pageIn(repo,path)) {
      const {text,starter,edit} = await get("page",{repo,path});
      if (id !== generation) return;
      const title = pageIn(repo,path).title;
      pageCrumb(project,pageIn(repo,path));
      watchDisplay(project,path);
      document.title = title+" · Quilt";
      const doc = article(text, repo, path, title, starter);
      reading = {repo, path, text, starter, edit, hash:location.hash};
      $("#edit-page").hidden = !edit || !!starter;
      const foot = el("footer");
      const history = el("button",t("Page history","Seitenverlauf"),"link");
      history.setAttribute("aria-haspopup","dialog");
      history.onclick = pageHistory;
      $("#versions").hidden = false;
      foot.append(el("span",path,"sub"),history);
      paper.replaceChildren(doc,foot);
      outline(doc,repo,path);
    } else {
      reading = null;
      breadcrumb(projectName(project),t("Pages","Seiten"));
      document.title = "Quilt";
      const empty = project?.local ? t("Ask Codex to document this project. The first page will appear here.","Bitte Codex um die Dokumentation. Hier erscheint die erste Seite.") :
        t("Create your first Markdown page in docs/index.md, then select Refresh.","Erste Seite in docs/index.md anlegen und aktualisieren.");
      paper.replaceChildren(el("h1",project?.missing?t("Folder unavailable","Ordner nicht verfügbar"):path?t("Page unavailable","Seite nicht verfügbar"):projectName(project)),
        el("p",path || project?.missing ? t("Open another page or refresh the wiki.","Eine andere Seite öffnen oder Wiki aktualisieren.") : empty));
      outline();
    }
    message();
    if (!refresh) window.scrollTo(0,0);
    // GitHub keeps a hyphen for each space around punctuation in headings like "Names & labels".
    const sectionId = anchor && "section-" + slug(anchor);
    const section = anchor && (document.getElementById(sectionId) ||
      document.getElementById(sectionId.replace(/-{2,}/g, "-")));
    if (section) {
      const refs = section.closest("details.references");
      if (refs) refs.open = true;
      if (!refresh) {
        const destination = section.closest("summary") || section;
        if (destination === section) section.tabIndex = -1;
        destination.focus({preventScroll:true});
        destination.scrollIntoView();
      }
    }
  } catch {
    if (id !== generation) return;
    // The first load has no page to fall back to. Do not leave its placeholder beside the error.
    $("#loading")?.remove();
    message(["#changes","#status"].includes(location.hash) ?
      t("Project data unavailable. Quilt will retry automatically.","Projektdaten nicht verfügbar. Quilt versucht es erneut.") :
      t("Could not load the page. Refresh the wiki to try again.","Seite nicht verfügbar. Wiki aktualisieren und erneut versuchen."));
  } finally { if (id===generation) $("#refresh").classList.remove("busy"); }
}

// Refresh only the changed surface. In particular, keep the page history DOM alive.
function refreshSidebar(repo, path) {
  const side = $("#side"), nav = $("#pages"), active = document.activeElement;
  const scroll = side.scrollTop;
  const groups = new Map([...nav.querySelectorAll("details")].map(d => [d.dataset.key, d.open]));
  const focused = nav.contains(active) && (active.href || active.parentElement.dataset.key);
  sidebar(repo, path);
  for (const group of nav.querySelectorAll("details")) {
    if (groups.has(group.dataset.key)) group.open = groups.get(group.dataset.key);
  }
  if (focused) {
    const next = [...nav.querySelectorAll("a, summary")].find(n =>
      (n.href || n.parentElement.dataset.key) === focused);
    next?.focus({preventScroll:true});
  }
  side.scrollTop = scroll;
}

function refreshArticle(doc) {
  const old = paper.querySelector("article"), active = document.activeElement;
  const key = d => d.querySelector("h2")?.id || d.querySelector("summary span")?.textContent;
  const open = new Set([...old.querySelectorAll("details[open]")].map(key));
  for (const d of doc.querySelectorAll("details")) {
    if (open.has(key(d))) d.open = true;
  }
  // Pin a visible, unchanged block when text was inserted above the viewport.
  const y = window.scrollY, x = window.scrollX;
  let pin, top;
  if (y > 0) {
    const blocks = [...doc.children];
    for (const block of old.children) {
      const rect = block.getBoundingClientRect();
      if (rect.bottom <= 0) continue;
      if (rect.top >= window.innerHeight) break;
      const matches = blocks.filter(n => block.id ? n.id === block.id :
        n.tagName === block.tagName && n.textContent === block.textContent);
      if (matches.length === 1) { pin = matches[0]; top = rect.top; break; }
    }
    if (old.getBoundingClientRect().bottom <= 0) {
      pin = paper.querySelector("footer");
      top = pin.getBoundingClientRect().top;
    }
  }
  const hadFocus = old.contains(active);
  old.replaceWith(doc);
  outline(doc,reading.repo,reading.path);
  if (hadFocus) {
    const next = active.id ? document.getElementById(active.id) :
      active.href ? [...doc.querySelectorAll("a")].find(a => a.href === active.href) :
      document.getElementById(active.querySelector("h2")?.id)?.closest("summary");
    if (next?.id) next.tabIndex = -1;
    next?.focus({preventScroll:true});
  }
  window.scrollTo(x, pin ? window.scrollY + pin.getBoundingClientRect().top - top : y);
}

async function syncWiki(force = false) {
  // Static exports have no revision endpoint. Wait for a reader to finish selecting text.
  if (syncing || !projects[0]?.revision || $("#refresh").classList.contains("busy")) return;
  const id = generation, hash = location.hash;
  const ready = () => id === generation && hash === location.hash && !document.hidden && !historyDialog.open && !pageEditor.open && !importDialog.open &&
    window.getSelection()?.isCollapsed !== false;
  if (!ready()) return;
  syncing = true;
  if (force) $("#refresh").classList.add("busy");
  try {
    if (!force) {
      const stamps = await get("revision");
      if (!ready() || (stamps.length === projects.length && stamps.every((stamp,i) => stamp === projects[i]?.revision))) return;
    }
    const next = await get("index");
    if (!ready()) return;
    const {repo,path} = reading ?? target();
    const project = next.find(r => r.name === repo);
    const page = project?.pages.find(p => p.path === path);
    const changed = reading && page && (force ||
      project.revision !== projects.find(r => r.name === repo)?.revision);
    const {text,starter,edit} = (changed ? await get("page", {repo,path}) : reading) ?? {};
    if (!ready()) return;
    const metadata = list => JSON.stringify(list.map(r => [r.name, r.missing, r.pages, r.theme]));
    const updateList = metadata(next) !== metadata(projects);
    const previous = projects;
    projects = next;
    if (updateList) appearance(repo);
    if (project) watchDisplay(project, path);
    if (updateList || (changed && query.value.trim())) refreshSidebar(repo, path);
    if (hash === "#changes" || hash === "#status") return;
    if (!reading) {
      if (page || updateList) await show();
      return;
    }
    if (!page || !text.trim() || (!changed && reading.empty)) {
      $("#edit-page").hidden = true;
      reading.empty = true;
      liveStatus(page ? t("Empty page. Showing last copy.","Seite leer. Letzte Fassung wird angezeigt.") : t("Page moved or deleted. Showing last copy.","Seite verschoben oder gelöscht. Letzte Fassung wird angezeigt."));
      return;
    }
    reading.empty = false;
    $("#edit-page").hidden = !edit || !!starter;
    if (text !== reading.text || updateList) {
      try {
        const doc = article(text, repo, path, page.title, starter);
        if (!doc.isEqualNode(paper.querySelector("article"))) refreshArticle(doc);
        reading.text = text;
        reading.starter = starter;
        pageCrumb(project,page);
        document.title = page.title + " · Quilt";
      } catch (error) {
        projects = previous;
        throw error;
      }
    }
    reading.edit = edit;
    liveStatus();
  } catch {
    // An editor may briefly replace or lock a file. Retry without clearing the reader.
    if (force && ready()) liveStatus(t("Refresh unavailable. Showing last copy.","Aktualisierung nicht verfügbar. Letzte Fassung wird angezeigt."));
  } finally {
    syncing = false;
    if (force && id === generation) $("#refresh").classList.remove("busy");
  }
}

async function poll() {
  if (busy || document.hidden || importDialog.open || $("#refresh").classList.contains("busy") ||
      !["#changes","#status"].includes(location.hash) || $("#paper .file[open]")) return;
  busy = true;
  const id = generation;
  try {
    const active = projects.find(p=>p.name===selectedProject);
    const status = location.hash === "#status";
    const next = await feed(status ? active.name : null);
    if (id !== generation) return;
    message();
    const key = JSON.stringify(next);
    if (key !== lastFeed) {
      // Rebuilding replaces every control. Keep keyboard focus on the same filter, row or link.
      const controls = () => [...paper.querySelectorAll("button, a, summary")];
      const name = n => n.dataset.key ?? (n.matches("summary") ? n.parentElement.dataset.key ?? n.textContent : n.href || n.textContent);
      const focused = paper.contains(document.activeElement) && document.activeElement;
      const keep = focused && [name(focused), controls().filter(n => name(n) === name(focused)).indexOf(focused)];
      if (status) paper.replaceChildren(statusView(active,next));
      else {
        const label = d => d.dataset.key ?? d.firstElementChild.textContent;
        const expanded = new Set([...paper.querySelectorAll("details[open]")].map(label));
        const list = timeline(next);
        list.querySelectorAll("details").forEach(d => { if (expanded.has(label(d))) d.open = true; });
        paper.replaceChildren(el("h1",t("Changes","Änderungen")),list);
      }
      lastFeed = key;
      if (keep) {
        const same = controls().filter(n => name(n) === keep[0]);
        (same[keep[1]] ?? same[0])?.focus({preventScroll:true});
      }
    }
  } catch { if(id===generation) message(t("Connection lost. Quilt will retry automatically.","Verbindung unterbrochen. Quilt versucht es erneut.")); }
  finally {busy = false;}
}
query.addEventListener("input",()=>sidebar(target().repo,target().path));
query.addEventListener("keydown",ev=>{
  if(ev.key==="Enter" && !ev.isComposing) { ev.preventDefault(); $("#pages a")?.click(); }
  if(ev.key==="ArrowDown") { ev.preventDefault(); $("#pages a")?.focus(); }
});
$("#projects").onchange = ev => {
  const project = projects.find(p => p.name === ev.target.value);
  if (!project) return;
  toggleMenu(false);
  query.value = "";
  if (location.hash === "#status") {
    selectedProject = project.name;
    focusState = "";
    show(true);
    return;
  }
  const hash = route(project.name, homePage(project)?.path || "");
  if (hash === location.hash) show();
  else location.hash = hash;
};
$("#side").addEventListener("click",ev=>{
  const a=ev.target.closest("a");
  if(!a || a.id==="library")return;
  toggleMenu(false);
  query.value="";
  if(a.hash===location.hash) show();
});
$("#menu").onclick=()=>toggleMenu(true);
$("#shade").onclick=()=>toggleMenu(false);
$("#versions").onclick=pageHistory;
$("#edit-page").onclick=editPage;
$("#import-pages").onclick=importPages;
$("#close").onclick=()=>historyDialog.close();
historyDialog.addEventListener("close",()=> {
  $("#comparison").replaceChildren();
  $("#restore-version").onclick = null;
  $("#snapshots").onclick = $("#commits").onclick = $("#cancel").onclick = null;
  syncWiki();
});
$("#refresh").onclick=()=>reading?.hash === location.hash && projects[0]?.revision ? syncWiki(true) : show(true);
document.addEventListener("keydown",ev=>{
  if(historyDialog.open) return;
  // Close the drawer first so focus returns to the menu button before the list is rebuilt.
  if(ev.key==="Escape"){toggleMenu(false);query.value="";sidebar(target().repo,target().path);query.blur();}
  if (ev.altKey || (ev.shiftKey && ev.ctrlKey) || ev.metaKey || ev.isComposing) return;
  // Search shortcut: Press Ctrl+K to open Search from any page.
  // Why: Keep both hands on the keyboard while reading.
  const shortcut = ev.ctrlKey && ev.key.toLowerCase() === "k";
  const slash = ev.key === "/" && !ev.ctrlKey && !ev.metaKey && ev.target !== query;
  if(shortcut || slash){
    ev.preventDefault();
    if (matchMedia("(max-width:820px)").matches)toggleMenu(true);
    query.focus();
    if (shortcut) query.select();
  }
});
window.addEventListener("hashchange",()=>show());
window.addEventListener("scroll",trackSection,{passive:true});
window.addEventListener("resize",trackSection);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) { syncWiki(); poll(); watchProject(); }
});
setInterval(watchProject, 1600);
setInterval(syncWiki, 2500);
setInterval(poll, 7500);
// `quilt app` stops its local server once no open page has reported for a while.
setInterval(() => fetch("api/alive",{cache:"no-store"}).catch(() => {}), 30000);
show();
