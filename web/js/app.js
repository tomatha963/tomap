"use strict";
/* Tomap — interface principale */

const PLAN_UI = {   // couleur et pictogramme de chaque entrée du plan (les textes viennent d'insights.py)
  recycle: ["#ac8e68", "i-trash"], temp: ["#ff9f0a", "i-trash"], winold: ["#8e8e93", "i-win"], winupdate: ["#0a84ff", "i-win"], adobe_cache: ["#ff453a", "i-spark"],
  video_previews: ["#ff375f", "i-film"], gpu_cache: ["#30d158", "i-gpu"], gpu_setup: ["#30d158", "i-gpu"], browser_cache: ["#40c8e0", "i-globe"], app_cache: ["#5e5ce6", "i-apps"],
  dumps: ["#8e8e93", "i-alert"], dev_cache: ["#40c8e0", "i-code"], downloads: ["#0a84ff", "i-arrow-down"], desktop: ["#5e5ce6", "i-overview"], old_files: ["#bf5af2", "i-clock"],
  adobe_old: ["#ff453a", "i-spark"], node_modules: ["#40c8e0", "i-code"], iphone: ["#66d4cf", "i-phone"], steam_dl: ["#5e5ce6", "i-game"], hiber: ["#8e8e93", "i-moon"], wsl: ["#40c8e0", "i-drive"],
};
const LEVELS = [["safe", "Sans risque", "Se recrée tout seul, ou ne sert plus."], ["sort", "À trier", "Tes affaires : à toi de décider."], ["know", "Bon à savoir", "Des réglages à changer seulement si tu sais pourquoi."]];
const ACTION_LABEL = { storage: "Ouvrir le stockage Windows", cleanmgr: "Ouvrir « Nettoyage de disque »", recycle: "Ouvrir la Corbeille", "view:old": "Voir la liste" };

const TITLES = {
  welcome: ["Bienvenue", "Choisis un disque pour commencer."], scanning: ["Analyse en cours", "Tomap lit tes dossiers sans rien modifier."],
  overview: ["Vue d'ensemble"], clean: ["Nettoyage", "Ce qui peut partir, du plus sûr au plus délicat."],
  map: ["Carte", "Chaque bloc est un dossier, à sa vraie taille. Clique pour entrer."], apps: ["Applis & jeux", "Ce que pèse chaque programme, et depuis quand il n'a pas servi."],
  files: ["Gros fichiers", "Les fichiers les plus lourds de l'analyse."], types: ["Catégories", "Où part ton espace, type par type."],
  dupes: ["Doublons", "Les mêmes fichiers rangés à plusieurs endroits."], history: ["Évolution", "Comment ton disque se remplit au fil du temps."],
  checkup: ["Check-up", "Ce qui ralentit ce PC, expliqué simplement."],
};
const TABS = ["overview", "clean", "map", "apps", "files", "types", "dupes", "history", "checkup"];
const NEED_SCAN = ["overview", "clean", "map", "files", "types", "dupes"];

/* ------------------------------------------------------------------ état & navigation */
const S = { summary: null, top: null, node: null, view: "", root: null, scanning: false, drives: [], prefs: {}, fileCat: "", fileAge: 0, fileSort: "size", mapColor: "cat", trail: [] };

