"""Recherche de doublons (lecture seule) à partir de la liste des gros fichiers du scan."""
import hashlib
import os
import threading
import time

SAMPLE = 256 * 1024
FULL_HASH_MAX = 512 * 1024 * 1024    # au-delà : comparaison par échantillons (début / milieu / fin)
SKIP_CATS_DEFAULT = {"Windows & système", "Programmes", "Jeux", "Adobe & création", "Dev & code"}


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
    with open(path, "rb") as f:
        while True:
            if job.cancel:
                return None
            b = f.read(4 * 1024 * 1024)
            if not b:
                break
            h.update(b)
            job.hashed_bytes += len(b)
    return h.hexdigest()


class DupeJob:
    def __init__(self, big_files, include_all=False, min_size=2 * 1024 * 1024):
        self.include_all = include_all
        self.files = [f for f in big_files
                      if f[0] >= min_size and (include_all or f[2] not in SKIP_CATS_DEFAULT)]
        self.state = "idle"
        self.cancel = False
        self.step = ""
        self.done = 0
        self.total = 0
        self.hashed_bytes = 0
        self.groups = []
        self.error = None
        self.started = None
        self.finished = None

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        self.state = "running"
        self.started = time.time()
        try:
            by_size = {}
            for size, path, cat in self.files:
                by_size.setdefault(size, []).append((path, cat))
            cands = [(s, lst) for s, lst in by_size.items() if len(lst) > 1]
            self.step = "Comparaison rapide (échantillons)"
            self.total = sum(len(l) for _, l in cands)
            self.done = 0
            sampled = {}
            for size, lst in cands:
                for path, cat in lst:
                    if self.cancel:
                        raise InterruptedError
                    try:
                        k = _sample_hash(path, size)
                        sampled.setdefault((size, k), []).append((path, cat))
                    except OSError:
                        pass
                    self.done += 1
            groups = [(k[0], lst) for k, lst in sampled.items() if len(lst) > 1]

            self.step = "Vérification complète"
            self.total = sum(len(l) for s, l in groups if s <= FULL_HASH_MAX)
            self.done = 0
            result = []
            for size, lst in groups:
                if size > FULL_HASH_MAX:
                    result.append(self._group(size, lst, confirmed=False))
                    continue
                full = {}
                for path, cat in lst:
                    if self.cancel:
                        raise InterruptedError
                    try:
                        k = _full_hash(path, self)
                        if k:
                            full.setdefault(k, []).append((path, cat))
                    except OSError:
                        pass
                    self.done += 1
                for sub in full.values():
                    if len(sub) > 1:
                        result.append(self._group(size, sub, confirmed=True))
            result.sort(key=lambda g: g["wasted"], reverse=True)
            self.groups = result
            self.state = "done"
        except InterruptedError:
            self.state = "cancelled"
        except Exception as exc:  # pragma: no cover
            self.error = repr(exc)
            self.state = "error"
        self.finished = time.time()

    @staticmethod
    def _group(size, lst, confirmed):
        return {
            "size": size, "count": len(lst), "wasted": size * (len(lst) - 1),
            "confirmed": confirmed, "name": os.path.basename(lst[0][0]),
            "files": [{"path": p, "cat": c} for p, c in lst],
        }

    def progress(self):
        return {
            "state": self.state, "step": self.step, "done": self.done, "total": self.total,
            "candidates": len(self.files), "error": self.error,
            "groups": len(self.groups), "wasted": sum(g["wasted"] for g in self.groups),
            "elapsed": (self.finished or time.time()) - (self.started or time.time()),
        }

    def result(self, limit=400):
        return {"groups": self.groups[:limit], "total_groups": len(self.groups),
                "wasted": sum(g["wasted"] for g in self.groups), "include_all": self.include_all}
