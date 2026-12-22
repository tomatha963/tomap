"""Serveur local (127.0.0.1 uniquement) qui alimente l'interface de Tomap.

Protections : seules les pages servies par Tomap peuvent l'appeler. L'en-tête Host est vérifié (un site web
ne peut pas se faire passer pour 127.0.0.1) et toute action exige un en-tête que les autres sites ne peuvent pas envoyer.
"""
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import apps
import checkup
import drives
import history
import paths
import report
import scanner
import updater
from dupes import DupeJob

IS_WIN = os.name == "nt"
KEEP_IN_MEMORY = 3
PREF_KEYS = {"theme", "plan_done", "map_color", "last_root", "zoom"}

# Seules fenêtres que l'interface peut ouvrir. Tomap n'y change rien : c'est toi qui agis ensuite.
OPEN_TARGETS = {
    "storage": ["explorer", "ms-settings:storagesense"],
    "apps": ["explorer", "ms-settings:appsfeatures"],
    "startup": ["explorer", "ms-settings:startupapps"],
    "display": ["explorer", "ms-settings:display-advanced"],
    "power": ["explorer", "ms-settings:powersleep"],
    "update": ["explorer", "ms-settings:windowsupdate"],
    "recycle": ["explorer", "shell:RecycleBinFolder"],
    "cleanmgr": ["cleanmgr.exe"],
    "taskmgr": ["taskmgr.exe"],
    "devices": ["mmc.exe", "devmgmt.msc"],
    "performance": ["SystemPropertiesPerformance.exe"],
    "claude": ["explorer", "https://claude.ai/new"],
    "github": ["explorer", "https://github.com/tomatha963/tomap"],
}


def resource_dir():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "web")


class State:
    updater = updater.Updater()
    scan = None
    scans = {}                 # analyses gardées en mémoire : {emplacement en minuscules: Scan}
    apps = None
    checkup = None
    recorder = None
    lock = threading.Lock()
    quit_event = threading.Event()
    focus = None               # posé par app.py : ramène la fenêtre au premier plan


def _keep(scan):
    k = scan.root_path.lower()
    State.scans.pop(k, None)
    State.scans[k] = scan
    while len(State.scans) > KEEP_IN_MEMORY:
        State.scans.pop(next(iter(State.scans)))


def _finish(scan):
    """Appelé à la fin d'une analyse, avant l'affichage des résultats."""
    history.save(scan, drives.usage(scan.root_path))
    scan.since = history.since_last(scan.root_path)


def start_scan(root):
    with State.lock:
        if State.scan and State.scan.state == "running":
            State.scan.cancel = True
        if State.scan and State.scan.dupes:
            State.scan.dupes.cancel = True
        s = scanner.Scan(root, 3 if drives.is_ssd(root) is False else 8)
        s.on_finish = _finish
        State.scan = s
        s.state = "running"

    def work():
        s.start().join()
        if s.state in ("done", "cancelled"):
            _keep(s)
        if s.state == "done":
            try:
                s.save_snapshot()
            except OSError:
                pass
    threading.Thread(target=work, daemon=True).start()
    paths.save_prefs({"last_root": root})


def open_scan(root):
    """Rouvre la dernière analyse de cet emplacement, depuis la mémoire ou le disque."""
    s = State.scans.get(root.lower()) or scanner.load_snapshot(root)
    if s is None:
        return False
    with State.lock:
        if State.scan is not s and State.scan and State.scan.state == "running":
            State.scan.cancel = True
        State.scan = s
        _keep(s)
    paths.save_prefs({"last_root": s.root_path})
    return True


def scan_time(root):
    s = State.scans.get(root.lower())
    return s.finished if s and s.state == "done" else scanner.snapshot_time(root)


def normalize(root):
    root = os.path.expandvars(root.strip().strip('"'))
    if IS_WIN:
        if len(root) == 2 and root[1] == ":":
            root += "\\"
        root = os.path.abspath(root)
        if len(root) >= 2 and root[1] == ":":
            root = root[0].upper() + root[1:]
    return root