function movePill() {
  const b = $("#nav button.active"), p = $("#navPill");
  if (!b) { p.classList.remove("on"); return; }
  p.style.transform = `translateY(${b.offsetTop}px)`; p.style.height = b.offsetHeight + "px"; p.classList.add("on");
}
function syncTools() {
  const v = S.view, s = S.summary;
  $("#revealBtn").hidden = !(v === "map" && S.node);
  $("#rescanBtn").hidden = !(s && NEED_SCAN.includes(v));
  $("#rescanBtn").classList.toggle("nudge", !!s && Date.now() / 1000 - s.time > 3 * 86400);
  $("#exportBtn").hidden = v === "checkup" ? !(CK.result || CK.recCount) : !(s && NEED_SCAN.includes(v));
}
function setView(v) {
  if (NEED_SCAN.includes(v) && !S.summary) v = S.scanning ? "scanning" : "welcome";
  const changed = S.view !== v, prev = S.view;
  S.view = v;
  setMode(v === "checkup" ? "checkup" : "");
  $$(".view").forEach(x => x.classList.toggle("active", x.id === "view-" + v));
  $$("#nav button").forEach(b => { const on = b.dataset.tab === v; b.classList.toggle("active", on); on ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"); });
  movePill();
  $("#title").textContent = TITLES[v][0];
  $("#subtitle").textContent = v === "overview" && S.summary ? `${S.summary.root} · ${nf(S.summary.files)} · ${S.summary.restored ? "analyse faite " + ago(S.summary.time) : "analysé en " + dur(S.summary.duration)}` : TITLES[v][1] || "";
  syncTools();
  if (changed) $("#scroller").scrollTop = 0;
  if (v === "overview") renderOverview(changed);
  if (v === "clean") renderClean(changed);
  if (v === "map") { if (!S.node) openNode(0, "none"); else requestAnimationFrame(() => renderTiles(S.node, changed ? "in-soft" : "none")); }
  if (v === "files") renderFiles();
  if (v === "types") renderTypes(changed);
  if (v === "apps") loadApps();
  if (v === "dupes") enterDupes();
  if (v === "history" && (changed || !prev)) loadHistory();
  if (v === "welcome") stagger($("#driveGrid"));
  if (v === "checkup") ckEnter(changed);
}
$("#nav").addEventListener("click", e => { const b = e.target.closest("button"); if (b && !b.disabled) { S.clickAt = [e.clientX || 120, e.clientY || 300]; setView(b.dataset.tab); } });
$("#brandBtn").onclick = () => { if (!S.scanning) { loadDrives(); setView("welcome"); } };

/* le mode Check-up change l'ambiance de toute l'app */
function setMode(m) {
  const root = document.documentElement;
  if ((root.dataset.mode || "") === m) return;
  const apply = () => { if (m) root.dataset.mode = m; else delete root.dataset.mode; };
  const at = S.clickAt; S.clickAt = null;
  at ? circleReveal(apply, at[0], at[1], 750) : apply();
}
function enableNav(on) { $$("#nav button").forEach(b => { if (NEED_SCAN.includes(b.dataset.tab)) b.disabled = !on; }); }

function applyTheme(t, save) {
  document.documentElement.dataset.theme = t;
  clear($("#themeBtn")).append(icon(t === "dark" ? "i-sun" : "i-moon"));
  if (save) { S.prefs.theme = t; api("prefs", { theme: t }).catch(() => { }); }
}
$("#themeBtn").onclick = e => { const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; circleReveal(() => applyTheme(next, true), e.clientX || 200, e.clientY || innerHeight - 40, 650); };

/* rien ne bouge quand on ne regarde pas : Tomap ne doit pas consommer pour rien */
const rest = () => document.documentElement.classList.toggle("resting", document.hidden || !document.hasFocus());
addEventListener("blur", rest); addEventListener("focus", rest); document.addEventListener("visibilitychange", rest);

/* ------------------------------------------------------------------ disques */
const driveName = d => `${d.label || (d.system ? "Système" : d.type)} (${bare(d.root)})`;
async function loadDrives() {
  const list = S.drives = await api("drives").catch(() => S.drives);
  const side = clear($("#drives")), grid = clear($("#driveGrid"));
  for (const d of list) {
    const p = pct(d.used, d.total), cls = p > 90 ? "full" : p > 80 ? "high" : "";
    side.append(h("button", { class: "drive" + (S.root === d.root && (S.summary || S.scanning) ? " active" : ""), title: `${fmt(d.free)} libres sur ${fmt(d.total)}${d.last_scan ? "\nDernière analyse " + ago(d.last_scan) : "\nPas encore analysé"}`, onclick: () => pickDrive(d) },
      icon("i-drive"), h("div", { class: "dn" }, h("span", {}, driveName(d)), h("small", {}, fmt(d.free))), h("div", { class: "cap" }, h("i", { class: cls, "data-w": p + "%" }))));
    grid.append(h("div", { class: "drive-card glass" },
      h("div", { class: "top" }, h("div", { class: "disk" }, icon("i-drive")), h("div", { style: "min-width:0" }, h("div", { class: "nm" }, driveName(d)), h("div", { class: "tp" }, [d.type, d.fs].filter(Boolean).join(" · ")))),
      h("div", { class: "cap" }, h("i", { class: cls, "data-w": p + "%" })),
      h("div", { class: "nums" }, h("span", {}, h("b", {}, fmt(d.free)), " libres"), h("span", {}, `sur ${fmt(d.total)}`)),
      h("div", { class: "dc-act" }, h("button", { class: "btn primary", onclick: () => startScan(d.root) }, d.last_scan ? "Réanalyser" : "Analyser"),
        d.last_scan ? h("button", { class: "btn", onclick: () => openScan(d.root), title: datetime(d.last_scan) }, "Rouvrir", h("small", {}, ago(d.last_scan))) : null)));
  }
  growBars(side); growBars(grid);
}
function pickDrive(d) {
  if (S.scanning) { toast("Une analyse est en cours", { label: "L'arrêter", run: () => api("scan/cancel", {}) }); return; }
  if (S.summary && S.root === d.root) { setView("overview"); return; }
  d.last_scan ? openScan(d.root) : startScan(d.root);
}
async function openScan(root, quiet) {
  try { await api("scan/open", { root }); } catch (e) { if (!quiet) toast(e.message); return false; }
  forget(); await loadResults(); return true;
}
function forget() { S.summary = S.top = S.node = null; S.apps = null; S.trail = []; S.dupesFor = null; S.fileCat = ""; S.fileAge = 0; $("#fileFilter").value = ""; }
$("#pathForm").addEventListener("submit", e => { e.preventDefault(); const v = $("#pathInput").value.trim(); if (v) startScan(v); });
const modal = on => { $("#pathModal").hidden = !on; if (on) $("#modalInput").focus(); };
$("#customBtn").onclick = () => modal(true); $("#modalCancel").onclick = () => modal(false);
$("#pathModal").addEventListener("mousedown", e => { if (e.target.id === "pathModal") modal(false); });
$("#modalForm").addEventListener("submit", e => { e.preventDefault(); const v = $("#modalInput").value.trim(); if (v) { modal(false); startScan(v); } });
$("#rescanBtn").onclick = () => S.root && startScan(S.root);
$("#revealBtn").onclick = () => S.node && reveal(S.node.path);
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (e) { }
  const a = h("textarea", { style: "position:fixed;opacity:0" }); a.value = text; document.body.append(a); a.select();
  const ok = document.execCommand("copy"); a.remove(); return ok;
}
$("#exportBtn").onclick = async () => {
  const b = $("#exportBtn"), r = await attempt(() => api(S.view === "checkup" ? "checkup/export" : "export", {})); if (!r) return;
  const copied = await copyText(r.text);
  b.classList.remove("done"); void b.offsetWidth; b.classList.add("done");
  toast(copied ? "Rapport copié ✓ Il ne reste qu'à le coller dans Claude" : "Rapport enregistré dans Documents\\Tomap", { label: copied ? "Ouvrir Claude" : "Voir le fichier", run: () => copied ? openWin("claude") : reveal(r.path) });
};
$("#quitBtn").onclick = async () => { try { await api("quit", {}); } catch (e) { } document.body.className = "bye"; clear(document.body).append(h("div", {}, h("img", { src: "icon.png", width: 72, alt: "" }), h("h2", {}, "À bientôt 👋"), h("p", {}, "Tu peux fermer cette fenêtre."))); window.close(); };

/* ------------------------------------------------------------------ analyse en cours */
let pollT;
async function startScan(root) {
  const r = await attempt(() => api("scan", { root })); if (!r) return;
  forget(); S.root = r.root; S.scanning = true; enableNav(false);
  $("#scanTitle").textContent = "Analyse de " + r.root; clear($("#liveList")); clear($("#liveSeg")); $("#liveEmpty").hidden = false; setRing(null);
  loadDrives(); setView("scanning"); poll();
}
function setRing(p) {
  $("#ringWrap").classList.toggle("unknown", p === null);
  $("#ringFg").style.strokeDashoffset = p === null ? 245 : 326.7 * (1 - Math.min(1, p / 100));
  $("#scanPct").textContent = p === null ? "…" : Math.floor(p) + " %";
}
async function poll() {
  clearTimeout(pollT);
  let p; try { p = await api("progress"); } catch (e) { pollT = setTimeout(poll, 1000); return; }
  if (p.state === "running") {
    setRing(p.percent); $("#scanFiles").textContent = num(p.files); $("#scanDirs").textContent = num(p.dirs); $("#scanBytes").textContent = fmt(p.bytes); $("#scanTime").textContent = dur(Math.floor(p.elapsed));
    clear($("#scanPath")).append(p.finishing ? "On range tout ça…" : h("bdi", {}, p.current || "")); renderLive(p);
    pollT = setTimeout(poll, 250);
  } else if (p.state === "done" || p.state === "cancelled") {
    setRing(100); S.scanning = false; await new Promise(r => setTimeout(r, 350)); await loadResults();
    if (p.state === "cancelled") toast("Analyse arrêtée : résultats partiels");
  } else if (p.state === "error") { S.scanning = false; toast("L'analyse a échoué : " + p.error); setView("welcome"); }
}
/* ce que Tomap a déjà trouvé : les plus gros dossiers se classent sous tes yeux */
function renderLive(p) {
  const L = $("#liveList"), rowH = 46, max = p.live[0]?.size || 1; $("#liveEmpty").hidden = !!p.live.length;
  const seen = new Set();
  p.live.slice(0, 9).forEach((d, i) => {
    seen.add(String(d.id));
    let el = L.querySelector(`[data-id="${d.id}"]`);
    if (!el) { el = h("div", { class: "live-row", "data-id": d.id }, h("span", { class: "nm" }, d.name), h("b", {}), h("div", { class: "cap" }, h("i", { style: `background:${grad(catColor(d.cat))}` }))); el.style.transform = `translateY(${i * rowH + 20}px)`; L.append(el); void el.offsetWidth; }
    el.style.transform = `translateY(${i * rowH}px)`; el.style.opacity = 1; el.querySelector("b").textContent = fmt(d.size); el.querySelector("i").style.width = Math.max(1, pct(d.size, max)) + "%";
  });
  L.querySelectorAll(".live-row").forEach(el => { if (!seen.has(el.dataset.id)) el.remove(); });
  const G = $("#liveSeg");
  p.cats.slice(0, 10).forEach(([k, v]) => { let e = G.querySelector(`[data-k="${CSS.escape(k)}"]`); if (!e) { e = h("i", { "data-k": k, title: k, style: `background:${catColor(k)};flex:0 1 0` }); G.append(e); } e.style.flexGrow = v; });
}
$("#cancelBtn").onclick = () => api("scan/cancel", {});

async function loadResults() {
  S.scanning = false;
  S.summary = await api("summary"); S.root = S.summary.root;
  api("top").then(t => { S.top = t; if (S.view === "files") { buildChips(); renderFiles(); } });
  enableNav(true); loadDrives();
  const plan = S.summary.plan; $("#cleanBadge").textContent = plan.safe > 2 ** 30 ? fmt(plan.safe).replace(/,\d+/, "") : ""; $("#cleanBadge").hidden = plan.safe <= 2 ** 30;
  const target = ["", "welcome", "scanning", "history", "checkup"].includes(S.view) ? "overview" : S.view;
  S.view = ""; setView(target);
}

/* ------------------------------------------------------------------ vue d'ensemble */
function segments() {
  const s = S.summary, disk = s.disk, whole = s.is_drive && disk;
  const segs = s.categories.map(c => ({ name: c.name, size: c.size, color: catColor(c.name) }));
  if (whole && disk.used - s.size > disk.total * .003) segs.push({ name: "Non comptabilisé", size: disk.used - s.size, color: catColor("Non comptabilisé") });
  return { segs, whole, total: whole ? disk.total : s.size };
}
function renderOverview(animate) {
  const s = S.summary, disk = s.disk, { segs, whole, total } = segments(), ringSegs = groupSmall(segs, total), legend = [];
  const [bn, unit] = fmt(s.size).split(" ");
  const ring = ringChart($("#gauge"), ringSegs, { id: "gg", size: 210, stroke: 20, total, animate, center: whole ? Math.round(pct(disk.used, disk.total)) + " %" : bn, sub: whole ? "utilisé" : unit, font: 34,
    onHighlight: i => legend.forEach(([el, ri]) => el.style.opacity = i === null || i === ri ? 1 : .35) });
  $("#heroKicker").textContent = whole ? `Disque ${bare(s.root)}` : s.root;
  const free = whole ? disk.free : s.size, hf = $("#heroFree");
  $("#heroFreeOf").textContent = whole ? `libres sur ${fmt(disk.total)}` : "dans ce dossier";
  animate ? countUp(hf, free, fmt, 1100) : hf.textContent = fmt(free);
  const seg = clear($("#seg")), lg = clear($("#segLegend"));
  segs.filter(g => pct(g.size, total) >= .15).forEach(g => seg.append(h("div", { style: `flex:${animate ? 0 : g.size} 1 0;background:linear-gradient(180deg,${shade(g.color, .15)},${g.color})`, "data-flex": g.size, title: `${g.name} · ${fmt(g.size)}` })));
  if (whole) seg.append(h("div", { style: `flex:${disk.free} 1 0;background:transparent`, "data-flex": disk.free }));
  if (animate) requestAnimationFrame(() => requestAnimationFrame(() => seg.querySelectorAll("div").forEach((d, i) => { d.style.transitionDelay = i * 40 + "ms"; d.style.flexGrow = d.dataset.flex; })));
  for (const g of segs.slice(0, 9)) {
    const ri = ringSegs.findIndex(r => r.name === g.name || (r.group || []).some(x => x.name === g.name));
    const el = h("span", {}, h("i", { style: `background:${g.color}` }), g.name, " ", h("b", {}, fmt(g.size)));
    el.onmouseenter = () => ring.highlight(ri); el.onmouseleave = () => ring.highlight(null);
    legend.push([el, ri]); lg.append(el);
  }

  // nettoyage en bref
  const plan = s.plan, PC = clear($("#planCard"));
  add(PC, h("div", { class: "panel-head" }, h("h3", {}, "Nettoyage")),
    plan.safe > 2 ** 20 ? h("div", { class: "pc-big" }, h("span", { "data-count": plan.safe, "data-kind": "bytes" }, fmt(plan.safe)), h("small", {}, "à récupérer sans risque")) : h("div", { class: "pc-big" }, plan.items.length ? "À trier" : "Rien à retirer 👌"),
    h("div", { class: "pc-list" }, plan.items.slice(0, 4).map(x => { const [c, i] = PLAN_UI[x.key]; return h("button", { onclick: () => setView("clean") }, h("span", { class: "ic", style: `background:${grad(c)}` }, icon(i)), h("span", { class: "nm" }, x.title), h("b", {}, fmt(x.size))); })),
    plan.items.length ? h("button", { class: "btn primary", onclick: () => setView("clean") }, "Voir le plan de nettoyage") : null);

  // depuis la dernière fois
  const SC = clear($("#sinceCard")), d = s.since;
  SC.append(h("div", { class: "panel-head" }, h("h3", {}, d ? `Depuis le ${new Date(d.time * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "long" })}` : "Évolution")));
  if (d) {
    const movers = [...d.grew.map(x => [x, 1]), ...d.shrank.map(x => [x, -1])].sort((a, b) => Math.abs(b[0].delta) - Math.abs(a[0].delta)).slice(0, 4);
    SC.append(h("div", { class: "pc-big " + (d.delta > 2 ** 20 ? "up" : d.delta < -(2 ** 20) ? "down" : "") }, h("span", {}, Math.abs(d.delta) < 2 ** 20 ? "Rien n'a bougé" : signed(d.delta)), h("small", {}, d.delta > 2 ** 20 ? "le disque s'est rempli" : d.delta < -(2 ** 20) ? "de place gagnée, bien joué" : "")),
      h("div", { class: "pc-list" }, movers.map(([x, k]) => h("button", { title: x.path, onclick: () => goPath(x.path) }, h("span", { class: "ic", style: `background:${grad(k > 0 ? "#ff9f0a" : "#30d158")}` }, icon(k > 0 ? "i-arrow-up" : "i-arrow-down")), h("span", { class: "nm" }, x.path.split(/[\\/]/).filter(Boolean).slice(-2).join(" › ")), h("b", { class: k > 0 ? "up" : "down" }, signed(x.delta)))),
        movers.length ? null : h("div", { class: "more" }, "Aucun dossier n'a changé de plus de 10 Mo.")),
      h("button", { class: "btn", onclick: () => setView("history") }, "Voir l'évolution"));
  } else SC.append(h("div", { class: "pc-empty" }, icon("i-history"), h("p", {}, "C'est ta première analyse ici. Refais-en une dans quelques jours : Tomap te montrera ce qui a grossi et à quel rythme.")));

  const HS = clear($("#hotspots")), maxH = s.hotspots[0]?.size || 1;
  s.hotspots.slice(0, 12).forEach(x => HS.append(item({ ic: "i-folder", color: catColor(x.cat), name: x.name, sub: x.path, val: fmt(x.size), valSub: nf(x.nfiles), cap: pct(x.size, maxH), id: x.id, path: x.path, onclick: () => goNode(x.id) })));
  if (!s.hotspots.length) HS.append(h("div", { class: "more" }, "Aucun dossier ne se démarque."));
  $("#catSub").textContent = nf(s.categories.length, "catégorie");
  const CL = clear($("#catList"));
  s.categories.slice(0, 12).forEach(c => CL.append(item({ ic: "", color: catColor(c.name), name: c.name, sub: nf(c.count), val: fmt(c.size), valSub: pctTxt(c.size, s.size), cap: pct(c.size, s.categories[0].size), onclick: () => goFiles({ cat: c.name }) })));

  const N = clear($("#notes")), note = (...k) => N.append(h("div", {}, k));
  if (s.partial) note("Analyse arrêtée avant la fin : ces chiffres sont partiels.");
  if (s.denied) note(`${nf(s.denied, "dossier")} protégé${s.denied > 1 ? "s" : ""} par Windows n'${s.denied > 1 ? "ont" : "a"} pas pu être lu${s.denied > 1 ? "s" : ""}. `, S.windows && !S.admin ? h("button", { class: "link-btn", onclick: () => elevate(s.root) }, "Relancer en administrateur") : null);
  if (whole && disk.used - s.size > 2 ** 30) note(`« Non comptabilisé » (${fmt(disk.used - s.size)}) : points de restauration, dossiers protégés, espace réservé par Windows, et ${fmt(s.slack)} perdus en arrondis parce qu'un fichier occupe toujours des blocs entiers.`);
  if (s.hard_files) note(`${num(s.hard_files)} fichiers de Windows portent plusieurs noms. Tomap les compte une seule fois (l'Explorateur afficherait ${fmt(s.hard_saved)} de trop).`);
  if (s.sparse_files && s.sparse_saved > 2 ** 28) note(`Disques virtuels (Google Play Jeux, émulateurs…) et fichiers compressés comptés à leur vraie taille : Windows affiche ${fmt(s.sparse_saved)} de plus, pas réellement occupés.`);
  if (s.cloud_files) note(`${nf(s.cloud_files)} OneDrive « en ligne uniquement » ignoré${s.cloud_files > 1 ? "s" : ""} (${fmt(s.cloud_bytes)}) : ils ne prennent pas de place ici.`);
  if (animate) ["#planCard .pc-list", "#sinceCard .pc-list", "#hotspots", "#catList"].forEach(q => finish($(q))), countAll(PC); else [HS, CL].forEach(growBars);
}
const goNode = id => { S.node = null; setViewMap(id); };
function setViewMap(id) { openNode(id, "none").then(() => setView("map")); }
async function goPath(p) { const r = await attempt(() => api("find?path=" + encodeURIComponent(p))); if (r && r.id !== null) goNode(r.id); else reveal(p); }
function goFiles({ cat = "", age = 0, q = "" }) { S.fileCat = cat; S.fileAge = age; $("#fileFilter").value = q; if (S.top) buildChips(); setView("files"); }

/* ------------------------------------------------------------------ nettoyage */
const planDone = () => { const d = S.prefs.plan_done; return d && d.root === S.summary.root && d.time === S.summary.time ? d.keys : []; };
function renderClean(animate) {
  const s = S.summary, plan = s.plan, done = new Set(planDone()), safe = plan.items.filter(x => x.level === "safe");
  const left = plan.safe - safe.filter(x => done.has(x.key)).reduce((a, x) => a + x.size, 0), H = clear($("#cleanHero"));
  H.append(h("div", { class: "ch-main" }, h("div", { class: "hero-kicker" }, done.size ? "Reste à récupérer sans risque" : "À récupérer sans risque"),
    h("div", { class: "hero-big" }, h("span", animate ? { "data-count": left, "data-kind": "bytes" } : {}, fmt(left))),
    h("p", {}, "Tomap ne supprime rien : il t'emmène au bon endroit, tu fais le ménage. Coche ce qui est fait, puis réanalyse pour voir la place gagnée.")));
  if (s.is_drive && s.disk) {
    const dk = s.disk, a = pct(dk.used - plan.safe, dk.total), b = pct(plan.safe, dk.total);
    H.append(h("div", { class: "ch-bar" }, h("div", { class: "cb-row" }, h("span", {}, h("small", {}, "Libre aujourd'hui"), h("b", {}, fmt(dk.free))), icon("i-chev"), h("span", {}, h("small", {}, "Après nettoyage"), h("b", { class: "down" }, fmt(dk.free + plan.safe)))),
      h("div", { class: "cb" }, h("i", { class: "u", "data-w": a + "%" }), h("i", { class: "s", "data-w": Math.max(.5, b) + "%" })), h("div", { class: "cb-leg" }, h("span", {}, h("i", { class: "u" }), "occupé"), h("span", {}, h("i", { class: "s" }), "récupérable"), h("span", {}, h("i", {}), "libre"))));
  }
  const B = clear($("#cleanList"));
  for (const [lvl, title, sub] of LEVELS) {
    const items = plan.items.filter(x => x.level === lvl); if (!items.length) continue;
    const box = h("div", { class: "reco-grid" }, items.map(x => planCard(x, done)));
    B.append(h("div", { class: "section-head" }, h("i", { class: "lvl " + lvl }), h("h3", {}, title), h("span", {}, sub)), box);
    if (animate) stagger(box);
  }
  if (!plan.items.length) B.append(h("div", { class: "empty-note" }, "Rien d'évident à alléger ici 👌"));
  growBars(H); if (animate) countAll(H);
}
function planCard(x, done) {
  const [c, ic] = PLAN_UI[x.key], ok = done.has(x.key);
  const extra = x.installers ? h("div", { class: "rx" }, `Dont ${fmt(x.installers.size)} d'installeurs et d'archives de plus d'un mois.`) : null;
  const where = x.where.length > 1 ? h("details", { class: "rw" }, h("summary", {}, nf(x.count, "dossier")), x.where.map(w => h("div", { class: "rwp", "data-path": w.path, title: w.path, onclick: () => reveal(w.path) }, h("span", {}, h("bdi", {}, w.path)), h("b", {}, fmt(w.size))))) : null;
  const act = [];
  if (x.action) act.push(h("button", { class: "link-btn strong", onclick: () => x.action === "view:old" ? goFiles({ age: 365, cat: "@mine" }) : openWin(x.action) }, ACTION_LABEL[x.action] || "Ouvrir"));
  if (x.path && x.key !== "recycle") act.push(h("button", { class: "link-btn", onclick: () => reveal(x.path) }, "Ouvrir le dossier"));
  if (x.id !== null) act.push(h("button", { class: "link-btn", onclick: () => goNode(x.id) }, "Voir sur la carte"));
  return h("div", { class: "reco glass" + (ok ? " done" : "") },
    h("div", { class: "ri", style: `background:${grad(c)}` }, icon(ic)), h("div", { class: "rt" }, x.title), h("div", { class: "rs" }, fmt(x.size)),
    x.level === "know" ? h("span", {}) : h("button", { class: "tick" + (ok ? " on" : ""), "aria-pressed": String(ok), "aria-label": "C'est fait", title: ok ? "Décocher" : "Marquer comme fait", onclick: () => togglePlan(x.key) }, icon("i-check")),
    h("div", { class: "rd" }, x.text, extra, where), act.length ? h("div", { class: "ra" }, act) : null);
}
function togglePlan(key) {
  const k = new Set(planDone()); k.has(key) ? k.delete(key) : k.add(key);
  S.prefs.plan_done = { root: S.summary.root, time: S.summary.time, keys: [...k] }; api("prefs", { plan_done: S.prefs.plan_done }).catch(() => { });
  renderClean(false);
}

/* ------------------------------------------------------------------ carte */
function tileItems(n) {
  const items = n.children.map(c => ({ kind: "dir", id: c.id, name: c.name, value: c.size, cat: c.cat, mix: c.mix || [], kids: c.children || [], via: c.via || [], nfiles: c.nfiles, last: c.last }));
  n.files.slice(0, 40).forEach(f => items.push({ kind: "file", name: f.name, value: f.size, cat: f.cat, mix: [], last: f.last }));
  items.sort((a, b) => b.value - a.value);
  const kept = items.filter(i => i.value >= n.size * .0012 && i.value > 0), shown = kept.reduce((a, i) => a + i.value, 0);
  if (n.size - shown > n.size * .004) kept.push({ kind: "other", name: "Petits éléments", value: n.size - shown, cat: "Autres", mix: [] });
  return kept;
}
const tileColor = d => S.mapColor === "age" && d.last ? ageOf(d.last).c : catColor(d.cat);
const paint = c => `--c1:${shade(c, .16)};--c2:${c};--c3:${shade(c, -.22)}`;
function renderTiles(n, mode = "none") {
  const tm = $("#treemap"), W = tm.clientWidth, H = tm.clientHeight; if (!W || !H) return;
  tm.classList.remove("leaving", "has-hover"); tm.querySelectorAll(".tn,.tm-empty").forEach(e => e.remove());
  const items = tileItems(n), GAP = 5;
  if (!items.length) { tm.append(h("div", { class: "tm-empty" }, n.denied ? "Windows n'a pas laissé Tomap lire ce dossier." : "Ce dossier est vide.")); return; }
  const frag = document.createDocumentFragment();
  squarify(items, 0, 0, W, H).forEach((r, i) => {
    const d = r.d, w = Math.max(0, r.w - GAP), hh = Math.max(0, r.h - GAP), c = tileColor(d);
    const nested = d.kind === "dir" && d.kids.length > 1 && w >= 120 && hh >= 92;
    const size = w >= 170 && hh >= 110 ? "l" : w >= 88 && hh >= 50 ? "m" : w >= 50 && hh >= 26 ? "s" : "xs";
    const el = h("div", { class: `tn ${d.kind} ${size}${nested ? " nested" : ""}${luma(c) > .62 ? " ink" : ""}${mode !== "none" && !RM ? (mode === "out" ? " enter-out" : " enter") : ""}`,
      style: `left:${r.x + GAP / 2}px;top:${r.y + GAP / 2}px;width:${w}px;height:${hh}px;border-radius:${Math.min(14, w / 4, hh / 4)}px;--i:${Math.min(i, 24)};${paint(c)}`, "data-id": d.id });
    el._d = d;
    if (size !== "xs") el.append(h("div", { class: "lab" }, h("div", { class: "nm" }, d.kind === "dir" && size !== "s" ? icon("i-folder") : null, h("span", {}, d.name), nested && d.via.length ? h("small", {}, "› " + d.via.join(" › ")) : null), h("div", { class: "sz" }, fmt(d.value)), h("div", { class: "pc" }, pctTxt(d.value, n.size))));
    if (nested) {      // les sous-dossiers, dessinés dans le bloc : on voit déjà ce qu'il y a dedans
      const px = 6, top = 34, pw = w - px * 2, ph = hh - top - px;
      squarify(d.kids.map(k => ({ ...k, value: k.size })), px, top, pw, ph).forEach(k => {
        const kw = k.w - 3, kh = k.h - 3; if (kw < 4 || kh < 4) return;
        const kc = k.d.name ? (S.mapColor === "age" && k.d.last ? ageOf(k.d.last).c : catColor(k.d.cat)) : c;
        const s = h("div", { class: "tsub" + (k.d.name ? "" : " rest") + (luma(kc) > .62 ? " ink" : ""), style: `left:${k.x + 1.5}px;top:${k.y + 1.5}px;width:${kw}px;height:${kh}px;border-radius:${Math.min(8, kw / 4, kh / 4)}px;${paint(kc)}` });
        if (k.d.name) { s._d = { ...k.d, kind: k.d.id !== undefined ? "dir" : "file", value: k.d.size, dir: d.id, dirName: [d.name, ...d.via].join(sepOf(n.path)), mix: [] }; if (kw > 54 && kh > 22) s.append(h("span", {}, k.d.name)); if (kw > 62 && kh > 40) s.append(h("em", {}, fmt(k.d.size))); }
        el.append(s);
      });
    }
    frag.append(el);
  });
  tm.append(frag);
}
/* navigation dans la carte, avec effet de zoom */
async function openNode(id, how) {
  const tm = $("#treemap"), prev = S.node;
  if (how === undefined) how = prev && prev.ancestors.some(a => a.id === id) && id !== prev.id ? "out" : "in";
  if (S.view !== "map" || RM) how = "none";
  let zoom = null;
  if (how === "in") {
    const t = [...tm.querySelectorAll(".tn,.tsub")].find(x => x._d && x._d.id === id);
    if (t) {
      const b = t.getBoundingClientRect(), o = tm.getBoundingClientRect(), R = getComputedStyle(t);
      zoom = h("div", { class: "zoomer", style: `--c1:${R.getPropertyValue("--c1")};--c2:${R.getPropertyValue("--c2")};--c3:${R.getPropertyValue("--c3")}` });
      tm.append(zoom); tm.classList.add("leaving");
      zoom.animate([{ left: b.left - o.left + "px", top: b.top - o.top + "px", width: b.width + "px", height: b.height + "px", borderRadius: R.borderRadius }, { left: "0px", top: "0px", width: tm.clientWidth + "px", height: tm.clientHeight + "px", borderRadius: "18px" }],
        { duration: 380, easing: "cubic-bezier(.2,.8,.2,1)", fill: "forwards" });
    }
  }
  let n;
  try {
    [n] = await Promise.all([api("node?id=" + id), zoom ? new Promise(r => setTimeout(r, 330)) : null]);
    // un dossier qui ne contient qu'un seul dossier : on le traverse
    const lonely = x => x.children.length === 1 && !x.more_dirs.count && x.children[0].size >= x.size * .97 && !x.files.length;
    if (how === "out") while (lonely(n) && n.ancestors.length > 1) n = await api("node?id=" + n.ancestors[n.ancestors.length - 2].id);
    else for (let g = 0; lonely(n) && g < 6; g++) n = await api("node?id=" + n.children[0].id);
  } catch (e) { zoom && zoom.remove(); tm.classList.remove("leaving"); toast(e.message); return; }
  S.node = n; renderCrumbs(n);
  if (S.view === "map") renderTiles(n, how === "none" ? "in-soft" : how);
  renderInspector(n); syncTools();
  if (zoom) zoom.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 320, easing: "ease-out", fill: "forwards" }).finished.then(() => zoom.remove());
  if (how === "out" && prev) {
    const anc = new Set([prev.id, ...prev.ancestors.map(a => a.id)]), t = [...tm.querySelectorAll(".tn.dir")].find(x => anc.has(+x.dataset.id));
    if (t) {
      const z = h("div", { class: "zoomer", style: paint(tileColor(prev)) }); tm.append(z);
      z.animate([{ left: 0, top: 0, width: tm.clientWidth + "px", height: tm.clientHeight + "px", borderRadius: "18px", opacity: 1 }, { left: t.style.left, top: t.style.top, width: t.style.width, height: t.style.height, borderRadius: t.style.borderRadius, opacity: 0 }],
        { duration: 440, easing: "cubic-bezier(.2,.8,.2,1)", fill: "forwards" }).finished.then(() => z.remove());
    }
  }
}
const goUp = () => { const a = S.node?.ancestors; if (S.view === "map" && a && a.length > 1) openNode(a[a.length - 2].id); };
$("#upBtn").onclick = goUp;
addEventListener("mouseup", e => { if (e.button === 3 && S.view === "map") { e.preventDefault(); goUp(); } });
function renderCrumbs(n) {
  const cr = clear($("#crumbs"));
  n.ancestors.forEach((a, i) => { if (i) cr.append(icon("i-chev")); cr.append(h("button", { onclick: () => a.id !== n.id && openNode(a.id) }, bare(a.name))); });
  $("#upBtn").disabled = n.ancestors.length < 2;
  $("#mapMeta").textContent = `${fmt(n.size)} · ${nf(n.nfiles)}`;
}
function drawMapColor() {
  segmented($("#mapColor"), [["cat", "Catégories"], ["age", "Ancienneté"]], S.mapColor, v => { S.mapColor = v; api("prefs", { map_color: v }).catch(() => { }); drawMapColor(); if (S.node) { renderTiles(S.node, "none"); renderInspector(S.node, false); } });
  const L = clear($("#mapLegend")); L.hidden = S.mapColor !== "age";
  AGES.forEach(a => L.append(h("span", {}, h("i", { style: `background:${a.c}` }), a.n)));
}
(function mapEvents() {
  const tm = $("#treemap"), tip = $("#tip"); let cur = null;
  const off = () => { tip.classList.remove("on"); tm.classList.remove("has-hover"); cur?.classList.remove("hot"); cur = null; };
  const at = e => { const t = e.target.closest(".tsub,.tn"); return t && t._d ? t : e.target.closest(".tn"); };
  const pathOf = d => join(d.dirName ? join(S.node.path, d.dirName) : S.node.path, d.name);
  tm.addEventListener("mousemove", e => {
    const t = at(e); if (!t || tm.classList.contains("leaving")) { off(); return; }
    if (cur !== t) {
      cur?.classList.remove("hot"); cur = t; t.classList.add("hot"); tm.classList.add("has-hover");
      const d = t._d, n = S.node, tot = d.mix.reduce((a, m) => a + m[1], 0);
      add(clear(tip), h("div", { class: "tt" }, d.dirName ? `${d.dirName.replace(/[\\/]/g, " › ")} › ${d.name}` : d.name), h("div", { class: "tv" }, fmt(d.value), h("small", {}, pctTxt(d.value, n.size))),
        d.mix.length > 1 ? h("div", { class: "tmix" }, d.mix.map(([k, v]) => h("i", { style: `flex:${v} 1 0;background:${catColor(k)}` }))) : null,
        h("div", { class: "tl" }, (d.mix.length > 1 ? d.mix.slice(0, 4) : [[d.cat, tot || d.value]]).map(([k, v]) => h("div", {}, h("em", { style: `background:${catColor(k)}` }), k, d.mix.length > 1 ? h("b", {}, pctTxt(v, tot)) : null))),
        d.last ? h("div", { class: "tl" }, h("div", {}, h("em", { style: `background:${ageOf(d.last).c}` }), "Dernier changement", h("b", {}, ago(d.last)))) : null,
        h("div", { class: "th" }, d.kind === "dir" ? "Clic pour entrer · clic droit pour plus d'options" : d.kind === "file" ? "Clic pour l'afficher dans l'Explorateur" : "Trop petits pour être dessinés"));
    }
    const r = tip.getBoundingClientRect(); let x = e.clientX + 18, y = e.clientY + 18;
    if (x + r.width > innerWidth - 10) x = e.clientX - r.width - 18;
    if (y + r.height > innerHeight - 10) y = Math.max(8, e.clientY - r.height - 18);
    tip.style.left = x + "px"; tip.style.top = y + "px"; tip.classList.add("on");
  });
  tm.addEventListener("mouseleave", off);
  tm.addEventListener("click", e => { const t = at(e); if (!t) return; const d = t._d; off(); if (d.kind === "dir") openNode(d.id, "in"); else if (d.kind === "file") reveal(pathOf(d)); });
  tm.addEventListener("contextmenu", e => { const t = at(e); if (!t) return; e.preventDefault(); e.stopPropagation(); off(); if (t._d.kind !== "other") menu(e, pathOf(t._d), t._d.kind === "dir" ? t._d.id : undefined); });
  let rt; new ResizeObserver(() => { clearTimeout(rt); rt = setTimeout(() => S.node && S.view === "map" && renderTiles(S.node, "none"), 80); }).observe(tm);
})();
function renderInspector(n, animate = true) {
  $("#inspTitle").textContent = bare(n.name);
  $("#inspSub").textContent = `${nf(n.children.length + n.more_dirs.count, "dossier")} · ${nf(n.files.length + n.other_files.count)}${n.last ? " · changé " + ago(n.last) : ""}`;
  const L = clear($("#inspList")), hot = (id, on) => { const t = $(`#treemap .tn[data-id="${id}"]`); if (t) t.classList.toggle("hot", on); $("#treemap").classList.toggle("has-hover", on && !!t); };
  [...n.children.map(c => ({ ...c, dir: true })), ...n.files].sort((a, b) => b.size - a.size).slice(0, 110).forEach(it => {
    const el = item(it.dir ? { ic: "i-folder", color: tileColor(it), name: it.name, sub: it.denied ? "accès refusé par Windows" : nf(it.nfiles) + (S.mapColor === "age" && it.last ? " · " + ago(it.last) : ""), id: it.id, path: join(n.path, it.name), val: fmt(it.size), valSub: pctTxt(it.size, n.size), cap: pct(it.size, n.size), onclick: () => openNode(it.id) }
      : { ic: (extOf(it.name) || "?").slice(0, 4), color: tileColor(it), name: it.name, sub: `${it.cat} · ${ago(it.last)}`, val: fmt(it.size), valSub: pctTxt(it.size, n.size), cap: pct(it.size, n.size), path: join(n.path, it.name), onclick: () => reveal(join(n.path, it.name)) });
    if (it.dir) { el.onmouseenter = () => hot(it.id, true); el.onmouseleave = () => hot(it.id, false); }
    L.append(el);
  });
  if (n.more_dirs.count) L.append(h("div", { class: "more" }, `+ ${nf(n.more_dirs.count, "petit dossier", "petits dossiers")} · ${fmt(n.more_dirs.size)}`));
  if (n.other_files.count) L.append(h("div", { class: "more" }, `+ ${nf(n.other_files.count, "autre fichier", "autres fichiers")} · ${fmt(n.other_files.size)}`));
  animate ? finish(L) : growBars(L);
}

