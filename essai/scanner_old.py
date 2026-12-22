"""Moteur de scan de Tomap : parcourt un disque en lecture seule et agrège les tailles."""
import heapq
import os
import stat
import threading
import time

# Attributs de fichiers Windows
ATTR_REPARSE = 0x400          # lien symbolique / jonction : ignoré pour ne pas compter deux fois
ATTR_OFFLINE = 0x1000
ATTR_RECALL_OPEN = 0x40000    # fichier cloud (OneDrive...) non téléchargé
ATTR_RECALL_ACCESS = 0x400000
CLOUD_MASK = ATTR_OFFLINE | ATTR_RECALL_OPEN | ATTR_RECALL_ACCESS
TAG_MOUNT_POINT = 0xA0000003  # jonction / point de montage
TAG_SYMLINK = 0xA000000C
ATTR_SPARSE = 0x200           # fichier « creux » (ex. disques virtuels) : taille affichée >> taille réelle
ATTR_COMPRESSED = 0x800

if os.name == "nt":
    import ctypes
    from ctypes import wintypes
    _GetCompressedFileSizeW = ctypes.windll.kernel32.GetCompressedFileSizeW
    _GetCompressedFileSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    _GetCompressedFileSizeW.restype = wintypes.DWORD

    def real_size(path, fallback):
        """Place réellement occupée sur le disque (fichiers creux ou compressés)."""
        hi = wintypes.DWORD(0)
        lo = _GetCompressedFileSizeW(path, ctypes.byref(hi))
        if lo == 0xFFFFFFFF and ctypes.GetLastError() != 0:
            return fallback
        return (hi.value << 32) + lo
else:
    def real_size(path, fallback):
        try:
            return min(fallback, os.stat(path).st_blocks * 512)
        except (OSError, AttributeError):
            return fallback

KEEP_FILES_PER_DIR = 40       # fichiers gardés en détail par dossier (le reste est agrégé)
TOP_FILES = 1000              # classement global des plus gros fichiers
DUPE_MIN_SIZE = 2 * 1024 * 1024
MIX_MIN = 20 * 1024 * 1024    # composition par catégorie gardée pour les dossiers de plus de 20 Mo

# ---------------------------------------------------------------- catégories
CATEGORIES = [
    "Jeux", "Adobe & création", "Programmes", "Windows & système", "Corbeille",
    "Caches & temporaires", "Dev & code", "Vidéos", "Images", "Audio",
    "Archives & images disque", "Projets créatifs", "Documents", "Autres",
]

DIR_RULES = [  # (fragment de chemin en minuscules, catégorie) — le premier qui matche gagne
    ("\\$recycle.bin", "Corbeille"),
    ("/.trash", "Corbeille"),
    ("\\steamapps\\", "Jeux"), ("\\steamlibrary", "Jeux"), ("\\riot games", "Jeux"),
    ("\\epic games", "Jeux"), ("\\xboxgames", "Jeux"), ("\\ubisoft game launcher\\games", "Jeux"),
    ("\\ea games", "Jeux"), ("\\electronic arts", "Jeux"), ("\\gog galaxy\\games", "Jeux"),
    ("\\gog games", "Jeux"), ("\\battle.net", "Jeux"), ("\\blizzard", "Jeux"),
    ("\\curseforge", "Jeux"), ("\\.minecraft", "Jeux"), ("\\roblox", "Jeux"),
    ("\\rockstar games", "Jeux"), ("\\hoyoplay", "Jeux"), ("\\ankama", "Jeux"),
    ("\\windowsapps", "Programmes"),
    ("\\node_modules", "Dev & code"), ("\\.git\\", "Dev & code"), ("\\.venv", "Dev & code"),
    ("\\site-packages", "Dev & code"), ("\\.gradle", "Dev & code"), ("\\.nuget", "Dev & code"),
    ("\\.cache", "Caches & temporaires"), ("\\temp\\", "Caches & temporaires"), ("\\tmp\\", "Caches & temporaires"),
    ("\\cache", "Caches & temporaires"), ("\\crashdumps", "Caches & temporaires"),
    ("\\dxcache", "Caches & temporaires"), ("\\glcache", "Caches & temporaires"),
    ("\\shadercache", "Caches & temporaires"), ("\\media cache", "Caches & temporaires"),
    ("\\softwaredistribution\\download", "Caches & temporaires"),
    ("\\adobe\\", "Adobe & création"), ("\\maxon", "Adobe & création"),
    ("\\blender foundation", "Adobe & création"),
    ("\\program files", "Programmes"), ("\\appdata\\local\\programs", "Programmes"),
]
ROOT_RULES = [  # chemins qui commencent par...
    ("c:\\windows", "Windows & système"), ("c:\\programdata\\microsoft", "Windows & système"),
    ("c:\\system volume information", "Windows & système"), ("c:\\recovery", "Windows & système"),
]
SYSTEM_FILES = {"pagefile.sys", "hiberfil.sys", "swapfile.sys", "dumpstack.log", "memory.dmp"}

