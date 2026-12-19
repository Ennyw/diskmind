"use strict";
/* Mise front end: plain DOM, no framework, nothing leaves this computer. */

const TOKEN = document.querySelector('meta[name="mise-token"]').content;
const $ = (id) => document.getElementById(id);
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------------------------------------------------------------- helpers
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : String(kid));
  return el;
}
async function api(path, body) {
  const res = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: { "X-Mise-Token": TOKEN, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({ error: "Mise stopped responding. Is it still running?" }));
  if (!res.ok) throw new Error(data.error || "Something went wrong.");
  return data;
}
const plural = (n, one, many = one + "s") => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const folderOf = (d) => d.slice(0, d.lastIndexOf("/"));
const fileOf = (d) => d.slice(d.lastIndexOf("/") + 1);
const extOf = (n) => { const i = n.lastIndexOf("."); return i > 0 ? n.slice(i) : ""; };
const leaf = (f) => (f === "_Duplicates" ? "Duplicates" : f.split("/").pop());
const pretty = (f) => (f === "_Duplicates" ? "Duplicates" : f.replace(/\//g, " / "));
const mb = (b) => (b >= 1e9 ? (b / 1e9).toFixed(1) + " GB" : b >= 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1e3)) + " KB");
const safePart = (s) => s.replace(/[<>:"\\|?*\x00-\x1f]/g, "").trim().replace(/[. ]+$/, "");
const thumbUrl = (root, i) => `/api/thumb?root=${encodeURIComponent(root)}&i=${i}&t=${encodeURIComponent(TOKEN)}`;
const IMG = /^(PNG|JPE?G|JPG_SMALL|WEBP|GIF|BMP|HEIC|TIFF?|PSD)$/;
function ago(t) {
  const s = Date.now() / 1000 - t;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
function rand(seed) {             // small deterministic random, so a pile looks the same between refreshes
  let x = 0;
  for (const c of String(seed)) x = (x * 31 + c.charCodeAt(0)) | 0;
  return () => { x = (x * 1103515245 + 12345) | 0; return ((x >>> 8) & 0xffff) / 0xffff; };
}

const SVGNS = "http://www.w3.org/2000/svg";
function s(tag, attrs = {}, ...kids) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null) el.setAttribute(k, v);
  for (const kid of kids.flat()) if (kid != null) el.append(kid.nodeType ? kid : String(kid));
  return el;
}
const folderIcon = (cls = "") => s("svg", { viewBox: "0 0 32 32", class: cls, "aria-hidden": "true" }, s("use", { href: "#folder" }));
const chevron = () => s("svg", { viewBox: "0 0 16 16", class: "chev", "aria-hidden": "true" }, s("path", { d: "M6 3.5 10.5 8 6 12.5", "stroke-linecap": "round", "stroke-linejoin": "round" }));

function toast(msg, { error = false, action = null, ms = 6000 } = {}) {
  const el = h("div", { class: "toast" + (error ? " error" : ""), role: error ? "alert" : "status" }, h("span", {}, msg));
  if (action) el.append(h("button", { type: "button", onclick: () => { el.remove(); action.run(); } }, action.label));
  $("toasts").append(el);
  setTimeout(() => el.remove(), error ? ms + 4000 : ms);
  while ($("toasts").children.length > 3) $("toasts").firstChild.remove();
}
const fail = (e) => toast(e.message, { error: true });

// ---------------------------------------------------------------- theme
function setTheme(t) { document.documentElement.dataset.theme = t; localStorage.setItem("mise-theme", t); }
setTheme(localStorage.getItem("mise-theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
$("theme").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");

// ---------------------------------------------------------------- state
const S = {
  desk: null, since: Date.now() / 1000,
  root: localStorage.getItem("mise-root"), // the folder on screen
  moves: null, scanned: null,             // its plan, and which scan it came from
  dirty: false, open: new Set(), busy: false,
};
const current = () => S.desk && S.desk.folders.find((f) => f.path === S.root);
const list = (xs) => (xs.length <= 1 ? xs.join("") : xs.slice(0, -1).join(", ") + " and " + xs[xs.length - 1]);

// ---------------------------------------------------------------- polling: everything updates itself
let pollTimer;
async function refresh() {
  clearTimeout(pollTimer);
  try {
    const d = await api("/api/desk?since=" + S.since);
    S.desk = d;
    for (const e of d.events) {
      toast(`Autopilot tidied ${plural(e.files, "file")} in ${e.name}.`, { action: { label: "Undo", run: () => undo([e.id]) }, ms: 12000 });
      S.since = Math.max(S.since, e.when);
    }
    if (!current()) select((d.folders.find((f) => f.loose) || d.folders[0] || {}).path || null, true);
    renderSide();
    await syncMain();
  } catch (e) {
    $("side-status").textContent = e.message;
  }
  pollTimer = setTimeout(refresh, document.hidden ? 8000 : S.desk && S.desk.busy ? 900 : 3000);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });

// ---------------------------------------------------------------- sidebar
function renderSide() {
  const d = S.desk;
  const key = JSON.stringify([d.folders.map((f) => [f.path, f.name, f.status, f.loose, f.unsure, f.autopilot]), S.root]);
  if ($("folders").dataset.k !== key) {
    $("folders").dataset.k = key;
    $("folders").replaceChildren(...d.folders.map((f) => {
      const busy = f.status === "scanning" || f.status === "queued" || f.status === "waiting";
      const n = busy ? h("span", { class: "n" }, h("span", { class: "spin", "aria-label": "Looking" }))
        : h("span", { class: "n" + (f.unsure ? " call" : "") }, f.autopilot ? h("span", { class: "auto", title: "Autopilot is on" }, "Auto") : null, f.loose ? String(f.loose) : null);
      return h("li", {}, h("button", {
        type: "button", class: "fold", "aria-current": String(f.path === S.root), title: f.path,
        onclick: () => { if (f.path !== S.root && leaveOk()) select(f.path); },
      }, folderIcon(), h("span", { class: "name" }, f.name), n));
    }));
  }
  const scanning = d.folders.find((f) => f.status === "scanning");
  const pilots = d.folders.filter((f) => f.autopilot).length;
  $("side-status").textContent = scanning
    ? `${scanning.name}: ${(scanning.stage || "looking").toLowerCase()}${scanning.total ? `, ${scanning.done} of ${scanning.total}` : ""}`
    : d.folders.length ? `Watching ${plural(d.folders.length, "folder")}` + (pilots ? `, ${pilots} on autopilot` : "") : "";
  const ready = d.folders.filter((f) => f.sure);
  const sure = ready.reduce((a, f) => a + f.sure, 0);
  $("tidy-all").hidden = ready.length < 2;
  $("tidy-all").textContent = `Tidy all ${ready.length} folders (${sure})`;
}
$("tidy-all").onclick = async () => {
  try {
    const r = await api("/api/apply-all", {});
    const n = r.runs.reduce((a, x) => a + x.files, 0);
    if (n) toast(`Tidied ${plural(n, "file")} in ${plural(r.runs.length, "folder")}.`, { action: { label: "Undo", run: () => undo(r.runs.map((x) => x.id)) }, ms: 14000 });
    r.errors.forEach((e) => toast(e, { error: true }));
  } catch (e) { fail(e); }
  S.scanned = null; S.dirty = false; refresh();
};

const leaveOk = () => !S.dirty || confirm("Leave without tidying? The changes you made here will be lost.");
function select(path, quiet = false) {
  S.root = path;
  if (path) localStorage.setItem("mise-root", path);
  S.moves = null; S.scanned = null; S.dirty = false; S.open.clear();
  closePop();
  if (!quiet) { renderSide(); syncMain(); $("main").scrollTop = 0; }
}

// ---------------------------------------------------------------- main pane
async function syncMain() {
  const f = current();
  if (!f) return renderEmpty();
  if (f.status === "ready" && f.scanned !== S.scanned && !S.dirty && !S.busy) {
    try {
      const plan = await api("/api/plan?root=" + encodeURIComponent(f.path));
      if (S.root !== f.path) return;
      S.moves = plan.moves.map((m) => ({ ...m, skip: false }));
      S.scanned = f.scanned;
    } catch (e) { return fail(e); }
  } else if (f.status === "clean" && !S.dirty && !S.busy) {
    S.moves = []; S.scanned = f.scanned;
  }
  renderMain();
}

function renderHead(f) {
  $("head").hidden = false;
  $("title").textContent = f.name;
  const pilot = $("pilot");
  pilot.checked = !!f.autopilot;
  pilot.onchange = () => setPilot(f, pilot.checked);
  $("reveal").onclick = () => api("/api/open", { root: f.path }).catch(fail);
  const meta = $("meta");
  const moves = S.moves || [];
  const moving = moves.filter((m) => !m.skip && !m.unsure);
  const ask = moves.filter((m) => m.unsure && !m.skip);
  const tidy = $("tidy");
  if (S.moves && moves.length) {
    const drawers = new Set(moving.map((m) => folderOf(m.dest).split("/")[0])).size;
    meta.replaceChildren(`${plural(moves.length, "loose file")}, going into ${plural(drawers, "drawer")}.`,
      ask.length ? " " : "", ask.length ? h("span", { class: "call" }, `${ask.length} ${ask.length === 1 ? "needs" : "need"} you.`) : "");
    const clash = new Set(), seen = new Set();
    for (const m of moving) { const k = m.dest.toLowerCase(); if (seen.has(k)) clash.add(k); seen.add(k); }
    tidy.hidden = false;
    tidy.disabled = !moving.length || clash.size > 0 || S.busy;
    tidy.textContent = clash.size ? "Two files share a name" : moving.length ? `Tidy ${plural(moving.length, "file")}` : "Tidy";
    tidy.title = ask.length ? `Files that need you stay put until you choose. Ctrl+Enter` : "Ctrl+Enter";
  } else {
    tidy.hidden = true;
    meta.textContent = f.status === "error" ? f.error || "Mise couldn't read this folder." : f.path;
  }
}

function renderMain() {
  const f = current();
  renderHead(f);
  const body = $("body");
  if (!S.moves) {               // first look at this folder
    const n = f.total ? Math.round((f.done / f.total) * 100) : null;
    body.replaceChildren(h("div", { class: "scan" },
      h("h2", {}, f.status === "error" ? "Mise couldn't read this folder" : `Looking through ${f.name}`),
      h("p", {}, f.status === "error" ? f.error : f.stage ? `${f.stage}${f.total ? `, ${f.done} of ${f.total}` : ""}.` : "Waiting for another folder to finish."),
      f.status === "error" ? null : h("div", { class: "bar" + (n == null ? " loop" : "") }, h("span", { dataset: { w: n ?? "" } })),
      h("div", { class: "ghost-rows" }, h("i"), h("i"), h("i"))));
    const bar = body.querySelector(".bar span");
    if (bar && n != null) bar.style.width = n + "%";
    return;
  }
  if (!S.moves.length) return renderTidy(f);
  const kids = [flow(), calls(), drawers(), h("p", { class: "flow-cap" },
    "Open a drawer to see its files. Click a file to rename it or send it somewhere else, or drag it onto another drawer. ",
    h("button", { type: "button", class: "side-link", onclick: () => watch(f.path, false) }, "Stop watching this folder"))];
  body.replaceChildren(...kids.filter(Boolean));
}

function renderTidy(f) {
  const others = S.desk.folders.filter((x) => x.loose && x.path !== f.path);
  $("body").replaceChildren(h("div", { class: "empty" },
    h("div", { class: "empty-art" }, folderIcon("big"), h("div", { class: "tick" }, s("svg", { viewBox: "0 0 16 16" }, s("path", { d: "M3.5 8.5 6.5 11.5 12.5 4.5" })))),
    h("h2", {}, `${f.name} is tidy`),
    h("p", {}, f.autopilot
      ? "Autopilot is on. New files that Mise is sure about get put away by themselves, and the rest show up here."
      : "Mise keeps watching. New files show up here the moment they land. Turn on Autopilot and you won't have to come back at all."),
    others.length ? h("button", { type: "button", class: "btn primary big", onclick: () => select(others[0].path) }, `${others[0].name} has ${plural(others[0].loose, "loose file")}`) : null));
}

function renderEmpty() {
  $("head").hidden = true;
  $("body").replaceChildren(h("div", { class: "empty" },
    folderIcon("big"),
    h("h2", {}, "Which folder always ends up a mess?"),
    h("p", {}, "Point Mise at it. It reads every loose file, works out where each one belongs, and keeps watching for new ones."),
    h("button", { type: "button", class: "btn primary big", onclick: openAdder }, "Add a folder")));
}

// ---------------------------------------------------------------- groups shared by the flow and the drawer list
function groups() {
  const ask = [], stay = [], dups = [], by = new Map();
  for (const m of S.moves) {
    if (m.skip) stay.push(m);
    else if (m.unsure) ask.push(m);
    else if (m.dest.startsWith("_Duplicates/")) dups.push(m);
    else { const f = folderOf(m.dest); if (!by.has(f)) by.set(f, []); by.get(f).push(m); }
  }
  const out = [...by.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]))
    .map(([folder, ms]) => ({ key: folder, folder, kind: "drawer", ms }));
  if (dups.length) out.push({ key: "_Duplicates", folder: "_Duplicates", kind: "dup", ms: dups });
  if (stay.length) out.push({ key: "_stay", folder: null, kind: "stay", ms: stay });
  return { ask, drawers: out };
}