/* ------------------------------------------------------------------ gros fichiers */
const MINE = new Set(["Vidéos", "Images", "Audio", "Archives & images disque", "Projets créatifs", "Documents", "Autres"]);   // les fichiers de la personne, par opposition aux jeux, programmes et Windows
const SORTS = { name: (a, b) => a.name.localeCompare(b.name, "fr"), cat: (a, b) => a.cat.localeCompare(b.cat, "fr") || b.size - a.size, last: (a, b) => a.last - b.last, size: (a, b) => b.size - a.size };
const fillFiles = virtualList($("#fileRows"), 56, f => h("div", { class: "trow", "data-path": join(f.dir, f.name), title: "Clic : afficher dans l'Explorateur", onclick: () => reveal(join(f.dir, f.name)) },
  h("div", { class: "f" }, fileIcon(f.name, f.cat), h("div", { style: "min-width:0" }, h("div", { class: "fn" }, f.name), h("div", { class: "fp" }, f.dir))),
  h("div", { class: "c" }, h("i", { style: `background:${catColor(f.cat)}` }), f.cat), h("div", { class: "d", title: date(f.last) }, ago(f.last)), h("div", { class: "s" }, fmt(f.size))));
function buildChips() {
  const C = clear($("#fileChips")), present = new Set(S.top.map(f => f.cat)), pick = c => { S.fileCat = c; buildChips(); renderFiles(); };
  C.append(h("button", { class: "chip" + (S.fileCat ? "" : " active"), onclick: () => pick("") }, "Tout"), h("button", { class: "chip" + (S.fileCat === "@mine" ? " active" : ""), title: "Sans les jeux, les programmes, les caches et Windows", onclick: () => pick(S.fileCat === "@mine" ? "" : "@mine") }, "Mes fichiers"));
  S.summary.categories.filter(c => present.has(c.name)).forEach(c => C.append(h("button", { class: "chip" + (S.fileCat === c.name ? " active" : ""), onclick: () => pick(S.fileCat === c.name ? "" : c.name) }, h("i", { style: `background:${catColor(c.name)}` }), c.name)));
}
let ft; $("#fileFilter").addEventListener("input", () => { clearTimeout(ft); ft = setTimeout(renderFiles, 90); });
$("#fileHead").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { S.fileSort = b.dataset.s; renderFiles(); } });
function renderFiles() {
  if (!S.top) { $("#fileCount").textContent = "Chargement…"; return; }
  if (!$("#fileChips").children.length || S.chipsFor !== S.summary) { S.chipsFor = S.summary; buildChips(); }
  segmented($("#fileAge"), [[0, "Tous"], [182, "Pas touchés depuis 6 mois"], [365, "1 an"], [730, "2 ans"]], S.fileAge, v => { S.fileAge = v; renderFiles(); });
  $$("#fileHead button").forEach(b => b.classList.toggle("on", b.dataset.s === S.fileSort));
  const q = $("#fileFilter").value.trim().toLowerCase().split(/\s+/).filter(Boolean), lim = Date.now() / 1000 - S.fileAge * 86400;
  const rows = S.top.filter(f => (!S.fileCat || (S.fileCat === "@mine" ? MINE.has(f.cat) : f.cat === S.fileCat)) && (!S.fileAge || f.last < lim) && q.every(w => join(f.dir, f.name).toLowerCase().includes(w))).sort(SORTS[S.fileSort]);
  fillFiles(rows); $("#fileNone").hidden = !!rows.length;
  $("#fileCount").textContent = `${nf(rows.length)} · ${fmt(rows.reduce((a, f) => a + f.size, 0))}${S.top.length >= 5000 ? " · parmi les 5 000 plus gros" : ""}`;
}

