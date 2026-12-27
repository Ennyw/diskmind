/* Sky: a map of what your files are about. Stars that sit together are files about the same thing. */
"use strict";
const SKY_COLOR = { Images: "#f0884f", Documents: "#9cc7ff", Audio: "#ecee5c", Videos: "#ff7a9b", Spreadsheets: "#8ee59a", Presentations: "#c9a2ff" };
const SKY_WORD = { Images: "Pictures", Documents: "Documents", Audio: "Music", Videos: "Videos", Spreadsheets: "Spreadsheets", Presentations: "Slides" };
const skyColor = (k) => SKY_COLOR[k] || "#b9b2c4";
let K = null;            // everything on screen: stars, camera, what's lit
let skyTimer, skySeq = 0;

async function loadSky() {
  clearTimeout(skyTimer);
  let d;
  try { d = await api("/api/sky"); } catch (e) { return fail(e); }
  if (S.view !== "sky") return;
  if (d.building && !d.ready || !d.files) skyTimer = setTimeout(loadSky, 1200);
  if (!d.ready) {
    K = null;
    const [a, b] = !d.files || d.building && d.ai ? ["Charting your files…", "DiskMind reads what each file is about, then puts files about the same thing together. It takes a moment the first time."]
      : !d.ai ? ["Your sky needs the AI", "The AI that reads your files isn't ready yet, so there's nothing to arrange them by. It comes with the Windows app; from source, install requirements.txt."]
        : ["Nothing up there yet", "Once there are files in the places DiskMind looks after, they'll appear here."];
    return $("main").replaceChildren(h("div", { class: "skyv" }, h("div", { class: "sky-wait" }, h("h1", {}, a), h("p", {}, b))));
  }
  if (K && K.built === d.built && document.body.contains(K.cv)) return;
  openSky(d);
}

function openSky(d) {
  const cv = h("canvas", { role: "img", "aria-label": `A map of ${plural(d.stars.length, "file")}. The named groups can be opened with the keyboard, and Find lists the same files.` });
  const names = h("div", { class: "sky-names" }), card = h("div", { class: "sky-card", hidden: "" });
  const kinds = [...new Set(d.stars.map((s) => (SKY_COLOR[s.kind] ? s.kind : "Other")))];
  const title = h("h1", {}, plural(d.stars.length, "file") + ", by what they're about");
  const sub = h("p", {}, d.left_out ? `The newest ${d.stars.length.toLocaleString()}. ${d.left_out.toLocaleString()} older ones aren't shown.` : "Search to light one up. Scroll to fly closer.");
  const box = h("div", { class: "skyv" }, cv, names, h("div", { class: "sky-head" }, title, sub), card,
    h("div", { class: "sky-foot" },
      h("button", { type: "button", onclick: skyReplay }, "Watch it fill up"), h("button", { type: "button", onclick: () => skyFly(0, 0, 1) }, "See it all"), h("button", { type: "button", onclick: skyKeep }, "Save as wallpaper"),
      h("div", { class: "sky-key" }, kinds.map((k) => { const dot = h("i"); dot.style.background = skyColor(k); return h("span", {}, dot, SKY_WORD[k] || "Everything else"); }))));
  $("main").replaceChildren(box);
  const r = rand("sky");
  K = { built: d.built, cv, names, card, title, sub, was: [title.textContent, sub.textContent], x: 0, y: 0, z: 1, to: null, lit: null, hover: -1, pick: -1,
    until: Infinity, born: performance.now(), stars: d.stars.map((s) => ({ ...s, r: 1.5 + Math.min(2.6, Math.log10(Math.max(1, s.size)) / 3), ph: r() * 7 })),
    order: null, dust: Array.from({ length: 240 }, () => [r(), r(), r() * .8 + .2]), sprite: {} };
  for (const k of [...kinds, "lit"]) K.sprite[k] = skySprite(k === "lit" ? "#ffffff" : skyColor(k));
  K.lines = d.groups.flatMap((g) => g.lines || []);
  K.labels = d.groups.map((g) => { const b = h("button", { type: "button", "aria-label": `${g.name}, ${plural(g.n, "file")}`, onclick: () => skyFly(g.x, g.y, 4.2) }, g.name); names.append(b); return { ...g, b }; });
  skyHands(cv);
  requestAnimationFrame(skyDraw);
}