// ---------------------------------------------------------------- the flow: loose files fanning out into drawers
function flow() {
  const { ask, drawers } = groups();
  const top = new Map();        // the flow shows top-level drawers; the list below has the detail
  for (const g of drawers.filter((g) => g.kind === "drawer")) {
    const t = g.folder.split("/")[0];
    if (!top.has(t)) top.set(t, { key: t, kind: "drawer", label: t, ms: [], subs: [] });
    top.get(t).ms.push(...g.ms); top.get(t).subs.push(g.key);
  }
  let rows = [...(ask.length ? [{ key: "_ask", kind: "call", label: "Needs you", ms: ask }] : []),
    ...[...top.values()].sort((a, b) => b.ms.length - a.ms.length || a.label.localeCompare(b.label)),
    ...drawers.filter((g) => g.kind !== "drawer").map((g) => ({ ...g, label: g.kind === "stay" ? "Staying put" : "Duplicates" }))];
  const total = S.moves.length;
  const panel = h("section", { class: "panel flow", "aria-label": "Where the loose files are going" });
  const draw = () => {
    const W = Math.max(panel.clientWidth - 48, 320);
    const narrow = W < 640;
    const L = narrow ? 92 : 150, R = narrow ? 150 : 270, gap = 8;
    const unit = Math.min(13, 320 / total);
    const hs = rows.map((r) => Math.max(5, r.ms.length * unit));
    const H = Math.max(hs.reduce((a, b) => a + b, 0) + gap * (rows.length - 1), 120);
    const srcH = hs.reduce((a, b) => a + b, 0), srcY = (H - srcH) / 2;
    const x0 = L + 6, x1 = W - R;
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": rows.map((r) => `${r.ms.length} to ${pretty(r.label)}`).join(", ") });
    svg.append(s("text", { class: "src-n", x: 0, y: H / 2 + 4 }, total.toLocaleString()),
      s("text", { class: "src-l", x: 0, y: H / 2 + 24 }, total === 1 ? "loose file" : "loose files"),
      s("rect", { class: "src", x: L, y: srcY, width: 6, height: srcH, rx: 3 }));
    let sy = srcY, ty = 0;
    const ribs = s("g"), done = s("g"), nodes = s("g"), labs = s("g"), hits = s("g");
    rows.forEach((r, i) => {
      const hh = hs[i], c = (x0 + x1) / 2;
      const d = `M${x0},${sy} C${c},${sy} ${c},${ty} ${x1},${ty} L${x1},${ty + hh} C${c},${ty + hh} ${c},${sy + hh} ${x0},${sy + hh} Z`;
      const rib = s("path", { d, class: "rib" + (r.kind === "call" ? " call" : r.kind === "drawer" ? " warm" : "") });
      ribs.append(rib);
      if (r.kind === "drawer" || r.kind === "dup") done.append(s("path", { d, class: "done-rib" }));
      nodes.append(s("rect", { class: "node " + r.kind, x: x1, y: ty, width: 6, height: hh, rx: 2 }));
      const my = ty + hh / 2 + 4.5;
      const sub = r.subs && r.subs.length > 1 ? `  ${r.subs.length} drawers` : r.subs && r.subs[0].includes("/") ? "  " + leaf(r.subs[0]) : "";
      labs.append(s("text", { class: "lab", x: x1 + 18, y: my }, pretty(r.label), sub ? s("tspan", { class: "lab-n" }, sub) : null),
        s("text", { class: "lab-n", x: W, y: my, "text-anchor": "end" }, r.ms.length));
      const hit = s("rect", { class: "hit", x: x0, y: Math.min(sy, ty) - gap / 2, width: W - x0, height: Math.max(hh, 18) + Math.abs(sy - ty) * 0 + gap });
      hit.setAttribute("y", ty - gap / 2); hit.setAttribute("x", x1 - 40); hit.setAttribute("width", W - x1 + 40); hit.setAttribute("height", hh + gap);
      const on = (v) => rib.classList.toggle("hi", v);
      rib.addEventListener("mouseenter", () => on(true)); rib.addEventListener("mouseleave", () => on(false));
      hit.addEventListener("mouseenter", () => on(true)); hit.addEventListener("mouseleave", () => on(false));
      const go = () => reveal(r);
      rib.addEventListener("click", go); hit.addEventListener("click", go);
      rib.style.cursor = "pointer";
      hits.append(hit);
      sy += hh; ty += hh + gap;
    });
    const clip = s("clipPath", { id: "sweep" }, s("rect", { x: 0, y: 0, width: 0, height: H }));
    const grad = s("linearGradient", { id: "warm", x1: 0, x2: 1, y1: 0, y2: 0 },
      s("stop", { offset: "0", class: "g0" }), s("stop", { offset: "1", class: "g1" }));
    done.setAttribute("clip-path", "url(#sweep)");
    svg.append(s("defs", {}, clip, grad), ribs, done, nodes, labs, hits);
    panel.replaceChildren(svg);
  };
  requestAnimationFrame(draw);
  new ResizeObserver(() => requestAnimationFrame(draw)).observe(panel);
  return panel;
}