/* ------------------------------------------------------------------ catégories */
function renderTypes(animate) {
  const s = S.summary, segs = groupSmall(s.categories.map(c => ({ name: c.name, size: c.size, color: catColor(c.name) })), s.size, .008), LG = clear($("#donutLegend"));
  const rows = segs.map((g, i) => {
    const el = h("div", { class: "lg", onclick: g.group ? null : () => goFiles({ cat: g.name }) }, h("i", { style: `background:${grad(g.color)}` }), h("span", {}, g.name), h("b", {}, fmt(g.size)), h("small", {}, pctTxt(g.size, s.size)));
    el.onmouseenter = () => ring.highlight(i); el.onmouseleave = () => ring.highlight(null); LG.append(el); return el;
  });
  const [bn, un] = fmt(s.size).split(" ");
  const ring = ringChart($("#donut"), segs, { id: "dn", size: 300, stroke: 30, animate, center: bn, sub: un + " analysés", font: 44, onHighlight: i => { LG.classList.toggle("hovering", i !== null); rows.forEach((r, k) => r.classList.toggle("hl", k === i)); } });
  const E = clear($("#extList")), max = s.extensions[0]?.size || 1;
  s.extensions.slice(0, 40).forEach(e => E.append(item({ ic: (e.name.replace(/[.()]/g, "") || "?").slice(0, 4), color: "#636366", name: e.name === "(sans)" ? "Sans extension" : e.name, sub: `${nf(e.count)} · ${fmt(e.size / e.count)} en moyenne`, val: fmt(e.size), cap: pct(e.size, max), capColor: "var(--accent)", onclick: e.name === "(sans)" ? null : () => goFiles({ q: e.name }) })));
  if (animate) { finish(LG); finish(E); } else growBars(E);
}

