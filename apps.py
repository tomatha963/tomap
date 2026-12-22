"""Applis et jeux installés : place occupée et dernière utilisation (lecture seule).

Sources : liste « Applications installées » de Windows (registre), bibliothèques Steam et Epic Games,
et le compteur d'utilisation que Windows tient pour le menu Démarrer (UserAssist). Rien ne quitte le PC.
"""
import codecs
import glob
import json
import os
import re
import struct
import threading
import time

IS_WIN = os.name == "nt"
MB = 1024 * 1024
FILETIME_EPOCH = 11644473600
KNOWN = {   # dossiers connus de Windows, tels qu'écrits dans UserAssist
    "{6D809377-6AF0-444B-8957-A3773F02200E}": "ProgramW6432", "{905E63B6-C1BF-494E-B29C-65B732D3D21A}": "ProgramFiles",
    "{7C5A40EF-A0FB-4BFC-874A-C0F2E0B9FA8E}": "ProgramFiles(x86)", "{F38BF404-1D43-42F2-9305-67DE0B28FC23}": "SystemRoot",
}
SKIP = re.compile(r"redistributable|\bruntime\b|visual c\+\+|\.net (host|framework|core)|\bsdk\b|hotfix|language pack|update for|"
                  r"mise à jour|webview2|\bdriver\b|pilote|physx|directx|vulkan|maintenance service|update helper", re.I)
GAME_DIRS = re.compile(r"\\(steamapps|riot games|epic games|xboxgames|gog games|gog galaxy\\games|ea games|electronic arts|rockstar games|"
                       r"hoyoplay|battle\.net|blizzard|ubisoft game launcher\\games|ankama|roblox|\.minecraft|games|jeux)(\\|$)", re.I)
GAME_PUB = re.compile(r"riot games|mojang|roblox|mihoyo|cognosphere|hoyoverse|ankama|rockstar|electronic arts|ubisoft|blizzard|bethesda|cd projekt|supercell", re.I)
LAUNCHERS = re.compile(r"^(steam|epic games launcher|gog galaxy|ubisoft connect|ea app|battle\.net|riot client|rockstar games launcher)$", re.I)


# ---------------------------------------------------------------- lecture des formats
def parse_vdf(text):
    """Lit un fichier de configuration Valve (« "clé" "valeur" » et blocs entre accolades)."""
    root, stack, key = {}, [], None
    cur = root
    for m in re.finditer(r'"((?:[^"\\]|\\.)*)"|([{}])', text):
        s, br = m.group(1), m.group(2)
        if br == "{":
            new = {}
            cur[key if key is not None else ""] = new
            stack.append(cur)
            cur, key = new, None
        elif br == "}":
            cur = stack.pop() if stack else root
            key = None
        elif key is None:
            key = s
        else:
            cur[key] = s.replace("\\\\", "\\").replace('\\"', '"')
            key = None
    return root


def _low(d):
    return {k.lower(): v for k, v in d.items()} if isinstance(d, dict) else {}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def steam_games(steam_dir):
    libs = [steam_dir]
    try:
        d = _low(parse_vdf(_read(os.path.join(steam_dir, "steamapps", "libraryfolders.vdf"))))
        for v in _low(d.get("libraryfolders")).values():
            p = _low(v).get("path") if isinstance(v, dict) else None
            if p and all(os.path.normcase(p) != os.path.normcase(x) for x in libs):
                libs.append(p)
    except OSError:
        pass
    out = []
    for lib in libs:
        for mf in glob.glob(os.path.join(glob.escape(os.path.join(lib, "steamapps")), "appmanifest_*.acf")):
            try:
                a = _low(_low(parse_vdf(_read(mf))).get("appstate"))
            except OSError:
                continue
            if not a.get("name") or a.get("appid") in ("228980",):     # composants communs de Steam
                continue
            last = _int(a.get("lastplayed"))
            out.append({"name": a["name"], "kind": "game", "source": "Steam", "path": os.path.join(lib, "steamapps", "common", a.get("installdir", "")),
                        "declared": _int(a.get("sizeondisk")), "last_used": last if last > 86400 * 365 * 20 else None, "key": "steam:" + str(a.get("appid"))})
    return out