function reveal(r) {
  if (r.kind === "call") return $("calls")?.scrollIntoView({ behavior: REDUCED ? "auto" : "smooth", block: "center" });
  if (r.more) return $("drawers")?.scrollIntoView({ behavior: REDUCED ? "auto" : "smooth", block: "start" });
  (r.subs || [r.key]).forEach((k) => S.open.add(k));
  renderMain();
  document.querySelector(`.drawer[data-key="${CSS.escape((r.subs || [r.key])[0])}"]`)?.scrollIntoView({ behavior: REDUCED ? "auto" : "smooth", block: "center" });
}

function sweep() {                 // the ribbons fill in, left to right, as the files go
  const rect = document.querySelector("#sweep rect");
  if (!rect || REDUCED) return Promise.resolve();
  const W = Number(document.querySelector(".flow svg").getAttribute("viewBox").split(" ")[2]);
  return new Promise((done) => {
    const t0 = performance.now(), dur = 650;
    const step = (t) => {
      const p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3);
      rect.setAttribute("width", e * W);
      if (p < 1) requestAnimationFrame(step); else setTimeout(done, 180);
    };
    requestAnimationFrame(step);
  });
}

// ---------------------------------------------------------------- files that need a decision
function thumb(m) {
  const ext = extOf(m.src).slice(1).toUpperCase() || "FILE";
  const box = h("div", { class: "th" });
  if (IMG.test(ext)) {
    const img = h("img", { src: thumbUrl(S.root, m.id), alt: "", loading: "lazy", draggable: "false" });
    img.onerror = () => img.replaceWith(h("span", { class: "ext" }, ext));
    box.append(img);
  } else box.append(h("span", { class: "ext" }, ext));
  return box;
}

