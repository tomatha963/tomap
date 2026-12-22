"""Moteur d'analyse de Tomap : parcourt un disque en lecture seule et agrège les tailles.

Deux temps :
1. un lecteur en C (native/tomapscan.c) liste les dossiers en parallèle, Python les classe au fur et à mesure ;
2. un seul passage, des feuilles vers la racine, additionne le tout.
"""
import gzip
import heapq
import json
import os
import re
import shutil
import stat
import threading
import time

import native
import paths
from rules import CATEGORIES, EXT_CATS, RULES_VERSION, classify_dir, classify_file, classify_path

IS_WIN = os.name == "nt"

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

KEEP_FILES_PER_DIR = 40       # fichiers gardés en détail par dossier (le reste est agrégé)
TOP_FILES = 5000              # classement global des plus gros fichiers
DUPE_MIN_SIZE = 2 * 1024 * 1024
MIX_MIN = 20 * 1024 * 1024    # composition par catégorie gardée pour les dossiers de plus de 20 Mo
HARDLINK_MIN = 128 * 1024     # dossier Windows : on vérifie les fichiers partagés au-delà de cette taille
SNAP_DIR_MIN = 1024 * 1024    # analyse enregistrée : dossiers et fichiers plus petits regroupés
SNAP_FILE_MIN = 256 * 1024
SNAP_VERSION = 2
OTHER = "Autres"

if IS_WIN:
    import ctypes
    from ctypes import wintypes
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _GetCompressedFileSizeW = _k32.GetCompressedFileSizeW
    _GetCompressedFileSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    _GetCompressedFileSizeW.restype = wintypes.DWORD

    def real_size(path, fallback):
        """Place réellement occupée sur le disque (fichiers creux ou compressés)."""
        hi = wintypes.DWORD(0)
        ctypes.set_last_error(0)
        lo = _GetCompressedFileSizeW(path, ctypes.byref(hi))
        if lo == 0xFFFFFFFF and ctypes.get_last_error() != 0:
            return fallback
        return (hi.value << 32) + lo

    def cluster_size(root):
        a, b, c, d = (wintypes.DWORD() for _ in range(4))
        drive = os.path.splitdrive(root)[0] + "\\"
        if _k32.GetDiskFreeSpaceW(drive, ctypes.byref(a), ctypes.byref(b), ctypes.byref(c), ctypes.byref(d)):
            return a.value * b.value or 4096
        return 4096

    def long_path(p):
        """Au-delà de 260 caractères, Windows exige le préfixe \\\\?\\ pour ouvrir un dossier."""
        if len(p) < 240 or p.startswith("\\\\?\\"):
            return p
        return "\\\\?\\UNC\\" + p[2:] if p.startswith("\\\\") else "\\\\?\\" + p
else:
    def real_size(path, fallback):
        try:
            return min(fallback, os.stat(path).st_blocks * 512)
        except (OSError, AttributeError):
            return fallback

    def cluster_size(root):
        return 4096

    def long_path(p):
        return p


def is_drive_root(p):
    return bool(re.fullmatch(r"[A-Za-z]:\\?", p)) or p == "/" or (not IS_WIN and os.path.ismount(p))


# ---------------------------------------------------------------- arbre
class Node:
    __slots__ = ("id", "name", "parent", "depth", "size", "nfiles", "ndirs", "children", "mix", "cat", "last",
                 "files", "other_size", "other_count", "denied", "more_count", "more_size")

    def __init__(self, nid, name, parent, depth, cat=None):
        self.id = nid
        self.name = name
        self.parent = parent
        self.depth = depth
        self.cat = cat           # catégorie du dossier lui-même (None = selon les fichiers)
        self.size = 0
        self.nfiles = 0
        self.ndirs = 0
        self.children = ()
        self.files = ()          # [(taille, nom, dernier changement)] les plus gros
        self.other_size = 0      # fichiers non détaillés
        self.other_count = 0
        self.more_count = 0      # petits dossiers non détaillés (analyse rouverte)
        self.more_size = 0
        self.denied = False
        self.mix = None          # {catégorie: taille} (gardé seulement pour les dossiers > 20 Mo)
        self.last = 0            # date du changement le plus récent à l'intérieur

    def path(self):
        parts = []
        n = self
        while n.parent is not None:
            parts.append(n.name)
            n = n.parent
        if not parts:
            return n.name
        sep = "\\" if "\\" in n.name else os.sep
        return n.name.rstrip("\\/") + sep + sep.join(reversed(parts))


