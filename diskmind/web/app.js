"use strict";
/* DiskMind front end: plain DOM, no framework, nothing leaves this computer. */

const TOKEN = document.querySelector('meta[name="diskmind-token"]').content;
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
    headers: { "X-DiskMind-Token": TOKEN, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({ error: "DiskMind stopped responding. Is it still running?" }));
  if (!res.ok) throw new Error(data.error || "Something went wrong.");
  return data;
}
const plural = (n, one, many = one + "s") => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const folderOf = (d) => d.slice(0, d.lastIndexOf("/"));
const fileOf = (d) => d.slice(d.lastIndexOf("/") + 1);
const extOf = (n) => { const i = n.lastIndexOf("."); return i > 0 ? n.slice(i) : ""; };
const leaf = (f) => (f === "_Duplicates" ? "Duplicates" : f.split("/").pop());
const pretty = (f) => (f === "_Duplicates" ? "Duplicates" : f.replace(/\//g, " / "));
const mb = (b) => (!b ? "Empty" : b >= 1e9 ? (b / 1e9).toFixed(1) + " GB" : b >= 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1e3)) + " KB");
const safePart = (s) => s.replace(/[<>:"\\|?*\x00-\x1f]/g, "").trim().replace(/[. ]+$/, "");
const uri = (x) => { try { return encodeURIComponent(x); } catch { return ""; } };     // a broken file name has no address
const thumbUrl = (root, m) => `/api/thumb?root=${uri(root)}&src=${uri(m.src)}&v=${m.mtime}&t=${encodeURIComponent(TOKEN)}`;
const IMG = /^(PNG|JPE?G|JPG_SMALL|JFIF|WEBP|GIF|BMP|HEIC|HEIF|AVIF|TIFF?|PSD)$/;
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
const BI = {                                 // line icons for buttons, drawn on a 20 grid
  tidy: "M10 2.8l1.5 4.2 4.2 1.5-4.2 1.5L10 14.2 8.5 10 4.3 8.5 8.5 7zM15.5 13.2l.6 1.7 1.7.6-1.7.6-.6 1.7-.6-1.7-1.7-.6 1.7-.6z",
  undo: "M7.5 4.5 4 8l3.5 3.5M4 8h7.5a4.5 4.5 0 0 1 0 9H9",
  trash: "M4 6h12M8 6V4.5h4V6M5.5 6l.8 9.6a1 1 0 0 0 1 .9h5.4a1 1 0 0 0 1-.9L14.5 6M8.5 9v5M11.5 9v5",
  folder: "M3 6.5a1 1 0 0 1 1-1h3.6l1.6 1.7H16a1 1 0 0 1 1 1v6.8a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM10 9.5v3.5M8.3 11.3 10 13l1.7-1.7",
  open: "M11 4h5v5M16 4l-7 7M14 11.5V15a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h3.5",
  enter: "M4 10h10M10 5.5 14.5 10 10 14.5",
  remove: "M4.5 4.5h4v4h-4zM11.5 4.5h4v4h-4zM4.5 11.5h4v4h-4zM12 12l3 3M15 12l-3 3",
  watch: "M2.5 10s2.8-5 7.5-5 7.5 5 7.5 5-2.8 5-7.5 5-7.5-5-7.5-5zM10 8a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
  choose: "M5 10.5 8.3 14 15 6.5",
};
const ic = (name) => s("svg", { viewBox: "0 0 20 20", "aria-hidden": "true" }, s("path", { d: BI[name] }));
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
function setTheme(t) { document.documentElement.dataset.theme = t; localStorage.setItem("diskmind-theme", t); }
setTheme(localStorage.getItem("diskmind-theme") || "dark");
$("theme").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");

// ---------------------------------------------------------------- state
const S = {
  desk: null, since: Date.now() / 1000,
  root: null,                              // the place on screen; null is the home screen
  moves: null, scanned: null,             // its plan, and which scan it came from
  dirty: false, open: new Set(), busy: false, view: "tidy",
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
      toast(`Put away ${plural(e.files, "new file")} in ${e.name}.`, { action: { label: "Undo", run: () => undo([e.id]) }, ms: 12000 });
      S.since = Math.max(S.since, e.when);
    }
    if (S.root && !current()) select(null, true);
    renderSide();
    await syncMain();
  } catch (e) {
    $("side-status").textContent = e.message;
  }
  pollTimer = setTimeout(refresh, document.hidden ? 8000 : S.desk && S.desk.busy ? 900 : 3000);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });

// ---------------------------------------------------------------- folder pills
function renderSide() {
  const d = S.desk;
  const scanning = d.folders.find((f) => f.status === "scanning");
  $("side-status").textContent = scanning
    ? `${scanning.name}: ${scanning.left ? scanning.left.toLowerCase() : (scanning.stage || "looking").toLowerCase()}`
    : d.keep_tidy ? "Keeping everything tidy" : "";
}

const leaveOk = () => !S.dirty || confirm("Leave without tidying? The changes you made here will be lost.");
function select(path, quiet = false) {
  S.root = path;
  S.moves = null; S.scanned = null; S.dirty = false; S.open.clear();
  closePop();
  if (!quiet) { renderSide(); syncMain(); scrollTo(0, 0); }
}

// ---------------------------------------------------------------- main
async function syncMain() {
  if (S.view !== "tidy") return;
  const f = current();
  if (!f) return renderHome();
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
  // only rebuild when something visible changed, so clicks, focus and hover survive the polling
  const key = JSON.stringify([f.path, f.status, f.stage, f.done, f.total, f.left, f.error, S.desk.keep_tidy, S.scanned, S.moves && S.moves.length,
    S.desk.folders.map((x) => [x.path, x.loose])]);
  if (key !== S.drawn) renderMain();
}

const icon = (d) => s("svg", { viewBox: "0 0 20 20", "aria-hidden": "true" }, s("path", { d }));
const ICON = {
  ask: "M7.6 7.4a2.5 2.5 0 1 1 3.4 2.3c-.6.3-1 .9-1 1.6v.4M10 14.6v.1",
  name: "M4 15.5h3l8-8-3-3-8 8zM11 5.5l3 3",
  auto: "M10 2.8v2M10 15.2v2M2.8 10h2M15.2 10h2M4.9 4.9l1.4 1.4M13.7 13.7l1.4 1.4M4.9 15.1l1.4-1.4M13.7 6.3l1.4-1.4M10 6.6a3.4 3.4 0 1 0 0 6.8 3.4 3.4 0 0 0 0-6.8z",
  open: "M7 4.5h8.5V13M15.5 4.5 5 15",
  next: "M7.5 4.5 13 10l-5.5 5.5",
};
const two = (n) => String(n).padStart(2, "0");

function renderMain() {
  if (S.view !== "tidy") return;
  const f = current();
  if (!f) return renderHome(true);
  S.drawn = JSON.stringify([f.path, f.status, f.stage, f.done, f.total, f.left, f.error, S.desk.keep_tidy, S.scanned, S.moves && S.moves.length,
    S.desk.folders.map((x) => [x.path, x.loose])]);
  const main = $("main");
  if (!S.moves) return main.replaceChildren(scanningDesk(f));
  if (!S.moves.length) return main.replaceChildren(cleanDesk(f));
  const kids = [h("div", { class: "desk" }, leftCol(f), rightCol(f)), drawers(),
    h("p", { class: "foot" },
      h("span", {}, "Open a drawer to see its files. Click a file to rename it or send it elsewhere, or drag it onto another drawer."),
      h("button", { type: "button", class: "link", onclick: () => watch(f.path, false) }, `Stop looking after ${f.name}`))];
  main.replaceChildren(...kids.filter(Boolean));
}

