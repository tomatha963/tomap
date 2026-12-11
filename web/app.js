"use strict";
/* Tomap — interface */

/* ------------------------------------------------------------------ palette (couleurs système Apple) */
const CATS = {
  "Jeux": "#5e5ce6", "Adobe & création": "#ff453a", "Programmes": "#0a84ff",
  "Windows & système": "#8e8e93", "Corbeille": "#ac8e68", "Caches & temporaires": "#ff9f0a",
  "Dev & code": "#40c8e0", "Vidéos": "#ff375f", "Images": "#30d158", "Audio": "#64d2ff",
  "Archives & images disque": "#ffd60a", "Projets créatifs": "#bf5af2", "Documents": "#66d4cf",
  "Autres": "#7c7c84", "Non comptabilisé": "#48484a",
};
const catColor = c => CATS[c] || "#7c7c84";

const RECOS = {
  temp:          { t: "Fichiers temporaires", c: "#ff9f0a", i: "i-trash",  d: "Laissés par Windows et tes applis. Supprimables sans risque : Paramètres › Système › Stockage › Fichiers temporaires." },
  adobe_cache:   { t: "Cache média Adobe",    c: "#ff453a", i: "i-spark",  d: "Fichiers de prévisualisation de Premiere et After Effects. Vide-le depuis Premiere › Paramètres › Cache multimédia, il se recrée au besoin." },
  downloads:     { t: "Téléchargements",      c: "#0a84ff", i: "i-arrow-down", d: "Souvent plein d'installeurs et de fichiers déjà utilisés. Trie-le par taille et fais du tri." },
  desktop:       { t: "Bureau",               c: "#5e5ce6", i: "i-overview", d: "Tout ce qui traîne sur ton Bureau. Les gros rushs et projets seraient mieux sur un autre disque." },
  winold:        { t: "Ancien Windows",       c: "#8e8e93", i: "i-history", d: "Copie de l'ancienne version de Windows gardée après une mise à jour. Supprimable via « Nettoyage de disque »." },
  winupdate:     { t: "Mises à jour Windows", c: "#8e8e93", i: "i-refresh", d: "Mises à jour déjà installées. « Nettoyage de disque » › Nettoyer les fichiers système." },
  gpu_cache:     { t: "Cache de la carte graphique", c: "#30d158", i: "i-spark", d: "Shaders précompilés par les jeux. « Nettoyage de disque » › Cache du nuanceur DirectX. Il se reconstruit en jouant." },
  recycle:       { t: "Corbeille",            c: "#ac8e68", i: "i-trash",  d: "Des fichiers déjà supprimés qui prennent encore de la place. Vide la corbeille pour la récupérer." },
  browser_cache: { t: "Cache des navigateurs", c: "#40c8e0", i: "i-search", d: "Pages et images mises en cache par Chrome, Edge… Se vide dans les paramètres du navigateur." },
  dumps:         { t: "Rapports de plantage", c: "#8e8e93", i: "i-files",  d: "Fichiers de diagnostic après des plantages d'applis. Supprimables sans risque." },
};

const TITLES = {
  welcome: ["Bienvenue", "Choisis un disque pour commencer."],
  scanning: ["Analyse en cours", "Tomap lit tes dossiers sans rien modifier."],
  overview: ["Vue d'ensemble", ""],
  map: ["Carte", "Clique sur un bloc pour entrer dans un dossier."],
  files: ["Gros fichiers", "Les fichiers les plus lourds de l'analyse."],
  types: ["Catégories", "Où part ton espace, regroupé intelligemment."],
  dupes: ["Doublons", "Les mêmes fichiers rangés à plusieurs endroits."],
  history: ["Évolution", "Compare deux analyses pour voir ce qui a bougé."],
  checkup: ["Check-up", "Ce qui ralentit ce PC, expliqué simplement."],
};

