"use strict";

const $ = selector => document.querySelector(selector);
const search = $("#search"), list = $("#projects"), forget = $("#forget");
function setupPrompts(storage, language, client) {
  const place = storage === "classic" ? " --classic" : storage === "local" ? " --local" : "";
  const agents = client === "both" ? " --agent codex --agent claude" :
    client === "claude" ? " --agent claude" : " --agent codex";
  const en = language === "en";
  const command = "quilt init" + place + " --language " + (en ? "en" : "de") + agents + " --register";
  const tools = client === "claude" ? "quilt map" : "quilt_project";
  const init = en ?
    `Set up Quilt only in this project folder. Preview with “${command} --dry-run”. Check for conflicts with existing client settings and preserve custom rules. If the preview is safe, run “${command}”. Report the backup ID and explain how to review the hooks. Leave global trust settings unchanged.` :
    `Richte Quilt nur in diesem Projektordner ein. Erstelle mit „${command} --dry-run“ eine Vorschau. Prüfe Konflikte mit vorhandenen Agenteneinstellungen und bewahre eigene Regeln. Wenn die Vorschau unbedenklich ist, führe „${command}“ aus. Nenne die Sicherungs-ID und erkläre die Hook-Prüfung. Lass globale Vertrauenseinstellungen unverändert.`;
  const wiki = en ?
    `Start with ${tools} and quilt work list. Read existing guidance, sources and tests. Extend this project's wiki using drafts. Write new text in English and preserve the language of existing pages. Link key workflows, decisions, risks and open work from the overview. Run quilt check and quilt status. Only confirm page reviews against the exact source snapshot you inspected.` :
    `Beginne mit ${tools} und quilt work list. Lies vorhandene Anleitungen, Quellen und Tests. Erweitere das Projektwiki über Entwürfe. Schreibe neue Texte auf Deutsch und erhalte die Sprache bestehender Seiten. Verlinke wichtige Abläufe, Entscheidungen, Risiken und offene Arbeiten in der Übersicht. Prüfe mit quilt check und quilt status. Bestätige nur Seiten, die du mit dem genauen Quellstand abgeglichen hast.`;
  return {init, wiki};
}

function updateOptions() {
  const storage = $("#storage").value, client = $("#client").value;
  const who = client === "claude" ? "Claude Code" : "Codex";
  const mode = storage === "classic" ? "Classic uses shared pages in docs/." :
    storage === "local" ? "Local keeps pages in .quilt/wiki/." :
    "Automatic keeps existing wikis and uses Local for new ones.";
  $("#selection").textContent = mode + " Applying setup replaces previous Quilt integrations.";
  $("#init-guide").textContent = "Open the project folder in " + who + " and paste the setup prompt.";
  const review = client === "claude" ? "Review the Quilt hooks in Claude Code." :
    "Review the Quilt hooks in Codex under Settings → Hooks." +
    (client === "both" ? " Check Claude Code too." : "");
  $("#wiki-guide").textContent = review + " Paste the task in a new session.";
  $("#manual").hidden = true;
}
let projects = [], lastResult = null, loading = false, busy = false, revision = 0;
let showSetup = false, feedbackTimer;

function feedback(message = "", error = false) {
  const status = $("#status");
  clearTimeout(feedbackTimer);
  status.classList.toggle("error",error);
  status.textContent = message;
  if (message && !error) feedbackTimer = setTimeout(() => { status.textContent = ""; },4000);
}

async function copyPrompt(button) {
  if (button.classList.contains("copied")) return;
  let text;
  $("#manual").hidden = true;
  if (button.id === "connect") {
    try {
      const response = await fetch("api/setup-prompt",{cache:"no-store"});
      if (!response.ok) throw Error();
      text = (await response.json()).prompt;
      if (typeof text !== "string" || !text.trim()) throw Error();
      feedback();
    } catch {
      feedback("Can’t load the setup prompt. Check the Quilt installation and try again.",true);
      return;
    }
  } else {
    text = setupPrompts($("#storage").value, $("#language").value, $("#client").value)[button.dataset.copy];
  }
  try {
    await navigator.clipboard.writeText(text);
    const label = button.querySelector("span");
    const original = label.textContent;
    button.classList.add("copied");
    label.textContent = "Copied";
    setTimeout(() => {
      label.textContent = original;
      button.classList.remove("copied");
    },2200);
  } catch {
    const area = $("#manual textarea");
    $("#manual").hidden = false;
    area.value = text;
    area.focus();
    area.select();
  }
}

function dateLabel(opened) {
  if (!opened) return "Never";
  const date = new Date(opened*1000), today = new Date();
  if (date.toDateString() === today.toDateString()) {
    return "Today, " + date.toLocaleTimeString("en-GB",{hour:"2-digit",minute:"2-digit"});
  }
  return date.toLocaleDateString("en-GB",{day:"numeric",month:"short",
    year:date.getFullYear() === today.getFullYear() ? undefined : "numeric"});
}

