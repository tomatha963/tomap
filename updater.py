"""Mises à jour de Tomap depuis les versions publiées sur GitHub."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

REPO = "tomatha963/tomap"
API = "https://api.github.com/repos/%s/releases/latest" % REPO
UA = {"User-Agent": "Tomap-updater", "Accept": "application/vnd.github+json"}


def _base():
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def current_version():
    try:
        with open(os.path.join(_base(), "version.txt"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "0.0.0"


def _vt(v):
    parts = []
    for p in v.lstrip("vV").split("."):
        num = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(num) if num else 0)
    return tuple(parts + [0] * (3 - len(parts)))


def _sha(asset):
    """Empreinte du fichier publiée par GitHub (« sha256:… »)."""
    d = (asset or {}).get("digest") or ""
    return d[7:].lower() if d.startswith("sha256:") else None


def clean_leftovers():
    """Efface les dossiers temporaires que Tomap a lui-même créés pour ses mises à jour."""
    tmp = tempfile.gettempdir()
    try:
        for n in os.listdir(tmp):
            p = os.path.join(tmp, n)
            if n.startswith("tomap-maj-") and os.path.isdir(p) and time.time() - os.path.getmtime(p) > 3600:
                shutil.rmtree(p, ignore_errors=True)
    except OSError:
        pass


def is_frozen():
    return bool(getattr(sys, "frozen", False))


def clean_env():
    """Environnement pour relancer Tomap.exe depuis Tomap : sans les variables internes de PyInstaller,
    sinon le nouvel exe se croit le « processus enfant » de l'ancien (qui n'existe plus) et refuse de démarrer."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI", "_MEI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def build_script(pids, new_exe, target):
    """Script qui attend la fermeture de Tomap, remplace l'exe puis le relance.
    Construit ligne par ligne : les « %n% » du .bat ne doivent jamais passer par l'opérateur % de Python."""
    lines = ["@echo off", "chcp 65001 >nul"]
    for i, p in enumerate(pids):
        lines.append(":w%d" % i)
        lines.append('tasklist /FI "PID eq %d" 2>nul | find "%d" >nul && (ping -n 2 127.0.0.1 >nul & goto w%d)' % (p, p, i))
    lines += [
        "set n=0",
        ":retry",
        'move /y "' + new_exe + '" "' + target + '" >nul 2>nul && goto ok',
        "set /a n+=1",
        "if %n% lss 15 (ping -n 2 127.0.0.1 >nul & goto retry)",
        ":ok",
        'start "" "' + target + '"',
        '(goto) 2>nul & del "%~f0"',
    ]
    return "\r\n".join(lines) + "\r\n"


class Updater:
    def __init__(self):
        self.lock = threading.Lock()
        self.last_check = 0
        self.info = None          # dernière réponse de check()
        self.state = "idle"       # idle | downloading | ready | error
        self.done = 0
        self.total = 0
        self.error = None

    def check(self, force=False):
        with self.lock:
            if not force and self.info and time.time() - self.last_check < 3600:
                return self.info
        cur = current_version()
        try:
            req = urllib.request.Request(API, headers=UA)
            with urllib.request.urlopen(req, timeout=8) as r:
                data = json.loads(r.read().decode("utf-8"))
            tag = data.get("tag_name", "")
            asset = next((a for a in data.get("assets", []) if a.get("name", "").lower() == "tomap.exe"), None)
            info = {
                "current": cur, "latest": tag.lstrip("vV"), "notes": data.get("body") or "",
                "available": bool(asset) and _vt(tag) > _vt(cur),
                "url": asset["browser_download_url"] if asset else None,
                "size": asset.get("size") if asset else None,
                "sha256": _sha(asset),
                "page": data.get("html_url"), "can_install": is_frozen(), "ok": True,
            }
        except Exception as exc:  # pas d'Internet, dépôt vide, limite de l'API…
            info = {"current": cur, "available": False, "ok": False, "error": str(exc), "can_install": is_frozen()}
        with self.lock:
            self.info = info
            self.last_check = time.time()
        return info

    def progress(self):
        return {"state": self.state, "done": self.done, "total": self.total, "error": self.error}

    def install(self, on_quit):
        """Télécharge la nouvelle version, puis la met à la place de l'exe actuel et relance Tomap."""
        info = self.info or self.check(force=True)
        if not info.get("available") or not info.get("url"):
            raise RuntimeError("aucune mise à jour disponible")
        if not is_frozen() or os.name != "nt":
            raise RuntimeError("mise à jour automatique possible seulement depuis Tomap.exe")
        if self.state == "downloading":
            return
        self.state, self.done, self.total, self.error = "downloading", 0, info.get("size") or 0, None
        threading.Thread(target=self._run, args=(info, on_quit), daemon=True).start()

    def _run(self, info, on_quit):
        try:
            tmp = tempfile.mkdtemp(prefix="tomap-maj-")
            new_exe = os.path.join(tmp, "Tomap.exe")
            req = urllib.request.Request(info["url"], headers={"User-Agent": "Tomap-updater"})
            sha = hashlib.sha256()
            with urllib.request.urlopen(req, timeout=30) as r, open(new_exe, "wb") as f:
                self.total = int(r.headers.get("Content-Length") or self.total or 0)
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    sha.update(chunk)
                    self.done += len(chunk)
            if self.total and self.done != self.total:
                raise RuntimeError("téléchargement incomplet")
            if info.get("sha256") and sha.hexdigest() != info["sha256"]:
                raise RuntimeError("le fichier reçu ne correspond pas à celui publié")
            target = sys.executable
            pids = [os.getpid(), os.getppid()]   # l'exe « onefile » tourne en deux processus
            bat = os.path.join(tmp, "maj.bat")
            script = build_script(pids, new_exe, target)
            with open(bat, "w", encoding="utf-8") as f:
                f.write(script)
            # Console cachée partagée par cmd et ses commandes (tasklist, find…). Surtout pas DETACHED_PROCESS :
            # sans console, chaque commande ouvrait sa propre fenêtre noire.
            flags = 0x08000000 | 0x00000200   # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
            subprocess.Popen(["cmd", "/c", bat], creationflags=flags, close_fds=True, env=clean_env())
            self.state = "ready"
            time.sleep(1.2)            # laisse l'interface afficher « Redémarrage… »
            on_quit()
        except Exception as exc:
            self.state, self.error = "error", str(exc)