def epic_games(manifests):
    out = []
    for mf in glob.glob(os.path.join(glob.escape(manifests), "*.item")):
        try:
            d = json.loads(_read(mf))
        except (OSError, ValueError):
            continue
        if not d.get("InstallLocation") or not d.get("DisplayName") or d.get("bIsIncompleteInstall"):
            continue
        cats = d.get("AppCategories") or []
        if cats and "games" not in cats and "applications" not in cats:   # extensions et contenus additionnels
            continue
        out.append({"name": d["DisplayName"], "kind": "game" if not cats or "games" in cats else "app", "source": "Epic Games", "path": d["InstallLocation"],
                    "declared": _int(d.get("InstallSize")), "last_used": None, "key": "epic:" + str(d.get("AppName"))})
    return out


def parse_userassist(entries, env=None):
    """{chemin de l'exe en minuscules: dernière ouverture}. entries = [(nom ROT13, octets)]."""
    env = env or os.environ
    out = {}
    for name, data in entries:
        if not isinstance(data, bytes) or len(data) < 68:
            continue
        p = codecs.decode(name, "rot13")
        m = re.match(r"\{[0-9A-Fa-f-]{36}\}", p)
        if m:
            base = env.get(KNOWN.get(m.group(0).upper(), ""), "")
            if not base:
                continue
            p = base + p[m.end():]
        if not p.lower().endswith(".exe"):
            continue
        ft = struct.unpack_from("<Q", data, 60)[0]
        if ft:
            t = ft / 1e7 - FILETIME_EPOCH
            k = p.lower()
            out[k] = max(out.get(k, 0), t)
    return out


def last_opened(folder, usage):
    """Dernière ouverture d'un exe rangé dans ce dossier (None si Windows n'en a pas gardé la trace)."""
    pre = folder.lower().rstrip("\\") + "\\"
    best = max((t for p, t in usage.items() if p.startswith(pre)), default=0)
    return best or None


# ---------------------------------------------------------------- registre Windows
def _registry_apps():
    import winreg as w
    out = []
    un = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    views = [(w.HKEY_LOCAL_MACHINE, w.KEY_WOW64_64KEY), (w.HKEY_LOCAL_MACHINE, w.KEY_WOW64_32KEY), (w.HKEY_CURRENT_USER, 0)]
    for hive, flag in views:
        try:
            root = w.OpenKey(hive, un, 0, w.KEY_READ | flag)
        except OSError:
            continue
        with root:
            for i in range(w.QueryInfoKey(root)[0]):
                try:
                    kn = w.EnumKey(root, i)
                    with w.OpenKey(root, kn) as k:
                        v = {}
                        for j in range(w.QueryInfoKey(k)[1]):
                            n, val, _ = w.EnumValue(k, j)
                            v[n.lower()] = val
                except OSError:
                    continue
                if not v.get("displayname") or v.get("systemcomponent") == 1 or v.get("parentkeyname") or v.get("releasetype"):
                    continue
                v["_key"] = kn
                out.append(v)
    return out


