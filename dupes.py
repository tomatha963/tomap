"""Recherche de doublons (lecture seule) à partir de la liste des gros fichiers de l'analyse."""
import hashlib
import os
import threading
import time

SAMPLE = 256 * 1024
FULL_HASH_MAX = 512 * 1024 * 1024    # au-delà : comparaison par échantillons (début / milieu / fin)
SKIP_CATS_DEFAULT = {"Windows & système", "Programmes", "Jeux", "Adobe & création", "Dev & code", "Données d'applis", "Caches & temporaires", "Corbeille"}
TRANSIT = ("\\downloads\\", "\\téléchargements\\", "\\temp\\", "\\desktop\\", "\\bureau\\", "/downloads/", "/desktop/")


class Cancelled(Exception):
    pass


def _sample_hash(path, size):
    h = hashlib.blake2b(digest_size=16)
    h.update(str(size).encode())
    with open(path, "rb") as f:
        for off in (0, max(0, size // 2 - SAMPLE // 2), max(0, size - SAMPLE)):
            f.seek(off)
            h.update(f.read(SAMPLE))
    return h.hexdigest()


def _full_hash(path, job):
    h = hashlib.blake2b(digest_size=20)
    with open(path, "rb", buffering=0) as f:
        while True:
            if job.cancel:
                raise Cancelled
            b = f.read(4 * 1024 * 1024)
            if not b:
                break
            h.update(b)
            job.done_bytes += len(b)
    return h.hexdigest()


def keep_score(path, last):
    """Quel exemplaire garder ? Celui qui est rangé (pas dans un dossier de passage, pas « copie (2) »), puis le plus ancien."""
    p = path.lower()
    name = os.path.splitext(p.replace("\\", "/").rsplit("/", 1)[-1])[0]
    copy = name.endswith(")") and "(" in name[-5:] or "copie" in name or "copy" in name
    return (any(t in p for t in TRANSIT), copy, last or 0, len(p))


class DupeJob:
    def __init__(self, big_files, include_all=False, min_size=2 * 1024 * 1024):
        self.include_all = include_all
        self.files = [f for f in big_files if f[0] >= min_size and (include_all or f[2] not in SKIP_CATS_DEFAULT)]
        self.state = "idle"
        self.cancel = False
        self.step = ""
        self.done = 0
        self.total = 0
        self.done_bytes = 0
        self.total_bytes = 0
        self.groups = []
        self.error = None
        self.started = None
        self.finished = None

    def start(self):
        self.state = "running"
        self.started = time.time()
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        self.state = "running"
        self.started = self.started or time.time()
        try:
            self._run()
            self.state = "done"
        except Cancelled:
            self.state = "cancelled"
        except Exception as exc:  # pragma: no cover
            self.error = repr(exc)
            self.state = "error"
        self.finished = time.time()

    def _run(self):
        by_size = {}
        for size, path, cat, last in self.files:
            by_size.setdefault(size, []).append((path, cat, last))
        cands = [(s, lst) for s, lst in by_size.items() if len(lst) > 1]
        self.step = "Comparaison rapide"
        self.total = sum(len(l) for _, l in cands)
        sampled = {}
        for size, lst in cands:
            seen = set()
            for path, cat, last in lst:
                if self.cancel:
                    raise Cancelled
                self.done += 1
                try:
                    st = os.stat(path)
                    if st.st_size != size and not getattr(st, "st_file_attributes", 0) & 0xA00:
                        continue                     # modifié depuis l'analyse
                    inode = (st.st_dev, st.st_ino)
                    if st.st_ino and inode in seen:  # même fichier sous deux noms : rien à récupérer
                        continue
                    seen.add(inode)
                    sampled.setdefault((size, _sample_hash(path, size)), []).append((path, cat, last))
                except OSError:
                    pass
        groups = [(k[0], lst) for k, lst in sampled.items() if len(lst) > 1]

        self.step = "Vérification du contenu"
        full = [(s, l) for s, l in groups if s <= FULL_HASH_MAX]
        self.done, self.total = 0, sum(len(l) for _, l in full)
        self.total_bytes = sum(s * len(l) for s, l in full)
        result = [self._group(s, l, False) for s, l in groups if s > FULL_HASH_MAX]
        for size, lst in sorted(full, key=lambda g: -g[0]):
            same = {}
            for item in lst:
                try:
                    same.setdefault(_full_hash(item[0], self), []).append(item)
                except OSError:
                    pass
                self.done += 1
            result += [self._group(size, sub, True) for sub in same.values() if len(sub) > 1]
            self.groups = result       # permet d'afficher ce qui est déjà trouvé
        result.sort(key=lambda g: g["wasted"], reverse=True)
        self.groups = result

    @staticmethod
    def _group(size, lst, confirmed):
        lst = sorted(lst, key=lambda f: keep_score(f[0], f[2]))
        return {
            "size": size, "count": len(lst), "wasted": size * (len(lst) - 1), "confirmed": confirmed,
            "name": lst[0][0].replace("\\", "/").rsplit("/", 1)[-1], "cat": lst[0][1],
            "files": [{"path": p, "cat": c, "last": l, "keep": i == 0} for i, (p, c, l) in enumerate(lst)],
        }

    def progress(self):
        by = bool(self.total_bytes)
        return {
            "state": self.state, "step": self.step, "done": self.done, "total": self.total,
            "done_bytes": self.done_bytes, "total_bytes": self.total_bytes,
            "percent": 100.0 * self.done_bytes / self.total_bytes if by else 100.0 * self.done / self.total if self.total else 0,
            "candidates": len(self.files), "error": self.error, "groups": len(self.groups),
            "wasted": sum(g["wasted"] for g in list(self.groups)),
            "elapsed": (self.finished or time.time()) - (self.started or time.time()),
        }

    def result(self, limit=400):
        return {"state": self.state, "groups": self.groups[:limit], "total_groups": len(self.groups),
                "wasted": sum(g["wasted"] for g in self.groups), "include_all": self.include_all,
                "elapsed": (self.finished or time.time()) - (self.started or time.time())}