class _Tally:
    """Compteurs tenus pendant la lecture."""
    __slots__ = ("files", "dirs", "bytes", "denied", "denied_paths", "links", "cloud_files", "cloud_bytes",
                 "sparse_files", "sparse_saved", "slack", "ext", "cat", "big", "hard", "buckets", "node")

    def __init__(self):
        self.files = self.dirs = self.bytes = self.denied = self.links = 0
        self.cloud_files = self.cloud_bytes = self.sparse_files = self.sparse_saved = self.slack = 0
        self.denied_paths = []
        self.ext = {}
        self.cat = {}
        self.big = []            # (taille, nom, dernier changement, catégorie, dossier)
        self.hard = []           # fichiers à plusieurs noms : comptés une seule fois, à la fin
        self.buckets = {}        # dossier de premier niveau -> octets (aperçu en direct)
        self.node = None         # dossier en cours


class Scan:
    def __init__(self, root_path, workers=None):
        self.root_path = root_path
        self.state = "idle"          # idle | running | finishing | done | cancelled | error
        self.error = None
        self.cancel = False
        self.started = None
        self.finished = None
        self.duration = 0
        self.restored = False        # rouverte depuis le disque
        self.workers = workers or 8
        self.engine = "natif"
        self.files = self.dirs = self.bytes = 0
        self.denied = self.links = 0
        self.denied_paths = []
        self.cloud_files = self.cloud_bytes = 0
        self.sparse_files = self.sparse_saved = 0
        self.hard_files = self.hard_saved = 0
        self.slack = 0
        self.nodes = []
        self.root = None
        self.ext = {}                # ext -> [taille, nombre]
        self.cat = {}                # cat -> [taille, nombre]
        self.big = []                # tous les fichiers >= 2 Mo : (taille, nom, dernier changement, cat, dossier)
        self.top = []
        self.dupes = None            # recherche de doublons liée à cette analyse
        self.since = None            # ce qui a changé depuis l'analyse précédente
        self.on_finish = None
        self.expected = None         # octets utilisés sur le disque (barre de progression)
        self._summary = None
        self._tallies = []
        if is_drive_root(root_path):
            try:
                self.expected = shutil.disk_usage(root_path).used
            except OSError:
                pass

    # -------------------------------------------------------------- lecture
    def start(self):
        t = threading.Thread(target=self.run, daemon=True)
        t.start()
        return t

    def run(self):
        self.state = "running"
        self.started = time.time()
        try:
            self._cluster = cluster_size(self.root_path)
            self._win_prefix = None
            if IS_WIN:
                self._win_prefix = os.environ.get("SystemRoot", r"C:\Windows").lower() + "\\"
            self.root = Node(0, self.root_path, None, 0, classify_path(self.root_path))
            self.nodes.append(self.root)
            self._walk()
            self.state = "finishing"
            self._roll_up()
            self.finished = time.time()
            self.duration = self.finished - self.started
            if self.on_finish and not self.cancel:
                try:
                    self.on_finish(self)     # historique : prêt avant que l'interface affiche les résultats
                except Exception:
                    pass
            self.summary()
            self.state = "cancelled" if self.cancel else "done"
        except Exception as exc:  # pragma: no cover
            self.error = repr(exc)
            self.finished = time.time()
            self.state = "error"

    def _walk(self):
        w = _Tally()
        self._tallies = [w]
        if native.library() is not None:
            return self._walk_native(w)
        # Secours en Python, un seul lecteur : plusieurs fils se gêneraient entre eux.
        self.engine = "python"
        stack = [(self.root, self.root_path, None)]
        while stack and not self.cancel:
            node, path, bucket = stack.pop()
            stack.extend(reversed(self._list(w, node, path, bucket)))

    def _walk_native(self, w):
        """Le lecteur en C liste les dossiers en parallèle ; ici on les classe au fur et à mesure."""
        self.engine = "natif"
        nodes, ext_stats, cat_stats, buckets, big = self.nodes, w.ext, w.cat, w.buckets, w.big
        lows = {0: self.root_path.lower().rstrip("\\/")}     # chemins en minuscules des dossiers dont on attend le contenu
        tops = {}                                            # numéro de dossier -> dossier de premier niveau
        splitext = os.path.splitext
        windir = os.environ.get("SystemRoot", r"C:\Windows") if IS_WIN else None
        for h, q, u, names in native.read_dirs(self.root_path, windir, self.workers, self._cluster, lambda: self.cancel):
            nid, flags, first, nsub, nfile, next_, nhard = h[1], h[2], h[3], h[4], h[5], h[6], h[7]
            node = nodes[nid]
            low = lows.pop(nid)
            w.node = node
            w.links += h[8]
            w.cloud_files += h[9]
            w.sparse_files += h[10]
            w.cloud_bytes += h[12]
            w.sparse_saved += h[13]
            w.slack += h[14]
            if flags & 1:
                node.denied = True
                w.denied += 1
                if len(w.denied_paths) < 300:
                    w.denied_paths.append(node.path())
            dir_cat = node.cat
            total = count = 0
            newest = h[11]
            mix = {}
            if nfile:
                files = []
                for j in range(nfile):
                    size, last, name = q[j], u[j], names[nsub + j]
                    nl = name.lower()
                    ext = splitext(nl)[1]
                    cat = classify_file(nl, ext, dir_cat)
                    if last > newest:
                        newest = last
                    total += size
                    files.append((size, name, last))
                    mix[cat] = mix.get(cat, 0) + size
                    s = ext_stats.get(ext)
                    if s is None:
                        ext_stats[ext] = [size, 1]
                    else:
                        s[0] += size
                        s[1] += 1
                    c = cat_stats.get(cat)
                    if c is None:
                        cat_stats[cat] = [size, 1]
                    else:
                        c[0] += size
                        c[1] += 1
                    if size >= DUPE_MIN_SIZE:
                        big.append((size, name, last, cat, node))
                count = nfile
                files.sort(reverse=True)
                if nfile > KEEP_FILES_PER_DIR:
                    kept = files[:KEEP_FILES_PER_DIR]
                    node.other_count = nfile - KEEP_FILES_PER_DIR
                    node.other_size = total - sum(f[0] for f in kept)
                    files = kept
                node.files = files
            for j in range(nfile, nfile + next_):         # petits fichiers, regroupés par extension
                size, n, ext = q[j], u[j], names[nsub + j]
                cat = dir_cat or EXT_CATS.get(ext, OTHER)
                total += size
                count += n
                node.other_count += n
                node.other_size += size
                mix[cat] = mix.get(cat, 0) + size
                s = ext_stats.setdefault(ext, [0, 0])
                s[0] += size
                s[1] += n
                c = cat_stats.setdefault(cat, [0, 0])
                c[0] += size
                c[1] += n
            if nhard:
                a, dev, sxs = nfile + next_, h[16], "winsxs" in low
                for j in range(a, a + nhard):
                    name = names[nsub + j]
                    nl = name.lower()
                    ext = splitext(nl)[1]
                    w.hard.append(((dev, q[j + nhard]), q[j], name, u[j], classify_file(nl, ext, dir_cat), ext, node, sxs))
            if count:
                node.size, node.nfiles, node.last, node.mix = total, count, newest, mix
                w.files += count
                w.bytes += total
            bucket = tops.pop(nid, None)
            if bucket is not None and total:
                buckets[bucket] = buckets.get(bucket, 0) + total
            if nsub:
                w.dirs += nsub
                depth = node.depth + 1
                made = []
                for j in range(nsub):
                    name = names[j]
                    p = low + os.sep + name.lower()
                    c = Node(first + j, name, node, depth, classify_dir(p, dir_cat))
                    made.append(c)
                    lows[first + j] = p
                    tops[first + j] = bucket if bucket is not None else c
                nodes.extend(made)
                node.children = made

    def _list(self, w, node, path, bucket):
        """Liste un dossier ; renvoie ses sous-dossiers à parcourir."""
        w.node = node
        dir_cat = node.cat
        try:
            it = os.scandir(long_path(path))
        except OSError:
            node.denied = True
            w.denied += 1
            if len(w.denied_paths) < 60:
                w.denied_paths.append(path)
            return ()
        base = path if path.endswith(("\\", "/")) else path + os.sep
        in_windows = self._win_prefix is not None and (base.lower().startswith(self._win_prefix))
        files, subdirs, mix = [], [], {}
        ext_stats, cat_stats, cluster = w.ext, w.cat, self._cluster
        total = newest = slack = 0
        S_ISDIR, S_ISREG, S_ISLNK, splitext = stat.S_ISDIR, stat.S_ISREG, stat.S_ISLNK, os.path.splitext
        with it:
            while True:
                try:
                    e = next(it)
                except StopIteration:
                    break
                except OSError:
                    break
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                mode = st.st_mode
                attrs = getattr(st, "st_file_attributes", 0)
                # Liens symboliques et jonctions : ignorés (sinon les mêmes fichiers seraient comptés deux fois).
                # Les fichiers OneDrive sont aussi des « reparse points » mais doivent, eux, être comptés.
                if S_ISLNK(mode) or (attrs & ATTR_REPARSE and getattr(st, "st_reparse_tag", 0) in (TAG_MOUNT_POINT, TAG_SYMLINK)):
                    w.links += 1
                    continue
                if S_ISDIR(mode):
                    subdirs.append(e.name)
                    continue
                if not S_ISREG(mode):
                    continue
                size = st.st_size
                name = e.name
                if attrs & CLOUD_MASK:       # OneDrive, « en ligne uniquement » : ne prend pas de place ici
                    w.cloud_files += 1
                    w.cloud_bytes += size
                    continue
                if attrs & (ATTR_SPARSE | ATTR_COMPRESSED):
                    real = real_size(long_path(base + name), size)
                    if real < size:
                        w.sparse_saved += size - real
                        w.sparse_files += 1
                        size = real
                nl = name.lower()
                ext = splitext(nl)[1]
                cat = classify_file(nl, ext, dir_cat)
                last = st.st_mtime
                if IS_WIN:       # un fichier copié garde son ancienne date : on retient son arrivée sur le disque
                    born = getattr(st, "st_birthtime", None) or st.st_ctime
                    if born > last:
                        last = born
                last = int(last)
                # Un même fichier peut avoir plusieurs noms (courant dans C:\Windows) : compté une seule fois.
                links = st.st_nlink
                if in_windows and size >= HARDLINK_MIN:
                    try:
                        full = os.stat(long_path(base + name), follow_symlinks=False)
                        links, ino, dev = full.st_nlink, full.st_ino, full.st_dev
                    except OSError:
                        links = 1
                elif links > 1:
                    ino, dev = st.st_ino, st.st_dev
                if links > 1:
                    w.hard.append(((dev, ino), size, name, last, cat, ext, node, "winsxs" in base.lower()))
                    continue
                if last > newest:
                    newest = last
                total += size
                if size > 700:       # en dessous, NTFS range le contenu avec la fiche du fichier
                    slack += -size % cluster
                files.append((size, name, last))
                mix[cat] = mix.get(cat, 0) + size
                s = ext_stats.get(ext)
                if s is None:
                    ext_stats[ext] = [size, 1]
                else:
                    s[0] += size
                    s[1] += 1
                c = cat_stats.get(cat)
                if c is None:
                    cat_stats[cat] = [size, 1]
                else:
                    c[0] += size
                    c[1] += 1
                if size >= DUPE_MIN_SIZE:
                    w.big.append((size, name, last, cat, node))
        if files:
            files.sort(reverse=True)
            node.size = total
            node.nfiles = len(files)
            node.last = newest
            node.mix = mix
            if len(files) > KEEP_FILES_PER_DIR:
                node.files = files[:KEEP_FILES_PER_DIR]
                node.other_count = len(files) - KEEP_FILES_PER_DIR
                node.other_size = total - sum(f[0] for f in node.files)
            else:
                node.files = files
            w.files += len(files)
            w.bytes += total
            w.slack += slack
        if not subdirs:
            if bucket is not None:
                w.buckets[bucket] = w.buckets.get(bucket, 0) + total
            return ()
        w.dirs += len(subdirs)
        depth = node.depth + 1
        low = base.lower()
        made = [Node(0, n, node, depth, classify_dir(low + n.lower(), dir_cat)) for n in subdirs]
        for i, c in enumerate(made, len(self.nodes)):     # un parent est toujours créé avant ses enfants : son numéro est plus petit
            c.id = i
        self.nodes.extend(made)
        node.children = made
        if bucket is not None:
            w.buckets[bucket] = w.buckets.get(bucket, 0) + total
            return [(c, base + c.name, bucket) for c in made]
        return [(c, base + c.name, c) for c in made]

    # -------------------------------------------------------------- agrégation
    def _roll_up(self):
        hard = []
        for w in self._tallies:
            for k in ("files", "dirs", "bytes", "denied", "links", "cloud_files", "cloud_bytes", "sparse_files", "sparse_saved", "slack"):
                setattr(self, k, getattr(self, k) + getattr(w, k))
            for src, dst in ((w.ext, self.ext), (w.cat, self.cat)):
                for k, (s, n) in src.items():
                    d = dst.setdefault(k, [0, 0])
                    d[0] += s
                    d[1] += n
            self.big.extend(w.big)
            self.denied_paths.extend(w.denied_paths)
            hard.extend(w.hard)
        self.denied_paths.sort(key=lambda p: (p.count("\\") + p.count("/"), p))
        self._place_hardlinks(hard)

        for n in reversed(self.nodes):       # enfants avant parents
            p = n.parent
            if p is not None:
                p.size += n.size
                p.nfiles += n.nfiles
                p.ndirs += 1 + n.ndirs
                if n.last > p.last:
                    p.last = n.last
                if n.mix:
                    if p.mix is None:
                        p.mix = dict(n.mix)
                    else:
                        m = p.mix
                        for k, v in n.mix.items():
                            m[k] = m.get(k, 0) + v
            if n.size < MIX_MIN:
                n.mix = None
            if len(n.children) > 1:
                n.children.sort(key=lambda c: c.size, reverse=True)
        self._build_top()
        self._tallies = []

    def _place_hardlinks(self, hard):
        """Garde un seul exemplaire de chaque fichier à plusieurs noms (de préférence hors de WinSxS)."""
        seen = {}
        for h in hard:
            k = h[0]
            cur = seen.get(k)
            if cur is None or (h[7], h[6].depth, h[2]) < (cur[7], cur[6].depth, cur[2]):
                if cur is not None:
                    self.hard_saved += h[1]
                    self.hard_files += 1
                seen[k] = h
            else:
                self.hard_saved += h[1]
                self.hard_files += 1
        for _, size, name, last, cat, ext, node, _x in seen.values():
            node.size += size
            node.nfiles += 1
            node.last = max(node.last, last)
            if node.mix is None:
                node.mix = {}
            node.mix[cat] = node.mix.get(cat, 0) + size
            fl = list(node.files)
            fl.append((size, name, last))
            fl.sort(reverse=True)
            if len(fl) > KEEP_FILES_PER_DIR:
                out = fl.pop()
                node.other_count += 1
                node.other_size += out[0]
            node.files = fl
            for d, k in ((self.ext, ext), (self.cat, cat)):
                e = d.setdefault(k, [0, 0])
                e[0] += size
                e[1] += 1
            if size >= DUPE_MIN_SIZE:
                self.big.append((size, name, last, cat, node))
            self.files += 1
            self.bytes += size

    def _build_top(self):
        key = lambda f: f[0]
        self.top = heapq.nlargest(TOP_FILES, self.big, key=key)
        if len(self.top) < TOP_FILES:
            small = ((s, n, l, classify_file(n.lower(), os.path.splitext(n.lower())[1], d.cat), d)
                     for d in self.nodes for s, n, l in d.files if s < DUPE_MIN_SIZE)
            self.top += heapq.nlargest(TOP_FILES - len(self.top), small, key=key)

    # -------------------------------------------------------------- vues
    def progress(self):
        ts = self._tallies
        if self.state in ("running", "finishing") and ts:
            g = lambda k: sum(getattr(t, k) for t in ts)
            files, dirs, byts, denied = g("files"), g("dirs"), g("bytes"), g("denied")
        else:
            files, dirs, byts, denied = self.files, self.dirs, self.bytes, self.denied
        el = (self.finished or time.time()) - self.started if self.started else 0
        pct = None
        if self.state == "finishing":
            pct = 99.0
        elif self.state != "running":
            pct = 100.0
        elif self.expected:
            pct = min(98.0, 100.0 * byts / self.expected)
        out = {"state": "running" if self.state == "finishing" else self.state, "finishing": self.state == "finishing",
               "root": self.root_path, "files": files, "dirs": dirs, "bytes": byts, "elapsed": el, "percent": pct,
               "denied": denied, "error": self.error, "current": next((t.node.path() for t in ts if t.node), ""),
               "live": [], "cats": []}
        if self.state == "running" and ts:
            top, cats = {}, {}
            for t in ts:
                for d, dst in ((t.buckets, top), (t.cat, cats)):
                    for _ in range(3):
                        try:
                            items = list(d.items())
                            break
                        except RuntimeError:     # modifié pendant la copie : on recommence
                            items = []
                    for k, v in items:
                        dst[k] = dst.get(k, 0) + (v if d is t.buckets else v[0])
            best = sorted(top.items(), key=lambda kv: -kv[1])[:14]
            out["live"] = [{"id": n.id, "name": n.name, "size": s, "cat": n.cat or OTHER} for n, s in best if s]
            out["cats"] = [[k, v] for k, v in sorted(cats.items(), key=lambda kv: -kv[1]) if v]
        return out

    @staticmethod
    def _mix(n, limit=6):
        if n.mix:
            return [[k, v] for k, v in sorted(n.mix.items(), key=lambda kv: -kv[1])[:limit] if v > 0]
        return [[n.cat or OTHER, n.size]] if n.size else []

    def _dominant(self, n):
        return max(n.mix.items(), key=lambda kv: kv[1])[0] if n.mix else (n.cat or OTHER)

    def node_json(self, nid):
        n = self.nodes[nid]
        anc = []
        p = n
        while p is not None:
            anc.append({"id": p.id, "name": p.name})
            p = p.parent
        anc.reverse()

        def file_cat(name, d):
            nl = name.lower()
            return classify_file(nl, os.path.splitext(nl)[1], d.cat)

        def inside(c):
            """Contenu dessiné dans un bloc de la carte : ses plus gros sous-dossiers et fichiers.
            Les dossiers qui n'en contiennent qu'un seul sont traversés (ex. Steam › steamapps › common)."""
            via = []
            while len(c.children) == 1 and not c.files and c.children[0].size >= c.size * .97 and len(via) < 8:
                c = c.children[0]
                via.append(c.name)
            out = [{"id": g.id, "name": g.name, "size": g.size, "cat": self._dominant(g), "last": g.last} for g in c.children[:24]]
            out += [{"name": f[1], "size": f[0], "cat": file_cat(f[1], c), "last": f[2]} for f in c.files[:12]]
            out = [k for k in out if k["size"] >= c.size * .004]
            out.sort(key=lambda k: k["size"], reverse=True)
            rest = c.size - sum(k["size"] for k in out)
            if rest > c.size * .004:
                out.append({"size": rest})
            return {"children": out, "via": via}

        ch = n.children[:80]
        more = n.children[80:]
        return {
            "id": n.id, "name": n.name, "path": n.path(), "size": n.size, "nfiles": n.nfiles, "ndirs": n.ndirs,
            "denied": n.denied, "ancestors": anc, "cat": self._dominant(n), "mix": self._mix(n), "last": n.last,
            "children": [{"id": c.id, "name": c.name, "size": c.size, "nfiles": c.nfiles, "ndirs": c.ndirs,
                          "denied": c.denied, "cat": self._dominant(c), "mix": self._mix(c), "last": c.last,
                          **(inside(c) if c.size >= n.size * .01 else {})} for c in ch],
            "more_dirs": {"count": len(more) + n.more_count, "size": sum(c.size for c in more) + n.more_size},
            "files": [{"name": f[1], "size": f[0], "last": f[2], "cat": file_cat(f[1], n)} for f in n.files],
            "other_files": {"count": n.other_count, "size": n.other_size},
        }

    def find(self, path):
        """Dossier de l'arbre correspondant à un chemin (None s'il n'est pas dans l'analyse)."""
        norm = lambda s: s.replace("/", "\\").rstrip("\\").lower()
        r, p = norm(self.root_path), norm(path)
        if p == r:
            return self.root
        if not p.startswith(r + "\\"):
            return None
        n = self.root
        for part in p[len(r) + 1:].split("\\"):
            n = next((c for c in n.children if c.name.lower() == part), None)
            if n is None:
                return None
        return n

    def search(self, query, limit=40):
        """Dossiers et fichiers dont le nom contient tous les mots tapés, les plus lourds d'abord."""
        words = [w for w in query.lower().split() if w]
        if not words:
            return {"dirs": [], "files": [], "total": 0}
        w0, rest = words[0], words[1:]

        def ok(name):
            nl = name.lower()
            return w0 in nl and all(w in nl for w in rest)
        dirs = [n for n in self.nodes if n.parent is not None and ok(n.name)]
        files = [(f[0], f[1], f[2], d) for d in self.nodes for f in d.files if ok(f[1])]
        exact = " ".join(words)
        best_d = heapq.nlargest(limit, dirs, key=lambda n: (n.name.lower() == exact, n.size))
        best_f = heapq.nlargest(limit, files, key=lambda f: f[0])
        return {
            "total": len(dirs) + len(files),
            "dirs": [{"id": n.id, "name": n.name, "path": n.path(), "size": n.size, "cat": self._dominant(n)} for n in best_d],
            "files": [{"name": nm, "path": self._join(d, nm), "size": s, "last": l, "dir": d.id,
                       "cat": classify_file(nm.lower(), os.path.splitext(nm.lower())[1], d.cat)} for s, nm, l, d in best_f],
        }

    @staticmethod
    def _join(node, name):
        p = node.path()
        sep = "\\" if "\\" in p else os.sep
        return p.rstrip("\\/") + sep + name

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
        cand = {n.id for n in out}

        def covered(n):
            tot = 0
            st = list(n.children)
            while st:
                c = st.pop()
                if c.size < threshold:
                    continue
                if c.id in cand:
                    tot += c.size
                else:
                    st.extend(c.children)
            return tot
        out = [n for n in out if covered(n) < 0.5 * n.size]
        out.sort(key=lambda n: n.size, reverse=True)

        def label(n):
            return (n.parent.name.rstrip("\\/") + " › " + n.name) if n.parent is not None and n.parent.parent is not None else n.name
        return [{"id": n.id, "name": label(n), "path": n.path(), "size": n.size, "nfiles": n.nfiles, "cat": self._dominant(n), "last": n.last}
                for n in out[:limit]]

    def summary(self):
        if self._summary is None:
            import insights
            stat_list = lambda d: sorted(({"name": k, "size": v[0], "count": v[1]} for k, v in d.items()), key=lambda x: x["size"], reverse=True)
            root = self.root
            exts = stat_list(self.ext)[:60]
            for e in exts:
                e["name"] = e["name"] or "(sans)"
            plan = insights.compute(self)
            self._summary = {
                "root": self.root_path, "is_drive": is_drive_root(self.root_path), "size": root.size if root else 0,
                "files": self.files, "dirs": self.dirs, "denied": self.denied, "denied_paths": self.denied_paths[:50],
                "links": self.links, "cloud_files": self.cloud_files, "cloud_bytes": self.cloud_bytes,
                "sparse_files": self.sparse_files, "sparse_saved": self.sparse_saved,
                "hard_files": self.hard_files, "hard_saved": self.hard_saved, "slack": self.slack,
                "categories": stat_list(self.cat), "extensions": exts,
                "top_level": [{"id": c.id, "name": c.name, "size": c.size, "nfiles": c.nfiles} for c in (root.children[:20] if root else [])],
                "hotspots": self.hotspots(), "plan": plan, "duration": self.duration, "time": self.finished,
            }
        out = dict(self._summary)
        out["restored"] = self.restored
        out["since"] = self.since
        out["partial"] = self.state == "cancelled"
        return out

    def top_files(self):
        dirs = {}

        def d(n):
            p = dirs.get(n.id)
            if p is None:
                p = dirs[n.id] = n.path()
            return p
        return [{"size": s, "name": n, "dir": d(node), "id": node.id, "last": l, "cat": c} for s, n, l, c, node in self.top]

    def big_files(self):
        """Fichiers d'au moins 2 Mo avec leur chemin complet (pour la recherche de doublons)."""
        return [(s, self._join(node, n), c, l) for s, n, l, c, node in self.big]

    def dir_sizes_for_history(self, max_depth=6, min_size=20 * 1024 * 1024):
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

    # -------------------------------------------------------------- analyse enregistrée
    def save_snapshot(self):
        """Enregistre l'essentiel de l'analyse pour pouvoir la rouvrir instantanément."""
        cats = {c: i for i, c in enumerate(CATEGORIES)}
        ci = lambda c: cats.get(c, -1)
        ids, rows = {}, []
        for n in self.nodes:
            if n.size < SNAP_DIR_MIN and n.depth > 1:
                continue
            ids[n.id] = len(rows)
            files = [f for f in n.files if f[0] >= SNAP_FILE_MIN]
            lost = [f for f in n.files if f[0] < SNAP_FILE_MIN]
            gone = [c for c in n.children if c.size < SNAP_DIR_MIN and c.depth > 1]
            rows.append([
                ids[n.parent.id] if n.parent is not None else -1, n.name, n.size, n.nfiles, n.ndirs, ci(n.cat), n.last, int(n.denied),
                n.other_count + len(lost), n.other_size + sum(f[0] for f in lost),
                n.more_count + len(gone), n.more_size + sum(c.size for c in gone),
                [[ci(k), v] for k, v in n.mix.items()] if n.mix else 0,
                [list(f) for f in files]])
        data = {
            "v": SNAP_VERSION, "rules": RULES_VERSION, "cats": CATEGORIES, "root": self.root_path, "time": self.finished, "duration": self.duration,
            "stats": {k: getattr(self, k) for k in _STATS}, "ext": dict(sorted(self.ext.items(), key=lambda kv: -kv[1][0])[:80]),
            "cat": self.cat, "since": self.since, "denied_paths": self.denied_paths[:50], "nodes": rows,
            "big": [[ids[node.id], n, s, l, ci(c)] for s, n, l, c, node in self.big if node.id in ids],
        }
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        paths.write_atomic(snapshot_path(self.root_path), gzip.compress(raw, 5))