function headline(a, b) { return h("h1", { class: "headline" }, h("span", {}, a), h("span", { class: "mute" }, b)); }

function whereBtn(f) {
  return h("span", { class: "r-nav" },
    h("button", { type: "button", class: "back", onclick: () => { if (leaveOk()) select(null); } }, s("svg", { viewBox: "0 0 16 16", "aria-hidden": "true" }, s("path", { d: "M10 3.5 5.5 8 10 12.5" })), "Everything"),
    h("button", { type: "button", class: "where", title: "Show in folder", onclick: () => api("/api/open", { root: f.path }).catch(fail) },
      h("span", {}, f.path), icon(ICON.open)));
}

function leftCol(f) {
  const tops = topRows().filter((r) => r.kind === "drawer");
  return h("div", { class: "left" },
    headline("Every file", "in its place"),
    featureTile(),
    h("div", { class: "minis" }, tops.slice(0, 4).map((r) => {
      const sub = r.subs.length > 1 ? `${r.subs.length} drawers` : r.subs[0].includes("/") ? leaf(r.subs[0]) : "One drawer";
      return h("button", { type: "button", class: "tile mini", onclick: () => reveal(r) },
        h("span", { class: "label" }, r.label),
        h("span", { class: "corner" }, folderIcon()),
        h("span", { class: "count thin" }, r.ms.length),
        h("span", { class: "tag soft" }, sub));
    })));
}

function featureTile() {
  const byNew = [...S.moves].sort((a, b) => b.mtime - a.mtime);
  const m = byNew.find((x) => IMG.test(extOf(x.src).slice(1).toUpperCase())) || byNew[0];
  const isImg = IMG.test(extOf(m.src).slice(1).toUpperCase());
  const ext = extOf(m.src).slice(1).toUpperCase() || "FILE";
  const art = h("div", { class: "art" });
  if (IMG.test(ext)) {
    const img = h("img", { src: thumbUrl(S.root, m), alt: "", draggable: "false" });
    img.onerror = () => img.replaceWith(h("span", { class: "ext" }, ext));
    art.append(img);
  } else art.append(h("span", { class: "ext" }, ext));
  const t = new Date(m.mtime * 1000), today = new Date().toDateString() === t.toDateString();
  const what = isImg ? "Newest image" : "Newest file";
  const when = today ? `${what}, today` : `${what}, ` + t.toLocaleDateString(undefined, { day: "numeric", month: "short" });
  return h("button", { type: "button", class: "tile feature", title: `${m.src}\n${m.why}`, onclick: (e) => openPop(m, e.currentTarget) },
    art, h("div", { class: "shade" }),
    h("div", { class: "over" },
      h("span", { class: "label" }, when),
      h("span", { class: "time thin" }, h("span", {}, two(t.getHours())), h("span", {}, two(t.getMinutes()))),
      h("span", { class: "name" }, fileOf(m.dest)),
      h("span", { class: "tag" }, m.unsure ? "Needs you" : m.skip ? "Staying put" : leaf(folderOf(m.dest)))));
}

function rightCol(f) {
  const moving = S.moves.filter((m) => !m.skip && !m.unsure);
  const ask = S.moves.filter((m) => m.unsure && !m.skip);
  const drawersN = new Set(moving.map((m) => folderOf(m.dest).split("/")[0])).size;
  const clash = new Set(), seen = new Set();
  for (const m of moving) { const k = m.dest.toLowerCase(); if (seen.has(k)) clash.add(k); seen.add(k); }
  const tidyBtn = h("button", {
    type: "button", class: "btn primary big", id: "tidy", disabled: !moving.length || clash.size > 0 || S.busy ? true : null,
    title: ask.length ? "Files that need you stay put until you choose. Ctrl+Enter" : "Ctrl+Enter", onclick: tidy,
  }, clash.size ? null : ic("tidy"), clash.size ? "Two files share a name" : moving.length ? `Tidy ${plural(moving.length, "file")}` : "Tidy");
  return h("div", { class: "right" },
    h("div", { class: "r-head" }, whereBtn(f)),
    h("div", { class: "big-row" },
      h("p", { class: "bignum thin" }, S.moves.length, h("span", { class: "unit mute" }, S.moves.length === 1 ? "loose file" : "loose files")),
      tidyBtn),
    h("p", { class: "sub" }, `Going into ${plural(drawersN, "drawer")}.`, ask.length ? " " : "", ask.length ? h("span", { class: "call" }, `${ask.length} ${ask.length === 1 ? "needs" : "need"} you.`) : ""),
    flow(),
    h("div", { class: "duo" }, orangeTile(ask), keepTile()));
}

function orangeTile(ask) {
  if (ask.length) {
    const m = ask[0];
    const alts = [...new Set([...(m.alts || []), folderOf(m.proposed)])].filter((x) => !x.startsWith("_")).slice(0, 3);
    return h("section", { class: "tile accent orange", id: "calls", "aria-label": "Needs you" },
      h("span", { class: "label" }, ask.length > 1 ? `Needs you, 1 of ${ask.length}` : "Needs you"),
      h("span", { class: "corner" }, icon(ICON.ask)),
      h("div", { class: "file-line" }, thumb(m), h("b", { title: m.src }, fileOf(m.dest))),
      h("p", { class: "why" }, m.why),
      h("div", { class: "chip-row" },
        alts.map((x) => h("button", { type: "button", class: "chip", title: pretty(x), onclick: () => setFolder(m, x) }, leaf(x))),
        h("button", { type: "button", class: "chip quiet", onclick: (e) => openPop(m, e.currentTarget, true) }, "Elsewhere"),
        h("button", { type: "button", class: "chip quiet", onclick: () => { m.skip = true; m.unsure = false; touched(); } }, "Leave it")));
  }
  const renamed = S.moves.filter((m) => !m.skip && fileOf(m.dest) !== m.src && !m.dest.startsWith("_Duplicates/"));
  if (renamed.length) {
    const m = [...renamed].sort((a, b) => b.mtime - a.mtime)[0];
    return h("button", { type: "button", class: "tile accent orange", title: "Click to change this name", onclick: (e) => openPop(m, e.currentTarget) },
      h("span", { class: "label" }, "Clearer names"),
      h("span", { class: "corner" }, icon(ICON.name)),
      h("span", { class: "big thin" }, renamed.length),
      h("p", { class: "note" }, `"${m.src}" becomes "${fileOf(m.dest)}"`));
  }
  return h("section", { class: "tile accent orange" },
    h("span", { class: "label" }, "Nothing to ask"),
    h("span", { class: "corner" }, icon(ICON.ask)),
    h("span", { class: "big" }, "DiskMind is sure about every file"),
    h("p", { class: "note" }, "Check the drawers below if you like, or just tidy."));
}

function keepTile() {
  const on = !!S.desk.keep_tidy;
  const sw = h("input", { type: "checkbox", role: "switch", checked: on ? true : null, "aria-label": "Keep it tidy" });
  sw.onchange = () => setKeep(sw.checked);
  return h("section", { class: "tile accent yellow" },
    h("span", { class: "label" }, "Keep it tidy"),
    h("label", { class: "switch corner" }, sw, h("span", { class: "track", "aria-hidden": "true" })),
    h("span", { class: "big thin" }, on ? "On" : "Off"),
    h("p", { class: "note" }, on
      ? "New files DiskMind is sure about get put away about a minute after they land, everywhere. The rest wait for you."
      : "Turn it on and new files put themselves away from now on. Files already here wait for you. Everything can be undone."));
}