/* ------------------------------------------------------------------ utilitaires */
const $ = s => document.querySelector(s);
function h(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "style") n.style.cssText = v;
    else if (k === "html") n.innerHTML = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v);
  }
  for (const k of kids.flat()) if (k !== null && k !== undefined && k !== false) n.append(k.nodeType ? k : String(k));
  return n;
}
const icon = id => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.innerHTML = `<use href="#${id}"/>`; return s; };
function fmt(b) {
  if (b === null || b === undefined) return "—";
  const u = ["octets", "Ko", "Mo", "Go", "To"]; let i = 0, v = Math.abs(b);
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  const s = i === 0 ? v.toFixed(0) : v >= 100 ? v.toFixed(0) : v >= 10 ? v.toFixed(1) : v.toFixed(2);
  return (b < 0 ? "−" : "") + s.replace(".", ",") + " " + u[i];
}
const num = n => (n ?? 0).toLocaleString("fr-FR");
const nf = (n, w = "fichier") => `${num(n)} ${w}${n > 1 ? "s" : ""}`;
const pct = (a, b) => b ? 100 * a / b : 0;
const pctTxt = (a, b) => pct(a, b).toFixed(pct(a, b) < 10 ? 1 : 0).replace(".", ",") + " %";
const date = t => t ? new Date(t * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" }) : "";
const datetime = t => new Date(t * 1000).toLocaleString("fr-FR", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const dur = s => s < 60 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${String(Math.round(s % 60)).padStart(2, "0")}`;
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const sepOf = p => p.includes("\\") ? "\\" : "/";
function shade(hex, amt) { // amt < 0 : plus sombre
  const n = parseInt(hex.slice(1), 16); let r = n >> 16, g = n >> 8 & 255, b = n & 255;
  const f = v => Math.round(amt < 0 ? v * (1 + amt) : v + (255 - v) * amt);
  return "#" + [f(r), f(g), f(b)].map(v => v.toString(16).padStart(2, "0")).join("");
}
const extOf = n => { const i = n.lastIndexOf("."); return i > 0 ? n.slice(i + 1).toLowerCase() : ""; };

async function api(path, body) {
  const r = await fetch("/api/" + path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.hidden = false; clearTimeout(toast.t); toast.t = setTimeout(() => t.hidden = true, 2600); }
async function reveal(path) {
  try { await api("reveal", { path }); toast("Ouvert dans l'Explorateur"); } catch (e) { toast("Introuvable"); }
}

/* ------------------------------------------------------------------ petites animations */
const RM = matchMedia("(prefers-reduced-motion: reduce)").matches;
function stagger(el, max = 16) {
  if (!el) return;
  [...el.children].forEach((c, i) => c.style.setProperty("--i", Math.min(i, max)));
  el.classList.remove("stagger"); void el.offsetWidth; el.classList.add("stagger");
}
function growBars(root) {
  const bars = root.querySelectorAll("[data-w]");
  bars.forEach(b => b.style.width = "0%");
  requestAnimationFrame(() => requestAnimationFrame(() => bars.forEach(b => b.style.width = b.dataset.w)));
}
function countUp(el, to, format, ms = 950) {
  if (RM) { el.textContent = format(to); return; }
  const t0 = performance.now();
  const step = t => {
    const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3);
    el.textContent = format(to * e);
    if (k < 1) requestAnimationFrame(step); else el.textContent = format(to);
  };
  requestAnimationFrame(step);
}
function countAll(root) {
  root.querySelectorAll("[data-count]").forEach(el => {
    const v = +el.dataset.count, kind = el.dataset.kind;
    countUp(el, v, kind === "bytes" ? fmt : x => num(Math.round(x)));
  });
}
const lighten = (c, a) => shade(c, a);

/* ------------------------------------------------------------------ état & navigation */
const S = { summary: null, top: null, node: null, view: "welcome", root: null, fileCat: "" };
const NEED_SCAN = ["overview", "map", "files", "types", "dupes"];

function movePill() {
  const b = document.querySelector("#nav button.active"), p = $("#navPill");
  if (!b) { p.classList.remove("on"); return; }
  p.style.transform = `translateY(${b.offsetTop}px)`; p.style.height = b.offsetHeight + "px"; p.classList.add("on");
}
function setView(v) {
  if (NEED_SCAN.includes(v) && !S.summary) v = S.scanning ? "scanning" : "welcome";
  const changed = S.view !== v;
  S.view = v;
  setMode(v === "checkup" ? "checkup" : "");
  document.querySelectorAll(".view").forEach(x => x.classList.toggle("active", x.id === "view-" + v));
  document.querySelectorAll("#nav button").forEach(b => b.classList.toggle("active", b.dataset.tab === v));
  movePill();
  const [t, sub] = TITLES[v];
  $("#title").textContent = t;
  $("#subtitle").textContent = sub || (S.summary ? `${S.summary.root} · ${fmt(S.summary.size)} analysés en ${dur(S.summary.duration)}` : "");
  $("#revealBtn").hidden = !(v === "map" && S.node);
  $("#rescanBtn").hidden = !(S.summary && ["overview", "map"].includes(v));
  $("#exportBtn").hidden = v === "checkup" ? !(CK.result || CK.recCount) : !(S.summary && NEED_SCAN.includes(v));
  if (changed) $("#scroller").scrollTop = 0;
  if (v === "overview" && S.summary && changed) animateOverview();
  if (v === "map" && S.summary) { if (!S.node) openNode(0, "none"); else requestAnimationFrame(() => renderTiles(S.node, changed ? "in-soft" : "none")); }
  if (v === "files") renderFiles();
  if (v === "types") renderTypes();
  if (v === "history") loadHistory();
  if (v === "welcome") stagger($("#driveGrid"));
  if (v === "checkup") ckEnter(changed);
}
$("#nav").addEventListener("click", e => { const b = e.target.closest("button"); if (b && !b.disabled) { S.clickAt = [e.clientX, e.clientY]; setView(b.dataset.tab); } });

/* ambiance : le mode Check-up change tout le fond (révélation circulaire depuis le bouton cliqué) */
function setMode(m) {
  const root = document.documentElement;
  if ((root.dataset.mode || "") === m) return;
  const apply = () => { if (m) root.dataset.mode = m; else delete root.dataset.mode; };
  if (!document.startViewTransition || RM || !S.clickAt) { apply(); return; }
  const [x, y] = S.clickAt, r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  S.clickAt = null;
  const tr = document.startViewTransition(apply);
  tr.ready.then(() => root.animate(
    { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
    { duration: 750, easing: "cubic-bezier(.2,.8,.2,1)", pseudoElement: "::view-transition-new(root)" })).catch(() => { });
}
function enableNav(on) { document.querySelectorAll("#nav button").forEach(b => { if (NEED_SCAN.includes(b.dataset.tab)) b.disabled = !on; }); }

/* thème — révélation circulaire depuis le bouton */
function applyTheme(t) {
  document.documentElement.dataset.theme = t;
  $("#themeBtn").innerHTML = ""; $("#themeBtn").append(icon(t === "dark" ? "i-sun" : "i-moon"));
  try { localStorage.setItem("tomap-theme", t); } catch (e) { }
  if (S.summary) { renderOverview(false); if (S.node && S.view === "map") renderTiles(S.node, "none"); if (S.view === "types") renderTypes(false); }
}
$("#themeBtn").onclick = e => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  if (!document.startViewTransition || RM) return applyTheme(next);
  const x = e.clientX, y = e.clientY, r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  const tr = document.startViewTransition(() => applyTheme(next));
  tr.ready.then(() => document.documentElement.animate(
    { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
    { duration: 650, easing: "cubic-bezier(.2,.8,.2,1)", pseudoElement: "::view-transition-new(root)" }));
};

/* ------------------------------------------------------------------ disques */
async function loadDrives() {
  const drives = await api("drives");
  const side = $("#drives"); side.innerHTML = "";
  const grid = $("#driveGrid"); grid.innerHTML = "";
  for (const d of drives) {
    const p = pct(d.used, d.total), cls = p > 90 ? "full" : p > 80 ? "high" : "";
    const name = d.root.replace(/\\$/, "");
    const label = d.label || (d.system ? "Disque système" : d.type);
    const b = h("button", { class: "drive" + (S.root === d.root ? " active" : ""), title: `${fmt(d.free)} libres sur ${fmt(d.total)}` },
      icon("i-drive"),
      h("div", { class: "dn" }, h("span", {}, `${label} (${name})`), h("small", {}, fmt(d.free))),
      h("div", { class: "cap" }, h("i", { class: cls, "data-w": p + "%" })));
    b.onclick = () => startScan(d.root);
    side.append(b);
    const c = h("button", { class: "drive-card glass" },
      h("div", { class: "top" }, h("div", { class: "disk" }, icon("i-drive")), h("div", {}, h("div", { class: "nm" }, `${label} (${name})`), h("div", { class: "tp" }, [d.type, d.fs].filter(Boolean).join(" · ")))),
      h("div", { class: "cap" }, h("i", { "data-w": p + "%" })),
      h("div", { class: "nums" }, h("span", {}, h("b", {}, fmt(d.free)), " disponibles"), h("span", {}, `sur ${fmt(d.total)}`)));
    c.onclick = () => startScan(d.root);
    grid.append(c);
  }
  growBars(side); growBars(grid);
  if (S.view === "welcome") stagger(grid);
}
$("#pathForm").addEventListener("submit", e => { e.preventDefault(); const v = $("#pathInput").value.trim(); if (v) startScan(v); });
$("#customBtn").onclick = () => { $("#pathModal").hidden = false; $("#modalInput").focus(); };
$("#modalCancel").onclick = () => $("#pathModal").hidden = true;
$("#modalForm").addEventListener("submit", e => { e.preventDefault(); const v = $("#modalInput").value.trim(); if (v) { $("#pathModal").hidden = true; startScan(v); } });
$("#rescanBtn").onclick = () => S.root && startScan(S.root);
$("#exportBtn").onclick = async () => {
  const b = $("#exportBtn");
  let r; try { r = await api(S.view === "checkup" ? "checkup/export" : "export", { reveal: false }); } catch (e) { toast(e.message); return; }
  let copied = false;
  try { await navigator.clipboard.writeText(r.text); copied = true; } catch (e) { }
  b.classList.remove("done"); void b.offsetWidth; b.classList.add("done");
  const where = r.path ? "Documents\\Tomap" : "";
  toast(copied ? `Rapport copié ✓ Colle-le dans Claude${where ? " · aussi enregistré dans " + where : ""}` : `Rapport enregistré dans ${where}`);
};
$("#revealBtn").onclick = () => S.node && reveal(S.node.path);
$("#quitBtn").onclick = async () => {
  try { await api("quit", {}); } catch (e) { }
  document.body.innerHTML = "<div style='margin:auto;text-align:center;grid-column:1/-1;align-self:center;animation:rise .6s cubic-bezier(.2,.8,.2,1)'><img src='icon.png' width='72'><h2>À bientôt 👋</h2><p style='opacity:.6'>Tu peux fermer cette fenêtre.</p></div>";
  window.close();
};

/* ------------------------------------------------------------------ analyse */
let pollT;
async function startScan(root) {
  try { await api("scan", { root }); } catch (e) { toast(e.message); return; }
  S.root = root; S.summary = null; S.top = null; S.node = null; S.scanning = true; S.histShown = false;
  enableNav(false);
  $("#scanTitle").textContent = "Analyse de " + root;
  setRing(0);
  loadDrives(); setView("scanning"); poll();
}
function setRing(p) {
  $("#ringFg").style.strokeDashoffset = 326.7 * (1 - Math.min(1, p / 100));
  $("#scanPct").textContent = Math.floor(p) + " %";
}
async function poll() {
  clearTimeout(pollT);
  let p; try { p = await api("progress"); } catch (e) { pollT = setTimeout(poll, 1000); return; }
  if (p.state === "running") {
    setRing(p.percent ?? 0);
    $("#scanFiles").textContent = num(p.files); $("#scanDirs").textContent = num(p.dirs);
    $("#scanBytes").textContent = fmt(p.bytes); $("#scanTime").textContent = dur(p.elapsed);
    $("#scanPath").textContent = p.current || "";
    pollT = setTimeout(poll, 300);
  } else if (p.state === "done" || p.state === "cancelled") {
    setRing(100); S.scanning = false;
    await new Promise(r => setTimeout(r, 450));
    await loadResults();
    if (p.state === "cancelled") toast("Analyse arrêtée : résultats partiels");
  } else if (p.state === "error") { S.scanning = false; toast("Erreur : " + p.error); setView("welcome"); }
}
$("#cancelBtn").onclick = () => api("scan/cancel", {});

async function loadResults() {
  S.summary = await api("summary");
  S.top = await api("top");
  S.root = S.summary.root;
  enableNav(true);
  renderOverview(false); buildChips();
  loadDrives();
  const target = ["welcome", "scanning", "history"].includes(S.view) ? "overview" : S.view;
  S.view = "";  // force l'animation d'entrée
  setView(target);
}

/* ------------------------------------------------------------------ éléments communs */
function item({ ic, color, name, sub, val, valSub, cap, capColor, onclick, id }) {
  const icn = typeof ic === "string" && ic.startsWith("i-") ? icon(ic) : (ic || "");
  const el = h("div", { class: "item" + (onclick ? "" : " static"), onclick, title: sub || name, "data-id": id },
    h("div", { class: "ic", style: `background:linear-gradient(160deg,${lighten(color, .12)},${color})` }, icn),
    h("div", { style: "min-width:0" }, h("div", { class: "nm" }, name), sub ? h("div", { class: "sub" }, sub) : null),
    h("div", { class: "val" }, val, valSub ? h("small", {}, valSub) : null),
    cap !== undefined ? h("div", { class: "cap" }, h("i", { "data-w": Math.max(.6, cap) + "%", style: `background:${capColor || color}` })) : null);
  return el;
}
function tile(label, value, sub, color, ic, cls = "") {
  const v = typeof value === "object" ? h("div", { class: "tv", "data-count": value.n, "data-kind": value.k }, value.k === "bytes" ? fmt(0) : "0") : h("div", { class: "tv" }, value);
  return h("div", { class: "tile glass " + cls },
    h("div", { class: "tl" }, h("span", { class: "dot", style: `background:linear-gradient(160deg,${lighten(color, .15)},${color})` }, icon(ic)), label),
    v, h("div", { class: "ts" }, sub || ""));
}
function finish(root) { if (!root) return; stagger(root); growBars(root); countAll(root); }

/* ------------------------------------------------------------------ anneau (donut) maison */
function sectorPath(cx, cy, r0, r1, a0, a1, cr) {
  // secteur d'anneau aux coins arrondis (angles en radians, 0 = midi, sens horaire)
  const P = (r, a) => [cx + r * Math.sin(a), cy - r * Math.cos(a)];
  const sweep = a1 - a0;
  cr = Math.max(0, Math.min(cr, (r1 - r0) / 2, sweep * r0 / 2 - .2));
  if (sweep <= 0.0005) return "";
  const o0 = a0 + cr / r1, o1 = a1 - cr / r1, i0 = a0 + cr / r0, i1 = a1 - cr / r0;
  const large = o => (o > Math.PI ? 1 : 0);
  const f = v => v.toFixed(2);
  const [x1, y1] = P(r1, o0), [x2, y2] = P(r1, o1), [x3, y3] = P(r1 - cr, a1), [x4, y4] = P(r0 + cr, a1),
        [x5, y5] = P(r0, i1), [x6, y6] = P(r0, i0), [x7, y7] = P(r0 + cr, a0), [x8, y8] = P(r1 - cr, a0);
  return `M${f(x1)} ${f(y1)}A${r1} ${r1} 0 ${large(o1 - o0)} 1 ${f(x2)} ${f(y2)}A${cr} ${cr} 0 0 1 ${f(x3)} ${f(y3)}L${f(x4)} ${f(y4)}` +
    `A${cr} ${cr} 0 0 1 ${f(x5)} ${f(y5)}A${r0} ${r0} 0 ${large(i1 - i0)} 0 ${f(x6)} ${f(y6)}A${cr} ${cr} 0 0 1 ${f(x7)} ${f(y7)}L${f(x8)} ${f(y8)}A${cr} ${cr} 0 0 1 ${f(x1)} ${f(y1)}Z`;
}
function ringChart(host, segs, o) {
  const S0 = o.size, sw = o.stroke, pad = 9, r1 = S0 / 2 - pad, r0 = r1 - sw, cx = S0 / 2;
  const total = o.total || segs.reduce((a, s) => a + s.size, 0);
  const gapA = segs.length > 1 ? 3.2 / ((r0 + r1) / 2) : 0;   // ~3 px d'espace
  const TAU = Math.PI * 2;
  host.classList.add("donut"); host.innerHTML = "";
  let acc = 0;
  const geo = segs.map(s => { const a0 = acc / total * TAU, a1 = (acc + s.size) / total * TAU; acc += s.size; return { a0: a0 + gapA / 2, a1: Math.max(a0 + gapA / 2 + .001, a1 - gapA / 2), mid: (a0 + a1) / 2 }; });
  let defs = "";
  segs.forEach((s, i) => { defs += `<linearGradient id="${o.id}g${i}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${lighten(s.color, .22)}"/><stop offset="1" stop-color="${shade(s.color, -.14)}"/></linearGradient>`; });
  host.insertAdjacentHTML("beforeend", `<svg viewBox="0 0 ${S0} ${S0}"><defs>${defs}</defs>
    <circle cx="${cx}" cy="${cx}" r="${(r0 + r1) / 2}" fill="none" stroke="var(--fill2)" stroke-width="${sw}"/>
    ${segs.map((s, i) => `<path class="seg-arc" data-i="${i}" fill="url(#${o.id}g${i})" style="--glow:${s.color};transition:transform .4s cubic-bezier(.34,1.45,.64,1),opacity .3s,filter .3s"/>`).join("")}</svg>`);
  const paths = [...host.querySelectorAll(".seg-arc")];
  const cr = Math.min(7, sw / 3);
  const draw = k => paths.forEach((p, i) => {
    const g = geo[i], lim = k * TAU;
    p.setAttribute("d", g.a0 >= lim ? "" : sectorPath(cx, cx, r0, r1, g.a0, Math.min(g.a1, lim), cr));
  });
  if (o.animate && !RM) {
    const t0 = performance.now(), D = 1100;
    const step = t => { const k = Math.min(1, (t - t0) / D), e = 1 - Math.pow(1 - k, 4); draw(e); if (k < 1) requestAnimationFrame(step); };
    draw(0); requestAnimationFrame(step);
  } else draw(1);
  const center = h("div", { class: "center" }, h("div", { class: "cv", style: `font-size:${o.font || 34}px` }, o.center), h("div", { class: "cs" }, o.sub));
  host.append(center);
  const setCenter = (a, b) => {
    center.querySelector(".cv").textContent = a; center.querySelector(".cs").textContent = b;
    center.classList.remove("swap"); void center.offsetWidth; center.classList.add("swap");
  };
  const api_ = {
    highlight(i) {
      host.classList.toggle("hovering", i !== null);
      paths.forEach((p, k) => {
        p.classList.toggle("hl", k === i);
        const m = geo[k].mid, d = k === i ? 6 : 0;
        p.style.transform = `translate(${(Math.sin(m) * d).toFixed(2)}px,${(-Math.cos(m) * d).toFixed(2)}px)`;
      });
      if (i === null) setCenter(o.center, o.sub);
      else { const s = segs[i]; setCenter(fmt(s.size), `${s.name} · ${pctTxt(s.size, total)}`); }
      o.onHighlight && o.onHighlight(i);
    }
  };
  paths.forEach((p, i) => { p.addEventListener("mouseenter", () => api_.highlight(i)); p.addEventListener("mouseleave", () => api_.highlight(null)); });
  return api_;
}
function groupSmall(segs, total, min = .012) {
  const big = segs.filter(s => s.size >= total * min), small = segs.filter(s => s.size < total * min);
  if (small.length > 1) big.push({ name: "Divers", size: small.reduce((a, s) => a + s.size, 0), color: catColor("Autres"), group: small });
  else big.push(...small);
  return big;
}

/* ------------------------------------------------------------------ vue d'ensemble */
function renderOverview(animate = true) {
  const s = S.summary, disk = s.disk;
  const isDrive = /^[A-Za-z]:\\?$/.test(s.root) || s.root === "/";
  const segs = s.categories.map(c => ({ name: c.name, size: c.size, color: catColor(c.name) }));
  let total = s.size;
  if (isDrive && disk) {
    const unc = disk.used - s.size;
    if (unc > disk.total * .003) segs.push({ name: "Non comptabilisé", size: unc, color: catColor("Non comptabilisé") });
    total = disk.total;
  }
  const ringSegs = groupSmall(segs, isDrive && disk ? disk.total : s.size);
  const usedP = isDrive && disk ? pct(disk.used, disk.total) : 100;
  const [bigNum, unit] = fmt(s.size).split(" ");
  const legendEls = [];
  S.gauge = ringChart($("#gauge"), ringSegs, {
    id: "gg", size: 210, stroke: 20, total: isDrive && disk ? disk.total : s.size, animate,
    center: isDrive && disk ? Math.round(usedP) + " %" : bigNum, sub: isDrive && disk ? "utilisé" : unit, font: 34,
    onHighlight: i => legendEls.forEach((el, k) => el.style.opacity = i === null || ringSegs[i].name === el.dataset.name || (ringSegs[i].group || []).some(g => g.name === el.dataset.name) ? 1 : .35),
  });
  $("#heroKicker").textContent = isDrive ? `Disque ${s.root.replace(/\\$/, "")}` : s.root;
  const hf = $("#heroFree");
  if (isDrive && disk) { $("#heroFreeOf").textContent = `disponibles sur ${fmt(disk.total)}`; animate ? countUp(hf, disk.free, fmt, 1100) : hf.textContent = fmt(disk.free); }
  else { $("#heroFreeOf").textContent = "dans ce dossier"; animate ? countUp(hf, s.size, fmt, 1100) : hf.textContent = fmt(s.size); }
  const seg = $("#seg"); seg.innerHTML = "";
  const lg = $("#segLegend"); lg.innerHTML = "";
  segs.forEach(g => {
    if (pct(g.size, total) < .15) return;
    seg.append(h("div", { style: `flex:${animate ? 0 : g.size} 1 0;background:linear-gradient(180deg,${lighten(g.color, .15)},${g.color})`, "data-flex": g.size, title: `${g.name} · ${fmt(g.size)}` }));
  });
  if (isDrive && disk) seg.append(h("div", { style: `flex:${disk.free} 1 0;background:transparent`, "data-flex": disk.free }));
  if (animate) requestAnimationFrame(() => requestAnimationFrame(() => seg.querySelectorAll("div").forEach((d, i) => { d.style.transitionDelay = (i * 40) + "ms"; d.style.flexGrow = d.dataset.flex; })));
  for (const g of segs.slice(0, 9)) {
    const el = h("span", { "data-name": g.name }, h("i", { style: `background:${g.color}` }), g.name, " ", h("b", {}, fmt(g.size)));
    const ri = ringSegs.findIndex(r => r.name === g.name || (r.group || []).some(x => x.name === g.name));
    el.onmouseenter = () => S.gauge.highlight(ri); el.onmouseleave = () => S.gauge.highlight(null);
    legendEls.push(el); lg.append(el);
  }

  const T = $("#tiles"); T.innerHTML = "";
  const by = n => s.categories.find(c => c.name === n);
  const cache = by("Caches & temporaires"), games = by("Jeux"), bin = by("Corbeille");
  T.append(tile("Analysé", { n: s.size, k: "bytes" }, `${nf(s.files)} · ${nf(s.dirs, "dossier")}`, "#0a84ff", "i-overview"));
  T.append(tile("Caches & temporaires", { n: cache?.size || 0, k: "bytes" }, "souvent supprimables", "#ff9f0a", "i-trash", (cache?.size || 0) > 5 * 2 ** 30 ? "warn" : ""));
  T.append(tile("Jeux", { n: games?.size || 0, k: "bytes" }, games ? nf(games.count) : "aucun trouvé ici", "#5e5ce6", "i-spark"));
  T.append(tile("Corbeille", { n: bin?.size || 0, k: "bytes" }, bin ? nf(bin.count) : "vide", "#ac8e68", "i-trash"));
  T.append(tile("Inaccessibles", { n: s.denied, k: "n" }, s.denied ? "relance en admin pour tout voir" : "tout a été lu", "#8e8e93", "i-lock", s.denied ? "warn" : "good"));

  const R = $("#recos"); R.innerHTML = "";
  const ins = s.insights || [];
  if (!ins.length) R.append(h("div", { class: "empty-note" }, "Rien d'évident à alléger ici 👌"));
  for (const x of ins.slice(0, 8)) {
    const m = RECOS[x.key]; if (!m) continue;
    R.append(h("div", { class: "reco glass" },
      h("div", { class: "ri", style: `background:linear-gradient(160deg,${lighten(m.c, .18)},${m.c})` }, icon(m.i)),
      h("div", { class: "rt" }, m.t), h("div", { class: "rs" }, fmt(x.size)),
      h("div", { class: "rd" }, m.d),
      h("div", { class: "ra" },
        h("button", { class: "link-btn", onclick: () => { setView("map"); openNode(x.id, "none"); } }, "Voir sur la carte"),
        h("button", { class: "link-btn", onclick: () => reveal(x.path) }, "Ouvrir le dossier"))));
  }

  const HS = $("#hotspots"); HS.innerHTML = "";
  const maxH = s.hotspots[0]?.size || 1;
  for (const x of s.hotspots.slice(0, 12)) {
    HS.append(item({ ic: "i-folder", color: catColor(x.cat), name: x.name, sub: x.path, val: fmt(x.size), valSub: nf(x.nfiles),
      cap: pct(x.size, maxH), onclick: () => { setView("map"); openNode(x.id, "none"); } }));
  }
  if (!s.hotspots.length) HS.append(h("div", { class: "more" }, "Aucun dossier ne se démarque."));

  $("#catSub").textContent = `${s.categories.length} catégories`;
  const CL = $("#catList"); CL.innerHTML = "";
  for (const c of s.categories.slice(0, 12)) {
    CL.append(item({ ic: "", color: catColor(c.name), name: c.name, sub: nf(c.count), val: fmt(c.size), valSub: pctTxt(c.size, s.size),
      cap: pct(c.size, s.categories[0].size), onclick: () => { S.fileCat = c.name; buildChips(); setView("files"); } }));
  }

  const N = $("#notes"); N.innerHTML = "";
  if (isDrive && disk && disk.used - s.size > 2 ** 30) N.append(h("div", {}, `« Non comptabilisé » (${fmt(disk.used - s.size)}) : fichiers système protégés, points de restauration et espace réservé par Windows.`));
  if (s.top_level.some(c => c.name.toLowerCase() === "windows")) N.append(h("div", {}, "Le dossier Windows peut paraître un peu plus gros qu'en réalité (fichiers partagés). N'y supprime rien à la main."));
  if (s.sparse_files) N.append(h("div", {}, `${nf(s.sparse_files, "disque virtuel")} (Google Play Jeux, émulateurs…) compté à sa taille réelle : ${fmt(s.sparse_saved)} affichés par Windows mais pas réellement occupés.`));
  if (s.cloud_files) N.append(h("div", {}, `${nf(s.cloud_files)} OneDrive « en ligne uniquement » ignorés : ils ne prennent pas de place ici.`));

  if (animate) animateOverview(true); else { [T, HS, CL].forEach(growBars); T.querySelectorAll("[data-count]").forEach(el => el.textContent = el.dataset.kind === "bytes" ? fmt(+el.dataset.count) : num(+el.dataset.count)); }
}
function animateOverview(already) {
  if (!already) { renderOverview(true); return; }
  ["#tiles", "#recos", "#hotspots", "#catList"].forEach(sel => finish($(sel)));
}

/* ------------------------------------------------------------------ carte maison (treemap) */
function squarify(items, x, y, w, hgt) {
  const out = [], tot = items.reduce((a, d) => a + d.value, 0);
  if (!tot || w <= 0 || hgt <= 0) return out;
  let rest = items.map(d => ({ d, a: d.value / tot * w * hgt }));
  const worst = (row, side) => {
    const s = row.reduce((a, r) => a + r.a, 0); let mx = 0, mn = Infinity;
    for (const r of row) { mx = Math.max(mx, r.a); mn = Math.min(mn, r.a); }
    return Math.max(side * side * mx / (s * s), (s * s) / (side * side * mn));
  };
  while (rest.length) {
    const side = Math.min(w, hgt); let row = [], best = Infinity;
    while (rest.length) {
      const cand = [...row, rest[0]], wr = worst(cand, side);
      if (row.length && wr > best) break;
      row = cand; best = wr; rest.shift();
    }
    const s = row.reduce((a, r) => a + r.a, 0);
    if (w >= hgt) { const rw = s / hgt; let yy = y; for (const r of row) { const ih = r.a / rw; out.push({ d: r.d, x, y: yy, w: rw, h: ih }); yy += ih; } x += rw; w -= rw; }
    else { const rh = s / w; let xx = x; for (const r of row) { const iw = r.a / rh; out.push({ d: r.d, x: xx, y, w: iw, h: rh }); xx += iw; } y += rh; hgt -= rh; }
  }
  return out;
}
function tileItems(n) {
  const items = [];
  for (const c of n.children) {
    const dom = c.mix && c.mix.length ? c.mix[0][0] : c.cat;
    items.push({ kind: "dir", id: c.id, name: c.name, value: c.size, cat: dom, mix: c.mix || [], kids: c.children || [], nfiles: c.nfiles });
  }
  for (const f of n.files.slice(0, 30)) items.push({ kind: "file", name: f.name, value: f.size, cat: f.cat, mix: [[f.cat, f.size]] });
  items.sort((a, b) => b.value - a.value);
  const minV = n.size * .0012;
  const kept = items.filter(i => i.value >= minV);
  const shown = kept.reduce((a, i) => a + i.value, 0);
  if (n.size - shown > n.size * .004) kept.push({ kind: "other", name: "Petits éléments", value: n.size - shown, cat: "Autres", mix: [] });
  return kept.filter(i => i.value > 0);
}
function renderTiles(n, mode = "none") {
  const tm = $("#treemap");
  const W = tm.clientWidth, H = tm.clientHeight;
  if (!W || !H) return;
  tm.classList.remove("leaving", "has-hover");
  [...tm.querySelectorAll(".tn,.tm-empty")].forEach(e => e.remove());
  const items = tileItems(n);
  if (!items.length) { tm.append(h("div", { class: "tm-empty" }, "Ce dossier est vide.")); return; }
  const GAP = 6;
  const rects = squarify(items, 0, 0, W, H);
  rects.forEach((r, i) => {
    const d = r.d, x = r.x + GAP / 2, y = r.y + GAP / 2, w = Math.max(0, r.w - GAP), hh = Math.max(0, r.h - GAP);
    const size = w >= 170 && hh >= 110 ? "l" : w >= 88 && hh >= 50 ? "m" : w >= 56 && hh >= 30 ? "s" : "xs";
    const c = catColor(d.cat);
    const lum = (() => { const v = parseInt(c.slice(1), 16); return (.299 * (v >> 16) + .587 * (v >> 8 & 255) + .114 * (v & 255)) / 255; })();
    const el = h("div", {
      class: `tn ${d.kind} ${size}` + (lum > .62 ? " ink" : "") + (mode !== "none" && !RM ? (mode === "out" ? " enter-out" : " enter") : ""),
      style: `left:${x}px;top:${y}px;width:${w}px;height:${hh}px;border-radius:${Math.min(16, w / 4, hh / 4)}px;--i:${Math.min(i, 24)};--c1:${lighten(c, .2)};--c2:${c};--c3:${shade(c, -.25)}`,
      "data-id": d.id,
    });
    el._d = d;
    el.append(h("div", { class: "lab" },
      h("div", { class: "nm" }, icon(d.kind === "dir" ? "i-folder" : d.kind === "file" ? "i-files" : "i-overview"), h("span", {}, d.name)),
      h("div", { class: "sz" }, fmt(d.value)),
      h("div", { class: "pc" }, pctTxt(d.value, n.size) + (d.kind === "dir" ? ` · ${nf(d.nfiles)}` : ""))));
    // aperçu de la structure interne
    if (size === "l" && d.kind === "dir" && d.kids.length > 1 && hh >= 175 && w >= 200) {
      const px = 12, top = 86, bottom = d.mix.length > 1 ? 28 : 12;
      const pw = w - px * 2, ph = hh - top - bottom;
      if (pw > 60 && ph > 40) {
        const peek = h("div", { class: "peek", style: `left:${px}px;top:${top}px;width:${pw}px;height:${ph}px` });
        const kids = d.kids.filter(k => k.size > 0).map(k => ({ value: k.size }));
        for (const k of squarify(kids, 0, 0, pw, ph)) {
          if (k.w < 6 || k.h < 6) continue;
          peek.append(h("b", { style: `left:${k.x + 2}px;top:${k.y + 2}px;width:${k.w - 4}px;height:${k.h - 4}px;border-radius:${Math.min(7, k.w / 4, k.h / 4)}px` }));
        }
        el.append(peek);
      }
    }
    if (size === "l" && d.mix.length > 1) {
      const bar = h("div", { class: "mix" });
      d.mix.slice(0, 5).forEach(([k, v]) => bar.append(h("i", { style: `flex:${v} 1 0;--mc:${lighten(catColor(k), .35)}` })));
      el.append(bar);
    }
    tm.append(el);
  });
}
/* navigation dans la carte avec effet de zoom */
async function openNode(id, how) {
  const tm = $("#treemap"), prev = S.node;
  if (how === undefined) {
    if (prev && prev.children.some(c => c.id === id)) how = "in";
    else if (prev && prev.ancestors.some(a => a.id === id)) how = "out";
    else how = "none";
  }
  if (S.view !== "map" || RM) how = "none";
  let zoom = null;
  if (how === "in") {
    const t = tm.querySelector(`.tn[data-id="${id}"]`);
    if (t) {
      zoom = h("div", { class: "zoomer", style: t.getAttribute("style") + ";transition:none" });
      zoom.style.animation = "none";
      tm.append(zoom); tm.classList.add("leaving");
      zoom.animate([
        { left: t.style.left, top: t.style.top, width: t.style.width, height: t.style.height, borderRadius: t.style.borderRadius },
        { left: "0px", top: "0px", width: tm.clientWidth + "px", height: tm.clientHeight + "px", borderRadius: "20px" }],
        { duration: 520, easing: "cubic-bezier(.2,.8,.2,1)", fill: "forwards" });
    }
  }
  let [n] = await Promise.all([api("node?id=" + id), zoom ? new Promise(r => setTimeout(r, 470)) : null]);
  const lonely = x => x.children.length === 1 && x.children[0].size >= x.size * .97 && x.files.length === 0;
  if (how === "out") { while (lonely(n) && n.ancestors.length > 1) n = await api("node?id=" + n.ancestors[n.ancestors.length - 2].id); }
  else { let guard = 0; while (lonely(n) && guard++ < 6) n = await api("node?id=" + n.children[0].id); }
  S.node = n;
  renderCrumbs(n);
  if (S.view === "map") renderTiles(n, how === "none" ? "in-soft" : how);
  renderInspector(n);
  $("#revealBtn").hidden = S.view !== "map";
  if (zoom) zoom.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 420, easing: "ease-out", fill: "forwards" }).finished.then(() => zoom.remove());
  if (how === "out" && prev) {
    const anc = new Set([prev.id, ...prev.ancestors.map(a => a.id)]);
    const t = [...tm.querySelectorAll(".tn.dir")].find(x => anc.has(+x.dataset.id));
    if (t) {
      const c = prev.mix && prev.mix.length ? catColor(prev.mix[0][0]) : catColor(prev.cat);
      const z = h("div", { class: "zoomer", style: `--c1:${lighten(c, .2)};--c2:${c};--c3:${shade(c, -.25)};left:0;top:0;width:${tm.clientWidth}px;height:${tm.clientHeight}px` });
      tm.append(z);
      z.animate([
        { left: "0px", top: "0px", width: tm.clientWidth + "px", height: tm.clientHeight + "px", borderRadius: "20px", opacity: 1 },
        { left: t.style.left, top: t.style.top, width: t.style.width, height: t.style.height, borderRadius: t.style.borderRadius, opacity: .0 }],
        { duration: 520, easing: "cubic-bezier(.2,.8,.2,1)", fill: "forwards" }).finished.then(() => z.remove());
    }
  }
}
function renderCrumbs(n) {
  const cr = $("#crumbs"); cr.innerHTML = "";
  n.ancestors.forEach((a, i) => {
    if (i) cr.append(icon("i-chev"));
    cr.append(h("button", { onclick: () => openNode(a.id) }, a.name.replace(/[\\/]$/, "") || a.name));
  });
  stagger(cr, 10);
  $("#upBtn").disabled = n.ancestors.length < 2;
  $("#upBtn").onclick = () => n.ancestors.length > 1 && openNode(n.ancestors[n.ancestors.length - 2].id);
  $("#mapMeta").textContent = `${fmt(n.size)} · ${nf(n.nfiles)}`;
}
/* infobulle */
(function mapTip() {
  const tm = $("#treemap"), tip = $("#tip");
  let cur = null;
  tm.addEventListener("mousemove", e => {
    const t = e.target.closest(".tn");
    if (!t || tm.classList.contains("leaving")) { tip.classList.remove("on"); tm.classList.remove("has-hover"); cur = null; return; }
    tm.classList.add("has-hover");
    if (cur !== t) {
      cur = t; const d = t._d, n = S.node;
      tip.innerHTML = "";
      tip.append(h("div", { class: "tt" }, d.name), h("div", { class: "tv" }, fmt(d.value), h("small", {}, pctTxt(d.value, n.size))));
      if (d.mix && d.mix.length) {
        const tot = d.mix.reduce((a, m) => a + m[1], 0);
        tip.append(h("div", { class: "tmix" }, d.mix.map(([k, v]) => h("i", { style: `flex:${v} 1 0;background:${catColor(k)}` }))));
        tip.append(h("div", { class: "tl" }, d.mix.slice(0, 4).map(([k, v]) => h("div", {}, h("em", { style: `background:${catColor(k)}` }), k, h("b", {}, pctTxt(v, tot))))));
      }
      tip.append(h("div", { class: "th" }, d.kind === "dir" ? "Clic pour ouvrir · clic droit pour l'Explorateur" : d.kind === "file" ? "Clic pour l'afficher dans l'Explorateur" : "Fichiers trop petits pour être détaillés"));
    }
    const r = tip.getBoundingClientRect();
    let x = e.clientX + 18, y = e.clientY + 18;
    if (x + r.width > innerWidth - 10) x = e.clientX - r.width - 18;
    if (y + r.height > innerHeight - 10) y = e.clientY - r.height - 18;
    tip.style.left = x + "px"; tip.style.top = y + "px"; tip.classList.add("on");
  });
  tm.addEventListener("mouseleave", () => { tip.classList.remove("on"); tm.classList.remove("has-hover"); cur = null; });
  tm.addEventListener("click", e => {
    const t = e.target.closest(".tn"); if (!t) return;
    const d = t._d; tip.classList.remove("on");
    if (d.kind === "dir") openNode(d.id, "in");
    else if (d.kind === "file") reveal(S.node.path.replace(/[\\/]$/, "") + sepOf(S.node.path) + d.name);
  });
  tm.addEventListener("contextmenu", e => {
    const t = e.target.closest(".tn.dir"); if (!t) return;
    e.preventDefault(); reveal(S.node.path.replace(/[\\/]$/, "") + sepOf(S.node.path) + t._d.name);
  });
  let rt; new ResizeObserver(() => { clearTimeout(rt); rt = setTimeout(() => S.node && S.view === "map" && renderTiles(S.node, "none"), 80); }).observe(tm);
})();
function renderInspector(n) {
  $("#inspTitle").textContent = n.name.replace(/[\\/]$/, "") || n.name;
  $("#inspSub").textContent = `${nf(n.children.length + n.more_dirs.count, "dossier")} · ${nf(n.files.length + n.other_files.count)}`;
  const L = $("#inspList"); L.innerHTML = "";
  const items = [...n.children.map(c => ({ ...c, kind: "dir" })), ...n.files.map(f => ({ ...f, kind: "file" }))].sort((a, b) => b.size - a.size);
  for (const it of items) {
    let el;
    if (it.kind === "dir") {
      const dom = it.mix && it.mix.length ? it.mix[0][0] : it.cat;
      el = item({ ic: "i-folder", color: catColor(dom), name: it.name, sub: `${nf(it.nfiles)}${it.denied ? " · accès refusé" : ""}`, id: it.id,
        val: fmt(it.size), valSub: pctTxt(it.size, n.size), cap: pct(it.size, n.size), onclick: () => openNode(it.id) });
    } else {
      const full = n.path.replace(/[\\/]$/, "") + sepOf(n.path) + it.name;
      el = item({ ic: (extOf(it.name) || "?").slice(0, 4), color: catColor(it.cat), name: it.name, sub: `${it.cat} · ${date(it.mtime)}`,
        val: fmt(it.size), valSub: pctTxt(it.size, n.size), cap: pct(it.size, n.size), onclick: () => reveal(full) });
    }
    if (it.kind === "dir") {
      el.onmouseenter = () => { const t = $(`#treemap .tn[data-id="${it.id}"]`); if (t) { t.classList.add("hot"); $("#treemap").classList.add("has-hover"); } };
      el.onmouseleave = () => { const t = $(`#treemap .tn[data-id="${it.id}"]`); if (t) t.classList.remove("hot"); $("#treemap").classList.remove("has-hover"); };
    }
    L.append(el);
  }
  if (n.more_dirs.count) L.append(h("div", { class: "more" }, `+ ${nf(n.more_dirs.count, "petit dossier")} · ${fmt(n.more_dirs.size)}`));
  if (n.other_files.count) L.append(h("div", { class: "more" }, `+ ${nf(n.other_files.count, "autre fichier")} · ${fmt(n.other_files.size)}`));
  finish(L);
}