_STATS = ("files", "dirs", "bytes", "denied", "links", "cloud_files", "cloud_bytes", "sparse_files", "sparse_saved", "hard_files", "hard_saved", "slack")


def snapshot_path(root):
    slug = re.sub(r"[^A-Za-z0-9]+", "_", root).strip("_") or "racine"
    return os.path.join(paths.app_dir("analyses"), slug[:120] + ".json.gz")


def snapshot_time(root):
    """Date de l'analyse enregistrée pour cet emplacement (None s'il n'y en a pas)."""
    try:
        return os.path.getmtime(snapshot_path(root))
    except OSError:
        return None


def load_snapshot(root):
    """Rouvre l'analyse enregistrée d'un disque ou d'un dossier. None si absente ou illisible."""
    try:
        with gzip.open(snapshot_path(root), "rb") as f:
            d = json.loads(f.read().decode("utf-8"))
        if d.get("v") != SNAP_VERSION or d["root"].lower() != root.lower():
            return None
        names = d["cats"]
        cat = lambda i: names[i] if i >= 0 else None
        s = Scan(d["root"])
        nodes = s.nodes
        for i, r in enumerate(d["nodes"]):
            parent = nodes[r[0]] if r[0] >= 0 else None
            n = Node(i, r[1], parent, parent.depth + 1 if parent else 0, cat(r[5]))
            n.size, n.nfiles, n.ndirs, n.last, n.denied = r[2], r[3], r[4], r[6], bool(r[7])
            n.other_count, n.other_size, n.more_count, n.more_size = r[8:12]
            n.mix = {names[k]: v for k, v in r[12]} if r[12] else None
            n.files = [tuple(f) for f in r[13]]
            if parent is not None:
                if parent.children == ():
                    parent.children = []
                parent.children.append(n)
            nodes.append(n)
        for n in nodes:
            if len(n.children) > 1:
                n.children.sort(key=lambda c: c.size, reverse=True)
        s.root = nodes[0]
        for k in _STATS:
            setattr(s, k, d["stats"].get(k, 0))
        s.ext, s.cat, s.since, s.denied_paths = d["ext"], d["cat"], d.get("since"), d["denied_paths"]
        s.big = [(b[2], b[1], b[3], cat(b[4]) or OTHER, nodes[b[0]]) for b in d["big"]]
        s.started, s.finished, s.duration = d["time"] - d["duration"], d["time"], d["duration"]
        s.restored = True
        s._build_top()
        s.summary()
        s.state = "done"
        return s
    except (OSError, ValueError, KeyError, IndexError, TypeError, EOFError):
        return None
