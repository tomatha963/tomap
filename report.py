"""Rapport texte (Markdown) d'une analyse, pensé pour être collé dans une conversation avec Claude."""
import os
import time

import history


def fmt(b):
    if b is None:
        return "—"
    units = ["o", "Ko", "Mo", "Go", "To"]
    v, i = float(abs(b)), 0
    while v >= 1024 and i < len(units) - 1:
        v /= 1024
        i += 1
    s = ("%.0f" if i == 0 or v >= 100 else "%.1f" if v >= 10 else "%.2f") % v
    return ("-" if b < 0 else "") + s.replace(".", ",") + " " + units[i]


def pct(a, b):
    return ("%.1f %%" % (100.0 * a / b)).replace(".", ",") if b else "—"


def day(t):
    return time.strftime("%d/%m/%Y", time.localtime(t)) if t else ""


RECO_LABELS = {
    "temp": "Fichiers temporaires", "adobe_cache": "Cache média Adobe", "downloads": "Téléchargements",
    "desktop": "Bureau", "winold": "Ancien Windows (Windows.old)", "winupdate": "Mises à jour Windows téléchargées",
    "gpu_cache": "Cache de la carte graphique", "recycle": "Corbeille", "browser_cache": "Cache des navigateurs",
    "dumps": "Rapports de plantage",
}


def tree_lines(scan, max_depth=3, min_size=500 * 1024 * 1024):
    out = []

    def walk(n, depth):
        for c in n.children:
            if c.size < min_size:
                break  # enfants triés du plus gros au plus petit
            out.append("%s- %s — %s (%s fichiers)" % ("  " * depth, c.name, fmt(c.size), c.nfiles))
            if depth + 1 < max_depth:
                walk(c, depth + 1)

    if scan.root:
        walk(scan.root, 0)
    return out


def build(scan, disk, dupes=None):
    s = scan.summary()
    L = []
    w = L.append
    w("# Rapport Tomap — %s" % s["root"])
    w("")
    w("_Généré le %s par Tomap (analyse en lecture seule). À coller dans Claude pour décider quoi nettoyer._" % time.strftime("%d/%m/%Y à %H:%M"))
    w("")
    w("## Résumé")
    if disk:
        w("- Disque : %s au total, %s utilisés (%s), **%s libres**" % (fmt(disk["total"]), fmt(disk["used"]), pct(disk["used"], disk["total"]), fmt(disk["free"])))
    w("- Analysé : %s · %s fichiers · %s dossiers · en %d s" % (fmt(s["size"]), s["files"], s["dirs"], s["duration"]))
    if disk and disk["used"] > s["size"]:
        w("- Non comptabilisé (système protégé, points de restauration, réservé) : %s" % fmt(disk["used"] - s["size"]))
    w("- Dossiers inaccessibles : %s%s" % (s["denied"], " (Tomap lancé sans droits administrateur)" if s["denied"] else ""))
    if s["cloud_files"]:
        w("- Fichiers OneDrive en ligne uniquement ignorés : %s (%s)" % (s["cloud_files"], fmt(s["cloud_bytes"])))
    w("")

    w("## Par catégorie")
    w("| Catégorie | Taille | Part | Fichiers |")
    w("|---|---:|---:|---:|")
    for c in s["categories"]:
        w("| %s | %s | %s | %s |" % (c["name"], fmt(c["size"]), pct(c["size"], s["size"]), c["count"]))
    w("")

    if s.get("insights"):
        w("## Pistes de nettoyage repérées")
        w("| Élément | Taille | Fichiers | Dossier principal |")
        w("|---|---:|---:|---|")
        for x in s["insights"]:
            w("| %s | %s | %s | `%s` |" % (RECO_LABELS.get(x["key"], x["key"]), fmt(x["size"]), x["nfiles"], x["path"]))
        w("")

    w("## Points chauds (dossiers précis les plus lourds)")
    w("| Dossier | Taille | Fichiers | Catégorie |")
    w("|---|---:|---:|---|")
    for x in s["hotspots"]:
        w("| `%s` | %s | %s | %s |" % (x["path"], fmt(x["size"]), x["nfiles"], x["cat"]))
    w("")

    w("## Arborescence des gros dossiers (> 500 Mo, 3 niveaux)")
    w("```")
    L.extend(tree_lines(scan) or ["(aucun dossier de plus de 500 Mo)"])
    w("```")
    w("")

    top = scan.top_files()[:150]
    w("## Les %d plus gros fichiers" % len(top))
    w("| Fichier | Taille | Catégorie | Modifié |")
    w("|---|---:|---|---|")
    for f in top:
        w("| `%s` | %s | %s | %s |" % (f["path"], fmt(f["size"]), f["cat"], day(f["mtime"])))
    w("")

    w("## Extensions les plus lourdes")
    w("| Extension | Taille | Fichiers |")
    w("|---|---:|---:|")
    for e in s["extensions"][:25]:
        w("| %s | %s | %s |" % (e["name"], fmt(e["size"]), e["count"]))
    w("")

    if dupes is not None and dupes.state == "done":
        r = dupes.result(limit=60)
        w("## Doublons (%s groupes, %s gaspillés)" % (r["total_groups"], fmt(r["wasted"])))
        for g in r["groups"]:
            w("- **%s** — %s copies de %s (%s gaspillés%s)" % (g["name"], g["count"], fmt(g["size"]), fmt(g["wasted"]), "" if g["confirmed"] else ", comparés par échantillons"))
            for f in g["files"]:
                w("  - `%s`" % f["path"])
        w("")
    else:
        w("## Doublons")
        w("_Recherche de doublons non lancée (onglet Doublons de Tomap)._")
        w("")

    try:
        scans = history.list_scans(scan.root_path)
        if len(scans) >= 2:
            d = history.diff(scans[1]["id"], scans[0]["id"], limit=15)
            w("## Depuis l'analyse précédente (%s)" % day(d["old"]["time"]))
            w("- Variation totale : %s" % fmt(d["new"]["size"] - d["old"]["size"]))
            for g in d["grew"]:
                w("  - + %s `%s`" % (fmt(g["delta"]), g["path"]))
            for g in d["shrank"]:
                w("  - %s `%s`" % (fmt(g["delta"]), g["path"]))
            w("")
    except Exception:
        pass

    if s["denied_paths"]:
        w("## Dossiers non lus (accès refusé)")
        for p in s["denied_paths"][:20]:
            w("- `%s`" % p)
        w("")
    return "\n".join(L)


def save(text, root):
    base = os.path.join(os.path.expanduser("~"), "Documents", "Tomap")
    os.makedirs(base, exist_ok=True)
    tag = "".join(ch for ch in root if ch.isalnum()) or "racine"
    path = os.path.join(base, "Rapport Tomap %s %s.md" % (tag[:20], time.strftime("%Y-%m-%d %H%M")))
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path
