"""Tomap — point d'entrée. Ouvre une fenêtre (WebView2) ou, à défaut, le navigateur."""
import os
import sys
import threading
import webbrowser

from server import State, start_server


def main():
    try:
        srv = start_server(47613)   # port fixe : l'apparence choisie est mémorisée d'une fois sur l'autre
    except OSError:
        srv = start_server(0)
    url = "http://127.0.0.1:%d/" % srv.server_address[1]
    if "--browser" not in sys.argv:
        try:
            import webview  # pywebview
            win = webview.create_window("Tomap", url,
                                  width=1440, height=900, min_size=(1100, 700),
                                  background_color="#141012")
            def watch_quit():
                State.quit_event.wait()
                try:
                    win.destroy()
                except Exception:
                    pass
                os._exit(0)
            threading.Thread(target=watch_quit, daemon=True).start()
            webview.start()
            os._exit(0)
        except Exception:
            pass
    webbrowser.open(url)
    print("Tomap tourne sur", url, "— ferme cette fenêtre ou clique sur Quitter pour arrêter.")
    State.quit_event.wait()
    os._exit(0)


if __name__ == "__main__":
    main()