// Only navigate to the project reader served under this library's private URL.
function localURL(path) {
  const root = new URL(".",location.href), target = new URL(path,root);
  if (target.origin !== root.origin || !target.pathname.startsWith(root.pathname)) {
    throw Error("Invalid local address.");
  }
  return target;
}

// Shorten long paths, but keep enough trailing folders to tell same-named projects apart.
function pathLabel(path, others = []) {
  const parts = path.split(/[\\/]/), sep = path.includes("\\") ? "\\" : "/";
  const tail = (segments, count) => segments.slice(-count).join("/").toLowerCase();
  const twins = others.map(other => other.split(/[\\/]/));
  let keep = 2;
  while (keep < parts.length && twins.some(twin => tail(twin,keep) === tail(parts,keep))) keep++;
  return path.length > 58 && parts.length > keep + 2 ? [parts[0],"…",...parts.slice(-keep)].join(sep) : path;
}

function projectRow(project) {
  const row = $("#row").content.firstElementChild.cloneNode(true);
  const open = row.querySelector(".open"), remove = row.querySelector(".remove");
  const name = project.name || project.path;
  row.dataset.id = project.id;
  open.disabled = !project.available;
  open.title = project.path;
  open.setAttribute("aria-label",project.available ? "Open " + name : name + " is unavailable");
  open.setAttribute("aria-description",project.path);
  open.onclick = () => run("open",project.id);
  remove.setAttribute("aria-label","Remove " + name + " from list");
  remove.onclick = () => {
    $("#forget-info strong").textContent = name;
    $("#confirm").onclick = () => {
      forget.close();
      run("forget",project.id);
    };
    forget.showModal();
  };
  const icon = row.querySelector(".icon");
  const initial = Array.from(name.trim())[0]?.toUpperCase() || "Q";
  icon.textContent = initial;
  if (project.logo && project.available) {
    try {
      const img = new Image(42,42);
      img.alt = "";
      img.loading = "lazy";
      img.onerror = () => { icon.textContent = initial; };
      img.src = localURL(project.logo);
      icon.replaceChildren(img);
    } catch { /* Keep the initial for a malformed or non-local logo reference. */ }
  }
  row.querySelector("strong").textContent = name;
  const description = row.querySelector(".description");
  description.textContent = project.description || "";
  description.hidden = !project.description;
  row.querySelector(".path").textContent = pathLabel(project.path, projects
    .filter(other => other !== project && (other.name || other.path) === name).map(other => other.path));
  const policy = row.querySelector(".policy");
  if (project.available && project.storage) {
    const agents = project.agents.map(name => name === "codex" ? "Codex" : "Claude Code");
    policy.textContent = [project.storage === "local" ? "Local" : "Classic",
      project.language.toUpperCase(), agents.join(" + ")].filter(Boolean).join(" · ");
  } else policy.hidden = true;
  row.querySelector(".date").textContent = dateLabel(project.opened);
  row.querySelector(".pages").textContent = !project.available ? "Folder unavailable" :
    project.pages === 1 ? "1 page" : project.pages + " pages";
  return row;
}

function filterProjects() {
  const terms = search.value.toLowerCase().trim().split(/\s+/);
  let count = 0;
  for (const row of list.children) {
    const text = [row.querySelector(".info").textContent, row.querySelector(".policy").textContent,
      row.querySelector(".open").title].join(" ").toLowerCase();
    row.hidden = !terms.every(term => text.includes(term));
    if (!row.hidden) count++;
  }
  $("#no-results").hidden = !!count || !projects.length;
}

function layout() {
  const first = !projects.length;
  document.body.classList.toggle("first",first);
  $("#heading").textContent = first ? "Start a local wiki" : "Projects";
  $("#intro").hidden = !first;
  $("#local").hidden = !first;
  $("#add span").textContent = first ? "Choose project folder" : "Add project";
  $("#guide").hidden = false;
  $("#documents").hidden = false;
  $("#guide").setAttribute("aria-expanded",String(showSetup));
  $("#setup").hidden = !showSetup;
  $("#library").hidden = first;
  $("#example").hidden = projects.some(project => project.example && project.available);
  $("#content").hidden = false;
  if (first) search.value = "";
}

async function refresh() {
  if (loading || busy || forget.open || document.hidden) return;
  loading = true;
  const version = revision;
  try {
    const response = await fetch("api/projects",{cache:"no-store"});
    if (!response.ok) throw Error();
    const data = await response.json();
    if (version !== revision || forget.open) return;
    $("#connection").hidden = true;
    const key = JSON.stringify(data.projects);
    if (key === lastResult) return;
    const focus = document.activeElement;
    const activeId = focus.closest("#projects li")?.dataset.id;
    projects = data.projects.sort((a,b) => b.opened - a.opened || a.name.localeCompare(b.name,"en"));
    list.replaceChildren(...projects.map(projectRow));
    layout();
    filterProjects();
    if (activeId) {
      const row = [...list.children].find(r => r.dataset.id === activeId);
      row?.querySelector(focus.matches(".remove") ? ".remove" : ".open")?.focus({preventScroll:true});
    }
    if (lastResult === null) {
      feedback();
      if (focus === document.body || focus === $("#retry")) (projects.length ? search : $("#connect")).focus();
    }
    lastResult = key;
  } catch {
    if (version === revision) {
      $("#connection").hidden = false;
      if (lastResult === null) feedback();
    }
  } finally { loading = false; }
}