/* ------------------------------------------------------------------ gros fichiers */
function buildChips() {
  const C = $("#fileChips"); C.innerHTML = "";
  const all = h("button", { class: "chip" + (S.fileCat ? "" : " active"), onclick: () => { S.fileCat = ""; buildChips(); renderFiles(); } }, "Tout");
  C.append(all);
  const present = new Set(S.top.map(f => f.cat));
  for (const c of S.summary.categories) {
    if (!present.has(c.name)) continue;
    C.append(h("button", { class: "chip" + (S.fileCat === c.name ? " active" : ""), onclick: () => { S.fileCat = c.name; buildChips(); renderFiles(); } },
      h("i", { style: `background:${catColor(c.name)}` }), c.name));
  }
}
$("#fileFilter").addEventListener("input", () => renderFiles());
function renderFiles() {
  if (!S.top) return;
  const q = $("#fileFilter").value.trim().toLowerCase();
  const rows = S.top.filter(f => (!S.fileCat || f.cat === S.fileCat) && (!q || f.path.toLowerCase().includes(q))).sort((a, b) => b.size - a.size);
  const tot = rows.reduce((a, f) => a + f.size, 0);
  $("#fileCount").textContent = `${nf(rows.length)} · ${fmt(tot)}`;
  const B = $("#fileRows"); B.innerHTML = "";
  const frag = document.createDocumentFragment();
  for (const f of rows.slice(0, 600)) {
    frag.append(h("div", { class: "trow", title: "Clic : afficher dans l'Explorateur", onclick: () => reveal(f.path) },
      h("div", { class: "f" }, h("div", { class: "ficon", style: `background:linear-gradient(160deg,${catColor(f.cat)},${catColor(f.cat)}bb)` }, (extOf(f.name) || "?").slice(0, 4).toUpperCase()),
        h("div", { style: "min-width:0" }, h("div", { class: "fn" }, f.name), h("div", { class: "fp" }, f.dir))),
      h("div", { class: "c" }, h("i", { style: `background:${catColor(f.cat)}` }), f.cat),
      h("div", { class: "d" }, date(f.mtime)),
      h("div", { class: "s" }, fmt(f.size))));
  }
  B.append(frag);
  stagger(B, 18);
  if (!rows.length) B.append(h("div", { class: "empty-note", style: "padding:30px" }, "Aucun fichier ne correspond."));
}