function calls() {
  const { ask } = groups();
  if (!ask.length) return null;
  return h("section", { id: "calls", class: "calls" },
    h("h2", { class: "section-title call" }, "Needs you", h("span", { class: "n" }, ask.length),
      h("span", { class: "aside" }, "Mise isn't sure where these go. They stay put until you choose.")),
    h("div", { class: "panel" }, ask.map((m) => {
      const alts = [...new Set([...(m.alts || []), folderOf(m.proposed)])].filter((f) => !f.startsWith("_")).slice(0, 3);
      return h("div", { class: "call-row" }, thumb(m),
        h("div", { class: "call-main" },
          h("div", { class: "call-name" }, h("b", { title: m.src }, fileOf(m.dest)), h("span", {}, m.why)),
          h("div", { class: "choices" },
            alts.map((f) => h("button", { type: "button", class: "choice", title: pretty(f), onclick: () => setFolder(m, f) }, folderIcon(), leaf(f))),
            h("button", { type: "button", class: "choice quiet", onclick: (e) => openPop(m, e.currentTarget, true) }, "Somewhere else"),
            h("button", { type: "button", class: "choice quiet", onclick: () => { m.skip = true; m.unsure = false; touched(); } }, "Leave it"))));
    })));
}

// ---------------------------------------------------------------- drawers
function drawers() {
  const { drawers: gs } = groups();
  if (!gs.length) return null;
  return h("section", { id: "drawers" },
    h("h2", { class: "section-title" }, "Drawers"),
    h("div", { class: "panel drawers" }, gs.map(drawer)));
}