function skySprite(color) {
  const c = document.createElement("canvas"); c.width = c.height = 64;
  const g = c.getContext("2d"), f = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  f.addColorStop(0, "#fff"); f.addColorStop(.13, color); f.addColorStop(.32, color + "55"); f.addColorStop(1, color + "00");
  g.fillStyle = f; g.fillRect(0, 0, 64, 64);
  return c;
}

// where a star is on the canvas. The sky is as big as the window at zoom 1.
function skyAt(s) {
  const w = K.cv.clientWidth, h2 = K.cv.clientHeight;
  return [w / 2 + (s.x - K.x) * K.z * w * .42, h2 / 2 + 12 + (s.y - K.y) * K.z * h2 * .37];
}
// each named group is a constellation: thin lines between a few of its stars, stopping short of the stars themselves
function skyLines(g, at, scale) {
  g.strokeStyle = "rgba(214,222,255,.34)"; g.lineWidth = 1.1 * scale; g.beginPath();
  for (const [a, b] of K.lines) {
    const [x1, y1] = at(K.stars[a]), [x2, y2] = at(K.stars[b]), d = Math.hypot(x2 - x1, y2 - y1), gap = 7 * scale;
    if (d < gap * 2.5) continue;
    const u = gap / d;
    g.moveTo(x1 + (x2 - x1) * u, y1 + (y2 - y1) * u); g.lineTo(x2 - (x2 - x1) * u, y2 - (y2 - y1) * u);
  }
  g.stroke();
}