function scanningDesk(f) {
  const n = f.total ? Math.round((f.done / f.total) * 100) : null;
  const err = f.status === "error";
  const bar = h("div", { class: "bar" + (n == null ? " loop" : "") }, h("span"));
  if (n != null) bar.firstChild.style.width = n + "%";
  return h("div", { class: "desk scan" },
    h("div", { class: "left" }, headline(err ? "Couldn't read" : "Looking through", f.name),
      h("div", { class: "tile ghost" }), h("div", { class: "minis" }, h("div", { class: "tile ghost" }), h("div", { class: "tile ghost" }))),
    h("div", { class: "right" },
      h("div", { class: "r-head" }, whereBtn(f)),
      h("p", { class: "bignum thin" }, f.total ? f.done : "…", h("span", { class: "unit mute" }, f.total ? `of ${f.total}` : "")),
      h("p", { class: "sub" }, err ? f.error : f.stage ? `${f.stage}.` : "Waiting for another folder to finish."),
      err ? null : h("div", { class: "tile" }, bar),
      !err && f.left ? h("p", { class: "sub mute eta", "aria-live": "polite" }, `${f.left}.`) : null));
}

function cleanDesk(f) {
  const next = S.desk.folders.find((x) => x.loose && x.path !== f.path);
  return h("div", { class: "desk" },
    h("div", { class: "left" }, headline(f.name, "is tidy"),
      h("div", { class: "tile clean-art" },
        h("div", { class: "fold-big" }, folderIcon(), h("span", { class: "tick" }, s("svg", { viewBox: "0 0 16 16" }, s("path", { d: "M3.5 8.5 6.5 11.5 12.5 4.5" })))),
        h("p", { class: "sub" }, "Nothing loose. New files show up here the moment they land."))),
    h("div", { class: "right" },
      h("div", { class: "r-head" }, whereBtn(f)),
      h("p", { class: "bignum thin" }, "0", h("span", { class: "unit mute" }, "loose files")),
      h("div", { class: "duo" },
        next ? h("button", { type: "button", class: "tile accent orange", onclick: () => select(next.path) },
          h("span", { class: "label" }, "Next up"), h("span", { class: "corner" }, icon(ICON.next)),
          h("span", { class: "big" }, next.name), h("p", { class: "note" }, `${plural(next.loose, "loose file")} waiting`))
          : h("section", { class: "tile accent orange" }, h("span", { class: "label" }, "Watching"), h("span", { class: "corner" }, icon(ICON.auto)),
            h("span", { class: "big" }, "Everything is tidy"), h("p", { class: "note" }, "DiskMind checks every few seconds. You can close it.")),
        keepTile()),
      h("p", { class: "foot" }, h("button", { type: "button", class: "link", onclick: () => watch(f.path, false) }, `Stop looking after ${f.name}`))));
}

// ---------------------------------------------------------------- home: every place at once, one button
const busyF = (f) => f.status === "scanning" || f.status === "queued" || f.status === "waiting" || (!f.status && !f.error);
function renderHome(force = false) {
  const d = S.desk;
  if (!d) return;
  const fs = d.folders;
  const key = JSON.stringify(["home", d.no_ai, d.keep_tidy, S.busy, (d.found || []).map((x) => x.path), fs.map((f) => [f.path, f.status, f.loose, f.sure, f.unsure, f.done, f.total, f.left, f.error, f.created])]);
  if (!force && S.drawn === key) return;
  S.drawn = key;
  const looking = fs.filter(busyF), ready = fs.filter((f) => f.loose);
  const loose = ready.reduce((a, f) => a + f.loose, 0);
  const sure = ready.reduce((a, f) => a + f.sure, 0);
  const ask = ready.reduce((a, f) => a + f.unsure, 0);
  const firstLook = looking.length && !ready.length && fs.every((f) => !f.created);

  let left;
  if (firstLook) {
    const f = looking.find((x) => x.status === "scanning") || looking[0];
    const n = f.total ? Math.round((f.done / f.total) * 100) : null;
    const bar = h("div", { class: "bar" + (n == null ? " loop" : "") }, h("span"));
    if (n != null) bar.firstChild.style.width = n + "%";
    left = [h("p", { class: "bignum thin" }, fs.length - looking.length, h("span", { class: "unit mute" }, `of ${plural(fs.length, "place")} looked at`)),
      h("p", { class: "sub" }, `Looking through ${f.name}. ${f.stage ? f.stage + "." : ""}`),
      h("div", { class: "tile" }, bar),
      f.left ? h("p", { class: "sub mute eta", "aria-live": "polite" }, `${f.left}.`) : null];
  } else {
    const first = ready.find((f) => f.unsure);
    const btn = !sure && first && !S.busy
      ? h("button", { type: "button", class: "btn primary big", onclick: () => select(first.path) }, ic("choose"), ask === 1 ? "Choose for it" : `Choose for ${ask}`)
      : h("button", { type: "button", class: "btn primary big", id: "tidy", disabled: !sure || S.busy ? true : null, onclick: tidyAll,
        title: ask ? "Files DiskMind isn't sure about stay put until you choose." : null },
        S.busy ? null : ic("tidy"), S.busy ? "Tidying" : sure ? `Tidy ${plural(sure, "file")}` : "Tidy");
    const where = list(ready.map((f) => f.name));
    left = [h("div", { class: "big-row" },
        h("p", { class: "bignum thin" }, loose, h("span", { class: "unit mute" }, loose === 1 ? "loose file" : "loose files")), btn),
      h("p", { class: "sub" }, loose ? `In ${where}.` : looking.length ? "Still looking through the rest." : "Nothing loose anywhere.",
        ask ? " " : "", ask ? h("span", { class: "call" }, `${ask} ${ask === 1 ? "needs" : "need"} you.`) : "")];
  }

  const rows = fs.map((f) => {
    const busy = busyF(f);
    const strip = h("span", { class: "strip", "aria-hidden": "true" }, (f.pile || []).slice(0, 5).map((p) => {
      const box = h("div", { class: "th" });
      if (p.img) {
        const img = h("img", { src: thumbUrl(f.path, p), alt: "", loading: "lazy", draggable: "false" });
        img.onerror = () => img.replaceWith(h("span", { class: "ext" }, p.ext));
        box.append(img);
      } else box.append(h("span", { class: "ext" }, p.ext));
      return box;
    }));
    const state = f.status === "error" ? h("span", { class: "count err", title: f.error }, "Couldn't read")
      : busy ? h("span", { class: "count" }, h("span", { class: "spin", "aria-hidden": "true" }), f.status === "scanning" ? " Looking" : " Waiting")
      : f.loose ? h("span", { class: "count" + (f.unsure ? " call" : "") }, plural(f.loose, "file"))
      : h("span", { class: "count ok" }, "Tidy");
    return h("div", { class: "drawer" }, h("button", { type: "button", class: "drawer-row spot", title: f.path, onclick: () => select(f.path) },
      folderIcon(), h("span", { class: "path" }, f.name), strip, state, chevron()));
  });

  $("main").replaceChildren(h("div", { class: "home" },
    h("div", { class: "desk" },
      h("div", { class: "left" }, headline("Every file", "in its place"),
        h("p", { class: "lede" }, "DiskMind looks after your Desktop, Downloads, Documents, Pictures, Videos and Music by itself. It works out where every loose file belongs with AI that runs on this computer."),
        d.no_ai ? h("p", { class: "sub call", title: d.no_ai }, "The AI isn't running, so files are being sorted by type only.") : null),
      h("div", { class: "right" }, ...left,
        h("div", { class: "duo" }, askTile(ready, ask, sure), keepTile()))),
    h("section", { class: "drawers-sec" },
      h("h2", { class: "sec-title" }, "Places", h("span", { class: "aside" }, "Open one to see where each file is going")),
      h("div", { class: "tile drawers" }, rows)),
    (d.found || []).length ? h("section", { class: "drawers-sec" },
      h("h2", { class: "sec-title" }, "DiskMind also found", h("span", { class: "aside" }, "Folders with a mix of your own files")),
      h("div", { class: "tile drawers" }, d.found.map((x) => h("div", { class: "drawer" }, h("div", { class: "drawer-row spot", title: x.path },
        folderIcon(), h("span", { class: "path" }, x.name, h("span", { class: "parent" }, "  " + x.path.slice(0, x.path.length - x.name.length - 1))),
        h("span", { class: "count" }, `${x.loose} loose`),
        h("button", { type: "button", class: "btn ghost", onclick: () => watch(x.path, true) }, ic("watch"), "Look after it"),
        h("span"))))),
      d.found.length > 1 ? h("p", { class: "foot" }, h("button", { type: "button", class: "link", onclick: async () => { for (const x of d.found) await watch(x.path, true); select(null); } }, `Look after all ${d.found.length}`)) : null) : null,
    h("p", { class: "foot" },
      h("span", {}, "Tidying never deletes anything, and every tidy can be undone from History."),
      h("button", { type: "button", class: "link", onclick: openAdder }, "Add another folder"))));
}