function drawer(g) {
  const open = S.open.has(g.key);
  const label = g.kind === "stay" ? "Staying put" : g.kind === "dup" ? "Duplicates" : g.folder;
  const parts = pretty(label).split(" / ");
  const strip = h("span", { class: "strip", "aria-hidden": "true" }, g.ms.slice(0, 5).map(thumb), g.ms.length > 5 ? h("span", { class: "more" }, `+${g.ms.length - 5}`) : null);
  const sub = g.kind === "dup" ? "Exact copies, set aside so you can check them. Nothing is deleted." : g.kind === "stay" ? "You chose to leave these where they are." : null;
  const row = h("button", { type: "button", class: "drawer-row", "aria-expanded": String(open), onclick: () => { open ? S.open.delete(g.key) : S.open.add(g.key); renderMain(); } },
    folderIcon(),
    h("span", { class: "path", title: sub || pretty(label) }, parts.length > 1 ? h("span", { class: "parent" }, parts.slice(0, -1).join(" / ") + " / ") : null, parts[parts.length - 1]),
    strip, h("span", { class: "count" }, plural(g.ms.length, "file")), chevron());
  if (g.folder) {
    row.addEventListener("dragover", (e) => { e.preventDefault(); row.classList.add("drop"); });
    row.addEventListener("dragleave", () => row.classList.remove("drop"));
    row.addEventListener("drop", (e) => {
      e.preventDefault(); row.classList.remove("drop");
      const m = S.moves.find((x) => x.id === Number(e.dataTransfer.getData("text/mise-id")));
      if (m) setFolder(m, g.folder);
    });
  }
  return h("div", { class: `drawer ${g.kind}${open ? " open" : ""}`, dataset: { key: g.key } }, row,
    open ? h("ul", { class: "files" }, g.ms.map(file)) : null);
}

