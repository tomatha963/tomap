"""Rapport texte (Markdown) d'une analyse, pensé pour être collé dans une conversation avec Claude."""
import os
import time

import history
import insights

GB = 1024 ** 3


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


def build(scan, disk, dupes=None, apps=None):
    s = scan.summary()
    L = []
    w = L.append
    w("# Rapport Tomap — %s" % s["root"])
    w("")
    w("_Analyse du %s, en lecture seule. Claude : aide-moi à décider quoi nettoyer, du plus rentable et sans risque au plus délicat. "
      "Demande-moi avant de conseiller de supprimer un fichier personnel._" % time.strftime("%d/%m/%Y à %H:%M", time.localtime(s["time"] or time.time())))
    w("")
    w("## Résumé")
    if disk:
        w("- Disque : %s au total, %s utilisés (%s), **%s libres**" % (fmt(disk["total"]), fmt(disk["used"]), pct(disk["used"], disk["total"]), fmt(disk["free"])))
    w("- Analysé : %s · %s fichiers · %s dossiers · en %d s" % (fmt(s["size"]), s["files"], s["dirs"], s["duration"]))
    if s["is_drive"] and disk and disk["used"] > s["size"]:
        w("- Non comptabilisé (système protégé, points de restauration, espace perdu en arrondis : %s) : %s" % (fmt(s["slack"]), fmt(disk["used"] - s["size"])))
    if s["denied"]:
        w("- Dossiers inaccessibles : %s (Tomap lancé sans droits administrateur ?)" % s["denied"])
    if s["cloud_files"]:
        w("- Fichiers OneDrive en ligne uniquement, ignorés : %s (%s)" % (s["cloud_files"], fmt(s["cloud_bytes"])))
    if s["hard_files"]:
        w("- Fichiers Windows à plusieurs noms, comptés une seule fois : %s (%s)" % (s["hard_files"], fmt(s["hard_saved"])))
    w("")

    plan = s["plan"]
    if plan["items"]:
        w("## Plan de nettoyage repéré par Tomap")
        w("_Sans risque au total : **%s**._" % fmt(plan["safe"]))
        for lvl, label in insights.LEVELS.items():
            items = [x for x in plan["items"] if x["level"] == lvl]
            if not items:
                continue
            w("### %s" % label)
            for x in items:
                extra = ""
                if x.get("installers"):
                    extra = " — dont %s d'installeurs et d'archives de plus d'un mois" % fmt(x["installers"]["size"])
                w("- **%s** : %s, %s fichiers%s. %s" % (x["title"], fmt(x["size"]), x["nfiles"], extra, x["text"]))
                for p in x["where"][:4]:
                    w("  - %s `%s`" % (fmt(p["size"]), p["path"]))
        w("")

    w("## Par catégorie")
    w("| Catégorie | Taille | Part | Fichiers |")
    w("|---|---:|---:|---:|")
    for c in s["categories"]:
        w("| %s | %s | %s | %s |" % (c["name"], fmt(c["size"]), pct(c["size"], s["size"]), c["count"]))
    w("")

    if apps and apps.get("items"):
        w("## Applis et jeux les plus lourds")
        w("| Nom | Type | Taille | Dernière utilisation | Dossier |")
        w("|---|---|---:|---|---|")
        for a in apps["items"][:40]:
            w("| %s | %s | %s%s | %s | `%s` |" % (a["name"], "jeu" if a["kind"] == "game" else "appli", "" if a["exact"] else "~", fmt(a["size"]), day(a.get("last_used")) or "inconnue", a["path"]))
        w("")

    w("## Points chauds (dossiers précis les plus lourds)")
    w("| Dossier | Taille | Fichiers | Catégorie | Dernier changement |")
    w("|---|---:|---:|---|---|")
    for x in s["hotspots"]:
        w("| `%s` | %s | %s | %s | %s |" % (x["path"], fmt(x["size"]), x["nfiles"], x["cat"], day(x["last"])))
    w("")

    w("## Arborescence des gros dossiers (> 500 Mo, 3 niveaux)")
    w("```")
    L.extend(tree_lines(scan) or ["(aucun dossier de plus de 500 Mo)"])
    w("```")
    w("")

    top = scan.top_files()[:150]
    w("## Les %d plus gros fichiers" % len(top))
    w("| Fichier | Taille | Catégorie | Dernier changement |")
    w("|---|---:|---|---|")
    for f in top:
        sep = "" if f["dir"].endswith(("\\", "/")) else ("\\" if "\\" in f["dir"] else "/")
        w("| `%s` | %s | %s | %s |" % (f["dir"] + sep + f["name"], fmt(f["size"]), f["cat"], day(f["last"])))
    w("")

    w("## Extensions les plus lourdes")
    w("| Extension | Taille | Fichiers |")
    w("|---|---:|---:|")
    for e in s["extensions"][:25]:
        w("| %s | %s | %s |" % (e["name"], fmt(e["size"]), e["count"]))
    w("")

    if dupes is not None and dupes.state == "done":
        r = dupes.result(limit=60)
        w("## Doublons (%s groupes, %s récupérables)" % (r["total_groups"], fmt(r["wasted"])))
        for g in r["groups"]:
            w("- **%s** — %s exemplaires de %s (%s récupérables%s)" % (g["name"], g["count"], fmt(g["size"]), fmt(g["wasted"]), "" if g["confirmed"] else ", comparés par échantillons"))
            for f in g["files"]:
                w("  - `%s`%s" % (f["path"], " ← à garder, d'après Tomap" if f["keep"] else ""))
        w("")
    else:
        w("## Doublons")
        w("_Recherche de doublons non lancée (onglet Doublons de Tomap)._")
        w("")

    d = s.get("since")
    if d:
        w("## Depuis l'analyse du %s" % day(d["time"]))
        w("- Variation totale : %s%s" % ("+" if d["delta"] > 0 else "", fmt(d["delta"])))
        for g in d["grew"]:
            w("  - +%s `%s`" % (fmt(g["delta"]), g["path"]))
        for g in d["shrank"]:
            w("  - %s `%s`" % (fmt(g["delta"]), g["path"]))
        try:
            t = history.trend(history.list_scans(scan.root_path))
            if t:
                w("- Rythme : %s%s par semaine%s" % ("+" if t["per_week"] > 0 else "", fmt(t["per_week"]), " · plein dans %d jours à ce rythme" % t["days_left"] if t["days_left"] else ""))
        except Exception:
            pass
        w("")

    if s["denied_paths"]:
        w("## Dossiers non lus (accès refusé)")
        for p in s["denied_paths"][:20]:
            w("- `%s`" % p)
        w("")
    return "\n".join(L)


def save(text, root):
    base = os.path.join(documents_dir(), "Tomap")
    os.makedirs(base, exist_ok=True)
    tag = "".join(ch for ch in root if ch.isalnum()) or "racine"
    path = os.path.join(base, "Rapport Tomap %s %s.md" % (tag[:20], time.strftime("%Y-%m-%d %H%M")))
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def documents_dir():
    """Le vrai dossier Documents (il peut être déplacé sur un autre disque ou dans OneDrive)."""
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                p = os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0])
                if os.path.isdir(p):
                    return p
        except OSError:
            pass
    return os.path.join(os.path.expanduser("~"), "Documents")
