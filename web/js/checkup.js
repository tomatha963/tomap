"use strict";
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
const elevate = async scan => {
  try { toast("Windows va te demander l'autorisation…"); await api("elevate", scan ? { scan } : {}); } catch (e) { toast("Relance annulée"); }
};
$("#ckAdmin").onclick = () => elevate(); $("#ckAdmin2").onclick = () => elevate();

async function ckPollProg() {
  clearTimeout(CK.progT);
  let p; try { p = await api("checkup/progress"); } catch (e) { CK.progT = setTimeout(ckPollProg, 800); return; }
  const box = $("#ckSteps");
  if (!box.children.length || box.dataset.n != p.steps.length) {
    box.replaceChildren(); box.dataset.n = p.steps.length;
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
  const pv = r.previous, PV = clear($("#ckPrev")); PV.hidden = !pv;
  if (pv) {
    const dd = sc - pv.score;
    add(PV, h("span", { class: "ck-delta " + (dd > 0 ? "up" : dd < 0 ? "dn" : "") }, dd > 0 ? `+${dd}` : dd < 0 ? `−${-dd}` : "="), h("div", {},
      `Check-up précédent ${ago(pv.time)} : ${pv.score}/100.`,
      pv.fixed.length ? h("div", {}, h("b", {}, "Réglé : "), pv.fixed.join(" · ")) : null, pv.new.length ? h("div", {}, h("b", {}, "Nouveau : "), pv.new.join(" · ")) : null));
  }
  const C2 = $("#ckCounts"); C2.replaceChildren();
  for (const k of ["bad", "warn", "info", "good"]) { const n = cnt(k); if (n) C2.append(h("span", { class: "ck-count" }, h("i", { style: `background:${SEV[k].c}` }), `${n} ${SEV[k].l}`)); }
  // constats
  const FB = $("#ckFindings"); FB.replaceChildren();
  F.forEach(f => FB.append(findingCard(f)));
  ckSpecs(d); ckStartup(d); ckNow(d); ckEvents(d);
  if (animate) { finish(FB); finish($("#ckSpecs")); stagger($("#ckEvents")); }
  if (S.view === "checkup") syncTools();
}
function findingCard(f) {
  const m = SEV[f.sev];
  return h("div", { class: `fd glass ${f.sev}`, style: `--sc:${m.c}` },
    h("div", { class: "fi" }, icon(m.i)),
    h("div", { class: "fa" }, f.area), h("div", { class: "ft" }, f.title),
    h("div", { class: "fdt" }, f.detail),
    f.fix ? h("div", { class: "ffix" }, h("b", {}, "À faire"), h("span", {}, f.fix, f.open ? h("button", { class: "link-btn", onclick: () => openWin(f.open) }, f.open_label) : null)) : null);
}
const asList = v => v == null ? [] : Array.isArray(v) ? v : [v];
function spec(ic, label, value, sub, rows) {
  return h("div", { class: "spec glass" }, h("div", { class: "sh" }, h("span", {}, icon(ic)), label),
    value ? h("div", { class: "sv" }, value) : null, sub ? h("div", { class: "ss" }, sub) : null, rows || null);
}
function ckSpecs(d) {
  const B = $("#ckSpecs"); B.replaceChildren();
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
  B.append(spec("i-gpu", "Graphismes", gp.map(g => g.name).join(" + ") || "—", asList(d.displays).length ? "" : gp.filter(g => g.hres).map(g => `${g.hres}×${g.vres} à ${g.hz} Hz`).join(" · "),
    asList(d.displays).length ? h("div", {}, asList(d.displays).map(m => h("div", { class: "row" }, h("span", { class: "nm", title: m.name }, m.name), h("span", { class: "tag" }, `${m.w}×${m.h}`),
      h("span", { class: "tag " + (m.max_hz - m.hz >= 14 ? "hdd" : "ssd") }, m.max_hz - m.hz >= 14 ? `${m.hz} Hz sur ${m.max_hz}` : `${m.hz} Hz`)))) : null));
  if (d.board && (d.board.model || d.board.maker)) B.append(spec("i-board", "Carte mère", `${d.board.maker || ""} ${d.board.model || ""}`.trim(), `BIOS ${d.board.bios || "?"}${d.board.bios_date ? " du " + new Date(d.board.bios_date).toLocaleDateString("fr-FR") : ""}`));
  const boot = d.live?.boot;
  B.append(spec("i-win", "Windows", (d.os?.caption || "").replace("Microsoft ", ""), [d.os?.build && `build ${d.os.build}`, boot && `allumé depuis ${dur((Date.now() / 1000 - boot))}`.replace(/ \d+ s$/, "")].filter(Boolean).join(" · ")));
}
function ckStartup(d) {
  const L = $("#ckStartup"); L.replaceChildren();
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
  const L = $("#ckNow"); L.replaceChildren();
  const lv = d.live || {}, P = lv.procs || [];
  $("#ckNowSub").textContent = lv.ram ? `RAM ${Math.round(lv.ram.percent)} % · CPU ${Math.round(lv.cpu || 0)} % · ${lv.nprocs} processus` : "";
  const max = P[0]?.ram || 1;
  for (const p of P.slice(0, 10)) L.append(item({ ic: (p.name || "?").replace(/\.exe$/i, "").slice(0, 3), color: "#bf5af2", name: p.name, sub: `${p.n} processus · CPU ${p.cpu.toFixed(1).replace(".", ",")} %`, val: fmt(p.ram), cap: pct(p.ram, max) }));
  if (!P.length) L.append(h("div", { class: "more" }, "Indisponible."));
  finish(L);
}
function ckEvents(d) {
  const E = $("#ckEvents"); E.replaceChildren();
  const groups = [["ev_crash", "Écrans bleus et arrêts brutaux", true], ["ev_whea", "Erreurs matérielles (WHEA)", true], ["ev_disk", "Erreurs de disque", true], ["ev_gpu", "Plantages du pilote graphique", false], ["ev_app", "Applis plantées ou figées", false]];
  for (const [k, lab, serious] of groups) {
    const ev = asList(d[k]).filter(e => !(k === "ev_disk" && (e.id === 98 || e.id === 157 || (e.lvl || 2) > 3)) && !(k === "ev_crash" && e.id === 1001 && !/WER-SystemErrorReporting|BugCheck/i.test(e.src || ""))), n = ev.length;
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
  document.documentElement.classList.toggle("quiet", on);      // pas d'animation pendant la mesure
  $("#ckDot").hidden = !on && !(CK.result && CK.result.findings.some(f => f.sev === "bad")); $("#ckDot").classList.toggle("rec", on);
  if (on) {
    $("#ckRecRes").hidden = true;
    $("#ckRecHint").textContent = "Ça tourne. Tu peux réduire Tomap et jouer ou travailler normalement : il continue en arrière-plan.";
    buildLanes();
  } else $("#ckRecHint").textContent = "Refais-en un au moment exact où ça rame pour confirmer.";
}
function buildLanes() {
  const L = $("#ckLanes"); L.replaceChildren();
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
  const sm = r.summary, R = $("#ckRecRes"); R.replaceChildren(); R.hidden = false;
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
  syncTools();
}