/* ------------------------------------------------------------------ catégories */
function renderTypes(animate = true) {
  const s = S.summary;
  const G = $("#catGrid"); G.innerHTML = "";
  for (const c of s.categories) {
    G.append(h("div", { class: "cat-card glass", onclick: () => { S.fileCat = c.name; buildChips(); setView("files"); } },
      h("div", { class: "ch" }, h("div", { class: "cb", style: `background:linear-gradient(160deg,${lighten(catColor(c.name), .2)},${catColor(c.name)})` }), h("div", { class: "cp" }, pctTxt(c.size, s.size))),
      h("div", {}, h("div", { class: "cn" }, c.name), h("div", { class: "cv", "data-count": c.size, "data-kind": "bytes" }, fmt(animate ? 0 : c.size)), h("div", { class: "cc" }, nf(c.count)))));
  }
  const segs = groupSmall(s.categories.map(c => ({ name: c.name, size: c.size, color: catColor(c.name) })), s.size, .008);
  const LG = $("#donutLegend"); LG.innerHTML = "";
  const rows = segs.map((g, i) => {
    const el = h("div", { class: "lg" }, h("i", { style: `background:linear-gradient(160deg,${lighten(g.color, .2)},${g.color})` }), h("span", {}, g.name), h("b", {}, fmt(g.size)), h("small", {}, pctTxt(g.size, s.size)));
    el.onmouseenter = () => ring.highlight(i); el.onmouseleave = () => ring.highlight(null);
    LG.append(el); return el;
  });
  const [bn, un] = fmt(s.size).split(" ");
  const ring = ringChart($("#donut"), segs, { id: "dn", size: 300, stroke: 30, animate, center: bn, sub: un + " analysés", font: 44,
    onHighlight: i => { LG.classList.toggle("hovering", i !== null); rows.forEach((r, k) => r.classList.toggle("hl", k === i)); } });
  const E = $("#extList"); E.innerHTML = "";
  const max = s.extensions[0]?.size || 1;
  for (const e of s.extensions.slice(0, 40)) {
    E.append(item({ ic: (e.name.replace(".", "") || "?").slice(0, 4), color: "#636366", name: e.name, sub: `${nf(e.count)} · ${fmt(e.size / e.count)} en moyenne`,
      val: fmt(e.size), cap: pct(e.size, max), capColor: "var(--accent)", onclick: () => { $("#fileFilter").value = e.name; S.fileCat = ""; buildChips(); setView("files"); } }));
  }
  if (animate) { finish(G); finish(LG); finish(E); } else { growBars(E); }
}