function askTile(ready, ask, sure) {
  const first = ready.find((f) => f.unsure);
  if (first) return h("button", { type: "button", class: "tile accent orange", onclick: () => select(first.path) },
    h("span", { class: "label" }, "Needs you"), h("span", { class: "corner" }, icon(ICON.ask)),
    h("span", { class: "big thin" }, ask),
    h("p", { class: "note" }, `${ask === 1 ? "A file" : "Files"} DiskMind isn't sure about. ${sure ? "Tidy the rest now and answer these whenever you like." : "Choose where they go."}`));
  if (!ready.length && S.desk.folders.some(busyF)) return h("section", { class: "tile accent orange" },
    h("span", { class: "label" }, "Looking"), h("span", { class: "corner" }, icon(ICON.auto)),
    h("span", { class: "big" }, "Reading your files"), h("p", { class: "note" }, "Anything DiskMind isn't sure about will show up here."));
  return h("section", { class: "tile accent orange" },
    h("span", { class: "label" }, ready.length ? "Nothing to ask" : "All tidy"), h("span", { class: "corner" }, icon(ICON.auto)),
    h("span", { class: "big" }, ready.length ? "DiskMind is sure about every file" : "Nothing loose"),
    h("p", { class: "note" }, ready.length ? "Open a place to check first if you like, or just tidy." : "New files show up here the moment they land."));
}

async function tidyAll() {
  if (S.busy) return;
  S.busy = true;
  renderHome(true);
  try {
    const r = await api("/api/apply-all", {});
    const n = r.runs.reduce((a, x) => a + x.files, 0);
    if (n) toast(`Tidied ${plural(n, "file")}` + (r.runs.length > 1 ? ` in ${plural(r.runs.length, "place")}.` : "."),
      { action: { label: "Undo", run: () => undo(r.runs.map((x) => x.id)) }, ms: 15000 });
    for (const e of r.errors) toast(e, { error: true });
  } catch (e) { fail(e); }
  S.busy = false;
  S.drawn = null;
  refresh();
}

// ---------------------------------------------------------------- groups shared by the flow, the tiles and the drawer list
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
function topRows() {
  const { ask, drawers } = groups();
  const top = new Map();
  for (const g of drawers.filter((g) => g.kind === "drawer")) {
    const t = g.folder.split("/")[0];
    if (!top.has(t)) top.set(t, { key: t, kind: "drawer", label: t, ms: [], subs: [] });
    top.get(t).ms.push(...g.ms); top.get(t).subs.push(g.key);
  }
  return [...(ask.length ? [{ key: "_ask", kind: "call", label: "Needs you", ms: ask }] : []),
    ...[...top.values()].sort((a, b) => b.ms.length - a.ms.length || a.label.localeCompare(b.label)),
    ...drawers.filter((g) => g.kind !== "drawer").map((g) => ({ ...g, label: g.kind === "stay" ? "Staying put" : "Duplicates" }))];
}

// ---------------------------------------------------------------- the flow: loose files fanning out into drawers
function flow() {
  const rows = topRows();
  const total = S.moves.length;
  const panel = h("section", { class: "tile flow", "aria-label": "Where the loose files are going" });
  const draw = () => {
    const W = Math.max(panel.clientWidth - 44, 300);
    const R = W < 560 ? 130 : 250, gap = 8;
    const unit = Math.min(9, 230 / total);
    const hs = rows.map((r) => Math.max(5, r.ms.length * unit));
    const H = Math.max(hs.reduce((a, b) => a + b, 0) + gap * (rows.length - 1), 110);
    const srcH = hs.reduce((a, b) => a + b, 0), srcY = (H - srcH) / 2;
    const x0 = 6, x1 = W - R;
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": rows.map((r) => `${r.ms.length} to ${pretty(r.label)}`).join(", ") });
    svg.append(s("rect", { class: "src", x: 0, y: srcY, width: 6, height: srcH, rx: 3 }));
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
      const sub = W < 560 ? "" : r.subs && r.subs.length > 1 ? `  ${r.subs.length} drawers` : r.subs && r.subs[0].includes("/") ? "  " + leaf(r.subs[0]) : "";
      labs.append(s("text", { class: "lab", x: x1 + 18, y: my }, pretty(r.label), sub ? s("tspan", { class: "lab-n" }, sub) : null),
        s("text", { class: "lab-n", x: W, y: my, "text-anchor": "end" }, r.ms.length));
      const hit = s("rect", { class: "hit", x: x1 - 40, y: ty - gap / 2, width: W - x1 + 40, height: hh + gap });
      const on = (v) => rib.classList.toggle("hi", v);
      for (const el of [rib, hit]) {
        el.addEventListener("mouseenter", () => on(true)); el.addEventListener("mouseleave", () => on(false));
        el.addEventListener("click", () => reveal(r));
      }
      hits.append(hit);
      sy += hh; ty += hh + gap;
    });
    const clip = s("clipPath", { id: "sweep" }, s("rect", { x: 0, y: 0, width: 0, height: H }));
    const grad = s("linearGradient", { id: "warm", x1: 0, x2: 1, y1: 0, y2: 0 }, s("stop", { offset: "0", class: "g0" }), s("stop", { offset: "1", class: "g1" }));
    done.setAttribute("clip-path", "url(#sweep)");
    svg.append(s("defs", {}, clip, grad), ribs, done, nodes, labs, hits);
    panel.replaceChildren(svg);
  };
  requestAnimationFrame(draw);
  new ResizeObserver(() => requestAnimationFrame(draw)).observe(panel);
  return panel;
}

function reveal(r) {
  const smooth = { behavior: REDUCED ? "auto" : "smooth", block: "center" };
  if (r.kind === "call") return $("calls")?.scrollIntoView(smooth);
  (r.subs || [r.key]).forEach((k) => S.open.add(k));
  renderMain();
  document.querySelector(`.drawer[data-key="${CSS.escape((r.subs || [r.key])[0])}"]`)?.scrollIntoView(smooth);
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

function thumb(m) {
  const ext = extOf(m.src).slice(1).toUpperCase() || "FILE";
  const box = h("div", { class: "th" });
  if (IMG.test(ext)) {
    const img = h("img", { src: thumbUrl(S.root, m), alt: "", loading: "lazy", draggable: "false" });
    img.onerror = () => img.replaceWith(h("span", { class: "ext" }, ext));
    box.append(img);
  } else box.append(h("span", { class: "ext" }, ext));
  return box;
}

// ---------------------------------------------------------------- drawers
function drawers() {
  const { drawers: gs } = groups();
  if (!gs.length) return null;
  return h("section", { id: "drawers", class: "drawers-sec" },
    h("h2", { class: "sec-title" }, "Drawers", h("span", { class: "aside" }, "Where each file is going, and why")),
    h("div", { class: "tile drawers" }, gs.map(drawer)));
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
      const m = S.moves.find((x) => x.id === Number(e.dataTransfer.getData("text/diskmind-id")));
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
      name !== m.src ? h("span", { class: "was", title: m.src }, "was ", h("s", {}, m.src)) : h("span", { class: "sub2" }, m.why)));
  li.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/diskmind-id", String(m.id)); e.dataTransfer.effectAllowed = "move"; li.classList.add("dragging"); });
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
  toast(`${fileOf(m.dest)} goes in ${pretty(folder)}.` + (learns ? " DiskMind will remember." : ""), { ms: 3500 });
}