// Your sky, the size of your screen, to put behind your desktop. Stars and lines only: nobody looking at it learns a file name.
function skyPicture(w, ht) {
  const c = document.createElement("canvas"); c.width = w; c.height = ht;
  const g = c.getContext("2d"), u = Math.min(w / 1280, ht / 720), r = rand("wallpaper");
  const back = g.createLinearGradient(0, 0, w * .35, ht);
  back.addColorStop(0, "#0a0913"); back.addColorStop(.6, "#14112a"); back.addColorStop(1, "#241a35");
  g.fillStyle = back; g.fillRect(0, 0, w, ht);
  // on the wall each figure is opened out, as far as its neighbours allow, so its shape can be seen from across the room
  const mid = K.labels.map((L) => [w / 2 + L.x * w * .41, ht / 2 + L.y * ht * .37]);
  const home = mid.map((m) => [...m]), room = Math.min(230 * u, Math.sqrt(w * ht / Math.max(1, mid.length)) * .72);
  for (let k = 0; k < 160; k++) for (let i = 0; i < mid.length; i++) {          // and nudged apart where groups crowd each other
    for (let j = 0; j < i; j++) {
      const dx = mid[i][0] - mid[j][0] || .1, dy = (mid[i][1] - mid[j][1]) * 1.35, d = Math.hypot(dx, dy) || .1, push = (room - d) / d * .25;
      if (push > 0) { mid[i][0] += dx * push; mid[j][0] -= dx * push; mid[i][1] += dy * push; mid[j][1] -= dy * push; }
    }
    mid[i][0] = Math.max(130 * u, Math.min(w - 130 * u, mid[i][0])); mid[i][1] = Math.max(95 * u, Math.min(ht - 95 * u, mid[i][1]));
  }
  const flat = (s) => [w / 2 + s.x * w * .41, ht / 2 + s.y * ht * .37], reach = mid.map(() => 1);
  for (const s of K.stars) if (s.g >= 0) { const [x, y] = flat(s); reach[s.g] = Math.max(reach[s.g], Math.hypot(x - home[s.g][0], y - home[s.g][1])); }
  const open = mid.map(([x, y], i) => {
    const next = Math.min(125 * u, ...mid.filter((_, j) => j !== i).map((m) => Math.hypot(m[0] - x, m[1] - y) * .46));
    return Math.max(1, Math.min(14, next / reach[i]));
  });
  const at = (s) => { const [x, y] = flat(s); if (!(s.g >= 0)) return [x, y]; const [a, b] = mid[s.g], [p, q] = home[s.g]; return [a + (x - p) * open[s.g], b + (y - q) * open[s.g]]; };
  const main = new Set(K.lines.flat()), hue = K.labels.map((_, i) => { const n = {}; for (const s of K.stars) if (s.g === i) n[s.kind] = (n[s.kind] || 0) + 1; return skyColor(Object.keys(n).sort((a, b) => n[b] - n[a])[0]); });
  g.globalCompositeOperation = "lighter";
  mid.forEach(([x, y], i) => {
    const size = 230 * u, f = g.createRadialGradient(x, y, 0, x, y, size); f.addColorStop(0, hue[i] + "17"); f.addColorStop(.5, hue[i] + "09"); f.addColorStop(1, hue[i] + "00");
    g.fillStyle = f; g.fillRect(x - size, y - size, size * 2, size * 2);
  });
  for (let i = 0; i < 1800; i++) { const b = r() ** 3; g.globalAlpha = .12 + b * .6; g.fillStyle = "#dfe6ff"; const q = (.7 + b * 1.2) * u; g.fillRect(r() * w, r() * ht, q, q); }
  g.globalAlpha = 1; g.globalCompositeOperation = "source-over"; skyLines(g, at, u * 1.15); g.globalCompositeOperation = "lighter";
  K.stars.forEach((s, i) => {
    const [x, y] = at(s), q = (main.has(i) ? 10 + Math.min(2.6, s.r) * 3.4 : 3 + Math.min(2.6, s.r) * 1.6) * u;
    g.globalAlpha = main.has(i) || !(s.g >= 0) ? 1 : .5; g.drawImage(K.sprite[SKY_COLOR[s.kind] ? s.kind : "Other"], x - q / 2, y - q / 2, q, q);
  });
  return c;
}
function skyKeep() {
  const d = Math.max(1, devicePixelRatio || 1), big = Math.max(1, 1920 / (screen.width * d));
  skyPicture(Math.round(screen.width * d * big), Math.round(screen.height * d * big)).toBlob((b) => {
    if (!b) return fail(new Error("Couldn't draw the wallpaper."));
    const a = h("a", { href: URL.createObjectURL(b), download: "My sky.png" }); document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    if (K) K.sub.textContent = "Saved to your downloads. It's only stars: no file names.";
  }, "image/png");
}

function skyFly(x, y, z) { K.to = { x, y, z }; K.pick = -1; if (REDUCED) Object.assign(K, K.to, { to: null }); }