/* ------------------------------------------------------------------ doublons */
let dupeT;
$("#dupeBtn").onclick = async () => {
  try { await api("dupes", { include_all: $("#dupeAll").checked }); } catch (e) { toast(e.message); return; }
  $("#dupeBtn").disabled = true; $("#dupeCancel").hidden = false; $("#dupeProg").hidden = false;
  $("#dupeList").innerHTML = ""; $("#dupeTiles").innerHTML = "";
  pollDupes();
};
$("#dupeCancel").onclick = () => api("dupes/cancel", {});
async function pollDupes() {
  clearTimeout(dupeT);
  const p = await api("dupes/progress");
  if (p.state === "running") {
    $("#dupeBar").style.width = (p.total ? pct(p.done, p.total) : 3) + "%";
    $("#dupeProgText").textContent = `${p.step} · ${num(p.done)} / ${num(p.total)} · ${dur(p.elapsed)}`;
    dupeT = setTimeout(pollDupes, 400); return;
  }
  $("#dupeBtn").disabled = false; $("#dupeCancel").hidden = true; $("#dupeProg").hidden = true;
  if (p.state === "cancelled") toast("Recherche arrêtée");
  if (p.state === "done") renderDupes(await api("dupes/result"), p.elapsed);
}
function renderDupes(r, el) {
  const T = $("#dupeTiles"); T.innerHTML = "";
  T.append(tile("Espace gaspillé", fmt(r.wasted), "si tu ne gardais qu'un exemplaire", "#bf5af2", "i-dupes", r.wasted > 2 ** 30 ? "warn" : ""));
  T.append(tile("Groupes de doublons", num(r.total_groups), r.total_groups > r.groups.length ? `les ${r.groups.length} plus lourds affichés` : `trouvés en ${dur(el || 0)}`, "#0a84ff", "i-files"));
  finish(T);
  const L = $("#dupeList"); L.innerHTML = "";
  if (!r.groups.length) { L.append(h("div", { class: "empty-note" }, "Aucun doublon trouvé 🎉")); return; }
  for (const g of r.groups) {
    const cat = g.files[0].cat;
    L.append(h("details", { class: "dupe glass" },
      h("summary", {},
        h("div", { class: "ficon", style: `width:30px;height:36px;background:linear-gradient(160deg,${catColor(cat)},${catColor(cat)}bb)` }, (extOf(g.name) || "?").slice(0, 4).toUpperCase()),
        h("div", { class: "dn" }, g.name, h("small", {}, `${g.count} copies de ${fmt(g.size)}`)),
        h("span", { class: "badge" + (g.confirmed ? " ok" : ""), title: g.confirmed ? "Contenu comparé en entier" : "Très gros fichier : comparé par échantillons" }, g.confirmed ? "Identiques" : "Très probablement identiques"),
        h("div", { class: "dw" }, fmt(g.wasted))),
      h("div", { class: "dfiles" }, g.files.map(f => h("div", { title: "Clic : afficher dans l'Explorateur", onclick: () => reveal(f.path) }, f.path)))));
  }
  stagger(L, 14);
}