// ---------------------------------------------------------------- tidy
async function tidy() {
  const f = current(), btn = $("tidy");
  if (!f || !btn || btn.disabled) return;
  S.busy = true;
  btn.disabled = true;
  btn.textContent = "Tidying";
  await sweep();
  try {
    const r = await api("/api/apply", { root: f.path, moves: S.moves.map((m) => ({ src: m.src, size: m.size, mtime: m.mtime, dest: m.dest, skip: m.skip || m.unsure })) });
    toast(`Tidied ${plural(r.run.files, "file")}.` + (r.learned ? ` DiskMind learned from ${plural(r.learned, "correction")}.` : "") +
      (r.left ? ` ${plural(r.left, "file")} changed since you looked, so ${r.left === 1 ? "it was" : "they were"} left alone.` : ""),
      { action: { label: "Undo", run: () => undo([r.run.id]) }, ms: 12000 });
    S.moves = S.moves.filter((m) => m.unsure && !m.skip);   // what's left until the rescan lands
    S.dirty = false; S.open.clear();
  } catch (e) { fail(e); }
  S.busy = false;
  renderMain();
  refresh();
}

async function setKeep(on) {
  try {
    await api("/api/autopilot", { on });
    S.desk.keep_tidy = on;
    toast(on ? "Keep it tidy is on. New files will put themselves away." : "Keep it tidy is off.", { ms: 5000 });
    S.drawn = null;
    refresh();
  } catch (e) { fail(e); }
}

async function undo(ids) {
  let back = 0, skipped = 0, stuck = 0;
  for (const id of ids) {
    try { const r = await api("/api/undo", { id }); back += r.restored; skipped += r.skipped.length; stuck += r.stuck.length; } catch (e) { fail(e); }
  }
  if (back || skipped) toast(`Put back ${plural(back, "file")}.` + (skipped ? ` ${plural(skipped, "file")} stayed, because something else is there now.` : ""));
  if (stuck) toast(`${plural(stuck, "file")} couldn't go back because another program is using ${stuck === 1 ? "it" : "them"}. Close it, then undo again from History.`, { error: true });
  if (!S.dirty) S.scanned = null;
  refresh();
  if ($("history").open) loadHistory();
}

async function watch(path, on) {
  try {
    const r = await api("/api/watch", { root: path, on });
    if (on) { $("adder").close(); select(r.root || path, true); }
    else S.root = null;
    toast(on ? `Added ${path.split(/[\\/]/).filter(Boolean).pop() || path}. DiskMind is looking through it now.` : `DiskMind stopped looking after ${path.split(/[\\/]/).filter(Boolean).pop()}.`);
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
$("browser-use").onclick = () => watch(browsePath, true);
const pasteGo = () => { const v = $("paste-path").value.trim().replace(/^"|"$/g, ""); if (v) watch(v, true); };
$("paste-go").onclick = pasteGo;
$("paste-path").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); pasteGo(); } });

// ---------------------------------------------------------------- history
async function loadHistory() {
  let runs = [];
  try { runs = (await api("/api/history")).runs; } catch (e) { return fail(e); }
  $("history-list").replaceChildren(...(runs.length ? runs.map((r) => h("li", {},
    h("span", { class: "what" }, `${plural(r.files, "file")} tidied ${ago(r.when)}`, r.auto ? h("span", { class: "tag" }, "By itself") : null),
    h("span", { class: "where2" }, r.root),
    h("span", { class: "act" }, r.undone ? h("span", { class: "gone" }, "Undone") : h("button", { type: "button", class: "btn ghost", onclick: () => undo([r.id]) }, ic("undo"), "Undo"))))
    : [h("li", { class: "none" }, "Nothing yet. Whatever DiskMind tidies shows up here, ready to undo.")]));
}
$("open-history").onclick = async () => { await loadHistory(); $("history").showModal(); };

// ---------------------------------------------------------------- drawers DiskMind knows
const STANDARD = ["Images/Screenshots", "Images/Photos", "Images/Artwork", "Images/Logos & icons", "Images/Memes",
  "Images/Thumbnails & banners", "Images/Documents & receipts", "Images/Products", "Images/GIFs", "Images/Other images",
  "Documents/Invoices & receipts", "Documents/School & college", "Documents/CV & jobs", "Documents/Money & bank",
  "Documents/Tickets & bookings", "Documents/Letters & forms", "Documents/Guides & manuals", "Documents/Notes",
  "Documents/Work & projects", "Documents/Writing & scripts", "Documents", "Videos", "Audio", "Books", "Archives", "Installers",
  "Spreadsheets", "Presentations", "Emails", "Calendar & contacts", "Fonts", "3D", "Code", "Other"];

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
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !document.querySelector("dialog[open]")) { e.preventDefault(); current() ? tidy() : tidyAll(); }
});
window.addEventListener("beforeunload", (e) => { if (S.dirty) { e.preventDefault(); e.returnValue = ""; } });


// ---------------------------------------------------------------- sections: Tidy, Space, Apps, and Find over all of them
function setView(v) {
  if (v === S.view) return;
  if (S.view === "tidy" && !leaveOk()) return;
  S.view = v; S.drawn = null;
  document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-current", String(t.dataset.view === v)));
  if (v !== "find") { $("find").value = ""; }
  closePop();
  scrollTo(0, 0);
  if (v === "tidy") { select(null, true); syncMain(); }
  else if (v === "space") loadSpace();
  else if (v === "apps") loadApps();
  else if (v === "sky") loadSky();
}
document.querySelectorAll(".tab").forEach((t) => (t.onclick = () => setView(t.dataset.view)));

function confirmBox(title, text, ok) {
  $("confirm-title").textContent = title;
  $("confirm-text").textContent = text;
  $("confirm-ok").textContent = ok;
  $("confirm").returnValue = "";
  $("confirm").showModal();
  return new Promise((res) => $("confirm").addEventListener("close", () => res($("confirm").returnValue === "ok"), { once: true }));
}
const reveal2 = (path) => api("/api/reveal", { root: path }).catch(fail);
const when = (t) => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

// ---------------------------------------------------------------- Find
let findTimer, findSeq = 0;
$("find").addEventListener("input", () => {
  clearTimeout(findTimer);
  const q = $("find").value.trim();
  if (!q) { if (S.view === "sky") skyFind(""); if (S.view === "find") setView("tidy"); return; }
  findTimer = setTimeout(() => runFind(q), 180);
});
$("find").addEventListener("keydown", (e) => { if (e.key === "Escape") { $("find").value = ""; if (S.view === "find") setView("tidy"); } });
document.addEventListener("keydown", (e) => {
  if ((e.key === "/" || (e.key.toLowerCase() === "f" && (e.ctrlKey || e.metaKey))) && !/INPUT|TEXTAREA/.test(document.activeElement.tagName) && !document.querySelector("dialog[open]")) {
    e.preventDefault(); $("find").focus();
  }
});