function file(m) {
  const name = fileOf(m.dest);
  const changed = (m.dest !== m.proposed && !m.wasUnsure) || m.skip;
  const li = h("li", { class: "file" + (changed ? " changed" : ""), draggable: "true" },
    h("button", { type: "button", class: "file-btn", title: `${name}\n${m.why}\nClick to rename or move`, onclick: (e) => openPop(m, e.currentTarget) },
      thumb(m), h("span", { class: "nm" }, name),
      name !== m.src ? h("span", { class: "was", title: m.src }, "was ", h("s", {}, m.src)) : h("span", { class: "sub" }, m.why)));
  li.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/mise-id", String(m.id)); e.dataTransfer.effectAllowed = "move"; li.classList.add("dragging"); });
  li.addEventListener("dragend", () => li.classList.remove("dragging"));
  return li;
}

function touched() { S.dirty = true; renderMain(); }
function setFolder(m, folder) {
  m.wasUnsure = m.wasUnsure || m.unsure;
  m.skip = false; m.unsure = false;
  m.dest = `${folder}/${fileOf(m.dest)}`;
  touched();
  const learns = m.learnable && folder !== folderOf(m.proposed) && !/^(_Duplicates|Design projects)/.test(folder);
  toast(`${fileOf(m.dest)} goes in ${pretty(folder)}.` + (learns ? " Mise will remember." : ""), { ms: 3500 });
}

// ---------------------------------------------------------------- tidy
async function tidy() {
  const f = current();
  if (!f || $("tidy").disabled || $("tidy").hidden) return;
  S.busy = true;
  $("tidy").disabled = true;
  $("tidy").textContent = "Tidying";
  await sweep();
  try {
    const r = await api("/api/apply", { root: f.path, moves: S.moves.map((m) => ({ id: m.id, dest: m.dest, skip: m.skip || m.unsure })) });
    toast(`Tidied ${plural(r.run.files, "file")}.` + (r.learned ? ` Mise learned from ${plural(r.learned, "correction")}.` : ""),
      { action: { label: "Undo", run: () => undo([r.run.id]) }, ms: 12000 });
    S.moves = S.moves.filter((m) => m.unsure && !m.skip);   // what's left until the rescan lands
    S.dirty = false; S.open.clear();
  } catch (e) { fail(e); }
  S.busy = false;
  renderMain();
  refresh();
}
$("tidy").onclick = tidy;

async function setPilot(f, on) {
  try {
    await api("/api/autopilot", { root: f.path, on });
    toast(on ? `Autopilot is on for ${f.name}. Files Mise is sure about get tidied by themselves.` : `Autopilot is off for ${f.name}.`, { ms: 7000 });
    if (on) { S.dirty = false; S.scanned = null; }
    refresh();
  } catch (e) { fail(e); }
}

