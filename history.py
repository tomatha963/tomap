"""Historique des scans : sauvegarde un instantané et compare deux scans."""
import gzip
import json
import os
import re
import time


def data_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    d = os.path.join(base, "Tomap", "historique")
    os.makedirs(d, exist_ok=True)
    return d


def _slug(root):
    return re.sub(r"[^A-Za-z0-9]+", "_", root).strip("_") or "racine"


def save(scan, disk):
    snap = {
        "root": scan.root_path, "time": time.time(), "size": scan.root.size,
        "files": scan.files, "disk": disk,
        "categories": {k: v[0] for k, v in scan.cat.items()},
        "dirs": scan.dir_sizes_for_history(),
    }
    name = "%s__%s.json.gz" % (_slug(scan.root_path), time.strftime("%Y%m%d-%H%M%S"))
    path = os.path.join(data_dir(), name)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(snap, f)
    return name


def list_scans(root=None):
    out = []
    for fn in sorted(os.listdir(data_dir()), reverse=True):
        if not fn.endswith(".json.gz"):
            continue
        if root and not fn.startswith(_slug(root) + "__"):
            continue
        try:
            with gzip.open(os.path.join(data_dir(), fn), "rt", encoding="utf-8") as f:
                s = json.load(f)
            out.append({"id": fn, "root": s["root"], "time": s["time"], "size": s["size"],
                        "files": s.get("files"), "disk": s.get("disk")})
        except (OSError, ValueError, KeyError):
            continue
    return out


def load(fid):
    fid = os.path.basename(fid)
    with gzip.open(os.path.join(data_dir(), fid), "rt", encoding="utf-8") as f:
        return json.load(f)


def diff(old_id, new_id, limit=40):
    a, b = load(old_id), load(new_id)
    da, db = a["dirs"], b["dirs"]
    deltas = {}
    for p in set(da) | set(db):
        d = db.get(p, 0) - da.get(p, 0)
        if abs(d) >= 10 * 1024 * 1024:
            deltas[p] = d
    # On ne garde que les dossiers où le changement se produit vraiment :
    # on saute un dossier si un de ses sous-dossiers explique 80 % de sa variation.
    def parent(p):
        q = p.rstrip("\\/")
        i = max(q.rfind("\\"), q.rfind("/"))
        if i <= 0:
            return None
        par = q[:i]
        if len(par) == 2 and par[1] == ":":   # "C:" -> "C:\"
            par += "\\"
        return par

    children = {}
    for p in deltas:
        children.setdefault(parent(p), []).append(p)
    keep = []
    for p, d in deltas.items():
        same = sum(deltas[c] for c in children.get(p, []) if c != p and (deltas[c] > 0) == (d > 0))
        explained = abs(same) >= 0.8 * abs(d)
        if not explained:
            keep.append({"path": p, "delta": d, "before": da.get(p, 0), "after": db.get(p, 0),
                         "before_small": p not in da, "after_small": p not in db})
    grew = sorted((k for k in keep if k["delta"] > 0), key=lambda k: -k["delta"])[:limit]
    shrank = sorted((k for k in keep if k["delta"] < 0), key=lambda k: k["delta"])[:limit]
    cats = []
    for c in set(a["categories"]) | set(b["categories"]):
        cats.append({"name": c, "before": a["categories"].get(c, 0), "after": b["categories"].get(c, 0)})
    cats.sort(key=lambda c: -abs(c["after"] - c["before"]))
    return {"old": {"time": a["time"], "size": a["size"]}, "new": {"time": b["time"], "size": b["size"]},
            "grew": grew, "shrank": shrank, "categories": cats}