async function runFind(q) {
  if (S.view === "sky") return skyFind(q);           // in the sky, finding a file lights it up where it is
  const seq = ++findSeq;
  if (S.view !== "find") {
    if (S.view === "tidy" && !leaveOk()) return;
    S.view = "find"; S.drawn = null;
    document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-current", "false"));
  }
  let d;
  try { d = await api("/api/find?q=" + encodeURIComponent(q)); } catch (e) { return fail(e); }
  if (seq !== findSeq || S.view !== "find") return;
  if (d.building) findTimer = setTimeout(() => { if ($("find").value.trim() === q) runFind(q); }, 2500);
  const note = d.building && d.total ? `Still getting to know your files (${plural(d.done, "file")} of ${d.total.toLocaleString()} looked at), so more may turn up.`
    : !d.files ? "DiskMind is still getting to know your files. Try again in a moment." : null;
  const rows = d.results.map((r) => {
    const isImg = r.kind === "Images";
    const box = h("div", { class: "th" });
    if (isImg) {
      const img = h("img", { src: `/api/thumb?file=${uri(r.path)}&t=${encodeURIComponent(TOKEN)}`, alt: "", loading: "lazy" });
      img.onerror = () => img.replaceWith(h("span", { class: "ext" }, extOf(r.name).slice(1).toUpperCase() || "FILE"));
      box.append(img);
    } else box.append(h("span", { class: "ext" }, extOf(r.name).slice(1).toUpperCase() || "FILE"));
    return h("li", { class: "hit" }, box,
      h("div", { class: "hit-text" },
        h("b", { title: r.path }, r.name),
        r.why ? h("span", { class: "why2" }, r.why) : null,
        h("span", { class: "meta" }, `${r.where}  ·  ${when(r.mtime)}  ·  ${mb(r.size)}`)),
      h("div", { class: "hit-act" },
        r.open ? h("button", { type: "button", class: "btn ghost", onclick: () => api("/api/open-file", { root: r.path }).catch(fail) }, ic("open"), "Open") : null,
        h("button", { type: "button", class: "btn ghost", onclick: () => reveal2(r.path) }, ic("folder"), "Show in folder")));
  });
  $("main").replaceChildren(h("div", { class: "findv" },
    headline(d.results.length ? plural(d.results.length, "match", "matches") : "Nothing yet", `for "${q}"`),
    note ? h("p", { class: "sub mute" }, note) : null,
    d.results.length ? h("ul", { class: "tile hits" }, rows)
      : h("p", { class: "lede" }, "Try other words: what's in it, what it was called, or roughly when you got it, like \"receipt from last month\" or \"cat picture\".")));
}

// ---------------------------------------------------------------- Space: what's taking up room
S.spacePath = null; S.spaceSel = null; S.spaceFocus = null;      // spaceFocus: the block the keyboard should land on next
let spaceTimer, pickTimer;
async function loadSpace(path = S.spacePath) {
  clearTimeout(spaceTimer);
  if (S.view !== "space") return;
  let d;
  try { d = await api("/api/space" + (path ? "?path=" + encodeURIComponent(path) : "")); } catch (e) { return fail(e); }
  if (S.view !== "space") return;
  if (d.node) S.spacePath = d.node.path;
  const on = document.activeElement?.closest?.(".tm");       // a refresh during a scan mustn't lose the keyboard's place
  if (on && !S.spaceFocus) S.spaceFocus = on.dataset.path;
  renderSpace(d);
  if (d.state === "scanning") spaceTimer = setTimeout(() => loadSpace(), 1500);
}

function renderSpace(d) {
  const scanning = d.state === "scanning", n = d.node;
  const drives = h("div", { class: "drives" }, d.drives.map((x) => {
    const used = x.total - x.free;
    const bar = h("span", { class: "dbar" }, h("span"));
    bar.firstChild.style.width = Math.round((used / x.total) * 100) + "%";
    const on = n && n.crumbs[0] && n.crumbs[0].path.toLowerCase() === x.path.toLowerCase();
    return h("button", { type: "button", class: "drive", "aria-current": String(!!on), onclick: () => { S.spaceSel = null; loadSpace(x.path); } },
      h("b", {}, x.name), bar, h("span", { class: "mute" }, `${mb(x.free)} free of ${mb(x.total)}`));
  }));
  const head = h("div", { class: "space-head" },
    headline("Space", n ? `${mb(n.size)} in ${n.name}` : "on this PC"),
    h("div", { class: "space-side" }, drives,
      h("p", { class: "sub mute" }, scanning ? `Looking through every folder: ${plural(d.files, "file")}, ${mb(d.bytes)} so far.`
        : d.finished ? `Looked through every folder ${ago(d.finished)}. ` : "",
        !scanning ? h("button", { type: "button", class: "link", onclick: async () => { await api("/api/space/scan", {}).catch(fail); loadSpace(); } }, d.finished ? "Look again" : "Look now") : null)));
  if (!n) {
    const bar = h("div", { class: "bar loop" }, h("span"));
    return $("main").replaceChildren(h("div", { class: "spacev" }, head, scanning ? h("div", { class: "tile pad" }, bar) : h("p", { class: "lede" }, "DiskMind hasn't looked through your drives yet.")));
  }
  const crumbs = h("nav", { class: "crumbs", "aria-label": "Where you are" }, n.crumbs.map((c, i) =>
    i === n.crumbs.length - 1 ? h("span", { "aria-current": "page" }, c.name) : h("button", { type: "button", class: "link", onclick: () => { S.spaceSel = null; loadSpace(c.path); } }, c.name)));
  const map = h("div", { class: "tile treemap", role: "group", "aria-label": `What's in ${n.name}, biggest first. Arrow keys move, Enter goes inside, Backspace goes up.` });
  let blocks = [];
  const go = (path, focus) => { S.spaceSel = null; S.spaceFocus = focus || null; loadSpace(path); };
  map.addEventListener("keydown", (e) => {
    const at = blocks.find((b) => b.el === document.activeElement);
    if (!at || e.ctrlKey || e.altKey || e.metaKey) return;
    if (e.key === "Backspace") {
      e.preventDefault();
      const up = n.crumbs[n.crumbs.length - 2];
      return up && go(up.path, n.path);                    // and land on the folder you came out of
    }
    if (e.key === "Enter") {
      e.preventDefault();
      if (at.r.dir && at.r.open) return go(at.r.path, true);
      clearTimeout(pickTimer);
      return selectSpace(at.r, n).then(() => document.querySelector("#space-pick button:last-of-type:not(:disabled)")?.focus());
    }
    const to = e.key === "Home" ? blocks[0] : e.key === "End" ? blocks[blocks.length - 1] : neighbour(blocks, at, e.key);
    if (!/^(Arrow(Left|Right|Up|Down)|Home|End)$/.test(e.key)) return;
    e.preventDefault();
    if (to) focusBlock(to);
  });
  const focusBlock = (b) => {
    for (const x of blocks) x.el.tabIndex = x === b ? 0 : -1;      // Tab stops once at the map, then moves on to the panel
    b.el.focus();
    clearTimeout(pickTimer);
    pickTimer = setTimeout(() => selectSpace(b.r, n), 150);
  };
  const items = n.kids.filter((k) => k.size > 0).map((k) => ({ ...k, v: k.size }));
  if (n.small > n.size * 0.004) items.push({ name: "Smaller items", size: n.small, v: n.small, rest: true });
  const draw = () => {
    const W = map.clientWidth, H = map.clientHeight;
    if (!W || !H) return;
    const held = map.contains(document.activeElement) ? document.activeElement.dataset.path : null;
    blocks = [];
    map.replaceChildren(...squarify(items.filter((x) => x.v > 0).sort((a, b) => b.v - a.v), 0, 0, W, H).map((r, i) => {
      const pct = n.size ? r.size / n.size : 0;
      const el = h(r.rest ? "div" : "button", {
        type: r.rest ? null : "button", role: r.rest ? "img" : null, class: "tm " + (r.rest ? "tm-rest" : r.dir ? "tm-d" + (i % 5) : "tm-f") + (S.spaceSel && S.spaceSel.path === r.path ? " sel" : ""),
        title: `${r.name}\n${mb(r.size)} (${(pct * 100).toFixed(1)}%)`, "aria-label": `${r.name}, ${r.rest ? "" : r.dir ? "folder, " : "file, "}${mb(r.size)}`,
        dataset: r.rest ? null : { path: r.path }, tabindex: r.rest ? null : "-1",
        onclick: () => { if (r.rest) return; if (r.dir && r.open && S.spaceSel && S.spaceSel.path === r.path) go(r.path); else selectSpace(r, n); },
        ondblclick: () => { if (r.dir && r.open) go(r.path); },
      });
      Object.assign(el.style, { left: r.x + "px", top: r.y + "px", width: Math.max(0, r.w - 3) + "px", height: Math.max(0, r.h - 3) + "px" });
      if (r.w > 70 && r.h > 34) el.append(h("span", { class: "tm-name" }, r.name), h("span", { class: "tm-size" }, mb(r.size)));
      if (!r.rest) blocks.push({ el, r });
      return el;
    }));
    // keep, or put back, the keyboard's place: the same block after a redraw, the first one after going inside
    const want = held || (S.spaceFocus && S.spaceFocus !== true ? S.spaceFocus : null) || (S.spaceSel && S.spaceSel.path);
    const b = blocks.find((x) => x.r.path === want) || blocks[0];
    if (!b) return;
    b.el.tabIndex = 0;
    if (held) b.el.focus();
    else if (S.spaceFocus) focusBlock(b);
    S.spaceFocus = null;
  };
  requestAnimationFrame(draw);
  new ResizeObserver(() => requestAnimationFrame(draw)).observe(map);
  const side = h("aside", { class: "tile space-pick", id: "space-pick" });
  const top = h("section", { class: "drawers-sec" },
    h("h2", { class: "sec-title" }, "Largest files", h("span", { class: "aside" }, "Anywhere on this PC")),
    h("ul", { class: "tile bigfiles" }, d.top.slice(0, 25).map((f) => h("li", {},
      h("span", { class: "bf-name", title: f.path }, f.name, h("span", { class: "mute" }, f.path.slice(0, f.path.length - f.name.length - 1))),
      h("span", { class: "bf-size" }, mb(f.size)),
      h("button", { type: "button", class: "btn ghost", onclick: () => reveal2(f.path) }, ic("folder"), "Show"),
      f.why ? h("span", { class: "why3 bf-why", title: f.why }, "Needed by an app")
        : h("button", { type: "button", class: "btn ghost danger", onclick: () => recycle({ path: f.path, name: f.name, size: f.size }) }, ic("trash"), "Delete")))));
  $("main").replaceChildren(h("div", { class: "spacev" }, head, crumbs, h("div", { class: "space-body" }, map, side), d.top.length ? top : null));
  renderPick(n);
}