/* ------------------------------------------------------------------ évolution */
async function loadHistory() {
  const scans = await api("history");
  const o = $("#histOld"), n = $("#histNew"); o.innerHTML = ""; n.innerHTML = "";
  for (const s of scans) {
    const lab = `${s.root}  ·  ${datetime(s.time)}  ·  ${fmt(s.size)}`;
    o.append(h("option", { value: s.id }, lab)); n.append(h("option", { value: s.id }, lab));
  }
  if (scans.length) { n.value = scans[0].id; const prev = scans.slice(1).find(s => s.root === scans[0].root); if (prev) o.value = prev.id; }
  const ok = scans.length >= 2;
  $("#histEmpty").hidden = ok;
  $("#histEmpty").textContent = ok ? "" : "Il faut au moins deux analyses du même disque. Refais une analyse dans quelques jours pour voir ce qui a changé.";
  $("#histBtn").disabled = !ok;
  if (ok && !S.histShown) { S.histShown = true; compare(); }
}
$("#histBtn").onclick = () => compare();
async function compare() {
  const r = await api(`history/diff?old=${encodeURIComponent($("#histOld").value)}&new=${encodeURIComponent($("#histNew").value)}`);
  const d = r.new.size - r.old.size;
  const T = $("#histTiles"); T.innerHTML = "";
  T.append(tile("Variation", (d > 0 ? "+" : "") + fmt(d), `${datetime(r.old.time)} → ${datetime(r.new.time)}`, d > 0 ? "#ff9f0a" : "#30d158", d > 0 ? "i-arrow-up" : "i-arrow-down", d > 0 ? "warn" : "good"));
  T.append(tile("Avant", fmt(r.old.size), datetime(r.old.time), "#8e8e93", "i-history"));
  T.append(tile("Après", fmt(r.new.size), datetime(r.new.time), "#0a84ff", "i-overview"));
  const max = Math.max(1, ...r.grew.map(g => g.delta), ...r.shrank.map(g => -g.delta));
  const fill = (box, list, up) => {
    box.innerHTML = "";
    if (!list.length) box.append(h("div", { class: "more" }, "Rien de notable."));
    for (const g of list) {
      const nm = g.path.split(/[\\/]/).filter(Boolean).pop() || g.path;
      const b = g.before_small ? "< 20 Mo" : fmt(g.before), a = g.after_small ? "< 20 Mo" : fmt(g.after);
      const it = item({ ic: up ? "i-arrow-up" : "i-arrow-down", color: up ? "#ff9f0a" : "#30d158", name: nm, sub: g.path,
        val: (up ? "+" : "−") + fmt(Math.abs(g.delta)), valSub: `${b} → ${a}`, cap: pct(Math.abs(g.delta), max), onclick: () => reveal(g.path) });
      it.querySelector(".val").classList.add(up ? "up" : "down");
      box.append(it);
    }
  };
  fill($("#histGrew"), r.grew, true); fill($("#histShrank"), r.shrank, false);
  finish(T); finish($("#histGrew")); finish($("#histShrank"));
  const C = $("#histCats"); C.innerHTML = "";
  const cm = Math.max(1, ...r.categories.map(x => Math.abs(x.after - x.before)));
  for (const x of r.categories) {
    const dd = x.after - x.before; if (Math.abs(dd) < 2 ** 20) continue;
    const it = item({ ic: "", color: catColor(x.name), name: x.name, sub: `${fmt(x.before)} → ${fmt(x.after)}`, val: (dd > 0 ? "+" : "−") + fmt(Math.abs(dd)), cap: pct(Math.abs(dd), cm) });
    it.querySelector(".val").classList.add(dd > 0 ? "up" : "down");
    C.append(it);
  }
  if (!C.children.length) C.append(h("div", { class: "more" }, "Aucune catégorie n'a bougé de plus de 1 Mo."));
  finish(C);
}

/* ------------------------------------------------------------------ mises à jour */
async function checkUpdate(manual) {
  let u; try { u = await api("update/check" + (manual ? "?force=1" : "")); } catch (e) { return; }
  $("#verBtn").textContent = "v" + u.current;
  if (u.available) {
    $("#updVer").textContent = `v${u.current} → v${u.latest}`;
    $("#updNotes").textContent = (u.notes || "").replace(/^[-*]\s*/gm, "• ").trim();
    $("#updCard").hidden = false;
    S.update = u;
  } else if (manual) toast(u.ok === false ? "Impossible de vérifier les mises à jour (Internet ?)" : `Tomap est à jour (v${u.current}) ✓`);
}
$("#verBtn").onclick = () => checkUpdate(true);
$("#updBtn").onclick = async () => {
  const u = S.update; if (!u) return;
  if (!u.can_install) { toast("Version lancée depuis le code : télécharge Tomap.exe sur la page GitHub de Tomap"); return; }
  try { await api("update/install", {}); } catch (e) { toast(e.message); return; }
  const btn = $("#updBtn"); btn.disabled = true; btn.textContent = "Téléchargement…"; $("#updBar").hidden = false;
  const tick = async () => {
    const p = await api("update/progress").catch(() => null);
    if (!p) { btn.textContent = "Redémarrage…"; return; }
    if (p.total) $("#updBarI").style.width = pct(p.done, p.total) + "%";
    if (p.state === "error") { btn.disabled = false; btn.textContent = "Réessayer"; toast("Échec de la mise à jour : " + p.error); return; }
    if (p.state === "ready") { $("#updBarI").style.width = "100%"; btn.textContent = "Redémarrage…"; return; }
    setTimeout(tick, 300);
  };
  tick();
};

/* ------------------------------------------------------------------ Check-up */
const CK = { result: null, status: null, recCount: 0, samples: [], recSeconds: 180, recT: null, progT: null, recording: false };
const SEV = {
  bad: { c: "#ff453a", i: "i-alert", l: "à corriger" },
  warn: { c: "#ff9f0a", i: "i-alert", l: "à vérifier" },
  info: { c: "#0a84ff", i: "i-info", l: "pour info" },
  good: { c: "#30d158", i: "i-check", l: "OK" },
};
const LANES = [
  { k: "cpu", n: "Processeur", c: "#0a84ff", sub: s => s.perf != null ? `perf. ${Math.round(s.perf)} %` : "", who: s => (s.top_cpu || []).map(([n, v]) => `${n} ${Math.round(v)} %`).join(" · ") },
  { k: "ram", n: "Mémoire", c: "#bf5af2", sub: () => "", who: () => "" },
  { k: "disk", n: "Disque", c: "#ff9f0a", sub: s => { const d = Object.values(s.disks || {}).sort((a, b) => b.busy - a.busy)[0]; return d && d.ops ? `${d.lat.toFixed(d.lat < 10 ? 1 : 0).replace(".", ",")} ms` : ""; }, who: s => (s.top_io || []).map(([n, v]) => `${n} ${String(v).replace(".", ",")} Mo/s`).join(" · ") },
  { k: "gpu", n: "Carte graphique", c: "#30d158", sub: () => "", who: () => "" },
];
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

