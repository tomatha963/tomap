"""Historique des analyses : garde un résumé de chacune, les compare et estime la tendance."""
import gzip
import json
import os
import re
import time

import paths
from rules import RULES_VERSION

MB = 1024 * 1024
_meta = {}      # nom de fichier -> résumé (évite de relire tous les fichiers à chaque affichage)


def data_dir():
    return paths.app_dir("historique")


def _slug(root):
    return re.sub(r"[^A-Za-z0-9]+", "_", root).strip("_") or "racine"


def save(scan, disk):
    snap = {
        "root": scan.root_path, "time": scan.finished or time.time(), "size": scan.root.size, "files": scan.files, "disk": disk,
        "rules": RULES_VERSION, "categories": {k: v[0] for k, v in scan.cat.items()}, "dirs": scan.dir_sizes_for_history(),
    }
    name = "%s__%s.json.gz" % (_slug(scan.root_path), time.strftime("%Y%m%d-%H%M%S"))
    paths.write_atomic(os.path.join(data_dir(), name), gzip.compress(json.dumps(snap, ensure_ascii=False).encode("utf-8"), 6))
    return name


def list_scans(root=None):
    out = []
    folder = data_dir()
    for fn in sorted(os.listdir(folder), reverse=True):
        if not fn.endswith(".json.gz") or (root and not fn.startswith(_slug(root) + "__")):
            continue
        m = _meta.get(fn)
        if m is None:
            try:
                s = load(fn)
                m = {"id": fn, "root": s["root"], "time": s["time"], "size": s["size"], "files": s.get("files"), "disk": s.get("disk")}
            except (OSError, ValueError, KeyError, EOFError):
                continue
            _meta[fn] = m
        if root and m["root"].lower() != root.lower():
            continue
        out.append(m)
    out.sort(key=lambda m: -m["time"])
    return out


def load(fid):
    with gzip.open(os.path.join(data_dir(), os.path.basename(fid)), "rt", encoding="utf-8") as f:
        return json.load(f)


def _parent(p):
    q = p.rstrip("\\/")
    i = max(q.rfind("\\"), q.rfind("/"))
    if i < 0:
        return None
    par = q[:i]
    if len(par) == 2 and par[1] == ":":   # "C:" -> "C:\"
        par += "\\"
    return par or "/"


def diff(old_id, new_id, limit=40):
    a, b = load(old_id), load(new_id)
    if a["time"] > b["time"]:
        a, b = b, a
    da, db = a["dirs"], b["dirs"]
    deltas = {}
    for p in set(da) | set(db):
        d = db.get(p, 0) - da.get(p, 0)
        if abs(d) >= 10 * MB:
            deltas[p] = d
    # On ne garde que les dossiers où le changement se produit vraiment :
    # on saute un dossier si ses sous-dossiers expliquent 80 % de sa variation.
    children = {}
    for p in deltas:
        children.setdefault(_parent(p), []).append(p)
    keep = []
    for p, d in deltas.items():
        same = sum(deltas[c] for c in children.get(p, []) if c != p and (deltas[c] > 0) == (d > 0))
        if abs(same) < 0.8 * abs(d):
            keep.append({"path": p, "delta": d, "before": da.get(p, 0), "after": db.get(p, 0),
                         "before_small": p not in da, "after_small": p not in db})
    grew = sorted((k for k in keep if k["delta"] > 0), key=lambda k: -k["delta"])[:limit]
    shrank = sorted((k for k in keep if k["delta"] < 0), key=lambda k: k["delta"])[:limit]
    cats = [{"name": c, "before": a["categories"].get(c, 0), "after": b["categories"].get(c, 0)}
            for c in set(a["categories"]) | set(b["categories"])]
    cats.sort(key=lambda c: -abs(c["after"] - c["before"]))
    meta = lambda s: {"time": s["time"], "size": s["size"], "files": s.get("files"), "disk": s.get("disk"), "root": s["root"]}
    return {"old": meta(a), "new": meta(b), "grew": grew, "shrank": shrank, "categories": cats,
            "rules_changed": a.get("rules", 1) != b.get("rules", 1)}


def since_last(root):
    """Ce qui a changé entre les deux dernières analyses du même emplacement (None s'il n'y en a qu'une)."""
    scans = list_scans(root)
    if len(scans) < 2:
        return None
    d = diff(scans[1]["id"], scans[0]["id"], limit=8)
    used = lambda m: (m.get("disk") or {}).get("used") or m["size"]
    for k in ("grew", "shrank"):
        d[k] = [x for x in d[k] if x["path"].rstrip("\\/").lower() != root.rstrip("\\/").lower()]
    return {"time": d["old"]["time"], "delta": used(scans[0]) - used(scans[1]), "grew": d["grew"], "shrank": d["shrank"]}


def trend(scans, now=None):
    """Rythme de remplissage du disque, par régression sur les 90 derniers jours."""
    now = now or time.time()
    pts = [(s["time"], s["disk"]["used"]) for s in scans if (s.get("disk") or {}).get("used") and now - s["time"] < 90 * 86400]
    if len(pts) < 3 or max(p[0] for p in pts) - min(p[0] for p in pts) < 5 * 86400:
        return None
    n = len(pts)
    mt, mu = sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
    var = sum((t - mt) ** 2 for t, _ in pts)
    slope = sum((t - mt) * (u - mu) for t, u in pts) / var       # octets par seconde
    per_week = slope * 7 * 86400
    free = scans[0]["disk"]["free"]
    out = {"per_week": per_week, "days_left": None}
    if per_week > 200 * MB:
        days = free / (slope * 86400)
        if days < 730:
            out["days_left"] = days
    return out