class Handler(BaseHTTPRequestHandler):
    server_version = "Tomap"
    sys_version = ""

    def log_message(self, *a):
        pass

    def _head(self, code, ctype, n, cache="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(n))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
        self.end_headers()

    def _json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8", "replace")
        self._head(code, "application/json; charset=utf-8", len(data))
        self.wfile.write(data)

    def _trusted(self, action):
        port = self.server.server_address[1]
        if (self.headers.get("Host") or "").lower() not in ("127.0.0.1:%d" % port, "localhost:%d" % port):
            return False
        return not action or self.headers.get("X-Tomap") == "1"

    def _static(self, rel):
        base = os.path.realpath(resource_dir())
        path = os.path.realpath(os.path.join(base, unquote(rel).lstrip("/") or "index.html"))
        if not path.startswith(base + os.sep) or not os.path.isfile(path):
            return self.send_error(404)
        ctype = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".woff2": "font/woff2"}.get(os.path.splitext(path)[1], "application/octet-stream")
        with open(path, "rb") as f:
            data = f.read()
        self._head(200, ctype, len(data))
        self.wfile.write(data)

    def _handle(self, method):
        u = urlparse(self.path)
        try:
            if not self._trusted(method == "POST"):
                return self._json({"error": "refusé"}, 403)
            if method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                if n > 1 << 20:
                    return self._json({"error": "trop long"}, 413)
                body = json.loads(self.rfile.read(n) or b"{}")
                fn = POST.get(u.path)
                return self._json(*as_reply(fn(body))) if fn else self._json({"error": "inconnu"}, 404)
            if not u.path.startswith("/api/"):
                return self._static(u.path)
            fn = GET.get(u.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            return self._json(*as_reply(fn(q))) if fn else self._json({"error": "inconnu"}, 404)
        except (ConnectionError, TimeoutError):
            pass
        except Oops as exc:
            self._json({"error": str(exc)}, exc.code)
        except Exception as exc:
            try:
                self._json({"error": repr(exc)}, 500)
            except OSError:
                pass

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")


class Oops(Exception):
    """Erreur à montrer telle quelle dans l'interface."""
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


def as_reply(r):
    return r if isinstance(r, tuple) else (r if r is not None else {"ok": True},)


def need_scan():
    s = State.scan
    if not s or s.root is None or s.state not in ("done", "cancelled"):
        raise Oops("Lance d'abord une analyse", 404)
    return s


# ---------------------------------------------------------------- lectures
def get_drives(q):
    out = drives.list_drives()
    for d in out:
        d["last_scan"] = scan_time(d["root"])
    return out


def get_summary(q):
    s = need_scan()
    return dict(s.summary(), disk=drives.usage(s.root_path), engine=s.engine)


def get_node(q):
    s = need_scan()
    i = int(q.get("id", 0))
    if not 0 <= i < len(s.nodes):
        raise Oops("Dossier introuvable", 404)
    return s.node_json(i)


def get_apps(q):
    if State.apps is None or q.get("refresh") == "1" and State.apps.state != "running":
        State.apps = apps.AppsJob([State.scan] + [s for s in reversed(list(State.scans.values())) if s is not State.scan])
        State.apps.start()
    return State.apps.result()


def get_history(q):
    scans = history.list_scans(q.get("root"))
    roots = {}
    for s in history.list_scans():
        roots[s["root"]] = roots.get(s["root"], 0) + 1
    return {"scans": scans, "roots": [{"root": r, "count": n} for r, n in roots.items()], "trend": history.trend(scans) if q.get("root") else None}


def get_record_result(q):
    r = State.recorder
    if not r or r.state == "running":
        return {"state": r.state if r else "none"}
    return {"state": r.state, "summary": r.summary(), "samples": r.samples, "disk_names": r.disk_names, "error": r.error}


GET = {
    "/api/version": lambda q: {"app": "Tomap", "current": updater.current_version()},
    "/api/prefs": lambda q: paths.load_prefs(),
    "/api/update/check": lambda q: State.updater.check(force=q.get("force") == "1"),
    "/api/update/progress": lambda q: State.updater.progress(),
    "/api/drives": get_drives,
    "/api/progress": lambda q: State.scan.progress() if State.scan else {"state": "none"},
    "/api/summary": get_summary,
    "/api/node": get_node,
    "/api/find": lambda q: {"id": (lambda n: n.id if n else None)(need_scan().find(q.get("path", "")))},
    "/api/top": lambda q: need_scan().top_files(),
    "/api/search": lambda q: need_scan().search(q.get("q", "")),
    "/api/apps": get_apps,
    "/api/dupes/progress": lambda q: State.scan.dupes.progress() if State.scan and State.scan.dupes else {"state": "none"},
    "/api/dupes/result": lambda q: State.scan.dupes.result() if State.scan and State.scan.dupes else {"groups": []},
    "/api/history": get_history,
    "/api/history/diff": lambda q: history.diff(q["old"], q["new"]),
    "/api/checkup/status": lambda q: {"admin": checkup.is_admin(), "windows": IS_WIN, "psutil": checkup.psutil is not None,
                                      "has_result": bool(State.checkup and State.checkup.state == "done"),
                                      "recording": bool(State.recorder and State.recorder.state == "running")},
    "/api/checkup/progress": lambda q: State.checkup.progress() if State.checkup else {"state": "none"},
    "/api/checkup/result": lambda q: State.checkup.result() if State.checkup else {"state": "none"},
    "/api/checkup/record/progress": lambda q: State.recorder.progress(int(q.get("since", 0))) if State.recorder else {"state": "none"},
    "/api/checkup/record/result": get_record_result,
}


# ---------------------------------------------------------------- actions
def post_scan(b):
    root = normalize(b.get("root") or "")
    if not os.path.isdir(root):
        raise Oops("Ce dossier n'existe pas")
    start_scan(root)
    return {"ok": True, "root": root}


def post_open_scan(b):
    if not open_scan(normalize(b.get("root") or "")):
        raise Oops("Aucune analyse enregistrée pour cet emplacement", 404)


def post_cancel(b):
    if State.scan:
        State.scan.cancel = True


def post_dupes(b):
    s = need_scan()
    if s.dupes:
        s.dupes.cancel = True
    s.dupes = DupeJob(s.big_files(), include_all=bool(b.get("include_all")))
    s.dupes.start()


def post_dupes_cancel(b):
    if State.scan and State.scan.dupes:
        State.scan.dupes.cancel = True


def post_reveal(b):
    """Montre un élément dans l'Explorateur (aucune modification)."""
    path = str(b.get("path") or "")
    if path.startswith(("\\\\", "//")) and not (State.scan and path.lower().startswith(State.scan.root_path.lower())):
        raise Oops("Chemin réseau refusé", 403)     # sinon Windows pourrait envoyer tes identifiants à un inconnu
    if not os.path.isabs(path) or not os.path.exists(path):
        raise Oops("Introuvable : il a peut-être été déplacé ou supprimé depuis l'analyse", 404)
    if IS_WIN:
        path = os.path.normpath(path)
        subprocess.Popen(["explorer", path] if os.path.isdir(path) else ["explorer", "/select,", path])


def post_open(b):
    cmd = OPEN_TARGETS.get(b.get("target"))
    if not cmd:
        raise Oops("Inconnu", 404)
    if IS_WIN:
        try:
            subprocess.Popen(cmd)
        except OSError:
            raise Oops("Windows n'a pas pu ouvrir cette fenêtre")


def post_export(b):
    s = need_scan()
    text = report.build(s, drives.usage(s.root_path), s.dupes, State.apps.result() if State.apps else None)
    try:
        path = report.save(text, s.root_path)
    except OSError:
        path = None
    return {"ok": True, "path": path, "text": text, "chars": len(text)}


def post_checkup(b):
    if not (State.checkup and State.checkup.state == "running"):
        State.checkup = checkup.CheckupJob()
        State.checkup.start()


def post_record(b):
    if State.recorder and State.recorder.state == "running":
        State.recorder.stop()
    names = {}
    if State.checkup and State.checkup.state == "done":
        for x in checkup.as_list(State.checkup.data.get("disks")):
            lt = ", ".join(checkup.as_list(x.get("letters")))
            names["PhysicalDrive%s" % x.get("id")] = (x.get("name") or "Disque %s" % x.get("id")) + (" (%s)" % lt if lt else "")
    State.recorder = checkup.Recorder(b.get("seconds", 180), names)
    State.recorder.start()
    return {"ok": True, "seconds": State.recorder.seconds}


def post_record_stop(b):
    if State.recorder:
        State.recorder.stop()


def post_checkup_export(b):
    text = checkup.report(State.checkup, State.recorder)
    try:
        path = checkup.save_report(text)
    except OSError:
        path = None
    return {"ok": True, "path": path, "text": text, "chars": len(text)}


def post_elevate(b):
    root = b.get("scan")
    try:
        checkup.relaunch_as_admin(["--scan", normalize(root)] if root else ["--checkup"])
    except Exception as exc:
        raise Oops(str(exc))
    threading.Timer(0.4, State.quit_event.set).start()


def post_update(b):
    try:
        State.updater.install(State.quit_event.set)
    except Exception as exc:
        raise Oops(str(exc))


def post_prefs(b):
    return paths.save_prefs({k: v for k, v in b.items() if k in PREF_KEYS})


def post_focus(b):
    if State.focus:
        State.focus()


def post_quit(b):
    threading.Timer(0.2, State.quit_event.set).start()


POST = {
    "/api/scan": post_scan, "/api/scan/open": post_open_scan, "/api/scan/cancel": post_cancel,
    "/api/dupes": post_dupes, "/api/dupes/cancel": post_dupes_cancel,
    "/api/reveal": post_reveal, "/api/open": post_open, "/api/export": post_export,
    "/api/checkup": post_checkup, "/api/checkup/record": post_record, "/api/checkup/record/stop": post_record_stop,
    "/api/checkup/export": post_checkup_export, "/api/elevate": post_elevate, "/api/update/install": post_update,
    "/api/prefs": post_prefs, "/api/focus": post_focus, "/api/quit": post_quit,
}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # Sous Windows, « réutiliser l'adresse » permettrait à deux Tomap d'écouter sur le même port et de se mélanger.
    allow_reuse_address = not IS_WIN

    def server_bind(self):
        if IS_WIN:
            import socket
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        pass


def start_server(port=0):
    srv = Server(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
