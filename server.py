"""Serveur local (127.0.0.1 uniquement) qui alimente l'interface de Tomap."""
import json
import os
import shutil
import string
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import checkup
import history
import report
from updater import Updater
from dupes import DupeJob
from scanner import Scan

IS_WIN = os.name == "nt"


def resource_dir():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "web")


def list_drives():
    drives = []
    if IS_WIN:
        import ctypes
        k32 = ctypes.windll.kernel32
        mask = k32.GetLogicalDrives()
        types = {2: "Amovible", 3: "Disque", 4: "Réseau", 5: "CD/DVD", 6: "RAM"}
        for i, letter in enumerate(string.ascii_uppercase):
            if not mask & (1 << i):
                continue
            root = letter + ":\\"
            dtype = k32.GetDriveTypeW(root)
            if dtype not in (2, 3, 4, 6):
                continue
            label = ctypes.create_unicode_buffer(261)
            fs = ctypes.create_unicode_buffer(261)
            k32.GetVolumeInformationW(root, label, 261, None, None, None, fs, 261)
            try:
                u = shutil.disk_usage(root)
            except OSError:
                continue
            drives.append({"root": root, "label": label.value, "fs": fs.value,
                           "type": types.get(dtype, ""), "total": u.total, "used": u.used,
                           "free": u.free, "system": root.upper() == (os.environ.get("SystemDrive", "C:") + "\\").upper()})
    else:
        for root in ["/"] + [os.path.join("/mnt", d) for d in (os.listdir("/mnt") if os.path.isdir("/mnt") else [])]:
            try:
                u = shutil.disk_usage(root)
                drives.append({"root": root, "label": "", "fs": "", "type": "Disque", "total": u.total,
                               "used": u.used, "free": u.free, "system": root == "/"})
            except OSError:
                pass
    return drives


def disk_info(root):
    try:
        u = shutil.disk_usage(root)
        return {"total": u.total, "used": u.used, "free": u.free}
    except OSError:
        return None


class State:
    updater = Updater()
    scan = None
    dupes = None
    history_saved = None
    checkup = None
    recorder = None
    lock = threading.Lock()
    quit_event = threading.Event()