async function selectSpace(r, n) {
  S.spaceSel = { ...r, why: undefined };
  document.querySelectorAll(".tm").forEach((x) => x.classList.toggle("sel", x.dataset.path === r.path));
  renderPick(n);
  try {
    const d = await api("/api/deletable?path=" + encodeURIComponent(r.path));
    if (S.spaceSel && S.spaceSel.path === r.path) { S.spaceSel.why = d.why; renderPick(n); }
  } catch (e) { /* the button stays, and the server checks again */ }
}

function renderPick(n) {
  const side = $("space-pick");
  if (!side) return;
  const r = S.spaceSel;
  const held = side.contains(document.activeElement) ? document.activeElement.textContent : null;     // this redraws when the
  if (held) queueMicrotask(() => [...side.querySelectorAll("button")].find((b) => b.textContent === held)?.focus());  // answer about Delete lands
  if (!r) return side.replaceChildren(h("span", { class: "label" }, n.name),
    h("span", { class: "big thin" }, mb(n.size)),
    h("p", { class: "note" }, `${plural(n.count || 0, "file")}. Click a block to see what it is, and click it again to go inside. With the keyboard, Tab to the map and use the arrow keys, Enter and Backspace.`));
  side.replaceChildren(
    h("span", { class: "label" }, r.dir ? "Folder" : "File"),
    h("b", { class: "pick-name", title: r.path }, r.name),
    h("span", { class: "big thin" }, mb(r.size)),
    h("p", { class: "note" }, `${n.size ? ((r.size / n.size) * 100).toFixed(1) : 0}% of ${n.name}` + (r.dir && r.count ? `, ${plural(r.count, "file")}` : "")),
    h("div", { class: "pick-act" },
      r.dir && r.open ? h("button", { type: "button", class: "btn primary", onclick: () => { S.spaceSel = null; loadSpace(r.path); } }, "Go inside", ic("enter")) : null,
      h("button", { type: "button", class: "btn ghost", onclick: () => reveal2(r.path) }, ic("folder"), "Show in folder"),
      r.why ? null : h("button", { type: "button", class: "btn ghost danger", disabled: r.why === undefined ? true : null, onclick: () => recycle(r) }, ic("trash"), "Delete")),
    ...(r.why ? [h("p", { class: "note why3" }, r.why)] : []));
}

async function recycle(r) {
  const ok = await confirmBox(`Delete ${r.name}?`,
    `It goes to the Recycle Bin, so you can put it back from there. That frees about ${mb(r.size)} once the Recycle Bin is emptied. If it's too big for the Recycle Bin, Windows will ask before deleting it for good.`,
    "Move to Recycle Bin");
  if (!ok) return;
  try {
    await api("/api/recycle", { root: r.path });
    toast(`Moved ${r.name} to the Recycle Bin.`);
    S.spaceSel = null;
    S.spaceFocus = true;
    loadSpace();
  } catch (e) { fail(e); }
}

// the block beside this one: the nearest edge that way first, then the one most level with where you are
function neighbour(blocks, at, key) {
  const across = key === "ArrowLeft" || key === "ArrowRight", ahead = key === "ArrowRight" || key === "ArrowDown";
  if (!across && key !== "ArrowUp" && key !== "ArrowDown") return null;
  const side = ({ r }) => (across ? { a: r.x, b: r.x + r.w, c: r.y, d: r.y + r.h } : { a: r.y, b: r.y + r.h, c: r.x, d: r.x + r.w });
  const me = side(at), mid = (me.c + me.d) / 2;
  let best = null, least = Infinity;
  for (const x of blocks) {
    if (x === at) continue;
    const o = side(x), gap = ahead ? o.a - me.b : me.a - o.b;
    if (gap < -1 || Math.min(o.d, me.d) - Math.max(o.c, me.c) <= 1) continue;
    const off = mid < o.c ? o.c - mid : mid > o.d ? mid - o.d : 0;
    const score = Math.round(gap) * 1000 + off;
    if (score < least) { least = score; best = x; }
  }
  return best;
}

