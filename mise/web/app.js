"use strict";
/* Mise front end: plain DOM, no framework, no network beyond this computer. */

const TOKEN = document.querySelector('meta[name="mise-token"]').content;
const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------- tiny helpers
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
const folderOf = (dest) => dest.slice(0, dest.lastIndexOf("/"));
const fileOf = (dest) => dest.slice(dest.lastIndexOf("/") + 1);
const extOf = (name) => { const i = name.lastIndexOf("."); return i > 0 ? name.slice(i) : ""; };
const mb = (b) => b >= 1e9 ? (b / 1e9).toFixed(1) + " GB" : b >= 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1e3)) + " KB";
const safePart = (s) => s.replace(/[<>:"\\|?*\x00-\x1f]/g, "").trim().replace(/[. ]+$/, "");
const ago = (t) => {
  const s = Date.now() / 1000 - t;
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} minutes ago`;
  if (s < 86400) return `${Math.round(s / 3600)} hours ago`;
  return new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
};

let toastTimer;
function toast(msg, { error = false, action = null } = {}) {
  const t = $("toast");
  t.replaceChildren(h("span", {}, msg));
  if (action) t.append(h("button", { type: "button", onclick: () => { t.hidden = true; action.run(); } }, action.label));
  t.className = "toast" + (error ? " error" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), error ? 9000 : 5000);
}

// ---------------------------------------------------------------- theme
function setTheme(t) {
  document.documentElement.dataset.theme = t;
  localStorage.setItem("mise-theme", t);
}
setTheme(localStorage.getItem("mise-theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
$("theme").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");

// ---------------------------------------------------------------- views
const S = { root: "", plan: null, moves: [], filter: "all", drawer: null, query: "", lastRun: null, dirty: false };

function show(view) {
  for (const v of ["home", "scan", "review", "done"]) $("view-" + v).hidden = v !== view;
  $("rescan").hidden = view !== "review";
  $("bar-path").hidden = !(view === "review" || view === "scan");
  closeMenu();
}
function leaveReview() {
  return !S.dirty || confirm("Leave without putting files away? Your changes to this plan will be lost.");
}
$("go-home").onclick = () => { if (leaveReview()) { api("/api/reset", {}).catch(() => {}); home(); } };
$("another").onclick = () => home();
$("rescan").onclick = () => { if (leaveReview()) scan(S.root); };

// ---------------------------------------------------------------- start screen
async function home() {
  S.dirty = false;
  show("home");
  let data;
  try { data = await api("/api/home"); } catch (e) { return toast(e.message, { error: true }); }
  $("places").replaceChildren(...data.places.map((p) =>
    h("button", { type: "button", class: "place", onclick: () => scan(p.path) },
      h("b", {}, p.name), h("span", {}, p.loose == null ? "" : p.loose ? plural(p.loose, "loose file") : "already tidy"))));
  $("recent").replaceChildren(...(data.recent.length ? data.recent.map((r) =>
    h("li", { class: "recent-item" }, h("button", { type: "button", title: r, onclick: () => scan(r) }, r)))
    : [h("li", { class: "muted" }, "Folders you scan will show up here.")]));
  const m = data.memory;
  $("memory").textContent = m.examples
    ? `Mise has learned from ${plural(m.examples, "correction")} across ${plural(m.folders, "drawer")}, and sorts more like you each time.`
    : "When you move a file to a different drawer, Mise remembers and sorts that way next time.";
  renderHistory(data.history);
  if (!$("root").value && data.recent[0]) $("root").value = data.recent[0];
  $("root").focus();
}
$("scan-form").onsubmit = (e) => { e.preventDefault(); scan($("root").value); };

// ---------------------------------------------------------------- folder browser
let browsePath = "";
async function browseTo(path) {
  let d;
  try { d = await api("/api/browse?path=" + encodeURIComponent(path || "")); } catch (e) { return toast(e.message, { error: true }); }
  browsePath = d.path;
  $("browser-path").textContent = d.path ? `${d.path}${d.loose != null ? `  (${plural(d.loose, "loose file")})` : ""}` : "This PC";
  $("browser-up").disabled = d.parent == null;
  $("browser-up").onclick = () => browseTo(d.parent);
  $("browser-use").disabled = !d.path;
  $("browser-list").replaceChildren(...(d.dirs.length ? d.dirs.map((x) =>
    h("li", {}, h("button", { type: "button", ondblclick: () => browseTo(x.path), onclick: () => browseTo(x.path) }, x.name)))
    : [h("li", { class: "muted pad" }, d.error ? `Can't open this folder: ${d.error}` : "No folders inside. Use this folder, or go up.")]));
}
$("browse").onclick = () => { $("browser").showModal(); browseTo($("root").value.trim() || ""); };
$("browser-use").onclick = () => { $("browser").close(); $("root").value = browsePath; scan(browsePath); };

// ---------------------------------------------------------------- history
function renderHistory(runs) {
  $("history-list").replaceChildren(...(runs.length ? runs.map((r) => h("li", {},
    h("span", { class: "what" }, `${plural(r.files, "file")} put away ${ago(r.when)}`),
    h("span", { class: "where" }, r.root),
    h("span", { class: "act" }, r.undone ? h("span", { class: "muted" }, "Undone")
      : h("button", { type: "button", class: "ghost", onclick: () => undoRun(r.id) }, "Undo")))) :
    [h("li", { class: "muted" }, "No runs yet. When you put files away, the run shows up here so you can undo it.")]));
}
$("open-history").onclick = async () => {
  try { renderHistory((await api("/api/home")).history); } catch (e) { return toast(e.message, { error: true }); }
  $("history").showModal();
};
async function undoRun(id) {
  try {
    const r = await api("/api/undo", { id });
    $("history").open && $("history").close();
    toast(`Put back ${plural(r.restored, "file")}` + (r.skipped.length ? `. ${plural(r.skipped.length, "file")} couldn't be moved back because something is in its place.` : "."));
    home();
  } catch (e) { toast(e.message, { error: true }); }
}

// ---------------------------------------------------------------- scanning
async function scan(root) {
  root = (root || "").trim().replace(/^"|"$/g, "");
  if (!root) { toast("Paste a folder path or pick one with Browse.", { error: true }); return $("root").focus(); }
  try { await api("/api/scan", { root, ai: $("use-ai").checked }); } catch (e) { return toast(e.message, { error: true }); }
  S.root = root;
  $("scan-folder").textContent = root;
  $("bar-path").textContent = root;
  $("scan-stage").textContent = "Starting";
  $("scan-count").textContent = "";
  $("meter").classList.add("indeterminate");
  $("meter-fill").style.width = "";
  show("scan");
  poll();
}
async function poll() {
  let st;
  try { st = await api("/api/status"); } catch (e) { toast(e.message, { error: true }); return home(); }
  if (st.status === "scanning") {
    $("scan-stage").textContent = st.stage || "Working";
    const pct = st.total ? Math.round((100 * st.done) / st.total) : null;
    $("meter").classList.toggle("indeterminate", pct == null);
    $("meter-fill").style.width = pct == null ? "" : pct + "%";
    $("meter").setAttribute("aria-valuenow", pct ?? 0);
    $("scan-count").textContent = st.total ? `${st.done.toLocaleString()} of ${plural(st.total, "file")}` : "";
    return setTimeout(poll, 350);
  }
  if (st.status === "error") { toast(st.error, { error: true }); return home(); }
  if (st.status === "ready") return review(st.plan);
  home();
}

// ---------------------------------------------------------------- review
const STANDARD = ["Images/Screenshots", "Images/Photos", "Images/Artwork", "Images/Logos & icons", "Images/Memes",
  "Images/Thumbnails & banners", "Images/Documents & receipts", "Images/Products", "Images/GIFs", "Images/Other images",
  "Documents/Invoices & receipts", "Documents/School & college", "Documents/CV & jobs", "Documents/Money & bank",
  "Documents/Tickets & bookings", "Documents/Letters & forms", "Documents/Guides & manuals", "Documents/Notes",
  "Documents/Work & projects", "Documents/Writing & scripts", "Documents", "Videos", "Audio", "Archives", "Installers",
  "Spreadsheets", "Presentations", "Code", "Other"];

function review(plan) {
  S.plan = plan;
  S.root = plan.root;
  // order is fixed once, so tiles don't jump while you edit: unsure first, duplicates last
  const rank = (m) => (m.unsure ? 0 : m.dest.startsWith("_Duplicates/") ? 2 : 1);
  S.moves = plan.moves.map((m) => ({ ...m, skip: false, wasUnsure: m.unsure }))
    .sort((a, b) => rank(a) - rank(b) || a.dest.localeCompare(b.dest));
  S.filter = "all";
  S.drawer = null;
  S.query = "";
  S.dirty = false;
  $("search").value = "";
  $("bar-path").textContent = plan.root;
  show("review");
  if (!S.moves.length) {
    $("tiles").replaceChildren();
    $("empty").hidden = false;
    $("empty").textContent = "There are no loose files in this folder. Everything is already in a subfolder.";
    $("apply").disabled = true;
    $("summary").textContent = "Nothing to put away.";
    $("drawers").replaceChildren();
    $("filters").replaceChildren();
    return;
  }
  renderAll();
}

function clashes() {
  const seen = new Map(), bad = new Set();
  for (const m of S.moves) {
    if (m.skip) continue;
    const k = m.dest.toLowerCase();
    if (seen.has(k)) { bad.add(m.id); bad.add(seen.get(k)); } else seen.set(k, m.id);
  }
  return bad;
}

function drawerList() {
  const counts = new Map();
  for (const m of S.moves) if (!m.skip) counts.set(folderOf(m.dest), (counts.get(folderOf(m.dest)) || 0) + 1);
  return counts;
}

function renderAll() { renderRail(); renderFilters(); renderTiles(); renderSummary(); }

function renderRail() {
  const counts = drawerList();
  const groups = new Map();
  for (const [folder, n] of counts) {
    const [top, ...rest] = folder.split("/");
    if (!groups.has(top)) groups.set(top, { n: 0, subs: [] });
    const g = groups.get(top);
    g.n += n;
    if (rest.length) g.subs.push({ folder, name: rest.join("/"), n });
  }
  const skipped = S.moves.filter((m) => m.skip).length;
  const order = [...groups.entries()].sort((a, b) => (a[0] === "_Duplicates") - (b[0] === "_Duplicates") || b[1].n - a[1].n);
  const items = order.map(([top, g]) => {
    const headFolder = g.subs.length ? top + "/" : top;
    const head = h("button", {
      type: "button", class: "drawer-head", "aria-pressed": String(S.drawer === headFolder),
      onclick: () => { S.drawer = S.drawer === headFolder ? null : headFolder; renderRail(); renderTiles(); },
    }, h("span", { class: "tape" + (top === "_Duplicates" ? " dup" : "") }, h("span", { class: "name" }, top === "_Duplicates" ? "Duplicates" : top)),
      h("span", { class: "count" }, g.n));
    if (!g.subs.length) dropTarget(head, top);
    const subs = g.subs.sort((a, b) => b.n - a.n).map((s) => {
      const b = h("button", {
        type: "button", class: "drawer-sub", "aria-pressed": String(S.drawer === s.folder), title: s.folder,
        onclick: () => { S.drawer = S.drawer === s.folder ? null : s.folder; renderRail(); renderTiles(); },
      }, h("span", { class: "name" }, s.name), h("span", { class: "count" }, s.n));
      dropTarget(b, s.folder);
      return h("li", {}, b);
    });
    return h("li", { class: "drawer-group" }, head, subs.length ? h("ul", { class: "drawer-subs" }, subs) : null);
  });
  if (skipped) {
    const b = h("button", { type: "button", class: "drawer-head", "aria-pressed": String(S.drawer === "\0skip"),
      onclick: () => { S.drawer = S.drawer === "\0skip" ? null : "\0skip"; renderRail(); renderTiles(); } },
      h("span", { class: "name muted" }, "Staying where they are"), h("span", { class: "count" }, skipped));
    items.push(h("li", { class: "drawer-group" }, b));
  }
  $("drawers").replaceChildren(...items);
}

function dropTarget(el, folder) {
  el.addEventListener("dragover", (e) => { e.preventDefault(); el.classList.add("drop-ok"); });
  el.addEventListener("dragleave", () => el.classList.remove("drop-ok"));
  el.addEventListener("drop", (e) => {
    e.preventDefault();
    el.classList.remove("drop-ok");
    const id = Number(e.dataTransfer.getData("text/mise-id"));
    const m = S.moves.find((x) => x.id === id);
    if (m) setFolder(m, folder);
  });
}

const FILTERS = [
  ["all", "All", () => true],
  ["unsure", "Needs a look", (m) => m.unsure && !m.skip],
  ["renamed", "Renamed", (m) => fileOf(m.dest) !== m.src],
  ["changed", "Your changes", (m) => m.dest !== m.proposed || m.skip],
  ["dups", "Duplicates", (m) => m.dest.startsWith("_Duplicates/")],
];
function renderFilters() {
  $("filters").replaceChildren(...FILTERS.filter(([key, , fn]) => key === "all" || key === S.filter || S.moves.some(fn)).map(([key, label, fn]) => {
    const n = S.moves.filter(fn).length;
    return h("button", { type: "button", "aria-pressed": String(S.filter === key), onclick: () => { S.filter = key; renderFilters(); renderTiles(); } },
      label, h("span", { class: "n" }, n));
  }));
  const unsure = S.moves.filter((m) => m.unsure && !m.skip).length;
  $("board-note").hidden = !unsure || S.filter === "unsure";
  $("board-note").replaceChildren(`Mise wasn't sure about ${plural(unsure, "file")}. `,
    h("button", { type: "button", class: "linkish", onclick: () => { S.filter = "unsure"; renderFilters(); renderTiles(); } }, "Show only those"));
  $("skip-unsure").hidden = !unsure;
}

function visible() {
  const fn = FILTERS.find((f) => f[0] === S.filter)[2];
  const q = S.query.toLowerCase();
  return S.moves.filter((m) => {
    if (!fn(m)) return false;
    if (S.drawer === "\0skip") { if (!m.skip) return false; }
    else if (S.drawer) {
      if (m.skip) return false;
      const f = folderOf(m.dest);
      if (S.drawer.endsWith("/") ? !f.startsWith(S.drawer) : f !== S.drawer) return false;
    }
    return !q || m.src.toLowerCase().includes(q) || m.dest.toLowerCase().includes(q);
  });
}

function renderTiles() {
  const list = visible();
  const bad = clashes();
  $("empty").hidden = list.length > 0;
  $("empty").textContent = "No files match. Clear the search or pick another filter.";
  $("tiles").replaceChildren(...list.map((m) => tile(m, bad.has(m.id))));
}

function tile(m, clash) {
  const name = fileOf(m.dest);
  const folder = folderOf(m.dest);
  const isDup = m.dest.startsWith("_Duplicates/");
  const changed = m.dest !== m.proposed;
  const learned = /Learned/.test(m.why);
  const ext = extOf(m.src).slice(1).toUpperCase() || "FILE";
  const thumbBox = h("div", { class: "thumb" });
  if (/^(PNG|JPE?G|JPG_SMALL|WEBP|GIF|BMP|HEIC|TIFF?|PSD)$/.test(ext)) {
    const img = h("img", { src: `/api/thumb?i=${m.id}&t=${encodeURIComponent(TOKEN)}`, alt: "", loading: "lazy", draggable: "false" });
    img.onerror = () => img.replaceWith(h("span", { class: "glyph" }, ext));
    img.onload = () => { if (!img.naturalWidth) img.onerror(); };
    thumbBox.append(img);
  } else thumbBox.append(h("span", { class: "glyph" }, ext));
  if (m.unsure && !m.skip) thumbBox.append(h("span", { class: "flag" }, "Not sure"));

  const nameBtn = h("button", { type: "button", class: "fname", title: `${name}\nClick to rename`, onclick: () => rename(m, nameBtn) }, name);
  const tapeBtn = h("button", {
    type: "button", class: "tape-btn", "aria-haspopup": "dialog", title: m.skip ? "Staying where it is" : folder,
    onclick: (e) => openMenu(m, e.currentTarget),
  }, h("span", { class: "tape" + (isDup ? " dup" : learned && !changed ? " learned" : "") },
    h("span", { class: "name" }, m.skip ? "Stays put" : isDup ? "Duplicates" : folder.replace(/\//g, " / ")), h("span", { class: "caret", "aria-hidden": "true" }, "▾")));

  const el = h("li", {
    class: "tile" + (m.skip ? " skipped" : "") + (changed || m.skip ? " changed" : "") + (clash ? " clash" : ""),
    draggable: "true", dataset: { id: m.id },
  }, thumbBox, h("div", { class: "tile-body" },
    nameBtn,
    name !== m.src ? h("p", { class: "was", title: m.src }, "was ", h("s", {}, m.src)) : null,
    tapeBtn,
    h("p", { class: "why" }, clash ? "Another file would get the same name here. Rename one of them." : m.skip ? "You chose to leave this file where it is." : m.why),
    h("div", { class: "tile-foot" }, h("span", {}, mb(m.size)),
      changed || m.skip ? h("button", { type: "button", class: "linkish", onclick: () => revert(m) }, "Use Mise's suggestion") : null)));
  el.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/mise-id", String(m.id)); e.dataTransfer.effectAllowed = "move"; el.classList.add("dragging"); });
  el.addEventListener("dragend", () => el.classList.remove("dragging"));
  return el;
}

function touched() { S.dirty = true; renderAll(); }
function setFolder(m, folder) {
  m.skip = false;
  m.unsure = false;
  m.dest = `${folder}/${fileOf(m.dest)}`;
  touched();
  const learns = m.learnable && folder !== folderOf(m.proposed) && !/^(_Duplicates|Design projects)/.test(folder);
  toast(`Moved to ${folder.replace(/\//g, " / ")}.` + (learns ? " Mise will learn from this when you put files away." : ""));
}
function revert(m) { m.dest = m.proposed; m.skip = false; m.unsure = m.wasUnsure; touched(); }

function rename(m, btn) {
  const old = fileOf(m.dest);
  const ext = extOf(old);
  const input = h("input", { class: "fname-input", value: old, "aria-label": "New file name" });
  btn.replaceWith(input);
  input.focus();
  input.setSelectionRange(0, ext ? old.length - ext.length : old.length);
  let done = false;
  const finish = (save) => {
    if (done) return;
    done = true;
    let v = safePart(input.value.replace(/\//g, " "));
    if (save && v && v !== old) {
      if (ext && !v.toLowerCase().endsWith(ext.toLowerCase())) v += ext;
      m.dest = `${folderOf(m.dest)}/${v}`;
      touched();
    } else renderTiles();
  };
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") finish(true); if (e.key === "Escape") finish(false); });
  input.addEventListener("blur", () => finish(true));
}

// drawer menu
let menuFor = null, menuAll = [];
function menuItems(q) {
  const m = menuFor, current = m.skip ? null : folderOf(m.dest);
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = menuAll.filter((f) => words.every((w) => f.toLowerCase().includes(w)));
  $("menu-list").replaceChildren(...shown.map((f) => {
    const [top, ...rest] = f.split("/");
    return h("li", {}, h("button", { type: "button", role: "option", "aria-selected": String(f === current), dataset: { folder: f },
      onclick: () => { closeMenu(); if (f !== current) setFolder(m, f); } },
      h("span", {}, top === "_Duplicates" ? "Duplicates" : top), rest.length ? h("span", { class: "sub" }, "/ " + rest.join(" / ")) : null));
  }));
  if (!shown.length) $("menu-list").append(h("li", { class: "muted pad" }, "No drawer by that name. Press Enter to make it."));
  $("menu-new-btn").textContent = shown.length && q ? "Use" : "Make";
  if (q.trim()) $("menu-list").querySelector("button")?.classList.add("next");   // what Enter will pick
}
function openMenu(m, anchor) {
  menuFor = m;
  const inPlan = [...drawerList().keys()];
  menuAll = [...new Set([...inPlan, ...STANDARD])].filter((f) => !f.startsWith("_Duplicates")).sort((a, b) => a.localeCompare(b));
  if (m.dest.startsWith("_Duplicates/") || m.proposed.startsWith("_Duplicates/")) menuAll.unshift("_Duplicates");
  $("menu-new-name").value = "";
  menuItems("");
  $("menu-leave").textContent = m.skip ? "Move this file after all" : "Leave this file where it is";
  const menu = $("menu");
  menu.hidden = false;
  const r = anchor.getBoundingClientRect();
  const w = menu.offsetWidth, hgt = menu.offsetHeight;
  menu.style.left = Math.min(r.left, innerWidth - w - 12) + "px";
  if (r.bottom + hgt + 8 > innerHeight) {        // open upwards, pinned to the tape so filtering doesn't move it away
    menu.style.top = "auto";
    menu.style.bottom = innerHeight - r.top + 6 + "px";
  } else {
    menu.style.bottom = "auto";
    menu.style.top = r.bottom + 6 + "px";
  }
  const sel = menu.querySelector('[aria-selected="true"]');
  if (sel) sel.scrollIntoView({ block: "center" });
  $("menu-new-name").focus();
}
function closeMenu() { $("menu").hidden = true; menuFor = null; }
$("menu-leave").onclick = () => { const m = menuFor; closeMenu(); m.skip = !m.skip; touched(); };
$("menu-new-name").addEventListener("input", (e) => menuItems(e.target.value));
$("menu-new").onsubmit = (e) => {
  e.preventDefault();
  const q = $("menu-new-name").value;
  const first = q.trim() && $("menu-list").querySelector("button");
  if (first) return first.click();
  const v = q.split(/[\\/]/).map(safePart).filter(Boolean).join("/");
  if (!v) return toast("Type a drawer name, like Uni or Uni/Year 2.", { error: true });
  const m = menuFor;
  closeMenu();
  $("menu-new-name").value = "";
  setFolder(m, v);
};
document.addEventListener("mousedown", (e) => { if (!$("menu").hidden && !$("menu").contains(e.target) && !e.target.closest(".tape-btn")) closeMenu(); });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("menu").hidden) { closeMenu(); return; }
  if (e.key === "/" && !$("view-review").hidden && document.activeElement.tagName !== "INPUT") { e.preventDefault(); $("search").focus(); }
});
$("menu").addEventListener("keydown", (e) => {
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  const btns = [...$("menu-list").querySelectorAll("button")];
  const i = btns.indexOf(document.activeElement);
  if (!btns.length) return;
  btns[(i + (e.key === "ArrowDown" ? 1 : -1) + btns.length) % btns.length]?.focus();
  e.preventDefault();
});
$("search").addEventListener("input", (e) => { S.query = e.target.value; renderTiles(); });
$("skip-unsure").onclick = () => {
  let n = 0;
  for (const m of S.moves) if (m.unsure && !m.skip) { m.skip = true; n++; }
  touched();
  toast(`${plural(n, "unsure file")} will stay where ${n === 1 ? "it is" : "they are"}.`);
};

function renderSummary() {
  const moving = S.moves.filter((m) => !m.skip);
  const drawers = new Set(moving.map((m) => folderOf(m.dest).split("/")[0])).size;
  const renamed = moving.filter((m) => fileOf(m.dest) !== m.src).length;
  const dups = moving.filter((m) => m.dest.startsWith("_Duplicates/")).length;
  const staying = S.moves.length - moving.length;
  const parts = [`${plural(moving.length, "file")} into ${plural(drawers, "drawer")}`];
  if (renamed) parts.push(`${renamed} renamed`);
  if (dups) parts.push(`${dups} duplicate${dups === 1 ? "" : "s"} set aside`);
  if (staying) parts.push(`${staying} staying put`);
  $("summary").textContent = parts.join(", ") + ".";
  const bad = clashes().size;
  $("apply").disabled = !moving.length || bad > 0;
  $("apply").textContent = moving.length ? `Put ${plural(moving.length, "file")} away` : "Nothing to put away";
  $("apply").title = bad ? "Two files would end up with the same name. Rename one of them first." : "";
}

$("apply").onclick = async () => {
  const btn = $("apply");
  btn.disabled = true;
  btn.textContent = "Putting files away…";
  try {
    const r = await api("/api/apply", { moves: S.moves.map((m) => ({ id: m.id, dest: m.dest, skip: m.skip })) });
    S.dirty = false;
    S.lastRun = r.run;
    done(r);
  } catch (e) {
    toast(e.message, { error: true });
    renderSummary();
  }
};

// ---------------------------------------------------------------- done
function done(r) {
  const run = r.run;
  const renamed = S.moves.filter((m) => !m.skip && fileOf(m.dest) !== m.src).length;
  const dups = S.moves.filter((m) => !m.skip && m.dest.startsWith("_Duplicates/")).length;
  $("done-title").textContent = `${plural(run.files, "file")} put away.`;
  const bits = [`Into ${plural(run.folders.length, "drawer")} in ${run.root}.`];
  if (renamed) bits.push(`${plural(renamed, "file")} got a clearer name.`);
  if (dups) bits.push(`${plural(dups, "duplicate")} ${dups === 1 ? "is" : "are"} waiting in the Duplicates drawer for you to check.`);
  $("done-detail").textContent = bits.join(" ");
  $("done-learned").hidden = !r.learned;
  $("done-learned").textContent = `Mise learned from your ${plural(r.learned, "correction")} and will sort that way next time.`;
  $("open-folder").onclick = () => api("/api/open", { path: run.root }).catch((e) => toast(e.message, { error: true }));
  $("undo-run").onclick = () => undoRun(run.id);
  show("done");
  $("open-folder").focus();
}

window.addEventListener("beforeunload", (e) => { if (S.dirty) { e.preventDefault(); e.returnValue = ""; } });
home();