function skyDraw(now) {
  if (!K || S.view !== "sky" || !document.body.contains(K.cv)) return;
  const cv = K.cv, dpr = Math.min(2, devicePixelRatio || 1), w = cv.clientWidth, ht = cv.clientHeight;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(ht * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(ht * dpr); }
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.fillStyle = "#0b0a10"; g.fillRect(0, 0, w, ht);
  if (K.to) {
    for (const k of ["x", "y", "z"]) K[k] += (K.to[k] - K[k]) * .11;
    if (Math.abs(K.z - K.to.z) < .004 && Math.hypot(K.x - K.to.x, K.y - K.to.y) < .001) { Object.assign(K, K.to); K.to = null; }
  }
  g.fillStyle = "#fff";
  for (const [a, b, c] of K.dust) { g.globalAlpha = c * .22; g.fillRect((a * w * 1.3 - K.x * 26 * c + w) % w, (b * ht * 1.3 - K.y * 26 * c + ht) % ht, 1.2, 1.2); }
  if (K.replay) skyTick(now);
  // opening: the stars rush out from the middle to their places
  const open = REDUCED ? 1 : Math.min(1, (now - K.born) / 1500), ease = 1 - (1 - open) ** 4;
  if (open === 1 && !K.replay) {
    g.globalAlpha = Math.min(1, (now - K.born - 1500) / 900) * (K.lit ? .25 : 1);
    skyLines(g, skyAt, 1);
  }
  g.globalCompositeOperation = "lighter";
  const grow = Math.min(2.3, .8 + K.z * .22);
  K.stars.forEach((s, i) => {
    if (s.mtime > K.until) return;
    let [x, y] = skyAt(s);
    if (open < 1) { x = w / 2 + (x - w / 2) * ease; y = ht / 2 + (y - ht / 2) * ease; }
    if (x < -30 || y < -30 || x > w + 30 || y > ht + 30) return;
    const lit = K.lit && K.lit.has(s.path), fresh = K.replay ? Math.max(0, 1 - (K.until - s.mtime) / K.replay.span * 22) : 0;
    const twinkle = REDUCED ? 1 : .86 + .14 * Math.sin(now / 900 + s.ph);
    let size = s.r * 7 * grow * (1 + fresh * 2.2);
    g.globalAlpha = K.lit ? (lit ? 1 : .3) : twinkle;
    if (lit) size *= 1.25 + (REDUCED ? 0 : .16 * Math.sin(now / 260));
    if (i === K.hover || i === K.pick) { size *= 1.7; g.globalAlpha = 1; }
    g.drawImage(K.sprite[lit ? "lit" : SKY_COLOR[s.kind] ? s.kind : "Other"], x - size / 2, y - size / 2, size, size);
  });
  g.globalCompositeOperation = "source-over"; g.globalAlpha = 1;
  // group names: the biggest first, and none on top of another
  const taken = [];
  for (const L of K.labels) {
    const [x, y0] = skyAt({ x: L.x, y: L.top }), y = y0 - 21, bw = L.name.length * 9 + 22, top = y - 13, left = x - bw / 2;
    const show = open > .9 && !K.replay && x > 0 && y > (left < w * .55 ? 84 : 8) && x < w && y < ht - 60 && !taken.some((t) => left < t[2] && left + bw > t[0] && top < t[3] && top + 26 > t[1]);
    if (show) taken.push([left, top, left + bw, top + 26]);
    L.b.style.visibility = show ? "" : "hidden";
    L.b.style.transform = `translate(${left.toFixed(1)}px, ${top.toFixed(1)}px)`;
  }
  K.names.classList.toggle("dim", !!K.lit || K.pick >= 0);
  if (K.pick >= 0) {
    const [x, y] = skyAt(K.stars[K.pick]), c = K.card;
    c.style.left = `${Math.max(12, Math.min(w - 280, x + 18))}px`; c.style.top = `${Math.max(12, Math.min(ht - c.offsetHeight - 12, y - 30))}px`;
  } else K.card.hidden = true;
  requestAnimationFrame(skyDraw);
}

