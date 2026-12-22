"use strict";
/* Tomap — outils communs : formats, appels au serveur local, petits éléments d'interface */

/* ------------------------------------------------------------------ couleurs des catégories */
const CATS = {
  "Jeux": "#5e5ce6", "Adobe & création": "#ff453a", "Programmes": "#0a84ff", "Données d'applis": "#5e9bd6",
  "Windows & système": "#8e8e93", "Corbeille": "#ac8e68", "Caches & temporaires": "#ff9f0a",
  "Dev & code": "#40c8e0", "Vidéos": "#ff375f", "Images": "#30d158", "Audio": "#64d2ff",
  "Archives & images disque": "#ffd60a", "Projets créatifs": "#bf5af2", "Documents": "#66d4cf",
  "Autres": "#7c7c84", "Non comptabilisé": "#48484a",
};
const catColor = c => CATS[c] || "#7c7c84";
/* ancienneté : du plus récent (chaud) au plus vieux (froid) */
const AGES = [
  { max: 30, c: "#ff5a3c", n: "moins d'un mois" }, { max: 182, c: "#ff9f0a", n: "1 à 6 mois" }, { max: 365, c: "#d9b44a", n: "6 mois à 1 an" },
  { max: 730, c: "#5f8fb8", n: "1 à 2 ans" }, { max: Infinity, c: "#54627c", n: "plus de 2 ans" },
];
const ageOf = t => AGES.find(a => (Date.now() / 1000 - t) / 86400 < a.max) || AGES[4];

/* ------------------------------------------------------------------ DOM */
const add = (el, ...kids) => { for (const k of kids.flat(4)) if (k !== null && k !== undefined && k !== false) el.append(k.nodeType ? k : String(k)); return el; };
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
function h(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "style") n.style.cssText = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  add(n, kids);
  // un bloc cliquable l'est aussi au clavier
  if (attrs && attrs.onclick && tag !== "button" && tag !== "summary" && tag !== "label") { n.tabIndex = 0; n.setAttribute("role", "button"); }
  return n;
}
document.addEventListener("keydown", e => {
  if ((e.key === "Enter" || e.key === " ") && e.target.getAttribute?.("role") === "button" && e.target.tagName !== "BUTTON") { e.preventDefault(); e.target.click(); }
});
const NS = "http://www.w3.org/2000/svg";
const icon = id => { const s = document.createElementNS(NS, "svg"), u = document.createElementNS(NS, "use"); u.setAttribute("href", "#" + id); s.append(u); return s; };
const clear = el => { el.replaceChildren(); return el; };