function squarify(items, x, y, w, h) {
  const out = [], total = items.reduce((a, b) => a + b.v, 0);
  if (!total) return out;
  const k = (w * h) / total;
  let rest = items.map((r) => ({ ...r, a: r.v * k })), row = [];
  const worst = (row, len) => {
    const s = row.reduce((a, b) => a + b.a, 0), mx = Math.max(...row.map((r) => r.a)), mn = Math.min(...row.map((r) => r.a));
    return Math.max((len * len * mx) / (s * s), (s * s) / (len * len * mn));
  };
  const place = (row) => {
    const s = row.reduce((a, b) => a + b.a, 0);
    if (w >= h) { const cw = s / h; let cy = y; for (const r of row) { const rh = r.a / cw; out.push({ ...r, x, y: cy, w: cw, h: rh }); cy += rh; } x += cw; w -= cw; }
    else { const rh = s / w; let cx = x; for (const r of row) { const rw = r.a / rh; out.push({ ...r, x: cx, y, w: rw, h: rh }); cx += rw; } y += rh; h -= rh; }
  };
  while (rest.length) {
    const len = Math.min(w, h), it = rest[0];
    if (!row.length || worst([...row, it], len) <= worst(row, len)) { row.push(it); rest.shift(); }
    else { place(row); row = []; }
  }
  if (row.length) place(row);
  return out;
}

// ---------------------------------------------------------------- Apps
async function loadApps() {
  if (S.view !== "apps") return;
  if (!S.appsDrawn) $("main").replaceChildren(h("div", { class: "appsv" }, headline("Apps", "on this PC"), h("div", { class: "tile pad" }, h("div", { class: "bar loop" }, h("span")))));
  let d;
  try { d = await api("/api/apps"); } catch (e) { return fail(e); }
  if (S.view !== "apps") return;
  S.appsDrawn = true;
  const max = Math.max(1, ...d.apps.map((a) => a.size || 0));
  const total = d.apps.reduce((a, b) => a + (b.size || 0), 0);
  const rows = d.apps.map((a) => {
    const bar = h("span", { class: "abar" }, h("span"));
    bar.firstChild.style.width = Math.max(1, Math.round(((a.size || 0) / max) * 100)) + "%";
    return h("li", { class: "app-row" },
      h("div", { class: "app-text" }, h("b", {}, a.name),
        h("span", { class: "mute" }, [a.publisher, a.version && `version ${a.version}`, a.installed && `installed ${new Date(a.installed).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}`].filter(Boolean).join(", ")),
        a.shared ? h("span", { class: "why3" }, "Other apps may need this. Only remove it if you know you don't.") : null),
      h("span", { class: "app-size" }, a.size ? mb(a.size) : h("span", { class: "mute" }, "Size unknown"), a.size ? bar : null),
      h("button", { type: "button", class: "btn ghost", onclick: () => uninstallApp(a) }, ic("remove"), "Uninstall"));
  });
  $("main").replaceChildren(h("div", { class: "appsv" },
    headline("Apps", `${plural(d.apps.length, "app")}, ${mb(total)}`),
    h("p", { class: "lede" }, "Biggest first. Uninstall opens the app's own uninstaller, the same one Windows uses, so it asks you before anything is removed."),
    h("ul", { class: "tile applist" }, rows),
    h("p", { class: "foot" }, h("span", {}, "Apps from the Microsoft Store are listed in Windows Settings."),
      h("button", { type: "button", class: "link", onclick: () => api("/api/store-apps", {}).catch(fail) }, "Open Windows Settings"))));
}

async function uninstallApp(a) {
  const ok = await confirmBox(`Uninstall ${a.name}?`,
    (a.shared ? "Other apps may rely on this one. " : "") + `Its own uninstaller will open and ask you to confirm.${a.size ? ` This frees about ${mb(a.size)}.` : ""}`, "Open uninstaller");
  if (!ok) return;
  try {
    await api("/api/uninstall", { id: a.id });
    toast(`${a.name}'s uninstaller is open. Follow its steps; this list updates when you come back.`, { ms: 9000 });
  } catch (e) { fail(e); }
}
addEventListener("focus", () => { if (S.view === "apps") loadApps(); });

// ---------------------------------------------------------------- the opening
// A messy pile of files tumbles in, then sweeps into one folder: the whole app in two seconds.
// Once per launch (not on refresh), skipped by a click or a key, and never with reduced motion.
function playIntro() {
  const intro = $("intro");
  if (REDUCED || sessionStorage.getItem("diskmind-intro") || !intro.animate) return Promise.resolve();
  sessionStorage.setItem("diskmind-intro", "1");
  intro.hidden = false;
  const stage = $("intro-stage"), folder = $("intro-folder"), word = $("intro-word");
  const kinds = ["PDF", "PNG", "JPG", "MP4", "ZIP", "DOCX", "PSD", "XLSX", "MP3", "GIF", "TXT", "HEIC"];
  const W = innerWidth, H = innerHeight, rnd = (a, b) => a + Math.random() * (b - a);
  const cards = Array.from({ length: 26 }, (_, i) => {
    const c = h("div", { class: "intro-card" + (i % 9 === 0 ? " o" : i % 11 === 3 ? " y" : i % 4 === 1 ? " d" : "") }, kinds[i % kinds.length]);
    stage.append(c);
    return c;
  });
  const anims = [];
  cards.forEach((c, i) => {
    const x = rnd(-W * .42, W * .42), y = rnd(-H * .36, H * .3), r = rnd(-38, 38), from = rnd(-H * .9, -H * .6);
    const land = 60 + i * 22, go = 1050 + i * 26;
    anims.push(c.animate([
      { transform: `translate(${x * .6}px, ${from}px) rotate(${r * 2}deg) scale(.9)`, opacity: 0, offset: 0 },
      { transform: `translate(${x}px, ${y}px) rotate(${r}deg) scale(1)`, opacity: 1, offset: land / 2200, easing: "cubic-bezier(.2,.9,.3,1.2)" },
      { transform: `translate(${x}px, ${y}px) rotate(${r}deg) scale(1)`, opacity: 1, offset: go / 2200, easing: "cubic-bezier(.6,0,.4,1)" },
      { transform: `translate(0px, -6px) rotate(0deg) scale(.32)`, opacity: 0, offset: Math.min(1, (go + 380) / 2200) },
      { transform: `translate(0px, -6px) rotate(0deg) scale(.32)`, opacity: 0, offset: 1 },
    ], { duration: 2200, fill: "forwards", delay: 0 }));
  });
  anims.push(folder.animate([
    { opacity: 0, transform: "scale(.6) translateY(20px)" },
    { opacity: 1, transform: "scale(1.06) translateY(0)", offset: .55 },
    { opacity: 1, transform: "scale(1)" },
  ], { duration: 700, delay: 850, fill: "forwards", easing: "cubic-bezier(.2,.8,.2,1)" }));
  anims.push(folder.querySelector(".intro-flap").animate([
    { transform: "scaleY(.55) skewX(-8deg)" }, { transform: "scaleY(.55) skewX(-8deg)", offset: .8 }, { transform: "none" },
  ], { duration: 2100, fill: "forwards", easing: "cubic-bezier(.3,1.5,.5,1)" }));
  anims.push(word.animate([
    { opacity: 0, transform: "translate(-50%, 14px)" }, { opacity: 1, transform: "translate(-50%, 0)" },
  ], { duration: 600, delay: 1900, fill: "forwards", easing: "cubic-bezier(.2,.8,.2,1)" }));
  return new Promise((resolve) => {
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      removeEventListener("keydown", finish);
      intro.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 450, easing: "ease-in", fill: "forwards" })
        .finished.then(() => { intro.remove(); resolve(); });
      $("main").classList.add("enter");
      document.querySelector(".top")?.classList.add("enter");
    };
    intro.addEventListener("click", finish);
    addEventListener("keydown", finish);
    setTimeout(finish, 3000);
  });
}

playIntro();
refresh();
