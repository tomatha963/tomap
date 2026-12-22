"""Vérifie le vrai Tomap.exe avant publication : il démarre, analyse un dossier avec le lecteur rapide et s'arrête."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

exe = os.path.abspath(sys.argv[1])
base = "http://127.0.0.1:47613/api/"


def call(path, body=None):
    r = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), headers={"X-Tomap": "1"})
    with urllib.request.urlopen(r, timeout=20) as x:
        return json.loads(x.read())


p = subprocess.Popen([exe, "--server"])
try:
    t = time.time()
    while True:
        try:
            v = call("version")
            break
        except OSError:
            assert time.time() - t < 60 and p.poll() is None, "Tomap.exe ne démarre pas"
            time.sleep(.3)
    print("démarré en %.1f s, version %s" % (time.time() - t, v["current"]))
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "version.txt"), encoding="utf-8") as f:
        assert v["current"] == f.read().strip()
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "été.txt"), "wb") as f:
        f.write(b"x" * 54321)
    call("scan", {"root": d})
    while call("progress")["state"] == "running":
        time.sleep(.1)
    s = call("summary")
    assert s["size"] == 54321 and s["engine"] == "natif", s
    print("analyse correcte, lecteur", s["engine"])
    page = urllib.request.urlopen("http://127.0.0.1:47613/", timeout=10).read().decode()
    assert "js/start.js" in page
    # un deuxième lancement rend la main au premier au lieu d'ouvrir une autre fenêtre
    q = subprocess.run([exe], timeout=60)
    assert q.returncode == 0
    print("deuxième lancement : rend la main au premier")
    call("quit", {})
    p.wait(timeout=30)
    print("arrêt propre")
finally:
    if p.poll() is None:
        p.kill()
