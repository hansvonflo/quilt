"use strict";

// Enhanced Markdown stays readable as plain text in any other editor.
const QuiltArticles = (() => {
  const german = () => document.documentElement.lang === "de";
  const node = (tag, cls, text) => {
    const item = document.createElement(tag);
    if (cls) item.className = cls;
    if (text) item.textContent = text;
    return item;
  };
  const icons = new Map([
    ["knowledge-architect", "M3 5h5v5H3z M16 5h5v5h-5z M10 15h5v5h-5z M8 7.5h8 M12.5 8v7"],
    ["technical-writer", "M4 20l5-1 12-12-4-4L5 15z M14 6l4 4 M4 20l4-4"],
    ["decision-historian", "M4 12a8 8 0 1 1 2.4 5.7 M4 6v6h6 M12 8v5l3 2"],
    ["visual-designer", "M3 5h18v14H3z M3 16l5-5 5 5 4-4 4 4 M16 9a1 1 0 1 1-2 0 1 1 0 1 1 2 0"],
    ["research-editor", "M16 10a6 6 0 1 1-12 0 6 6 0 1 1 12 0 M15 15l6 6"],
    ["onboarding-guide", "M3 6q5-2 9 1 4-3 9-1v13q-5-2-9 1-4-3-9-1z M12 7v13"],
    ["quality-reviewer", "M12 3l8 3v5q0 6-8 10-8-4-8-10V6z M8.7 12l2 2 4.7-5"],
    ["knowledge-curator", "M12 3L2 8l10 5 10-5z M2 12l10 5 10-5 M2 16l10 5 10-5"],
    ["maintenance-editor", "M4 12a8 8 0 0 1 14-5l2 2 M20 4v5h-5 M20 12a8 8 0 0 1-14 5l-2-2 M4 20v-5h5"],
    ["human", "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 20a8 6 0 0 1 16 0"]
  ]);
  function icon(path) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    const shape = document.createElementNS(ns, "path");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    shape.setAttribute("d", path);
    svg.append(shape);
    return svg;
  }
  function decorate(article, roles) {
    const heading = article.querySelector(":scope > h1");
    if (!heading || !roles?.length) return;
    const byline = node("div", "quilt-byline");
    byline.append(node("span", "byline-label", german() ? "Beiträge" : "By"));
    for (const role of roles) {
      const label = role === "human" ? (german() ? "Redaktion" : "Human editor")
        : role.split("-").filter(Boolean).map(word => word[0].toUpperCase()+word.slice(1)).join(" ");
      const author = node("span", "byline-role", label);
      if (icons.has(role)) author.prepend(icon(icons.get(role)));
      byline.append(author);
    }
    heading.after(byline);
  }

  function flow(text) {
    // Keep malformed diagrams as code so that no information goes missing.
    const lines = text.trim().split(/\r?\n/);
    if (lines.length < 2 || lines.length > 6) return null;
    const figure = node("figure", "quilt-flow");
    const list = node("ol");
    list.setAttribute("aria-label", german() ? "Ablauf" : "Workflow");
    for (const [i,line] of lines.entries()) {
      const [label, detail, extra] = line.split("|").map(part => part.trim());
      if (!label || extra !== undefined) return null;
      const step = node("li");
      const marker = node("span", "flow-marker", String(i+1).padStart(2,"0"));
      marker.setAttribute("aria-hidden", "true");
      step.append(marker, node("strong", null, label));
      if (detail) step.append(node("span", "flow-detail", detail));
      list.append(step);
    }
    const replay = node("button");
    replay.type = "button";
    replay.title = german() ? "Ablauf erneut zeigen" : "Replay flow";
    replay.setAttribute("aria-label", replay.title);
    replay.append(icon("M4 12a8 8 0 1 1 2.4 5.7 M4 6v6h6"));
    replay.onclick = () => {
      for (const animation of list.getAnimations({subtree:true})) {
        animation.currentTime = 0;
        animation.play();
      }
    };
    figure.append(list, replay);
    // Stack steps early when a long word, such as a German compound, would split in a column.
    const longest = selector => Math.max(0, ...[...list.querySelectorAll(selector)]
      .flatMap(item => item.textContent.split(/\s+/)).map(word => word.length));
    const column = Math.max(longest("strong") * 9, longest(".flow-detail") * 7.3) + 12;
    const needed = 30 + lines.length * column;
    if (needed > 560) figure.dataset.fit = needed > 680 ? "stack" : "680";
    return figure;
  }

  // Keep the user's open groups while navigating within this reader window.
  const expanded = new Map();
  function navigation(nav, searching) {
    if (!searching) {
      const groups = nav.querySelectorAll("details");
      const hasCurrent = nav.querySelector("a[aria-current]");
      for (const [index, group] of groups.entries()) {
        const key = group.dataset.key;
        if (!group.open) group.open = expanded.get(key) ?? (index === 0 && !hasCurrent);
        group.ontoggle = () => {
          if (group.isConnected) expanded.set(key, group.open);
        };
      }
    }
    nav.onkeydown = event => {
      if (event.altKey || event.metaKey || event.ctrlKey || event.shiftKey) return;
      const item = event.target.closest("a, summary");
      if (!item) return;
      const group = item.closest("details");
      const key = event.key;
      if (key === "ArrowLeft" && group) {
        if (item.matches("summary")) group.open = false;
        else group.firstElementChild.focus();
      } else if (key === "ArrowRight" && group && item.matches("summary")) {
        if (group.open) group.querySelector("a")?.focus();
        else group.open = true;
      } else if (["Home","End","ArrowUp","ArrowDown"].includes(key)) {
        const items = [...nav.querySelectorAll(":scope > a, summary, details[open] > a")];
        const pos = items.indexOf(item);
        if (pos < 0) return;
        const at = key === "Home" ? 0 : key === "End" ? items.length-1 :
          key === "ArrowDown" ? pos+1 : pos-1;
        if (at < 0) document.getElementById("search")?.focus();
        else items[at]?.focus();
      } else return;
      event.preventDefault();
    };
  }
  return {flow, decorate, navigation};
})();