async function ckInit() {
  try { CK.status = await api("checkup/status"); } catch (e) { CK.status = { admin: false, windows: false }; }
  const showAdmin = CK.status.windows && !CK.status.admin;
  $("#ckAdmin").hidden = !showAdmin; $("#ckAdmin2").hidden = !showAdmin;
  $("#ckNote").textContent = CK.status.admin ? "Tomap tourne en administrateur : check-up complet." :
    CK.status.windows ? "Conseil : en administrateur, Tomap voit aussi la santé détaillée des disques et la durée de démarrage." : "Hors Windows, le check-up est très partiel.";
  if (CK.status.has_result) { const r = await api("checkup/result"); if (r.state === "done") ckShow(r, false); }
  const rp = await api("checkup/record/progress").catch(() => null);
  if (rp && rp.state === "running") { ckRecUI(true, rp.seconds); CK.samples = []; ckPollRec(); }
  else if (rp && rp.state === "done") ckRecResult();
}
function ckEnter(changed) {
  if (!changed) return;
  if (CK.result) { finish($("#ckFindings")); finish($("#ckSpecs")); }
  else stagger($("#view-checkup"), 6);
}
async function ckRun() {
  try { await api("checkup", {}); } catch (e) { toast(e.message); return; }
  $("#ckIntro").hidden = true; $("#ckVerdict").hidden = true; $("#ckDetails").hidden = true; $("#ckProg").hidden = false;
  ckPollProg();
}
$("#ckRun").onclick = ckRun;
$("#ckRerun").onclick = ckRun;
const elevate = async () => {
  try { await api("elevate", {}); toast("Windows va te demander l'autorisation…"); } catch (e) { toast("Relance annulée"); }
};
$("#ckAdmin").onclick = elevate; $("#ckAdmin2").onclick = elevate;

async function ckPollProg() {
  clearTimeout(CK.progT);
  let p; try { p = await api("checkup/progress"); } catch (e) { CK.progT = setTimeout(ckPollProg, 800); return; }
  const box = $("#ckSteps");
  if (!box.children.length || box.dataset.n != p.steps.length) {
    box.innerHTML = ""; box.dataset.n = p.steps.length;
    p.steps.forEach(s => box.append(h("div", { class: "ck-step", "data-k": s.key }, h("span", { class: "st" }, icon("i-check")), s.label)));
  }
  const idx = p.state === "done" ? 99 : Math.max(0, p.steps.findIndex(s => s.key === p.step));
  [...box.children].forEach((el, i) => { el.classList.toggle("ok", i < idx); el.classList.toggle("now", i === idx); });
  if (p.state === "running") { CK.progT = setTimeout(ckPollProg, 350); return; }
  if (p.state === "error") { toast("Le check-up a échoué : " + (p.error || "")); $("#ckProg").hidden = true; $("#ckIntro").hidden = false; return; }
  if (p.state === "done") { await new Promise(r => setTimeout(r, 350)); const r = await api("checkup/result"); ckShow(r, true); }
}

