"""Tomap — point d'entrée. Ouvre une fenêtre (WebView2) ou, à défaut, le navigateur."""
import json
import os
import sys
import threading
import time
import urllib.request
import webbrowser

import updater
from server import State, start_scan, start_server

PORT = 47613           # port fixe : sert aussi à repérer un Tomap déjà ouvert
IS_WIN = os.name == "nt"


def arg(name):
    a = sys.argv
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else None


def already_open():
    """Un Tomap tourne déjà ? On ramène sa fenêtre devant au lieu d'en ouvrir une deuxième."""
    base = "http://127.0.0.1:%d/api/" % PORT
    try:
        with urllib.request.urlopen(base + "version", timeout=2) as r:
            if json.loads(r.read().decode("utf-8")).get("app") != "Tomap":
                return False
        req = urllib.request.Request(base + "focus", data=b"{}", headers={"X-Tomap": "1", "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=2).close()
        return True
    except Exception:
        return False


def listen():
    relaunched = "--checkup" in sys.argv or "--scan" in sys.argv     # l'ancienne fenêtre est en train de se fermer
    for i in range(24 if relaunched else 1):
        try:
            return start_server(PORT)
        except OSError:
            if relaunched:
                time.sleep(0.25)
    if not relaunched and already_open():
        return None
    return start_server(0)


def has_webview2():
    """Le moteur d'affichage de Windows 10/11. Sans lui, la fenêtre resterait blanche : mieux vaut le navigateur."""
    if not IS_WIN:
        return False
    import winreg as w
    guid = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for hive, key in ((w.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + guid), (w.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + guid), (w.HKEY_CURRENT_USER, "Software\\" + guid)):
        try:
            with w.OpenKey(hive, key) as k:
                if w.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


def dark_title_bar(win):
    try:
        import ctypes
        hwnd = int(win.native.Handle.ToInt64())
        on = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 20, ctypes.byref(on), 4)     # barre de titre sombre
        color = ctypes.c_int(0x00121011)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 35, ctypes.byref(color), 4)  # même teinte que l'app (Windows 11)
    except Exception:
        pass


def placement(webview):
    """Taille et position de la fenêtre : au milieu de l'écran principal, sans passer sous la barre des tâches."""
    w, h = 1440, 900
    try:
        scr = webview.screens[0]         # règle aussi la gestion du zoom d'affichage, à faire avant de mesurer
        if not IS_WIN:
            return min(w, int(scr.width * .94)), min(h, int(scr.height * .88)), None, None
        import ctypes
        area = (ctypes.c_long * 4)()
        ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(area), 0)      # zone libre de l'écran
        zoom = ctypes.windll.user32.GetDpiForSystem() / 96
        left, top, right, bottom = (v / zoom for v in area)
        if right - left < 400 or bottom - top < 300:
            return w, h, None, None
        w, h = min(w, int((right - left) * .96)), min(h, int((bottom - top) * .96))
        return w, h, int(left + (right - left - w) / 2), int(top + (bottom - top - h) / 2)
    except Exception:
        return w, h, None, None


def open_window(url):
    import webview  # pywebview
    w, h, x, y = placement(webview)
    win = webview.create_window("Tomap", url, width=w, height=h, x=x, y=y, min_size=(min(1040, w), min(640, h)), background_color="#111012", text_select=True)

    def focus():
        try:
            win.restore()
            win.show()
            win.on_top = True
            win.on_top = False
        except Exception:
            pass
    State.focus = focus

    def watch_quit():
        State.quit_event.wait()
        try:
            win.destroy()
        except Exception:
            pass
        os._exit(0)
    threading.Thread(target=watch_quit, daemon=True).start()
    win.events.shown += lambda *a: dark_title_bar(win)
    webview.start(gui="edgechromium" if IS_WIN else None)
    os._exit(0)


def main():
    srv = listen()
    if srv is None:
        return
    port = srv.server_address[1]
    root = arg("--scan")
    if root and os.path.isdir(root):
        start_scan(root)
    url = "http://127.0.0.1:%d/" % port + ("#checkup" if "--checkup" in sys.argv else "")
    threading.Thread(target=updater.clean_leftovers, daemon=True).start()
    if "--server" in sys.argv:           # essais automatiques : pas de fenêtre
        State.quit_event.wait()
        os._exit(0)
    if "--browser" not in sys.argv and (has_webview2() or not IS_WIN):
        try:
            open_window(url)
        except Exception:
            pass
    webbrowser.open(url)
    if sys.stdout:
        print("Tomap tourne sur", url, "— ferme cette fenêtre ou clique sur Quitter pour arrêter.")
    State.quit_event.wait()
    os._exit(0)


if __name__ == "__main__":
    main()