/* ------------------------------------------------------------------ formats */
function fmt(b) {
  if (b === null || b === undefined) return "—";
  const u = ["octets", "Ko", "Mo", "Go", "To"]; let i = 0, v = Math.abs(b);
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  const s = i === 0 || v >= 99.95 ? v.toFixed(0) : v >= 9.995 ? v.toFixed(1) : v.toFixed(2);
  return (b < 0 ? "−" : "") + s.replace(".", ",") + " " + u[i];
}
const signed = b => (b > 0 ? "+" : "") + fmt(b);
const num = n => (n ?? 0).toLocaleString("fr-FR");
const nf = (n, w = "fichier", ws) => `${num(n)} ${n > 1 ? ws || w + "s" : w}`;
const pct = (a, b) => b ? 100 * a / b : 0;
const pctTxt = (a, b) => { const p = pct(a, b); return (p > 0 && p < .1 ? "< 0,1" : p.toFixed(p < 10 ? 1 : 0).replace(".", ",")) + " %"; };
const date = t => t ? new Date(t * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" }) : "";
const datetime = t => new Date(t * 1000).toLocaleString("fr-FR", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const dur = s => s < 10 ? `${s.toFixed(1).replace(".", ",")} s` : s < 60 ? `${Math.round(s)} s` : s < 3600 ? `${Math.floor(s / 60)} min ${String(Math.round(s % 60) % 60).padStart(2, "0")}` : s < 86400 ? `${Math.floor(s / 3600)} h` : `${Math.floor(s / 86400)} j`;
/* « il y a 3 jours » */
function ago(t) {
  const s = Date.now() / 1000 - t, d = s / 86400;
  if (s < 90) return "à l'instant";
  if (s < 3600) return `il y a ${Math.round(s / 60)} min`;
  if (d < 1) return `il y a ${Math.round(s / 3600)} h`;
  if (d < 1.8) return "hier";
  if (d < 45) return `il y a ${Math.round(d)} jours`;
  if (d < 365) return `il y a ${Math.round(d / 30.4)} mois`;
  const y = Math.floor(d / 365.25); return y < 1 ? "il y a 1 an" : `il y a ${nf(y, "an")}`;
}
const extOf = n => { const i = n.lastIndexOf("."); return i > 0 ? n.slice(i + 1).toLowerCase() : ""; };
const sepOf = p => p.includes("\\") ? "\\" : "/";
const join = (dir, name) => dir.replace(/[\\/]$/, "") + sepOf(dir) + name;
const bare = n => n.replace(/[\\/]$/, "") || n;
function shade(hex, amt) { // amt < 0 : plus sombre
  const n = parseInt(hex.slice(1), 16), f = v => Math.round(amt < 0 ? v * (1 + amt) : v + (255 - v) * amt);
  return "#" + [n >> 16, n >> 8 & 255, n & 255].map(v => f(v).toString(16).padStart(2, "0")).join("");
}
const grad = c => `linear-gradient(160deg,${shade(c, .14)},${c})`;
const luma = c => { const v = parseInt(c.slice(1), 16); return (.299 * (v >> 16) + .587 * (v >> 8 & 255) + .114 * (v & 255)) / 255; };

/* ------------------------------------------------------------------ serveur local */
async function api(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Tomap": "1" }, body: JSON.stringify(body) };
  const r = await fetch("/api/" + path, opt);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function toast(msg, action) {
  const t = clear($("#toast")); t.append(h("span", {}, msg));
  if (action) t.append(h("button", { class: "link-btn", onclick: () => { t.hidden = true; action.run(); } }, action.label));
  t.hidden = false; clearTimeout(toast.t); toast.t = setTimeout(() => t.hidden = true, action ? 7000 : 3000);
}
const attempt = async (fn, ok) => { try { const r = await fn(); if (ok) toast(ok); return r; } catch (e) { toast(e.message); return null; } };
const reveal = path => attempt(() => api("reveal", { path }), "Ouvert dans l'Explorateur");
const openWin = target => attempt(() => api("open", { target }));

/* ------------------------------------------------------------------ animations */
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
  const t0 = performance.now(), id = countUp.n = (countUp.n || 0) + 1; el._cu = id;
  const step = t => {
    if (el._cu !== id) return;
    const k = Math.min(1, Math.max(0, (t - t0) / ms));
    el.textContent = format(k < 1 ? to * (1 - Math.pow(1 - k, 3)) : to);
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
function countAll(root) { root.querySelectorAll("[data-count]").forEach(el => countUp(el, +el.dataset.count, el.dataset.kind === "bytes" ? fmt : x => num(Math.round(x)))); }
function finish(root) { if (!root) return; stagger(root); growBars(root); countAll(root); }
/* révélation circulaire (thème, mode check-up) */
function circleReveal(apply, x, y, ms) {
  if (!document.startViewTransition || RM || document.hidden) { apply(); return; }
  const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  const tr = document.startViewTransition(apply);
  tr.ready.then(() => document.documentElement.animate({ clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
    { duration: ms, easing: "cubic-bezier(.2,.8,.2,1)", pseudoElement: "::view-transition-new(root)" })).catch(() => { });
}

/* ------------------------------------------------------------------ éléments communs */
function item({ ic, color, name, sub, val, valSub, cap, capColor, onclick, id, tip, path }) {
  const icn = typeof ic === "string" && ic.startsWith("i-") ? icon(ic) : (ic || "");
  return h("div", { class: "item" + (onclick ? "" : " static"), onclick, title: tip || sub || name, "data-id": id, "data-path": path, "data-dir": path && id !== undefined ? id : undefined },
    h("div", { class: "ic", style: `background:${grad(color)}` }, icn),
    h("div", { style: "min-width:0" }, h("div", { class: "nm" }, name), sub ? h("div", { class: "sub" }, sub) : null),
    h("div", { class: "val" }, val, valSub ? h("small", {}, valSub) : null),
    cap !== undefined ? h("div", { class: "cap" }, h("i", { "data-w": Math.max(.6, cap) + "%", style: `background:${capColor || color}` })) : null);
}
function tile(label, value, sub, color, ic, cls = "") {
  const v = typeof value === "object" ? h("div", { class: "tv", "data-count": value.n, "data-kind": value.k }, value.k === "bytes" ? fmt(0) : "0") : h("div", { class: "tv" }, value);
  return h("div", { class: "tile glass " + cls },
    h("div", { class: "tl" }, h("span", { class: "dot", style: `background:${grad(color)}` }, icon(ic)), label), v, h("div", { class: "ts" }, sub || ""));
}
const fileIcon = (name, cat, cls = "") => h("div", { class: "ficon " + cls, style: `background:linear-gradient(160deg,${shade(catColor(cat), -.12)},${shade(catColor(cat), -.34)})` }, (extOf(name) || "?").slice(0, 4).toUpperCase());
/* boutons « l'un ou l'autre » */
function segmented(host, options, value, onchange) {
  clear(host).append(...options.map(([v, label]) => h("button", { class: v === value ? "on" : "", "aria-pressed": String(v === value), onclick: () => { segmented(host, options, v, onchange); onchange(v); } }, label)));
}
/* liste à défilement virtuel : seules les lignes visibles existent, même avec 5 000 fichiers */
function virtualList(box, rowH, render) {
  const pad = h("div", { class: "vpad" }); let rows = [], from = -1, to = -1;
  clear(box).append(pad);
  const draw = force => {
    const a = Math.max(0, Math.floor(box.scrollTop / rowH) - 6), b = Math.min(rows.length, Math.ceil((box.scrollTop + (box.clientHeight || 700)) / rowH) + 6);
    if (!force && a === from && b === to) return;
    from = a; to = b;
    pad.style.height = rows.length * rowH + "px";
    pad.replaceChildren(...rows.slice(a, b).map((r, i) => { const el = render(r); el.style.top = (a + i) * rowH + "px"; el.style.height = rowH + "px"; return el; }));
  };
  box.onscroll = () => draw(false);
  new ResizeObserver(() => draw(true)).observe(box);
  return list => { rows = list; box.scrollTop = 0; draw(true); };
}
