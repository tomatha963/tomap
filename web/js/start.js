"use strict";
/* Tomap — démarrage */
addEventListener("resize", movePill);
let hr; addEventListener("resize", () => { clearTimeout(hr); hr = setTimeout(() => S.view === "history" && loadHistory(), 200); });
(async function init() {
  S.prefs = await api("prefs").catch(() => ({}));
  applyTheme(S.prefs.theme === "light" ? "light" : "dark"); S.mapColor = S.prefs.map_color === "age" ? "age" : "cat"; drawMapColor();
  enableNav(false); setView(location.hash === "#checkup" ? "checkup" : "welcome"); document.documentElement.classList.remove("boot");
  api("version").then(v => $("#verBtn").textContent = "v" + v.current).catch(() => { });
  setTimeout(() => checkUpdate(false), 1500); setInterval(() => checkUpdate(false), 6 * 3600 * 1000);
  await loadDrives();
  await ckInit(); S.admin = CK.status.admin; S.windows = CK.status.windows;
  const p = await api("progress").catch(() => ({ state: "none" }));
  if (p.state === "running") { S.root = p.root; S.scanning = true; $("#scanTitle").textContent = "Analyse de " + p.root; setView("scanning"); poll(); return; }
  if (location.hash === "#checkup") { history.replaceState(null, "", location.pathname); if (!CK.result) ckRun(); return; }
  if (p.state === "done" || p.state === "cancelled") { await loadResults(); return; }
  // on retrouve Tomap où on l'avait laissé : la dernière analyse se rouvre tout de suite
  const d = S.prefs.last_root;
  if (d && S.view === "welcome") await openScan(d, true);
})();
