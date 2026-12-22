"use strict";
/* Tomap — graphiques faits maison : anneau, carte proportionnelle, courbe */

function sectorPath(cx, cy, r0, r1, a0, a1, cr) {
  // secteur d'anneau aux coins arrondis (angles en radians, 0 = midi, sens horaire)
  const P = (r, a) => [cx + r * Math.sin(a), cy - r * Math.cos(a)];
  const sweep = a1 - a0;
  cr = Math.max(0, Math.min(cr, (r1 - r0) / 2, sweep * r0 / 2 - .2));
  if (sweep <= 0.0005) return "";
  const o0 = a0 + cr / r1, o1 = a1 - cr / r1, i0 = a0 + cr / r0, i1 = a1 - cr / r0;
  const large = o => (o > Math.PI ? 1 : 0), f = v => v.toFixed(2);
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
  host.classList.add("donut"); host.classList.remove("hovering"); host.innerHTML = "";
  let acc = 0;
  const geo = segs.map(s => { const a0 = acc / total * TAU, a1 = (acc + s.size) / total * TAU; acc += s.size; return { a0: a0 + gapA / 2, a1: Math.max(a0 + gapA / 2 + .001, a1 - gapA / 2), mid: (a0 + a1) / 2 }; });
  const defs = segs.map((s, i) => `<linearGradient id="${o.id}g${i}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${shade(s.color, .22)}"/><stop offset="1" stop-color="${shade(s.color, -.14)}"/></linearGradient>`).join("");
  host.insertAdjacentHTML("beforeend", `<svg viewBox="0 0 ${S0} ${S0}" aria-hidden="true"><defs>${defs}</defs>
    <circle cx="${cx}" cy="${cx}" r="${(r0 + r1) / 2}" fill="none" stroke="var(--fill2)" stroke-width="${sw}"/>
    ${segs.map((s, i) => `<path class="seg-arc" fill="url(#${o.id}g${i})" style="--glow:${s.color}"/>`).join("")}</svg>`);
  const arcs = [...host.querySelectorAll(".seg-arc")], cr = Math.min(7, sw / 3);
  const draw = k => arcs.forEach((p, i) => { const g = geo[i], lim = k * TAU; p.setAttribute("d", g.a0 >= lim ? "" : sectorPath(cx, cx, r0, r1, g.a0, Math.min(g.a1, lim), cr)); });
  if (o.animate && !RM) {
    const t0 = performance.now();
    const step = t => { const k = Math.min(1, Math.max(0, (t - t0) / 1100)); draw(1 - Math.pow(1 - k, 4)); if (k < 1) requestAnimationFrame(step); };
    draw(0); requestAnimationFrame(step);
  } else draw(1);
  const cv = h("div", { class: "cv", style: `font-size:${o.font || 34}px` }, o.center), cs = h("div", { class: "cs" }, o.sub);
  const center = h("div", { class: "center" }, cv, cs); host.append(center);
  const self = {
    highlight(i) {
      host.classList.toggle("hovering", i !== null);
      arcs.forEach((p, k) => {
        p.classList.toggle("hl", k === i);
        const m = geo[k].mid, d = k === i ? 6 : 0;
        p.style.transform = `translate(${(Math.sin(m) * d).toFixed(2)}px,${(-Math.cos(m) * d).toFixed(2)}px)`;
      });
      cv.textContent = i === null ? o.center : fmt(segs[i].size); cs.textContent = i === null ? o.sub : `${segs[i].name} · ${pctTxt(segs[i].size, total)}`;
      cv.style.fontSize = (i === null ? o.font || 34 : (o.font || 34) * .78) + "px";
      center.classList.remove("swap"); void center.offsetWidth; center.classList.add("swap");
      o.onHighlight && o.onHighlight(i);
    }
  };
  arcs.forEach((p, i) => { p.addEventListener("mouseenter", () => self.highlight(i)); p.addEventListener("mouseleave", () => self.highlight(null)); });
  return self;
}
function groupSmall(segs, total, min = .012) {
  const big = segs.filter(s => s.size >= total * min), small = segs.filter(s => s.size < total * min);
  if (small.length > 1) big.push({ name: "Divers", size: small.reduce((a, s) => a + s.size, 0), color: catColor("Autres"), group: small });
  else big.push(...small);
  return big;
}

/* carte proportionnelle : blocs aussi carrés que possible */
function squarify(items, x, y, w, hgt) {
  const out = [], tot = items.reduce((a, d) => a + d.value, 0);
  if (!tot || w <= 0 || hgt <= 0) return out;
  const A = items.map(d => ({ d, a: d.value / tot * w * hgt })); let i = 0;
  while (i < A.length) {
    const side = Math.min(w, hgt); let j = i, s = 0, mx = 0, mn = Infinity, best = Infinity;
    while (j < A.length) {
      const a = A[j].a, s2 = s + a, mx2 = Math.max(mx, a), mn2 = Math.min(mn, a), q = Math.max(side * side * mx2 / (s2 * s2), (s2 * s2) / (side * side * mn2));
      if (j > i && q > best) break;
      s = s2; mx = mx2; mn = mn2; best = q; j++;
    }
    if (w >= hgt) { const rw = s / hgt; let yy = y; for (; i < j; i++) { const ih = A[i].a / rw; out.push({ d: A[i].d, x, y: yy, w: rw, h: ih }); yy += ih; } x += rw; w -= rw; }
    else { const rh = s / w; let xx = x; for (; i < j; i++) { const iw = A[i].a / rh; out.push({ d: A[i].d, x: xx, y, w: iw, h: rh }); xx += iw; } y += rh; hgt -= rh; }
  }
  return out;
}