async function undo(ids) {
  let back = 0, skipped = 0;
  for (const id of ids) {
    try { const r = await api("/api/undo", { id }); back += r.restored; skipped += r.skipped.length; } catch (e) { fail(e); }
  }
  if (back || skipped) toast(`Put back ${plural(back, "file")}.` + (skipped ? ` ${plural(skipped, "file")} stayed, because something else is there now.` : ""));
  if (!S.dirty) S.scanned = null;
  refresh();
  if ($("history").open) loadHistory();
}

async function watch(path, on) {
  try {
    const r = await api("/api/watch", { root: path, on });
    if (on) { $("adder").close(); select(r.root || path, true); }
    else { S.root = null; localStorage.removeItem("mise-root"); }
    toast(on ? `Added ${path.split(/[\\/]/).filter(Boolean).pop() || path}. Mise is looking through it now.` : `Mise stopped watching ${path.split(/[\\/]/).filter(Boolean).pop()}.`);
    S.moves = null;
    refresh();
  } catch (e) { fail(e); }
}

// ---------------------------------------------------------------- add a folder
let browsePath = "";
async function browseTo(path) {
  let d;
  try { d = await api("/api/browse?path=" + encodeURIComponent(path || "")); } catch (e) { return fail(e); }
  browsePath = d.path;
  $("browser-path").textContent = d.path ? d.path + (d.loose != null ? `, ${plural(d.loose, "loose file")}` : "") : "This PC";
  $("browser-up").disabled = d.parent == null;
  $("browser-up").onclick = () => browseTo(d.parent);
  $("browser-use").disabled = !d.path;
  $("browser-list").replaceChildren(...(d.dirs.length
    ? d.dirs.map((x) => h("li", {}, h("button", { type: "button", onclick: () => browseTo(x.path) }, folderIcon(), x.name)))
    : [h("li", { class: "none" }, d.error ? `Can't open this folder: ${d.error}` : "No folders inside. Add this one, or go up.")]));
}
function openAdder() {
  const places = (S.desk && S.desk.places) || [];
  $("places").replaceChildren(...places.map((p) => h("button", { type: "button", class: "place", onclick: () => watch(p.path, true) }, folderIcon(), p.name)));
  $("places").hidden = !places.length;
  $("paste-path").value = "";
  $("adder").showModal();
  browseTo("");
}
$("add-folder").onclick = openAdder;
$("browser-use").onclick = () => watch(browsePath, true);
const pasteGo = () => { const v = $("paste-path").value.trim().replace(/^"|"$/g, ""); if (v) watch(v, true); };
$("paste-go").onclick = pasteGo;
$("paste-path").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); pasteGo(); } });

// ---------------------------------------------------------------- history
async function loadHistory() {
  let runs = [];
  try { runs = (await api("/api/history")).runs; } catch (e) { return fail(e); }
  $("history-list").replaceChildren(...(runs.length ? runs.map((r) => h("li", {},
    h("span", { class: "what" }, `${plural(r.files, "file")} tidied ${ago(r.when)}`, r.auto ? h("span", { class: "tag" }, "Autopilot") : null),
    h("span", { class: "where" }, r.root),
    h("span", { class: "act" }, r.undone ? h("span", { class: "gone" }, "Undone") : h("button", { type: "button", class: "btn ghost", onclick: () => undo([r.id]) }, "Undo"))))
    : [h("li", { class: "none" }, "Nothing yet. Whatever Mise tidies shows up here, ready to undo.")]));
}
$("open-history").onclick = async () => { await loadHistory(); $("history").showModal(); };

// ---------------------------------------------------------------- drawers Mise knows
const STANDARD = ["Images/Screenshots", "Images/Photos", "Images/Artwork", "Images/Logos & icons", "Images/Memes",
  "Images/Thumbnails & banners", "Images/Documents & receipts", "Images/Products", "Images/GIFs", "Images/Other images",
  "Documents/Invoices & receipts", "Documents/School & college", "Documents/CV & jobs", "Documents/Money & bank",
  "Documents/Tickets & bookings", "Documents/Letters & forms", "Documents/Guides & manuals", "Documents/Notes",
  "Documents/Work & projects", "Documents/Writing & scripts", "Documents", "Videos", "Audio", "Archives", "Installers",
  "Spreadsheets", "Presentations", "Code", "Other"];