/* ------------------------------------------------------------------ applis & jeux */
const AP = { kind: "", sort: "size", idle: false, t: null };
async function loadApps() {
  clearTimeout(AP.t);
  const r = await attempt(() => api("apps" + (S.apps ? "" : "?refresh=1"))); if (!r) return;
  S.apps = r; if (S.view !== "apps") return;
  renderApps(); if (r.state === "running") AP.t = setTimeout(loadApps, 800);
}
const fillApps = virtualList($("#appRows"), 60, a => {
  const max = AP.max || 1, color = a.kind === "game" ? "#5e5ce6" : "#0a84ff", old = a.last_used && Date.now() / 1000 - a.last_used > 182 * 86400;
  return h("div", { class: "trow arow", "data-path": a.path, "data-dir": a.id !== null && a.root === S.summary?.root ? a.id : undefined, title: a.path || "Dossier inconnu", onclick: a.path ? () => a.id !== null && a.root === S.summary?.root ? goNode(a.id) : reveal(a.path) : null },
    h("div", { class: "f" }, h("div", { class: "aicon", style: `background:${grad(color)}` }, a.kind === "game" ? icon("i-game") : a.name.replace(/[^\p{L}\p{N}]/gu, "").slice(0, 2)), h("div", { style: "min-width:0" }, h("div", { class: "fn" }, a.name), h("div", { class: "fp" }, [a.source, a.path && a.path.slice(0, 2)].filter(Boolean).join(" · ")))),
    h("div", { class: "abar" }, h("i", { style: `width:${Math.max(.8, pct(a.size, max))}%;background:${color}` })),
    h("div", { class: "d" + (old ? " old" : ""), title: a.last_used ? date(a.last_used) : "Windows n'en a pas gardé la trace" }, a.last_used ? ago(a.last_used) : "—"),
    h("div", { class: "s", title: a.exact ? "Mesuré sur le disque" : "Taille annoncée par le programme" }, (a.exact ? "" : "~ ") + fmt(a.size)));
});
function renderApps() {
  const r = S.apps, now = Date.now() / 1000, all = r.items, q = $("#appFilter").value.trim().toLowerCase();
  segmented($("#appKind"), [["", "Tout"], ["game", "Jeux"], ["app", "Applis"]], AP.kind, v => { AP.kind = v; renderApps(); });
  $("#appIdle").classList.toggle("active", AP.idle); $$("#appHead button").forEach(b => b.classList.toggle("on", b.dataset.s === AP.sort));
  AP.max = Math.max(1, ...all.map(a => a.size));
  const idle = a => a.last_used && now - a.last_used > 182 * 86400;
  const rows = all.filter(a => (!AP.kind || a.kind === AP.kind) && (!AP.idle || idle(a)) && (!q || (a.name + " " + a.source).toLowerCase().includes(q)))
    .sort(AP.sort === "last" ? (a, b) => (a.last_used || 9e12) - (b.last_used || 9e12) : AP.sort === "name" ? (a, b) => a.name.localeCompare(b.name, "fr") : (a, b) => b.size - a.size);
  const T = $("#appTiles"), games = all.filter(a => a.kind === "game"), sleepy = all.filter(idle), sum = l => l.reduce((a, x) => a + x.size, 0), key = JSON.stringify([games.length, all.length, sum(all)]);
  if (T.dataset.key !== key) { T.dataset.key = key; clear(T).append(tile("Jeux", fmt(sum(games)), nf(games.length, "jeu", "jeux"), "#5e5ce6", "i-game"), tile("Applis", fmt(sum(all) - sum(games)), nf(all.length - games.length, "appli"), "#0a84ff", "i-apps"), tile("Pas ouverts depuis 6 mois", fmt(sum(sleepy)), sleepy.length ? nf(sleepy.length, "programme") : "aucun repéré", "#ff9f0a", "i-clock", sum(sleepy) > 5 * 2 ** 30 ? "warn" : "")); }
  fillApps(rows);
  $("#appCount").textContent = r.state === "running" ? (r.total ? `Mesure des dossiers… ${r.done} / ${r.total}` : "Lecture des programmes installés…") : r.state === "error" ? "Impossible de lire la liste des programmes." : rows.length ? `${nf(rows.length, "programme")} · ${fmt(sum(rows))}` : "Aucun programme ne correspond.";
}
$("#appFilter").addEventListener("input", () => S.apps && renderApps());
$("#appIdle").onclick = () => { AP.idle = !AP.idle; if (AP.idle) AP.sort = "last"; renderApps(); };
$("#appHead").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { AP.sort = b.dataset.s; renderApps(); } });
$("#appWin").onclick = () => openWin("apps");