async function post(action, body) {
  const result = await fetch("api/" + action, {
    method:"POST", headers:{"Content-Type":"application/json","X-Quilt-Action":action},
    body:JSON.stringify(body)
  });
  const data = await result.json();
  if (!result.ok || data.error) throw Error(data.error || "The action failed. Try again.");
  return data;
}

function setBusy(value) {
  busy = value;
  $("#example").disabled = $("#documents").disabled = $("#connect").disabled = $("#add").disabled = $("#configure").disabled = value;
  list.inert = value;
  $("#content").setAttribute("aria-busy",String(value));
}

async function run(action, id) {
  if (busy) return;
  const trigger = document.activeElement;
  setBusy(true);
  revision++;
  feedback();
  const delay = setTimeout(() => {
    $("#status").textContent = action === "example" ? "Opening Quilt’s own wiki…" :
      action === "open" ? "Opening project…" :
      action === "forget" ? "Removing project from list…" :
      action === "documents" ? "Choose where to store your imported pages." : "Choose a project folder in the dialog.";
  },400);
  let navigating = false;
  try {
    const data = await post(action,id ? {id} : {});
    feedback();
    if (data.cancelled) return;
    if (action === "forget") {
      feedback("Project removed from the list. Its files are unchanged.");
      return;
    }
    const key = action === "open" ? id : data.id;
    if (action !== "open") {
      clearTimeout(delay);
      $("#status").textContent = "Opening project…";
    }
    const result = action === "open" ? data : await post("open",{id:key});
    const url = localURL(result.url);
    const expected = new URL("project/" + encodeURIComponent(key) + "/",location.href);
    if (url.href !== expected.href) throw Error("Invalid project address.");
    location.assign(url);
    navigating = true;
  } catch (error) {
    feedback(error instanceof TypeError || error instanceof SyntaxError ?
      "Can’t reach Quilt. Try again." : error.message,true);
  } finally {
    clearTimeout(delay);
    if (!navigating) {
      setBusy(false);
      if (action === "forget") (projects.length > 1 ? search : $("#add")).focus();
      else if (document.activeElement === document.body) trigger.focus();
      refresh();
    }
  }
}

$("#example").onclick = () => run("example");
$("#add").onclick = () => run("add");
$("#documents").onclick = () => run("documents");
$("#configure").onclick = () => run("configure");
$("#retry").onclick = refresh;
$("#cancel").onclick = () => forget.close();
$("#guide").onclick = () => {
  showSetup = !showSetup;
  layout();
  (showSetup ? $("#setup-title") : $("#guide")).focus();
};
for (const select of document.querySelectorAll("#options select")) select.onchange = updateOptions;
updateOptions();
for (const button of document.querySelectorAll("[data-copy]")) button.onclick = () => copyPrompt(button);
search.oninput = filterProjects;
$("#clear").onclick = () => { search.value = ""; filterProjects(); search.focus(); };
search.onkeydown = event => {
  const first = list.querySelector("li:not([hidden]) .open:enabled");
  if (event.key === "Enter") first?.click();
  if (event.key === "ArrowDown" && first) { event.preventDefault(); first.focus(); }
  if (event.key === "Escape" && search.value) {
    event.preventDefault();
    search.value = "";
    filterProjects();
  }
};
document.addEventListener("keydown",event => {
  if (forget.open || event.isComposing || event.defaultPrevented) return;
  if (showSetup && event.key === "Escape") { $("#guide").click(); return; }
  if (!projects.length || event.altKey || event.target.matches("textarea,select")) return;
  if (((event.ctrlKey || event.metaKey) && !event.shiftKey && event.key.toLowerCase() === "k") ||
      (event.key === "/" && !event.ctrlKey && !event.metaKey && event.target !== search)) {
    event.preventDefault();
    search.focus();
    search.select();
  }
});
window.addEventListener("pageshow",event => {
  if (event.persisted) {
    setBusy(false);
    feedback();
    refresh();
  }
});
let poll = 0;
// Poll only while the library is visible. Coming back refreshes at once.
function watchProjects() {
  clearInterval(poll);
  poll = document.hidden ? 0 : setInterval(refresh,4000);
  refresh();
}
document.addEventListener("visibilitychange",watchProjects);
window.addEventListener("focus",refresh);
watchProjects();
// `quilt app` stops its local server once no open page has reported for a while.
setInterval(() => fetch("api/alive",{cache:"no-store"}).catch(() => {}),30000);