def _watch_scan(scan):
    while scan.state == "running":
        time.sleep(0.5)
    if scan.state == "done" and scan.root is not None:
        try:
            State.history_saved = history.save(scan, disk_info(scan.root_path))
        except OSError:
            State.history_saved = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _static(self, rel):
        rel = rel.lstrip("/") or "index.html"
        path = os.path.normpath(os.path.join(resource_dir(), rel))
        if not path.startswith(resource_dir()) or not os.path.isfile(path):
            self.send_error(404)
            return
        ctype = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
                 ".png": "image/png", ".ico": "image/x-icon"}.get(os.path.splitext(path)[1], "application/octet-stream")
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        p = u.path
        if not p.startswith("/api/"):
            return self._static(p)
        s = State.scan
        try:
            if p == "/api/version":
                return self._json({"current": __import__("updater").current_version()})
            if p == "/api/update/check":
                return self._json(State.updater.check(force=q.get("force") == "1"))
            if p == "/api/update/progress":
                return self._json(State.updater.progress())
            if p == "/api/drives":
                return self._json(list_drives())
            if p == "/api/progress":
                return self._json(s.progress() if s else {"state": "none"})
            if p == "/api/summary":
                if not s or not s.root:
                    return self._json({"error": "aucun scan"}, 404)
                out = s.summary()
                out["disk"] = disk_info(s.root_path)
                return self._json(out)
            if p == "/api/node":
                return self._json(s.node_json(int(q.get("id", 0))))
            if p == "/api/top":
                return self._json(s.top_files())
            if p == "/api/dupes/progress":
                return self._json(State.dupes.progress() if State.dupes else {"state": "none"})
            if p == "/api/dupes/result":
                return self._json(State.dupes.result() if State.dupes else {"groups": []})
            if p == "/api/checkup/status":
                return self._json({"admin": checkup.is_admin(), "windows": IS_WIN, "psutil": checkup.psutil is not None,
                                   "has_result": bool(State.checkup and State.checkup.state == "done"),
                                   "recording": bool(State.recorder and State.recorder.state == "running")})
            if p == "/api/checkup/progress":
                return self._json(State.checkup.progress() if State.checkup else {"state": "none"})
            if p == "/api/checkup/result":
                return self._json(State.checkup.result() if State.checkup else {"state": "none"})
            if p == "/api/checkup/record/progress":
                if not State.recorder:
                    return self._json({"state": "none"})
                return self._json(State.recorder.progress(int(q.get("since", 0))))
            if p == "/api/checkup/record/result":
                r = State.recorder
                if not r or r.state == "running":
                    return self._json({"state": r.state if r else "none"})
                return self._json({"state": r.state, "summary": r.summary(), "samples": r.samples, "disk_names": r.disk_names, "error": r.error})
            if p == "/api/history":
                return self._json(history.list_scans(q.get("root")))
            if p == "/api/history/diff":
                return self._json(history.diff(q["old"], q["new"]))
        except Exception as exc:
            return self._json({"error": repr(exc)}, 500)
        self.send_error(404)

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        p = u.path
        if p == "/api/scan":
            root = body.get("root")
            if not root or not os.path.isdir(root):
                return self._json({"error": "dossier introuvable"}, 400)
            with State.lock:
                if State.scan and State.scan.state == "running":
                    State.scan.cancel = True
                if State.dupes and State.dupes.state == "running":
                    State.dupes.cancel = True
                State.dupes = None
                State.scan = Scan(root)
                State.scan.start()
                threading.Thread(target=_watch_scan, args=(State.scan,), daemon=True).start()
            return self._json({"ok": True})
        if p == "/api/scan/cancel":
            if State.scan:
                State.scan.cancel = True
            return self._json({"ok": True})
        if p == "/api/dupes":
            if not State.scan or State.scan.state != "done":
                return self._json({"error": "termine d'abord un scan"}, 400)
            if State.dupes and State.dupes.state == "running":
                State.dupes.cancel = True
            State.dupes = DupeJob(State.scan.big, include_all=bool(body.get("include_all")))
            State.dupes.start()
            return self._json({"ok": True})
        if p == "/api/dupes/cancel":
            if State.dupes:
                State.dupes.cancel = True
            return self._json({"ok": True})
        if p == "/api/reveal":
            # Ouvre l'Explorateur sur l'élément (aucune modification de fichier)
            path = body.get("path", "")
            if os.path.exists(path):
                if IS_WIN:
                    if os.path.isdir(path):
                        subprocess.Popen(["explorer", path])
                    else:
                        subprocess.Popen(["explorer", "/select,", path])
                return self._json({"ok": True})
            return self._json({"error": "introuvable"}, 404)
        if p == "/api/export":
            if not State.scan or State.scan.root is None or State.scan.state == "running":
                return self._json({"error": "termine d'abord une analyse"}, 400)
            text = report.build(State.scan, disk_info(State.scan.root_path), State.dupes)
            try:
                path = report.save(text, State.scan.root_path)
            except OSError:
                path = None
            if path and body.get("reveal") and IS_WIN:
                subprocess.Popen(["explorer", "/select,", path])
            return self._json({"ok": True, "path": path, "text": text, "chars": len(text)})
        if p == "/api/checkup":
            if State.checkup and State.checkup.state == "running":
                return self._json({"ok": True})
            State.checkup = checkup.CheckupJob()
            State.checkup.start()
            return self._json({"ok": True})
        if p == "/api/checkup/record":
            if State.recorder and State.recorder.state == "running":
                State.recorder.stop()
            names = {}
            if State.checkup and State.checkup.state == "done":
                for x in checkup.as_list(State.checkup.data.get("disks")):
                    lt = ", ".join(checkup.as_list(x.get("letters")))
                    names["PhysicalDrive%s" % x.get("id")] = (x.get("name") or "Disque %s" % x.get("id")) + (" (%s)" % lt if lt else "")
            State.recorder = checkup.Recorder(body.get("seconds", 180), names)
            State.recorder.start()
            return self._json({"ok": True, "seconds": State.recorder.seconds})
        if p == "/api/checkup/record/stop":
            if State.recorder:
                State.recorder.stop()
            return self._json({"ok": True})
        if p == "/api/checkup/export":
            text = checkup.report(State.checkup, State.recorder)
            try:
                path = checkup.save_report(text)
            except OSError:
                path = None
            return self._json({"ok": True, "path": path, "text": text, "chars": len(text)})
        if p == "/api/elevate":
            try:
                checkup.relaunch_as_admin()
            except Exception as exc:
                return self._json({"error": str(exc)}, 400)
            threading.Timer(0.4, State.quit_event.set).start()
            return self._json({"ok": True})
        if p == "/api/update/install":
            try:
                State.updater.install(State.quit_event.set)
            except Exception as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json({"ok": True})
        if p == "/api/quit":
            State.quit_event.set()
            return self._json({"ok": True})
        self.send_error(404)


def start_server(port=0):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