/* ------------------------------------------------------------------ doublons */
let dupeT;
async function enterDupes() {
  if (S.dupesFor === S.summary) return; S.dupesFor = S.summary;
  clear($("#dupeTiles")); clear($("#dupeList")); $("#dupeProg").hidden = true; dupeRunning(false);
  const p = await api("dupes/progress").catch(() => ({ state: "none" }));
  if (p.state === "running") { dupeRunning(true); pollDupes(); } else if (p.state === "done") renderDupes(await api("dupes/result"));
}
function dupeRunning(on) { $("#dupeBtn").disabled = on; $("#dupeCancel").hidden = !on; $("#dupeProg").hidden = !on; }
$("#dupeBtn").onclick = async () => { if (!await attempt(() => api("dupes", { include_all: $("#dupeAll").checked }))) return; clear($("#dupeList")); clear($("#dupeTiles")); dupeRunning(true); pollDupes(); };
$("#dupeCancel").onclick = () => api("dupes/cancel", {});
async function pollDupes() {
  clearTimeout(dupeT); const p = await api("dupes/progress").catch(() => null); if (!p) return;
  if (p.state === "running") {
    $("#dupeBar").style.width = Math.max(2, p.percent) + "%";
    $("#dupeProgText").textContent = `${p.step} · ${p.total_bytes ? `${fmt(p.done_bytes)} sur ${fmt(p.total_bytes)}` : `${num(p.done)} sur ${num(p.total)}`} · ${dur(Math.floor(p.elapsed))}${p.wasted ? ` · déjà ${fmt(p.wasted)} trouvés` : ""}`;
    dupeT = setTimeout(pollDupes, 400); return;
  }
  dupeRunning(false); if (p.state === "error") toast("La recherche a échoué : " + p.error);
  const r = await api("dupes/result"); if (p.state === "cancelled") toast(r.groups.length ? "Recherche arrêtée : voici ce qui a été trouvé" : "Recherche arrêtée");
  if (p.state === "done" || r.groups.length) renderDupes(r);
}
function renderDupes(r) {
  const T = clear($("#dupeTiles"));
  T.append(tile("Récupérable", fmt(r.wasted), "en gardant un seul exemplaire de chaque", "#bf5af2", "i-dupes", r.wasted > 2 ** 30 ? "warn" : ""), tile("Fichiers en double", num(r.total_groups), r.total_groups > r.groups.length ? `les ${r.groups.length} plus lourds affichés` : `trouvés en ${dur(r.elapsed || 0)}`, "#0a84ff", "i-files")); finish(T);
  const L = clear($("#dupeList")); if (!r.groups.length) { L.append(h("div", { class: "empty-note" }, "Aucun doublon trouvé 🎉")); return; }
  r.groups.forEach((g, i) => L.append(h("details", { class: "dupe glass", open: i === 0 },
    h("summary", {}, fileIcon(g.name, g.cat, "small"), h("div", { class: "dn" }, g.name, h("small", {}, `${g.count} exemplaires de ${fmt(g.size)}`)),
      h("span", { class: "badge" + (g.confirmed ? " ok" : ""), title: g.confirmed ? "Contenu comparé en entier" : "Très gros fichier : comparé par échantillons" }, g.confirmed ? "Identiques" : "Très probablement identiques"), h("div", { class: "dw" }, fmt(g.wasted))),
    h("div", { class: "dfiles" }, g.files.map(f => h("div", { "data-path": f.path, title: "Clic : afficher dans l'Explorateur", onclick: () => reveal(f.path) }, h("span", { class: "badge " + (f.keep ? "ok" : "") }, f.keep ? "À garder" : "En trop"), h("span", { class: "p" }, f.path), h("small", {}, ago(f.last))))))));
  L.append(h("div", { class: "foot-note" }, "« À garder » est une suggestion : l'exemplaire le mieux rangé, puis le plus ancien. Vérifie avant de supprimer.")); stagger(L, 14);
}