/* courbe d'évolution : pts = [{t, v}], max = taille du disque (facultatif), days = prolongement de la tendance */
function lineChart(host, pts, o) {
  clear(host);
  const W = Math.max(320, host.clientWidth), H = o.height || 240, L = 62, R = 18, T = 16, B = 28;
  let t0 = pts[0].t, t1 = pts[pts.length - 1].t; if (t1 - t0 < 3600) { t0 -= 43200; t1 += 43200; }
  const proj = o.perSec && t1 - t0 > 86400 ? Math.min((t1 - t0) * .35, 60 * 86400) : 0, tEnd = t1 + proj;
  const vals = pts.map(p => p.v); if (proj) vals.push(pts[pts.length - 1].v + o.perSec * proj);
  let lo = Math.min(...vals), hi = Math.max(...vals); const m = Math.max((hi - lo) * .18, hi * .01, 2 ** 28);
  lo = Math.max(0, lo - m); hi = hi + m; if (o.max && hi > o.max * .9) hi = o.max * 1.01;
  const X = t => L + (t - t0) / (tEnd - t0) * (W - L - R), Y = v => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  // graduations rondes
  const raw = (hi - lo) / 4, unit = 2 ** (10 * Math.floor(Math.log2(raw) / 10)), k = raw / unit, step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find(s => s >= k) * unit;
  let g = ""; for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) g += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" class="grid"/><text x="${L - 10}" y="${Y(v) + 4}" text-anchor="end">${fmt(v).replace(",00", "").replace(",0", "")}</text>`;
  const nT = Math.min(6, Math.floor((W - L - R) / 110)), long = tEnd - t0 > 300 * 86400;
  for (let i = 0; i <= nT; i++) { const t = t0 + (tEnd - t0) * i / nT; g += `<text x="${X(t)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === nT ? "end" : "middle"}">${new Date(t * 1000).toLocaleDateString("fr-FR", long ? { month: "short", year: "2-digit" } : { day: "numeric", month: "short" })}</text>`; }
  const line = pts.map(p => `${X(p.t).toFixed(1)} ${Y(p.v).toFixed(1)}`).join("L"), last = pts[pts.length - 1];
  if (o.max && o.max <= hi) g += `<line x1="${L}" x2="${W - R}" y1="${Y(o.max)}" y2="${Y(o.max)}" class="full"/><text x="${W - R}" y="${Y(o.max) - 6}" text-anchor="end" class="fullt">disque plein</text>`;
  const svg = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" class="lchart"><defs><linearGradient id="lcg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--accent)" stop-opacity=".32"/><stop offset="1" stop-color="var(--accent)" stop-opacity="0"/></linearGradient></defs>${g}
    <path d="M${X(pts[0].t).toFixed(1)} ${H - B}L${line}L${X(last.t).toFixed(1)} ${H - B}Z" fill="url(#lcg)"/>
    <path d="M${line}" class="ln" pathLength="1"/>
    ${proj ? `<path d="M${X(last.t)} ${Y(last.v)}L${X(tEnd)} ${Y(Math.min(last.v + o.perSec * proj, o.max || Infinity))}" class="proj"/>` : ""}
    ${pts.map((p, i) => `<circle cx="${X(p.t)}" cy="${Y(p.v)}" r="${pts.length > 40 ? 2.5 : 4}" class="pt" data-i="${i}"/>`).join("")}</svg>`;
  host.insertAdjacentHTML("beforeend", svg);
  const tip = h("div", { class: "ltip", hidden: true }); host.append(tip);
  host.onmousemove = e => {
    const r = host.getBoundingClientRect(), x = e.clientX - r.left;
    let b = 0; pts.forEach((p, i) => { if (Math.abs(X(p.t) - x) < Math.abs(X(pts[b].t) - x)) b = i; });
    host.querySelectorAll(".pt").forEach((c, i) => c.classList.toggle("on", i === b));
    add(clear(tip), h("b", {}, fmt(pts[b].v)), h("span", {}, datetime(pts[b].t)), b ? h("span", {}, signed(pts[b].v - pts[b - 1].v) + " depuis la précédente") : null);
    tip.hidden = false; const tw = tip.offsetWidth; tip.style.left = Math.max(4, Math.min(W - tw - 4, X(pts[b].t) - tw / 2)) + "px"; tip.style.top = Math.max(0, Y(pts[b].v) - tip.offsetHeight - 14) + "px";
  };
  host.onmouseleave = () => { tip.hidden = true; host.querySelectorAll(".pt.on").forEach(c => c.classList.remove("on")); };
}