EXT_CATS = {}
for cat, exts in {
    "Vidéos": "mp4 mov mkv avi webm m4v mxf wmv flv mts m2ts ts vob prores",
    "Images": "jpg jpeg png gif bmp webp heic tif tiff raw cr2 cr3 nef arw dng svg ico exr hdr",
    "Audio": "mp3 wav flac aac ogg m4a wma aiff opus",
    "Archives & images disque": "zip rar 7z tar gz bz2 xz iso img dmg vhd vhdx cab msi",
    "Projets créatifs": "psd psb ai aep prproj indd blend c4d fbx obj max ma mb spp sbs xd fig kra clip",
    "Documents": "pdf doc docx xls xlsx ppt pptx odt ods txt md csv rtf epub",
    "Dev & code": "py js ts json pdb lib obj dll cs cpp h java class jar",
}.items():
    for e in exts.split():
        EXT_CATS["." + e] = cat


# Catégories héritées qu'un sous-dossier peut encore préciser
REFINABLE = {
    "Programmes": {"Jeux", "Adobe & création", "Caches & temporaires", "Dev & code"},
    "Adobe & création": {"Caches & temporaires"},
}


def classify_dir(path_lower, parent_cat):
    # Une catégorie héritée est définitive, sauf « Programmes » qu'un sous-dossier peut préciser
    # (ex. Program Files\Adobe -> Adobe, Program Files (x86)\Steam\steamapps -> Jeux).
    if parent_cat and parent_cat not in REFINABLE:
        return parent_cat
    p = path_lower.replace("/", "\\") + "\\"
    for prefix, cat in ROOT_RULES:
        if p.startswith(prefix + "\\"):
            return cat
    for frag, cat in DIR_RULES:
        if frag in p and (not parent_cat or cat in REFINABLE[parent_cat]):
            return cat
    return parent_cat


def classify_file(name_lower, ext, dir_cat):
    if dir_cat:
        return dir_cat
    if name_lower in SYSTEM_FILES:
        return "Windows & système"
    return EXT_CATS.get(ext, "Autres")


# ---------------------------------------------------------------- arbre
class Node:
    __slots__ = ("id", "name", "parent", "size", "nfiles", "ndirs", "children", "mix",
                 "files", "other_size", "other_count", "denied", "depth")

    def __init__(self, nid, name, parent, depth):
        self.id = nid
        self.name = name
        self.parent = parent
        self.depth = depth
        self.size = 0
        self.nfiles = 0
        self.ndirs = 0
        self.children = []
        self.files = []          # [(taille, nom, mtime)] les plus gros
        self.other_size = 0      # fichiers non détaillés
        self.other_count = 0
        self.denied = False
        self.mix = None          # {catégorie: taille} (gardé seulement pour les dossiers > 20 Mo)

    def path(self):
        parts = []
        n = self
        while n.parent is not None:
            parts.append(n.name)
            n = n.parent
        parts.append(n.name)
        parts.reverse()
        return os.path.join(*parts) if len(parts) > 1 else parts[0]