/* ------------------------------------------------------------------ évolution */
async function loadHistory(root) {
  const all = await attempt(() => api("history")); if (!all) return;
  const roots = all.roots.sort((a, b) => b.count - a.count), cur = root || (roots.some(r => r.root === S.root) ? S.root : roots[0]?.root);
  $("#histRoots").hidden = roots.length < 2; segmented($("#histRoots"), roots.slice(0, 8).map(r => [r.root, bare(r.root)]), cur, loadHistory);
  const ok = !!cur; $("#histChartCard").hidden = !ok; $("#histCompare").hidden = true; $("#histDiff").hidden = true; $("#histEmpty").hidden = ok;
  $("#histEmpty").textContent = "Pas encore d'analyse terminée. Lances-en une : Tomap en garde la mémoire et te montrera l'évolution.";
  if (!ok) return;
  const r = await api("history?root=" + encodeURIComponent(cur)), scans = r.scans, used = s => s.disk && /^[A-Za-z]:\\?$/.test(cur) ? s.disk.used : s.size;
  const pts = scans.map(s => ({ t: s.time, v: used(s) })).reverse(), tr = r.trend, last = scans[0];
  $("#histTitle").textContent = `Espace occupé sur ${bare(cur)}`; $("#histCount").textContent = nf(scans.length, "analyse");
  requestAnimationFrame(() => lineChart($("#histChart"), pts, { max: last.disk && /^[A-Za-z]:\\?$/.test(cur) ? last.disk.total : 0, perSec: tr ? tr.per_week / 604800 : 0 }));
  const TR = clear($("#histTrend"));
  if (tr) TR.append(icon(tr.per_week > 0 ? "i-arrow-up" : "i-arrow-down"), h("span", {}, h("b", {}, signed(tr.per_week)), " par semaine en ce moment. ", tr.days_left ? h("span", {}, "À ce rythme, le disque sera plein ", h("b", { class: tr.days_left < 60 ? "up" : "" }, tr.days_left < 45 ? `dans ${Math.round(tr.days_left)} jours` : `dans ${Math.round(tr.days_left / 30.4)} mois`), ".") : tr.per_week > 0 ? "Rien d'inquiétant." : "La place se libère."));
  else TR.append(icon("i-info"), h("span", {}, "Il faut au moins trois analyses sur cinq jours pour estimer le rythme de remplissage."));
  if (scans.length < 2) return;
  $("#histCompare").hidden = false; const o = clear($("#histOld")), n = clear($("#histNew"));
  scans.forEach(s => { const lab = `${datetime(s.time)}  ·  ${fmt(used(s))}`; o.append(h("option", { value: s.id }, lab)); n.append(h("option", { value: s.id }, lab)); });
  n.value = scans[0].id; o.value = scans[1].id; compare();
}
$("#histOld").onchange = $("#histNew").onchange = () => compare();
async function compare() {
  if ($("#histOld").value === $("#histNew").value) { $("#histDiff").hidden = true; return; }
  const r = await attempt(() => api(`history/diff?old=${encodeURIComponent($("#histOld").value)}&new=${encodeURIComponent($("#histNew").value)}`)); if (!r) return;
  $("#histDiff").hidden = false;
  const max = Math.max(1, ...r.grew.map(g => g.delta), ...r.shrank.map(g => -g.delta));
  const fill = (box, list, up) => {
    clear(box); if (!list.length) box.append(h("div", { class: "more" }, "Rien de notable."));
    list.forEach(g => { const el = item({ ic: up ? "i-arrow-up" : "i-arrow-down", color: up ? "#ff9f0a" : "#30d158", name: g.path.replace(/[\\/]+$/, "") === bare(r.new.root) ? "Un peu partout" : g.path.split(/[\\/]/).filter(Boolean).pop() || g.path, sub: g.path, val: signed(g.delta), valSub: `${g.before_small ? "< 20 Mo" : fmt(g.before)} → ${g.after_small ? "< 20 Mo" : fmt(g.after)}`, cap: pct(Math.abs(g.delta), max), path: g.path, onclick: () => S.summary && g.path.toLowerCase().startsWith(S.summary.root.toLowerCase()) ? goPath(g.path) : reveal(g.path) }); el.querySelector(".val").classList.add(up ? "up" : "down"); box.append(el); });
    finish(box);
  };
  fill($("#histGrew"), r.grew, true); fill($("#histShrank"), r.shrank, false);
  const C = clear($("#histCats")), cm = Math.max(1, ...r.categories.map(x => Math.abs(x.after - x.before)));
  if (r.rules_changed) C.append(h("div", { class: "more" }, "Tomap range mieux certains dossiers depuis la 2.0 : entre ces deux analyses, une partie des écarts par catégorie vient de là."));
  r.categories.forEach(x => { const dd = x.after - x.before; if (Math.abs(dd) < 2 ** 20) return; const el = item({ ic: "", color: catColor(x.name), name: x.name, sub: `${fmt(x.before)} → ${fmt(x.after)}`, val: signed(dd), cap: pct(Math.abs(dd), cm) }); el.querySelector(".val").classList.add(dd > 0 ? "up" : "down"); C.append(el); });
  if (!C.children.length) C.append(h("div", { class: "more" }, "Aucune catégorie n'a bougé de plus de 1 Mo.")); finish(C);
}