function skyNear(e) {
  const b = K.cv.getBoundingClientRect(), mx = e.clientX - b.left, my = e.clientY - b.top;
  let best = -1, bd = 18 ** 2;
  K.stars.forEach((s, i) => { if (s.mtime > K.until) return; const [x, y] = skyAt(s), d = (x - mx) ** 2 + (y - my) ** 2; if (d < bd) { bd = d; best = i; } });
  return best;
}
function skyPick(i) {
  K.pick = i;
  if (i < 0) return;
  const s = K.stars[i], kids = [];
  if (s.kind === "Images") { const im = h("img", { src: `/api/thumb?file=${encodeURIComponent(s.path)}&t=${encodeURIComponent(TOKEN)}`, alt: "" }); im.onerror = () => im.remove(); kids.push(im); }
  kids.push(h("b", {}, s.name), h("span", {}, s.where), h("span", {}, `${when(s.mtime)}  ·  ${mb(s.size)}`),
    h("button", { type: "button", onclick: () => reveal2(s.path) }, "Show in folder"));
  K.card.replaceChildren(...kids); K.card.hidden = false;
}
function skyHands(cv) {
  const on = new Map();                    // fingers or mouse buttons that are down
  let moved = 0, gap = 0;
  const zoom = (f, cx, cy) => {
    const b = cv.getBoundingClientRect(), z = Math.max(.7, Math.min(24, K.z * f)), dx = (cx - b.left - b.width / 2) / (b.width * .42), dy = (cy - b.top - b.height / 2 - 12) / (b.height * .37);
    K.x += dx / K.z - dx / z; K.y += dy / K.z - dy / z; K.z = z; K.to = null;
  };
  cv.addEventListener("wheel", (e) => { e.preventDefault(); zoom(Math.exp(-Math.max(-60, Math.min(60, e.deltaY)) * .0042), e.clientX, e.clientY); }, { passive: false });
  cv.addEventListener("pointerdown", (e) => { cv.setPointerCapture(e.pointerId); on.set(e.pointerId, [e.clientX, e.clientY]); moved = 0; gap = 0; });
  cv.addEventListener("pointermove", (e) => {
    if (!on.has(e.pointerId)) { K.hover = skyNear(e); cv.classList.toggle("star", K.hover >= 0); cv.title = K.hover >= 0 ? K.stars[K.hover].name : ""; return; }
    const [px, py] = on.get(e.pointerId);
    on.set(e.pointerId, [e.clientX, e.clientY]);
    if (on.size === 2) {
      const [a, b] = [...on.values()], g2 = Math.hypot(a[0] - b[0], a[1] - b[1]);
      if (gap) zoom(g2 / gap, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
      gap = g2; moved = 99; return;
    }
    moved += Math.hypot(e.clientX - px, e.clientY - py);
    if (moved > 4) { K.x -= (e.clientX - px) / (cv.clientWidth * .42 * K.z); K.y -= (e.clientY - py) / (cv.clientHeight * .37 * K.z); K.to = null; }
  });
  const up = (e) => { if (!on.delete(e.pointerId)) return; if (e.type === "pointerup" && moved <= 4) skyPick(skyNear(e)); };
  cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up);
}

async function skyFind(q) {
  const seq = ++skySeq;
  if (!K) return;
  if (!q) { K.lit = null; [K.title.textContent, K.sub.textContent] = K.was; return; }
  let d;
  try { d = await api("/api/find?q=" + encodeURIComponent(q)); } catch (e) { return fail(e); }
  if (seq !== skySeq || S.view !== "sky" || !K) return;
  const got = new Set(d.results.map((r) => r.path)), hit = K.stars.filter((s) => got.has(s.path));
  K.lit = got; K.pick = -1; K.until = Infinity; K.replay = null;
  K.title.textContent = hit.length ? plural(hit.length, "match", "matches") : "No matches";
  K.sub.textContent = hit.length ? "Click a bright star to see the file." : "Try other words: what's in it, or what it was called.";
  if (!hit.length) return;
  // fly to where most of them are, ignoring the odd one far away
  const mid = (k) => hit.map((s) => s[k]).sort((a, b) => a - b)[hit.length >> 1], x = mid("x"), y = mid("y");
  const far = hit.map((s) => Math.max(Math.abs(s.x - x), Math.abs(s.y - y))).sort((a, b) => a - b)[Math.floor((hit.length - 1) * .8)];
  skyFly(x, y, Math.max(1, Math.min(3, .5 / Math.max(.05, far))));
}

// the sky as it grew: each file lights up on the day you got it
function skyReplay() {
  if (!K) return;
  skyFind(""); $("find").value = ""; skyFly(0, 0, 1);
  const t = K.stars.map((s) => s.mtime).sort((a, b) => a - b), from = t[Math.floor(t.length * .01)], to = t[t.length - 1];
  if (REDUCED || to - from < 86400) return;
  K.replay = { from, span: to - from, start: performance.now() }; K.until = from;
}
function skyTick(now) {
  const f = (now - K.replay.start) / 9000;
  if (f >= 1) { K.replay = null; K.until = Infinity; [K.title.textContent, K.sub.textContent] = K.was; return; }
  K.until = K.replay.from + K.replay.span * f;
  K.title.textContent = new Date(K.until * 1000).toLocaleDateString(undefined, { month: "long", year: "numeric" });
  K.sub.textContent = plural(K.stars.reduce((a, s) => a + (s.mtime <= K.until), 0), "file");
}