class Scan:
    def __init__(self, root_path):
        self.root_path = root_path
        self.state = "idle"          # idle | running | done | cancelled | error
        self.error = None
        self.cancel = False
        self.started = None
        self.finished = None
        self.files = 0
        self.dirs = 0
        self.bytes = 0
        self.current = ""
        self.denied = 0
        self.denied_paths = []
        self.links = 0
        self.cloud_files = 0
        self.cloud_bytes = 0
        self.sparse_files = 0
        self.sparse_saved = 0
        self.nodes = []
        self.root = None
        self.top = []                # heap (taille, chemin, mtime, cat)
        self.ext = {}                # ext -> [taille, nombre]
        self.cat = {}                # cat -> [taille, nombre]
        self.big = []                # (taille, chemin, cat) pour les doublons
        self.expected = None         # octets utilisés sur le disque (pour la barre de progression)
        try:
            import shutil
            u = shutil.disk_usage(root_path)
            self.expected = u.used
        except OSError:
            pass
        self._tick = 0

    # -------------------------------------------------------------- run
    def start(self):
        old = threading.stack_size()
        try:
            threading.stack_size(256 * 1024 * 1024)   # récursion profonde sans risque
        except (ValueError, RuntimeError):
            pass
        t = threading.Thread(target=self.run, daemon=True)
        t.start()
        try:
            threading.stack_size(old)
        except (ValueError, RuntimeError):
            pass
        return t

    def run(self):
        import sys
        sys.setrecursionlimit(10000)
        self.state = "running"
        self.started = time.time()
        try:
            self.root = self._new_node(self.root_path, None, 0)
            self._scan(self.root, self.root_path, None)
            self.state = "cancelled" if self.cancel else "done"
        except Exception as exc:  # pragma: no cover
            self.error = repr(exc)
            self.state = "error"
        self.finished = time.time()
        self.current = ""

    def _new_node(self, name, parent, depth):
        n = Node(len(self.nodes), name, parent, depth)
        self.nodes.append(n)
        return n

    def _scan(self, node, path, parent_cat):
        """Parcourt un dossier ; renvoie sa composition {catégorie: taille}."""
        if self.cancel:
            return {}
        dir_cat = classify_dir(path.lower(), parent_cat)
        try:
            it = os.scandir(path)
        except OSError:
            node.denied = True
            self.denied += 1
            if len(self.denied_paths) < 300:
                self.denied_paths.append(path)
            return {}
        files = []
        subdirs = []
        mix = {}
        with it:
            while True:
                try:
                    e = next(it)
                except StopIteration:
                    break
                except OSError:
                    continue
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                attrs = getattr(st, "st_file_attributes", 0)
                # Liens symboliques et jonctions : ignorés (sinon les mêmes fichiers seraient comptés deux fois).
                # Les fichiers OneDrive sont aussi des « reparse points » mais doivent, eux, être comptés.
                tag = getattr(st, "st_reparse_tag", 0)
                is_link = stat.S_ISLNK(st.st_mode) or tag in (TAG_MOUNT_POINT, TAG_SYMLINK)
                if not is_link and attrs & ATTR_REPARSE and stat.S_ISDIR(st.st_mode):
                    try:
                        is_link = e.is_junction() if hasattr(e, "is_junction") else False
                    except OSError:
                        is_link = False
                if is_link:
                    self.links += 1
                    continue
                if stat.S_ISDIR(st.st_mode):
                    subdirs.append(e)
                    continue
                if not stat.S_ISREG(st.st_mode):
                    continue
                size = st.st_size
                if attrs & (ATTR_SPARSE | ATTR_COMPRESSED):
                    real = real_size(e.path, size)
                    if real < size:
                        self.sparse_saved += size - real
                        self.sparse_files += 1
                        size = real
                if attrs & CLOUD_MASK:
                    self.cloud_files += 1
                    self.cloud_bytes += size
                    continue
                name = e.name
                nl = name.lower()
                ext = os.path.splitext(nl)[1]
                cat = classify_file(nl, ext, dir_cat)
                mtime = st.st_mtime
                files.append((size, name, mtime))
                mix[cat] = mix.get(cat, 0) + size
                s = self.ext.get(ext or "(sans)")
                if s is None:
                    self.ext[ext or "(sans)"] = [size, 1]
                else:
                    s[0] += size
                    s[1] += 1
                c = self.cat.get(cat)
                if c is None:
                    self.cat[cat] = [size, 1]
                else:
                    c[0] += size
                    c[1] += 1
                if size >= DUPE_MIN_SIZE or len(self.top) < TOP_FILES:
                    full = e.path
                    if len(self.top) < TOP_FILES:
                        heapq.heappush(self.top, (size, full, mtime, cat))
                    elif size > self.top[0][0]:
                        heapq.heapreplace(self.top, (size, full, mtime, cat))
                    if size >= DUPE_MIN_SIZE:
                        self.big.append((size, full, cat))
                self.files += 1
                self.bytes += size
        self._tick += 1
        if self._tick % 50 == 0:
            self.current = path

        for e in subdirs:
            if self.cancel:
                return mix
            child = self._new_node(e.name, node, node.depth + 1)
            node.children.append(child)
            self.dirs += 1
            cm = self._scan(child, e.path, dir_cat)
            for k, v in cm.items():
                mix[k] = mix.get(k, 0) + v
            node.size += child.size
            node.nfiles += child.nfiles
            node.ndirs += 1 + child.ndirs
            if child.denied and child.size == 0:
                pass

        files.sort(reverse=True)
        total = 0
        for f in files:
            total += f[0]
        node.size += total
        node.nfiles += len(files)
        node.files = files[:KEEP_FILES_PER_DIR]
        rest = files[KEEP_FILES_PER_DIR:]
        node.other_count = len(rest)
        node.other_size = total - sum(f[0] for f in node.files)
        node.children.sort(key=lambda n: n.size, reverse=True)
        if node.size >= MIX_MIN:
            node.mix = mix
        return mix

    # -------------------------------------------------------------- vues
    def progress(self):
        el = (self.finished or time.time()) - self.started if self.started else 0
        pct = None
        if self.expected:
            pct = min(99.0, 100.0 * self.bytes / self.expected) if self.state == "running" else 100.0
        return {
            "state": self.state, "root": self.root_path, "files": self.files, "dirs": self.dirs,
            "bytes": self.bytes, "current": self.current, "elapsed": el, "percent": pct,
            "denied": self.denied, "error": self.error,
        }

    def node_json(self, nid, grand=True):
        n = self.nodes[nid]
        anc = []
        p = n
        while p is not None:
            anc.append({"id": p.id, "name": p.name})
            p = p.parent
        anc.reverse()

        base_cat = None
        q = n
        chain = []
        while q is not None:
            chain.append(q)
            q = q.parent
        for q in reversed(chain):
            base_cat = classify_dir(q.path().lower(), base_cat)

        def mix_of(x, fallback):
            if x.mix:
                items = sorted(x.mix.items(), key=lambda kv: -kv[1])
                return [[k, v] for k, v in items[:6] if v > 0]
            return [[fallback, x.size]] if x.size else []

        def child_entry(c, with_kids):
            d = {"id": c.id, "name": c.name, "size": c.size, "nfiles": c.nfiles,
                 "ndirs": c.ndirs, "denied": c.denied, "has_children": bool(c.children),
                 "cat": classify_dir(c.path().lower(), base_cat) or "Autres"}
            d["mix"] = mix_of(c, d["cat"])
            if with_kids:
                ccat = classify_dir(c.path().lower(), base_cat)
                kids = []
                for g in c.children[:25]:
                    gcat = classify_dir(g.path().lower(), ccat) or "Autres"
                    gm = mix_of(g, gcat)
                    kids.append({"id": g.id, "name": g.name, "size": g.size, "type": "dir",
                                 "cat": gm[0][0] if gm else gcat})
                rest_dirs = sum(g.size for g in c.children[25:])
                for f in c.files[:10]:
                    fl = f[1].lower()
                    kids.append({"name": f[1], "size": f[0], "type": "file",
                                 "cat": classify_file(fl, os.path.splitext(fl)[1], ccat)})
                rest = c.size - sum(k["size"] for k in kids)
                if rest > 0:
                    kids.append({"name": "(autres)", "size": rest, "type": "other"})
                kids.sort(key=lambda k: k["size"], reverse=True)
                d["children"] = kids
                del rest_dirs
            return d

        children = [child_entry(c, grand) for c in n.children[:60]]
        more_dirs = n.children[60:]
        return {
            "id": n.id, "name": n.name, "path": n.path(), "size": n.size, "nfiles": n.nfiles,
            "ndirs": n.ndirs, "denied": n.denied, "ancestors": anc,
            "children": children,
            "more_dirs": {"count": len(more_dirs), "size": sum(c.size for c in more_dirs)},
            "cat": base_cat or "Autres",
            "mix": mix_of(n, base_cat or "Autres"),
            "files": [{"name": f[1], "size": f[0], "mtime": f[2],
                       "cat": classify_file(f[1].lower(), os.path.splitext(f[1].lower())[1], base_cat)}
                      for f in n.files],
            "other_files": {"count": n.other_count, "size": n.other_size},
        }

    def hotspots(self, limit=30):
        """Dossiers lourds « finaux » : gros, et dont aucun sous-dossier ne concentre l'essentiel."""
        if not self.root or not self.root.size:
            return []
        threshold = max(self.root.size * 0.005, 200 * 1024 * 1024)
        out = []
        stack = [self.root]
        while stack:
            n = stack.pop()
            if n.size < threshold:
                continue
            dominant = n.children and n.children[0].size >= 0.6 * n.size
            if not dominant and n is not self.root:
                out.append(n)
            stack.extend(c for c in n.children if c.size >= threshold)
        cand = set(id(n) for n in out)
        def covered(n):
            tot = 0
            st = list(n.children)
            while st:
                c = st.pop()
                if id(c) in cand:
                    tot += c.size
                else:
                    st.extend(c.children)
            return tot
        out = [n for n in out if covered(n) < 0.5 * n.size]
        out.sort(key=lambda n: n.size, reverse=True)
        def label(n):
            return (n.parent.name.rstrip("\\/") + " › " + n.name) if n.parent is not None and n.parent.parent is not None else n.name
        return [{"id": n.id, "name": label(n), "path": n.path(), "size": n.size,
                 "nfiles": n.nfiles, "cat": (max(n.mix.items(), key=lambda kv: kv[1])[0] if n.mix else self._cat_of(n))}
                for n in out[:limit]]

    def _cat_of(self, n):
        chain = []
        while n is not None:
            chain.append(n)
            n = n.parent
        cat = None
        for q in reversed(chain):
            cat = classify_dir(q.path().lower(), cat)
        return cat or "Autres"

    def insights(self, min_size=150 * 1024 * 1024):
        """Repère les dossiers connus qu'on peut souvent alléger (lecture seule : on ne fait que les montrer)."""
        found = {}
        for n in self.nodes:
            nm = n.name.lower()
            p = n.parent
            pn = p.name.lower() if p is not None else ""
            gp = p.parent.name.lower() if p is not None and p.parent is not None else ""
            key = None
            if nm in ("downloads", "téléchargements") and gp == "users":
                key = "downloads"
            elif nm in ("desktop", "bureau") and gp == "users":
                key = "desktop"
            elif nm == "temp" and pn == "local":
                key = "temp"
            elif nm == "temp" and pn == "windows":
                key = "temp"
            elif nm in ("media cache files", "media cache"):
                key = "adobe_cache"
            elif nm == "windows.old" and n.depth == 1:
                key = "winold"
            elif nm == "download" and pn == "softwaredistribution":
                key = "winupdate"
            elif nm in ("dxcache", "glcache", "nv_cache", "d3dscache"):
                key = "gpu_cache"
            elif nm == "$recycle.bin" and n.depth == 1:
                key = "recycle"
            elif nm in ("cache", "code cache", "cache_data") and (pn == "default" or gp == "default"):
                key = "browser_cache"
            elif nm == "crashdumps":
                key = "dumps"
            if key is None:
                continue
            # ne pas compter deux fois un dossier imbriqué dans un autre de la même clé
            q, nested = p, False
            while q is not None:
                if q.id in found.get(key, {}).get("ids", ()):
                    nested = True
                    break
                q = q.parent
            if nested:
                continue
            f = found.setdefault(key, {"key": key, "size": 0, "nfiles": 0, "ids": set(), "main": None})
            f["size"] += n.size
            f["nfiles"] += n.nfiles
            f["ids"].add(n.id)
            if f["main"] is None or n.size > f["main"].size:
                f["main"] = n
        out = []
        for f in found.values():
            if f["size"] < min_size:
                continue
            m = f["main"]
            out.append({"key": f["key"], "size": f["size"], "nfiles": f["nfiles"], "count": len(f["ids"]),
                        "id": m.id, "path": m.path()})
        out.sort(key=lambda d: d["size"], reverse=True)
        return out

    def summary(self):
        cats = sorted(({"name": k, "size": v[0], "count": v[1]} for k, v in self.cat.items()),
                      key=lambda d: d["size"], reverse=True)
        exts = sorted(({"name": k, "size": v[0], "count": v[1]} for k, v in self.ext.items()),
                      key=lambda d: d["size"], reverse=True)[:60]
        root = self.root
        return {
            "root": self.root_path, "root_id": 0, "size": root.size if root else 0,
            "files": self.files, "dirs": self.dirs, "denied": self.denied,
            "denied_paths": self.denied_paths[:50], "links": self.links,
            "cloud_files": self.cloud_files, "cloud_bytes": self.cloud_bytes,
            "sparse_files": self.sparse_files, "sparse_saved": self.sparse_saved,
            "categories": cats, "extensions": exts,
            "top_level": [{"id": c.id, "name": c.name, "size": c.size, "nfiles": c.nfiles}
                          for c in (root.children[:20] if root else [])],
            "hotspots": self.hotspots(),
            "insights": self.insights(),
            "duration": (self.finished or time.time()) - (self.started or time.time()),
        }

    def top_files(self):
        return [{"size": s, "path": p, "name": os.path.basename(p), "dir": os.path.dirname(p),
                 "mtime": m, "cat": c} for s, p, m, c in sorted(self.top, reverse=True)]

    def dir_sizes_for_history(self, max_depth=5, min_size=20 * 1024 * 1024):
        out = {}
        stack = [self.root] if self.root else []
        while stack:
            n = stack.pop()
            if n.size < min_size:
                continue
            out[n.path()] = n.size
            if n.depth < max_depth:
                stack.extend(n.children)
        return out