/* ------------------------------------------------------------------ recherche partout (Ctrl+K) */
const K = { sel: 0, rows: [], t: null, n: 0 };
const ACTIONS = () => [
  ...TABS.filter(t => S.summary || !NEED_SCAN.includes(t)).map(t => ({ ic: $(`#nav [data-tab=${t}] use`).getAttribute("href").slice(1), name: TITLES[t][0], sub: "Aller à l'onglet", run: () => setView(t) })),
  ...(S.summary ? [{ ic: "i-refresh", name: "Réanalyser " + bare(S.root), sub: "Action", run: () => startScan(S.root) }, { ic: "i-spark", name: "Exporter pour Claude", sub: "Action", run: () => { if (S.view === "checkup" || !NEED_SCAN.includes(S.view)) setView("overview"); $("#exportBtn").click(); } }] : []),
  ...S.drives.map(d => ({ ic: "i-drive", name: driveName(d), sub: d.last_scan ? "Ouvrir la dernière analyse" : "Analyser ce disque", run: () => pickDrive(d) })),
  { ic: "i-folder", name: "Analyser un dossier précis", sub: "Action", run: () => modal(true) }, { ic: "i-sun", name: "Changer d'apparence", sub: "Action", run: () => $("#themeBtn").click() }, { ic: "i-arrow-down", name: "Rechercher une mise à jour", sub: "Action", run: () => checkUpdate(true) },
];
const plain = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
function openSearch() { $("#spot").hidden = false; const i = $("#spotInput"); i.value = ""; i.focus(); runSearch(); }
const closeSearch = () => { $("#spot").hidden = true; };
async function runSearch() {
  const q = $("#spotInput").value.trim(), id = ++K.n, groups = [], a = ACTIONS().filter(x => !q || plain(x.name).includes(plain(q)));
  if (a.length) groups.push([q ? "Aller à" : "Raccourcis", a.slice(0, q ? 4 : 9)]);
  if (q.length > 1 && S.summary) {
    const r = await api("search?q=" + encodeURIComponent(q)).catch(() => null); if (id !== K.n) return;
    if (r?.dirs.length) groups.push(["Dossiers", r.dirs.slice(0, 12).map(d => ({ ic: "i-folder", color: catColor(d.cat), name: d.name, sub: d.path, val: fmt(d.size), path: d.path, run: () => goNode(d.id) }))]);
    if (r?.files.length) groups.push(["Fichiers", r.files.slice(0, 14).map(f => ({ ext: f, color: catColor(f.cat), name: f.name, sub: f.path, val: fmt(f.size), path: f.path, run: () => reveal(f.path) }))]);
  }
  K.rows = []; K.sel = 0; const L = clear($("#spotList"));
  for (const [title, list] of groups) {
    L.append(h("div", { class: "sg" }, title));
    for (const x of list) { const i = K.rows.length, el = h("div", { class: "sr", "data-path": x.path, onclick: () => choose(i), onmousemove: () => pickRow(i, false) }, x.ext ? fileIcon(x.name, x.ext.cat, "small") : h("span", { class: "ic", style: x.color ? `background:${grad(x.color)};color:#fff` : "" }, icon(x.ic)), h("div", { style: "min-width:0" }, h("div", { class: "nm" }, x.name), h("div", { class: "sub" }, x.sub)), x.val ? h("b", {}, x.val) : null); el.tabIndex = -1; K.rows.push({ x, el }); L.append(el); }
  }
  if (!K.rows.length) L.append(h("div", { class: "empty-note" }, S.summary ? `Rien ne correspond à « ${q} » dans cette analyse.` : "Lance une analyse pour chercher dans tes fichiers."));
  pickRow(0, true);
}
function pickRow(i, scroll) { if (!K.rows.length) return; K.rows[K.sel]?.el.classList.remove("on"); K.sel = (i + K.rows.length) % K.rows.length; const el = K.rows[K.sel].el; el.classList.add("on"); if (scroll) el.scrollIntoView({ block: "nearest" }); }
function choose(i, explorer) { const r = K.rows[i]; if (!r) return; closeSearch(); explorer && r.x.path ? reveal(r.x.path) : r.x.run(); }
$("#spotInput").addEventListener("input", () => { clearTimeout(K.t); K.t = setTimeout(runSearch, 110); });
$("#spotBtn").onclick = openSearch;
$("#spot").addEventListener("mousedown", e => { if (e.target.id === "spot") closeSearch(); });

/* ------------------------------------------------------------------ clic droit : les mêmes choix partout où il y a un fichier ou un dossier */
const closeMenu = () => $(".ctx")?.remove();
function menu(e, path, dir) {
  closeMenu();
  const back = document.activeElement, act = (ic, label, run) => h("button", { role: "menuitem", onclick: () => { closeMenu(); run(); } }, icon(ic), label);
  const m = h("div", { class: "ctx", role: "menu" }, h("div", { class: "ct", title: path }, path.split(/[\\/]/).filter(Boolean).pop() || path),
    act("i-folder", "Ouvrir dans l'Explorateur", () => reveal(path)),
    dir !== undefined && dir !== null ? act("i-map", "Voir sur la carte", () => goNode(+dir)) : null,
    act("i-copy", "Copier le chemin", async () => toast(await copyText(path) ? "Chemin copié ✓" : "Copie impossible")));
  document.body.append(m);
  const r = m.getBoundingClientRect(), x = e.clientX || 200, y = e.clientY || 200;
  m.style.left = Math.max(8, Math.min(x, innerWidth - r.width - 8)) + "px"; m.style.top = Math.max(8, Math.min(y, innerHeight - r.height - 8)) + "px";
  m.addEventListener("keydown", k => {
    const b = [...m.querySelectorAll("button")], i = b.indexOf(document.activeElement);
    if (k.key === "Escape" || k.key === "Tab") { closeMenu(); back?.focus?.(); } else if (k.key === "ArrowDown") b[(i + 1) % b.length].focus(); else if (k.key === "ArrowUp") b[(i - 1 + b.length) % b.length].focus(); else return;
    k.preventDefault(); k.stopPropagation();
  });
  m.querySelector("button").focus({ focusVisible: false });
}
addEventListener("contextmenu", e => { const t = e.target.closest?.("[data-path]"); if (!t || !t.dataset.path) return; e.preventDefault(); menu(e, t.dataset.path, t.dataset.dir); });
addEventListener("mousedown", e => { if (!e.target.closest?.(".ctx")) closeMenu(); }, true);
addEventListener("wheel", closeMenu, { passive: true }); addEventListener("blur", closeMenu); addEventListener("resize", closeMenu);

/* ------------------------------------------------------------------ clavier */
addEventListener("keydown", e => {
  const mod = e.ctrlKey || e.metaKey, typing = /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName || "");
  if (!$("#spot").hidden) {
    if (e.key === "Escape") closeSearch(); else if (e.key === "ArrowDown") pickRow(K.sel + 1, true); else if (e.key === "ArrowUp") pickRow(K.sel - 1, true);
    else if (e.key === "Enter") choose(K.sel, mod || e.shiftKey); else if (mod && e.key.toLowerCase() === "k") closeSearch(); else return;
    e.preventDefault(); return;
  }
  if (e.key === "Escape" && !$("#pathModal").hidden) { modal(false); return; }
  if (mod && (e.key.toLowerCase() === "k" || e.key.toLowerCase() === "f") || e.key === "/" && !typing) { e.preventDefault(); openSearch(); }
  else if (e.key === "F5" || mod && e.key.toLowerCase() === "r") { e.preventDefault(); if (S.summary && !S.scanning && NEED_SCAN.includes(S.view)) startScan(S.root); }
  else if (mod && e.key >= "1" && e.key <= "9") { const b = $(`#nav [data-tab=${TABS[e.key - 1]}]`); if (b && !b.disabled) { e.preventDefault(); setView(b.dataset.tab); } }
  else if (!typing && (e.key === "Backspace" || e.altKey && (e.key === "ArrowLeft" || e.key === "ArrowUp")) && S.view === "map") { e.preventDefault(); goUp(); }
});

/* ------------------------------------------------------------------ mises à jour */
async function checkUpdate(manual) {
  let u; try { u = await api("update/check" + (manual ? "?force=1" : "")); } catch (e) { return; }
  $("#verBtn").textContent = "v" + u.current;
  if (u.available) {
    $("#updVer").textContent = `v${u.current} → v${u.latest}`; $("#updNotes").textContent = (u.notes || "").replace(/\*\*/g, "").replace(/^#+\s*/gm, "").replace(/^[-*]\s*/gm, "• ").trim();
    $("#updCard").hidden = false; S.update = u;
  } else if (manual) toast(u.ok === false ? "Impossible de vérifier les mises à jour (Internet ?)" : `Tomap est à jour (v${u.current}) ✓`);
}
$("#verBtn").onclick = () => checkUpdate(true);
$("#updBtn").onclick = async () => {
  const u = S.update; if (!u) return;
  if (!u.can_install) { openWin("github"); return; }
  if (!await attempt(() => api("update/install", {}))) return;
  const btn = $("#updBtn"); btn.disabled = true; btn.textContent = "Téléchargement…"; $("#updBar").hidden = false;
  const tick = async () => {
    const p = await api("update/progress").catch(() => null);
    if (!p || p.state === "ready") { $("#updBarI").style.width = "100%"; btn.textContent = "Redémarrage…"; return; }
    if (p.total) $("#updBarI").style.width = pct(p.done, p.total) + "%";
    if (p.state === "error") { btn.disabled = false; btn.textContent = "Réessayer"; toast("Échec de la mise à jour : " + p.error); return; }
    setTimeout(tick, 300);
  };
  tick();
};