function ckShow(r, animate) {
  CK.result = r;
  $("#ckProg").hidden = true; $("#ckIntro").hidden = true; $("#ckVerdict").hidden = false; $("#ckDetails").hidden = false;
  const F = r.findings, cnt = k => F.filter(f => f.sev === k).length;
  const nb = cnt("bad"), nw = cnt("warn");
  $("#ckDot").hidden = !nb;
  // score
  const sc = r.score, col = sc >= 85 ? "#30d158" : sc >= 60 ? "#ff9f0a" : "#ff453a", C = 2 * Math.PI * 72;
  const box = $("#ckScore");
  box.innerHTML = `<svg viewBox="0 0 170 170"><circle class="bg" cx="85" cy="85" r="72"/><circle class="fg" cx="85" cy="85" r="72" stroke="${col}" style="--glow:${col}66;stroke-dasharray:${C};stroke-dashoffset:${C}"/></svg><div class="lbl"><b>0</b><span>sur 100</span></div>`;
  requestAnimationFrame(() => requestAnimationFrame(() => box.querySelector(".fg").style.strokeDashoffset = C * (1 - sc / 100)));
  countUp(box.querySelector("b"), sc, x => Math.round(x), animate ? 1200 : 1);
  const d = r.data;
  $("#ckWhen").textContent = `Check-up du ${new Date(d.time * 1000).toLocaleString("fr-FR", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })}${d.admin ? " · complet (administrateur)" : ""}`;
  const bads = F.filter(f => f.sev === "bad");
  $("#ckHeadline").textContent = nb ? `${nb} problème${nb > 1 ? "s" : ""} sérieux trouvé${nb > 1 ? "s" : ""}` : nw ? "Quelques réglages à revoir" : "Rien de grave côté configuration";
  $("#ckSummary").textContent = nb ? "Le plus probable : " + bads.slice(0, 2).map(f => /^(Windows|L'écran|Le |La |Les |Un |Une |Aucun|Seulement|\d)/.test(f.title) && !/^Windows/.test(f.title) ? f.title.charAt(0).toLowerCase() + f.title.slice(1) : f.title).join(", et ") + "."
    : nw ? "Pas de panne évidente, mais ces points peuvent expliquer des lenteurs. Lance aussi un enregistrement pendant que ça rame."
    : "La config a l'air saine. Si ça rame quand même, l'enregistrement en direct ci-dessous trouvera le coupable.";
  const C2 = $("#ckCounts"); C2.innerHTML = "";
  for (const k of ["bad", "warn", "info", "good"]) { const n = cnt(k); if (n) C2.append(h("span", { class: "ck-count" }, h("i", { style: `background:${SEV[k].c}` }), `${n} ${SEV[k].l}`)); }
  // constats
  const FB = $("#ckFindings"); FB.innerHTML = "";
  F.forEach(f => FB.append(findingCard(f)));
  ckSpecs(d); ckStartup(d); ckNow(d); ckEvents(d);
  if (animate) { finish(FB); finish($("#ckSpecs")); stagger($("#ckEvents")); }
  if (S.view === "checkup") $("#exportBtn").hidden = false;
}
function findingCard(f) {
  const m = SEV[f.sev];
  return h("div", { class: `fd glass ${f.sev}`, style: `--sc:${m.c}` },
    h("div", { class: "fi" }, icon(m.i)),
    h("div", { class: "fa" }, f.area), h("div", { class: "ft" }, f.title),
    h("div", { class: "fdt" }, f.detail),
    f.fix ? h("div", { class: "ffix" }, h("b", {}, "À faire"), h("span", {}, f.fix)) : null);
}
const asList = v => v == null ? [] : Array.isArray(v) ? v : [v];
function spec(ic, label, value, sub, rows) {
  return h("div", { class: "spec glass" }, h("div", { class: "sh" }, h("span", {}, icon(ic)), label),
    value ? h("div", { class: "sv" }, value) : null, sub ? h("div", { class: "ss" }, sub) : null, rows || null);
}
function ckSpecs(d) {
  const B = $("#ckSpecs"); B.innerHTML = "";
  for (const c of asList(d.cpu)) B.append(spec("i-cpu", "Processeur", c.name, [c.cores && `${c.cores} cœurs`, c.threads && `${c.threads} threads`, c.max_mhz && `${(c.max_mhz / 1000).toFixed(2).replace(".", ",")} GHz`].filter(Boolean).join(" · ")));
  const sticks = asList(d.ram), tot = sticks.reduce((a, s) => a + (s.cap || 0), 0) || (d.os?.ram_total_kb || 0) * 1024;
  const ddr = sticks[0] ? ({ 26: "DDR4", 34: "DDR5", 24: "DDR3" }[sticks[0].type] || "") : "";
  B.append(spec("i-ram", "Mémoire", `${fmt(tot)} ${ddr}`, sticks.length ? `${sticks.length} barrette${sticks.length > 1 ? "s" : ""}${d.ram_slots ? ` sur ${d.ram_slots} emplacements` : ""} · ${sticks[0].conf || sticks[0].speed || "?"} MT/s` : "",
    sticks.length ? h("div", {}, sticks.map(s => h("div", { class: "row" }, h("span", { class: "nm" }, `${s.slot || "?"} · ${s.part || s.maker || ""}`), h("span", { class: "tag" }, fmt(s.cap))))) : null));
  const disks = asList(d.disks);
  const kind = x => { const m = (x.media || "").toUpperCase(); return m === "SSD" || (x.bus || "").toUpperCase() === "NVME" ? "SSD" : m === "HDD" || x.spindle > 0 ? "HDD" : ""; };
  B.append(spec("i-drive", "Stockage", disks.length ? `${disks.length} disque${disks.length > 1 ? "s" : ""}` : "—", "",
    h("div", {}, (disks.length ? disks : asList(d.volumes)).map(x => h("div", { class: "row" },
      h("span", { class: "nm", title: x.name || x.letter }, `${x.name || x.letter}${asList(x.letters).length ? " · " + asList(x.letters).join(" ") : ""}`),
      x.system ? h("span", { class: "tag sys" }, "WINDOWS") : null,
      kind(x) ? h("span", { class: "tag " + kind(x).toLowerCase() }, kind(x)) : null,
      h("span", { class: "tag" }, fmt(x.size)))))));
  const gp = asList(d.gpus);
  B.append(spec("i-gpu", "Graphismes", gp.map(g => g.name).join(" + ") || "—", gp.filter(g => g.hres).map(g => `${g.hres}×${g.vres} à ${g.hz} Hz`).join(" · ") + (asList(d.monitors).length ? ` · écran jusqu'à ${Math.max(...asList(d.monitors).map(m => m.max_hz || 0))} Hz` : "")));
  if (d.board && (d.board.model || d.board.maker)) B.append(spec("i-board", "Carte mère", `${d.board.maker || ""} ${d.board.model || ""}`.trim(), `BIOS ${d.board.bios || "?"}${d.board.bios_date ? " du " + new Date(d.board.bios_date).toLocaleDateString("fr-FR") : ""}`));
  const boot = d.live?.boot;
  B.append(spec("i-win", "Windows", (d.os?.caption || "").replace("Microsoft ", ""), [d.os?.build && `build ${d.os.build}`, boot && `allumé depuis ${dur((Date.now() / 1000 - boot))}`.replace(/ \d+ s$/, "")].filter(Boolean).join(" · ")));
}
function ckStartup(d) {
  const L = $("#ckStartup"); L.innerHTML = "";
  const st = asList(d.startup), on = st.filter(x => !x.off);
  const boots = asList(d.boots).filter(b => b.boot_ms);
  $("#ckBootSub").textContent = `${on.length} programme${on.length > 1 ? "s" : ""} actif${on.length > 1 ? "s" : ""}` + (boots.length ? ` · dernier démarrage ${Math.round(boots[0].boot_ms / 1000)} s` : "");
  const slow = asList(d.boot_slow).filter(x => x.degr_ms > 0).sort((a, b) => b.degr_ms - a.degr_ms).slice(0, 4);
  for (const x of slow) L.append(item({ ic: "i-rocket", color: "#ff453a", name: x.name || x.file, sub: "a ralenti un démarrage", val: `+${(x.degr_ms / 1000).toFixed(1).replace(".", ",")} s` }));
  for (const x of [...on, ...st.filter(x => x.off)].slice(0, 16))
    L.append(item({ ic: "i-rocket", color: x.off ? "#8e8e93" : "#1fc8b4", name: x.name, sub: x.cmd, val: x.off ? "Désactivé" : "Actif" }));
  if (!st.length) L.append(h("div", { class: "more" }, "Aucun programme trouvé (ou liste inaccessible)."));
  finish(L);
}
function ckNow(d) {
  const L = $("#ckNow"); L.innerHTML = "";
  const lv = d.live || {}, P = lv.procs || [];
  $("#ckNowSub").textContent = lv.ram ? `RAM ${Math.round(lv.ram.percent)} % · CPU ${Math.round(lv.cpu || 0)} % · ${lv.nprocs} processus` : "";
  const max = P[0]?.ram || 1;
  for (const p of P.slice(0, 10)) L.append(item({ ic: (p.name || "?").replace(/\.exe$/i, "").slice(0, 3), color: "#bf5af2", name: p.name, sub: `${p.n} processus · CPU ${p.cpu.toFixed(1).replace(".", ",")} %`, val: fmt(p.ram), cap: pct(p.ram, max) }));
  if (!P.length) L.append(h("div", { class: "more" }, "Indisponible."));
  finish(L);
}
function ckEvents(d) {
  const E = $("#ckEvents"); E.innerHTML = "";
  const groups = [["ev_crash", "Écrans bleus et arrêts brutaux", true], ["ev_whea", "Erreurs matérielles (WHEA)", true], ["ev_disk", "Erreurs de disque", true], ["ev_gpu", "Plantages du pilote graphique", false], ["ev_app", "Applis plantées ou figées", false]];
  for (const [k, lab, serious] of groups) {
    const ev = asList(d[k]), n = ev.length;
    E.append(h("div", { class: "evg" },
      h("div", { class: "eh" }, h("span", {}, lab), h("b", { class: n ? (serious ? "nzb" : "nz") : "z" }, n)),
      h("div", { class: "el" }, n ? ev.slice(0, 3).map(e => h("div", { title: e.msg }, `${new Date(e.t).toLocaleDateString("fr-FR", { day: "numeric", month: "short" })} · ${e.app || (e.msg || "").split("\n")[0]}`)) : h("div", {}, "Rien à signaler"))));
  }
}

/* --- enregistrement en direct */
$("#ckDur").addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; [...$("#ckDur").children].forEach(x => x.classList.toggle("on", x === b)); CK.recSeconds = +b.dataset.s; });
$("#ckRecBtn").onclick = async () => {
  let r; try { r = await api("checkup/record", { seconds: CK.recSeconds }); } catch (e) { toast(e.message); return; }
  CK.samples = []; ckRecUI(true, r.seconds); ckPollRec();
  toast("Enregistrement lancé : utilise le PC normalement");
};
$("#ckStopBtn").onclick = () => api("checkup/record/stop", {});
function ckRecUI(on, seconds) {
  CK.recording = on; CK.recSeconds = seconds || CK.recSeconds;
  $("#ckRecBtn").hidden = on; $("#ckStopBtn").hidden = !on; $("#ckDur").classList.toggle("off", on);
  $("#ckRecIco").classList.toggle("on", on); $("#ckLive").hidden = false;
  $("#ckDot").hidden = !on && !(CK.result && CK.result.findings.some(f => f.sev === "bad")); $("#ckDot").classList.toggle("rec", on);
  if (on) {
    $("#ckRecRes").hidden = true;
    $("#ckRecHint").textContent = "Ça tourne. Tu peux réduire Tomap et jouer ou travailler normalement : il continue en arrière-plan.";
    buildLanes();
  } else $("#ckRecHint").textContent = "Refais-en un au moment exact où ça rame pour confirmer.";
}
function buildLanes() {
  const L = $("#ckLanes"); L.innerHTML = "";
  for (const ln of LANES) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 1000 46"); svg.setAttribute("preserveAspectRatio", "none");
    L.append(h("div", { class: "lane", "data-k": ln.k },
      h("div", { class: "ln" }, h("i", { style: `background:${ln.c}` }), h("div", {}, ln.n, h("small", {}, ""))),
      svg, h("div", { class: "lv" }, "—"), h("div", { class: "who" }, "")));
  }
}
function drawLanes(samples, total) {
  const last = samples[samples.length - 1];
  for (const ln of LANES) {
    const el = $(`#ckLanes .lane[data-k="${ln.k}"]`); if (!el) continue;
    const pts = samples.filter(s => s[ln.k] != null);
    const svg = el.querySelector("svg");
    if (!pts.length) { el.style.opacity = ln.k === "gpu" ? .45 : 1; el.querySelector(".lv").textContent = "—"; continue; }
    const X = t => (t / total * 1000).toFixed(1), Y = v => (44 - Math.min(100, v) * .42).toFixed(1);
    const line = pts.map(s => `${X(s.t)},${Y(s[ln.k])}`).join(" L");
    svg.innerHTML = `<defs><linearGradient id="lg${ln.k}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${ln.c}" stop-opacity=".55"/><stop offset="1" stop-color="${ln.c}" stop-opacity=".05"/></linearGradient></defs>` +
      `<line x1="0" x2="1000" y1="${Y(90)}" y2="${Y(90)}" stroke="var(--sep)" stroke-dasharray="6 6" stroke-width="1" vector-effect="non-scaling-stroke"/>` +
      `<path d="M${X(pts[0].t)},44 L${line} L${X(pts[pts.length - 1].t)},44Z" fill="url(#lg${ln.k})"/>` +
      `<path d="M${line}" fill="none" stroke="${ln.c}" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>`;
    const v = last[ln.k];
    const lv = el.querySelector(".lv"); lv.textContent = v == null ? "—" : Math.round(v) + " %"; lv.classList.toggle("hot", v >= 90);
    el.querySelector("small").textContent = ln.sub(last);
    el.querySelector(".who").textContent = ln.who(last);
  }
}
async function ckPollRec() {
  clearTimeout(CK.recT);
  let p; try { p = await api("checkup/record/progress?since=" + CK.samples.length); } catch (e) { CK.recT = setTimeout(ckPollRec, 1000); return; }
  CK.samples.push(...(p.samples || [])); CK.recCount = CK.samples.length;
  $("#ckRecBar").style.width = Math.min(100, pct(p.elapsed, p.seconds)) + "%";
  $("#ckRecTime").textContent = `${mmss(Math.min(p.elapsed, p.seconds))} / ${mmss(p.seconds)}`;
  if (CK.samples.length) drawLanes(CK.samples, p.seconds);
  if (p.state === "running") { CK.recT = setTimeout(ckPollRec, 1000); return; }
  if (p.state === "error") toast("Enregistrement impossible : " + (p.error || ""));
  ckRecResult();
}
async function ckRecResult() {
  const r = await api("checkup/record/result").catch(() => null);
  if (!r || !r.summary) return;
  CK.samples = r.samples; CK.recCount = r.samples.length;
  ckRecUI(false);
  ckRecUI.done = true;
  const total = Math.max(r.summary.seconds, 1);
  if (!$("#ckLanes").children.length) buildLanes();
  drawLanes(r.samples, total);
  $("#ckRecBar").style.width = "100%"; $("#ckRecTime").textContent = `Terminé · ${mmss(total)} enregistrées`;
  const sm = r.summary, R = $("#ckRecRes"); R.innerHTML = ""; R.hidden = false;
  const fbox = h("div", { class: "ck-findings" }); sm.findings.forEach(f => fbox.append(findingCard(f)));
  R.append(fbox);
  const col = (title, list, val, sub, color, ic) => {
    const p = h("div", { class: "panel" }, h("div", { class: "panel-head" }, h("h3", {}, title)));
    const L = h("div", { class: "list" });
    const mx = list.length ? Math.max(...list.map(x => x._v)) : 1;
    list.slice(0, 6).forEach(x => L.append(item({ ic, color, name: x.name, sub: sub(x), val: val(x), cap: pct(x._v, mx || 1) })));
    if (!list.length) L.append(h("div", { class: "more" }, "Rien de notable."));
    p.append(L); return p;
  };
  R.append(h("div", { class: "culprits" },
    col("Processeur", sm.top_cpu.map(x => ({ ...x, _v: x.cpu_avg })), x => x.cpu_avg.toFixed(1).replace(".", ",") + " %", x => `pointe à ${Math.round(x.cpu_max)} %`, "#0a84ff", "i-cpu"),
    col("Disque", sm.top_io.map(x => ({ ...x, _v: x.io_mb })), x => fmt(x.io_mb * 1048576), () => "lus + écrits", "#ff9f0a", "i-drive"),
    col("Mémoire", sm.top_ram.map(x => ({ ...x, _v: x.ram_max })), x => fmt(x.ram_max), () => "au plus haut", "#bf5af2", "i-ram")));
  finish(R);
  if (S.view === "checkup") $("#exportBtn").hidden = false;
}

/* ------------------------------------------------------------------ démarrage */
window.addEventListener("resize", () => { movePill(); });
(async function init() {
  let t = "dark"; try { t = localStorage.getItem("tomap-theme") || "dark"; } catch (e) { }
  applyTheme(t);
  enableNav(false);
  await loadDrives();
  api("version").then(v => $("#verBtn").textContent = "v" + v.current).catch(() => { });
  setTimeout(() => checkUpdate(false), 1500);
  setInterval(() => checkUpdate(false), 6 * 3600 * 1000);
  ckInit();
  if (location.hash === "#checkup") { history.replaceState(null, "", location.pathname); S.view = ""; setView("checkup"); if (!CK.result) ckRun(); return; }
  const p = await api("progress");
  if (p.state === "running") { S.root = p.root; S.scanning = true; $("#scanTitle").textContent = "Analyse de " + p.root; setView("scanning"); poll(); }
  else if (p.state === "done" || p.state === "cancelled") await loadResults();
  else { S.view = ""; setView("welcome"); }
})();