def _usage():
    import winreg as w
    out = []
    for g in ("{CEBFF5CD-ACE2-4F4F-9178-9926F41749EA}", "{F4E57C4B-2036-45F0-A9AB-443BCFE33D9F}"):
        try:
            with w.OpenKey(w.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist\%s\Count" % g) as k:
                for i in range(w.QueryInfoKey(k)[1]):
                    n, val, _ = w.EnumValue(k, i)
                    out.append((n, val))
        except OSError:
            pass
    return parse_userassist(out)


def _steam_dir():
    import winreg as w
    for hive, key, val in ((w.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                           (w.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        try:
            with w.OpenKey(hive, key) as k:
                p = os.path.normpath(w.QueryValueEx(k, val)[0])
                if os.path.isdir(p):
                    return p
        except OSError:
            pass
    return None


def _folder_of(v):
    """Dossier d'installation d'une entrée du registre : déclaré, sinon déduit de l'icône ou du désinstalleur."""
    loc = str(v.get("installlocation") or "").strip().strip('"').rstrip("\\")
    if loc and os.path.isdir(loc):
        return loc
    for k in ("displayicon", "uninstallstring"):
        m = re.match(r'\s*"?([A-Za-z]:\\[^"]+?\.(?:exe|ico))', str(v.get(k) or ""), re.I)
        if not m:
            continue
        d = os.path.dirname(m.group(1))
        if os.path.basename(d).lower() in ("bin", "uninstall", "uninst", "_uninst", "uninstaller"):
            d = os.path.dirname(d)
        if os.path.isdir(d):
            return d
    return ""


TOO_WIDE = re.compile(r"^[a-z]:\\?$|^[a-z]:\\(program files( \(x86\))?|programdata|windows|users)(\\(common files|package cache|installer|system32|syswow64)(\\.*)?)?$|"
                      r"^[a-z]:\\users\\[^\\]+(\\(appdata(\\(local|roaming|locallow)(\\(programs|temp|package cache.*))?)?|desktop|downloads|documents))?$", re.I)


def registry_items(entries, usage, now=None):
    out = []
    for v in entries:
        name = str(v["displayname"]).strip()
        if SKIP.search(name) or str(v.get("_key", "")).lower().startswith("steam app "):
            continue
        path = _folder_of(v)
        if path and TOO_WIDE.match(path):
            path = ""
        game = bool(GAME_DIRS.search(path) or GAME_PUB.search(str(v.get("publisher") or ""))) and not LAUNCHERS.match(name)
        d = str(v.get("installdate") or "")
        try:
            inst = time.mktime(time.strptime(d, "%Y%m%d")) if re.fullmatch(r"\d{8}", d) else None
        except (ValueError, OverflowError):
            inst = None
        out.append({"name": name, "kind": "game" if game else "app", "source": str(v.get("publisher") or "").strip() or "Windows", "path": path,
                    "declared": _int(v.get("estimatedsize")) * 1024, "installed": inst, "last_used": last_opened(path, usage) if path else None,
                    "key": "reg:" + str(v.get("_key"))})
    return out


def merge(items):
    """Retire les entrées qui désignent le même dossier (ex. un jeu connu de Steam et de Windows)."""
    seen, out = {}, []
    for it in items:
        k = os.path.normcase(os.path.normpath(it["path"])) if it["path"] else "nom:" + it["name"].lower()
        if k in seen:
            o = seen[k]
            o["last_used"] = max(o.get("last_used") or 0, it.get("last_used") or 0) or None
            o["installed"] = o.get("installed") or it.get("installed")
            o["declared"] = max(o["declared"], it["declared"])
            continue
        seen[k] = it
        out.append(it)
    return out


def folder_size(path, stop):
    total, stack = 0, [path]
    while stack and not stop():
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    try:
                        if e.is_symlink() or (hasattr(e, "is_junction") and e.is_junction()):
                            continue
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        else:
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total


class AppsJob:
    """Liste les applis puis mesure celles que l'analyse en cours ne couvre pas."""

    def __init__(self, scans=()):
        self.scans = [s for s in scans if s is not None and s.root is not None and s.state in ("done", "cancelled")]
        self.state = "running"
        self.error = None
        self.items = []
        self.done = self.total = 0
        self.stop = False
        self.time = time.time()

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def collect(self):
        fake = os.environ.get("TOMAP_FAKE_APPS")
        if fake:
            with open(fake, encoding="utf-8") as f:
                return json.load(f)
        if not IS_WIN:
            return []
        usage = _usage()
        items = []
        steam = _steam_dir()
        if steam:
            items += steam_games(steam)
        items += epic_games(os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "Epic", "EpicGamesLauncher", "Data", "Manifests"))
        for it in items:
            it["last_used"] = it["last_used"] or last_opened(it["path"], usage)
        items += registry_items(_registry_apps(), usage)
        return merge(items)

    def run(self):
        try:
            items = self.collect()
            todo = []
            for it in items:
                n = next((x for x in (s.find(it["path"]) for s in self.scans) if x), None) if it["path"] else None
                it["id"], it["root"] = None, None
                if n is not None and n.size:
                    it["size"], it["exact"], it["id"] = n.size, True, n.id
                    it["root"] = next(s.root_path for s in self.scans if s.find(it["path"]) is n)
                else:
                    it["size"], it["exact"] = it["declared"], False
                    if it["path"]:
                        todo.append(it)
            self.items = items
            self.total = len(todo)
            for it in sorted(todo, key=lambda x: -x["declared"]):
                if self.stop:
                    break
                s = folder_size(it["path"], lambda: self.stop)
                if s and not self.stop:
                    it["size"], it["exact"] = s, True
                self.done += 1
            self.state = "done"
        except Exception as exc:
            self.error = repr(exc)
            self.state = "error"
        self.time = time.time()

    def result(self):
        items = sorted((it for it in self.items if it["size"] >= 5 * MB), key=lambda x: -x["size"])
        return {"state": self.state, "error": self.error, "done": self.done, "total": self.total, "time": self.time, "items": items,
                "size": sum(i["size"] for i in items)}