// ---------------------------------------------------------------- the popover: rename, move, leave
let popFor = null, popAll = [];
function popItems(q) {
  const m = popFor, current = m.skip ? null : folderOf(m.dest);
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = popAll.filter((f) => words.every((w) => f.toLowerCase().includes(w)));
  $("pop-list").replaceChildren(...shown.map((f) => {
    const parts = pretty(f).split(" / ");
    return h("li", {}, h("button", { type: "button", role: "option", "aria-selected": String(f === current), onclick: () => { closePop(); if (f !== current) setFolder(m, f); } },
      h("span", {}, parts[0]), parts.length > 1 ? h("span", { class: "sub" }, "/ " + parts.slice(1).join(" / ")) : null));
  }));
  if (!shown.length) $("pop-list").append(h("li", { class: "none" }, `Press Enter to make a drawer called "${q.trim()}".`));
  else if (q.trim()) $("pop-list").querySelector("button").classList.add("next");
}
function openPop(m, anchor, focusFind = false) {
  popFor = m;
  popAll = [...new Set([...S.moves.filter((x) => !x.skip).map((x) => folderOf(x.dest)), ...STANDARD])].filter((f) => f !== "_Duplicates").sort((a, b) => a.localeCompare(b));
  if (m.proposed.startsWith("_Duplicates/")) popAll.unshift("_Duplicates");
  $("pop-name").value = fileOf(m.dest);
  $("pop-find").value = "";
  $("pop-leave").textContent = m.skip ? "Move this file after all" : "Leave this file where it is";
  popItems("");
  const pop = $("pop");
  pop.hidden = false;
  const r = anchor.getBoundingClientRect();
  const w = pop.offsetWidth, ht = pop.offsetHeight;
  pop.style.left = Math.max(12, Math.min(r.left, innerWidth - w - 12)) + "px";
  if (r.bottom + ht + 8 > innerHeight && r.top - ht - 8 > 0) { pop.style.top = "auto"; pop.style.bottom = innerHeight - r.top + 6 + "px"; }
  else { pop.style.bottom = "auto"; pop.style.top = Math.min(r.bottom + 6, innerHeight - ht - 12) + "px"; }
  const sel = pop.querySelector('[aria-selected="true"]');
  if (sel) sel.scrollIntoView({ block: "center" });
  if (focusFind) $("pop-find").focus();
  else { const n = $("pop-name"); n.focus(); const e = extOf(n.value); n.setSelectionRange(0, e ? n.value.length - e.length : n.value.length); }
}
function closePop() { $("pop").hidden = true; popFor = null; }
function saveName() {
  const m = popFor;
  if (!m) return;
  const old = fileOf(m.dest), ext = extOf(old);
  let v = safePart($("pop-name").value.replace(/[\\/]/g, " "));
  if (!v || v === old) return;
  if (ext && !v.toLowerCase().endsWith(ext.toLowerCase())) v += ext;
  m.dest = `${folderOf(m.dest)}/${v}`;
  touched();
}
$("pop-name").addEventListener("keydown", (e) => { if (e.key === "Enter") { saveName(); closePop(); } });
$("pop-name").addEventListener("change", saveName);
$("pop-find").addEventListener("input", (e) => popItems(e.target.value));
$("pop-find").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    const first = $("pop-list").querySelector("button");
    const q = $("pop-find").value;
    if (q.trim() && first) return first.click();
    const v = q.split(/[\\/]/).map(safePart).filter(Boolean).join("/");
    if (!v) return;
    const m = popFor;
    closePop();
    setFolder(m, v);
  }
});
$("pop-leave").onclick = () => { const m = popFor; closePop(); m.skip = !m.skip; touched(); };
$("pop").addEventListener("keydown", (e) => {
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  const btns = [...$("pop-list").querySelectorAll("button")];
  if (!btns.length) return;
  const i = btns.indexOf(document.activeElement);
  btns[(i + (e.key === "ArrowDown" ? 1 : -1) + btns.length) % btns.length].focus();
  e.preventDefault();
});
document.addEventListener("mousedown", (e) => { if (!$("pop").hidden && !$("pop").contains(e.target)) { saveName(); closePop(); } });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("pop").hidden) { closePop(); return; }
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !document.querySelector("dialog[open]")) { e.preventDefault(); tidy(); }
});
window.addEventListener("beforeunload", (e) => { if (S.dirty) { e.preventDefault(); e.returnValue = ""; } });

refresh();
