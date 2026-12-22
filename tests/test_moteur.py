"""Tests du moteur : python -m unittest discover tests"""
import os
import random
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_DATA = tempfile.mkdtemp(prefix="tomap-test-")
os.environ["LOCALAPPDATA"] = _DATA

import apps  # noqa: E402
import dupes  # noqa: E402
import history  # noqa: E402
import insights  # noqa: E402
import native  # noqa: E402
import report  # noqa: E402
import rules  # noqa: E402
import scanner  # noqa: E402

IS_WIN = os.name == "nt"
MB = 1024 * 1024


def tearDownModule():
    shutil.rmtree(_DATA, ignore_errors=True)


def write(path, size, age_days=0, seed=None):
    lp = scanner.long_path(path)
    os.makedirs(os.path.dirname(lp), exist_ok=True)
    with open(lp, "wb") as f:
        f.write(random.Random(seed).randbytes(size) if seed is not None else b"\1" * size)
    if age_days:
        t = time.time() - age_days * 86400
        os.utime(lp, (t, t))


def scan(root, native_on=True):
    old = native._lib
    if not native_on:
        native._lib = None
    try:
        s = scanner.Scan(root)
        s.run()
    finally:
        native._lib = old
    assert s.state == "done", s.error
    return s


class Arbre(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="tomap-arbre-")
        r = cls.root = os.path.join(cls.dir, "racine")
        rnd = random.Random(1)
        for i in range(300):
            write(os.path.join(r, "d%d" % (i % 13), "s%d" % (i % 7), "fichier %d.%s" % (i, rnd.choice(["txt", "MP4", "jpg", "sans_ext_tres_longue", "zip"]))), rnd.choice([0, 3, 700, 5000, 16383, 16384, 70000]))
        for i in range(60):
            write(os.path.join(r, "beaucoup", "f%02d.dat" % i), 20000 + i)
        write(os.path.join(r, "été à Noël 🎄", "vidéo.mp4"), 3 * MB, seed=1)
        write(os.path.join(r, ".gitignore"), 12)
        write(os.path.join(r, "gros.mov"), 5 * MB, seed=2)
        os.makedirs(os.path.join(r, "vide"))
        cls.extra = 0
        os.link(os.path.join(r, "gros.mov"), os.path.join(r, "beaucoup", "gros bis.mov"))
        if not IS_WIN:           # sous Windows, la recherche des doubles noms ne vise que C:\Windows
            os.symlink(r, os.path.join(r, "boucle"))
        else:
            cls.extra = 1        # nom en double compté deux fois hors du dossier Windows
        cls.deep = os.path.join(r, *["dossier-assez-long-%02d" % i for i in range(14)], "tout au fond.bin")
        write(cls.deep, 123456)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(scanner.long_path(cls.dir), ignore_errors=True)

    def truth(self):
        size = n = dirs = 0
        seen = set()
        for d, sub, files in os.walk(scanner.long_path(self.root) if not IS_WIN else "\\\\?\\" + self.root):
            sub[:] = [x for x in sub if not os.path.islink(os.path.join(d, x))]
            dirs += len(sub)
            for f in files:
                st = os.stat(os.path.join(d, f))
                if not IS_WIN:
                    if st.st_ino in seen:
                        continue
                    seen.add(st.st_ino)
                size += st.st_size
                n += 1
        return size, n, dirs

    def check(self, s):
        size, n, dirs = self.truth()
        self.assertEqual((s.root.size, s.root.nfiles, s.dirs), (size, n, dirs))
        self.assertEqual((s.bytes, s.files), (size, n))
        self.assertEqual(sum(v[0] for v in s.cat.values()), size)
        self.assertEqual(sum(v[1] for v in s.ext.values()), n)
        self.assertEqual(s.root.ndirs, dirs)
        for i, node in enumerate(s.nodes):
            self.assertEqual(node.id, i)
            self.assertEqual(node.size, sum(c.size for c in node.children) + sum(f[0] for f in node.files) + node.other_size)

    def test_natif(self):
        self.assertIsNotNone(native.library(), "lecteur natif absent")
        s = scan(self.root)
        self.assertEqual(s.engine, "natif")
        self.check(s)

    def test_python(self):
        s = scan(self.root, native_on=False)
        self.assertEqual(s.engine, "python")
        self.check(s)

    def test_memes_resultats(self):
        a, b = scan(self.root), scan(self.root, native_on=False)
        flat = lambda s: sorted((n.path(), n.size, n.nfiles, n.last) for n in s.nodes)
        self.assertEqual(flat(a), flat(b))
        self.assertEqual({k: tuple(v) for k, v in a.cat.items()}, {k: tuple(v) for k, v in b.cat.items()})

    def test_chemin_long_et_accents(self):
        s = scan(self.root)
        self.assertGreater(len(self.deep), 260)
        n = s.find(os.path.dirname(self.deep))
        self.assertIsNotNone(n)
        self.assertEqual(n.size, 123456)
        self.assertEqual(s.find(os.path.join(self.root, "été à Noël 🎄")).size, 3 * MB)

    def test_recherche(self):
        s = scan(self.root)
        r = s.search("vidéo")
        self.assertEqual([f["name"] for f in r["files"]], ["vidéo.mp4"])
        self.assertTrue(os.path.exists(r["files"][0]["path"]))
        self.assertEqual(s.search("noël")["dirs"][0]["name"], "été à Noël 🎄")
        self.assertEqual(s.search("  ")["total"], 0)

    def test_vues(self):
        s = scan(self.root)
        j = s.node_json(0)
        self.assertEqual(j["size"], s.root.size)
        self.assertEqual(len(j["files"]) + j["other_files"]["count"], s.root.nfiles - sum(c.nfiles for c in s.root.children))
        self.assertEqual(s.top_files()[0]["size"], 5 * MB)
        self.assertEqual(s.progress()["state"], "done")
        self.assertIn("plan", s.summary())
        self.assertIn("gros.mov", report.build(s, None))

    def test_reouverture(self):
        s = scan(self.root)
        s.save_snapshot()
        t = scanner.load_snapshot(self.root)
        self.assertIsNotNone(t)
        self.assertTrue(t.restored)
        self.assertEqual((t.root.size, t.root.nfiles, t.dirs), (s.root.size, s.root.nfiles, s.dirs))
        self.assertEqual([f["name"] for f in t.top_files()[:2]], [f["name"] for f in s.top_files()[:2]])
        for node in t.nodes:
            self.assertEqual(node.size, sum(c.size for c in node.children) + sum(f[0] for f in node.files) + node.other_size + node.more_size)
        self.assertIsNone(scanner.load_snapshot(self.root + "-inconnu"))
        with open(scanner.snapshot_path(self.root), "wb") as f:
            f.write(b"n'importe quoi")
        self.assertIsNone(scanner.load_snapshot(self.root))

    def test_arret(self):
        s = scanner.Scan(self.root)
        s.cancel = True
        s.run()
        self.assertEqual(s.state, "cancelled")
        s.node_json(0)

    def test_dossier_absent(self):
        s = scan(os.path.join(self.dir, "nexiste pas"))
        self.assertTrue(s.root.denied)

    def test_doublons(self):
        write(os.path.join(self.root, "Downloads", "vidéo (1).mp4"), 3 * MB, seed=1)
        try:
            s = scan(self.root)
            j = dupes.DupeJob(s.big_files(), include_all=True)     # le dossier de test est lui-même dans Temp
            j.run()
            self.assertEqual(j.state, "done", j.error)
            g = [x for x in j.groups if x["size"] == 3 * MB]
            self.assertEqual(len(g), 1)
            self.assertEqual(g[0]["wasted"], 3 * MB)
            keep = [f for f in g[0]["files"] if f["keep"]]
            self.assertIn("Noël", keep[0]["path"])
            self.assertFalse([x for x in j.groups if x["size"] == 5 * MB], "deux noms du même fichier ne sont pas un doublon")
        finally:
            shutil.rmtree(os.path.join(self.root, "Downloads"))


class Regles(unittest.TestCase):
    def test_categories(self):
        c = rules.classify_path
        d = rules.SYSTEM_DRIVE.upper()
        self.assertEqual(c(d + r"\Windows\System32"), "Windows & système")
        self.assertEqual(c(r"G:\SteamLibrary\steamapps\common\Jeu"), "Jeux")
        self.assertEqual(c(d + r"\Program Files (x86)\Steam\steamapps\common\Jeu"), "Jeux")
        self.assertEqual(c(d + r"\Program Files\Adobe\Adobe Photoshop 2025"), "Adobe & création")
        self.assertEqual(c(d + r"\Program Files\Truc"), "Programmes")
        self.assertEqual(c(d + r"\Users\a\AppData\Local\Temp\x"), "Caches & temporaires")
        self.assertEqual(c(d + r"\Users\a\AppData\Roaming\Truc"), "Données d'applis")
        self.assertEqual(c(d + r"\Users\a\AppData\Roaming\discord\Cache\Cache_Data"), "Caches & temporaires")
        self.assertIsNone(c(d + r"\Users\a\Videos\Rushs"))
        self.assertEqual(rules.classify_file("x.mp4", ".mp4", None), "Vidéos")
        self.assertEqual(rules.classify_file("pagefile.sys", ".sys", None), "Windows & système")


def fake_scan(tree, big=()):
    """Arbre à la main : {chemin: taille propre en Mo}."""
    s = scanner.Scan("C:\\")
    s.root = scanner.Node(0, "C:\\", None, 0)
    s.nodes.append(s.root)
    by = {"C:": s.root}

    def get(p):
        if p in by:
            return by[p]
        par, name = p.rsplit("\\", 1)
        pn = get(par)
        n = scanner.Node(len(s.nodes), name, pn, pn.depth + 1, rules.classify_path(p))
        s.nodes.append(n)
        pn.children = list(pn.children) + [n]
        by[p] = n
        return n
    for p, mb in tree.items():
        get(p).size += mb * MB
    for p, mb, age in big:
        d, name = p.rsplit("\\", 1)
        n = get(d)
        n.size += mb * MB
        s.big.append((mb * MB, name, int(time.time() - age * 86400), rules.classify_file(name.lower(), os.path.splitext(name.lower())[1], n.cat), n))
        n.files = list(n.files) + [(mb * MB, name, int(time.time() - age * 86400))]
    s._roll_up()
    s.finished = time.time()
    s.state = "done"
    return s


class Plan(unittest.TestCase):
    def test_plan(self):
        s = fake_scan({
            r"C:\Users\a\AppData\Local\Temp": 900, r"C:\Users\a\AppData\Local\Temp\DXCache": 200, r"C:\Windows\Temp": 100,
            r"C:\Users\a\AppData\Local\Google\Chrome\User Data\Default\Cache": 700, r"C:\Users\a\AppData\Roaming\discord\Cache": 400,
            r"C:\Users\a\AppData\Local\Spotify\Storage": 300, r"C:\$Recycle.Bin\S-1": 2000, r"C:\Windows.old\Users": 15000,
            r"C:\Program Files\Adobe\Adobe Photoshop 2024": 4000, r"C:\Program Files\Adobe\Adobe Photoshop 2025": 4500, r"C:\Program Files\Adobe\Adobe Premiere Pro 2025": 9000,
            r"C:\Users\a\code\site\node_modules": 600, r"C:\Users\a\code\site\node_modules\x\node_modules": 100,
        }, [(r"C:\Users\a\Downloads\win11.iso", 9000, 200), (r"C:\Users\a\Videos\vieux.mp4", 3000, 800), (r"C:\hiberfil.sys", 6000, 1)])
        p = insights.compute(s)
        it = {i["key"]: i for i in p["items"]}
        self.assertEqual(it["temp"]["size"], 1200 * MB, "un cache rangé dans Temp n'est compté qu'une fois")
        self.assertNotIn("gpu_cache", it)
        self.assertEqual(it["browser_cache"]["size"], 700 * MB)
        self.assertEqual(it["app_cache"]["size"], 700 * MB)
        self.assertEqual(it["adobe_old"]["size"], 4000 * MB)
        self.assertEqual(it["node_modules"]["size"], 700 * MB)
        self.assertEqual(it["downloads"]["installers"]["count"], 1)
        self.assertEqual(it["old_files"]["size"], 3000 * MB)
        self.assertEqual(it["hiber"]["level"], "know")
        self.assertEqual(p["safe"], (1200 + 700 + 700 + 2000 + 15000) * MB)
        self.assertTrue(all(i["title"] and i["text"] for i in p["items"]))

    def test_historique(self):
        a = fake_scan({r"C:\Users\a\Videos": 1000, r"C:\Jeux\X": 3000})
        a.finished = time.time() - 40 * 86400
        b = fake_scan({r"C:\Users\a\Videos": 5000, r"C:\Jeux\X": 1000})
        for s in (a, b):
            history.save(s, {"total": 10**12, "used": s.root.size, "free": 10**12 - s.root.size})
            time.sleep(1.1)
        sc = history.list_scans("C:\\")
        self.assertEqual(len(sc), 2)
        d = history.since_last("C:\\")
        self.assertEqual(d["delta"], 2000 * MB)
        self.assertEqual((d["grew"][0]["path"], d["grew"][0]["delta"]), (r"C:\Users\a\Videos", 4000 * MB))
        self.assertTrue(d["shrank"][0]["path"].startswith(r"C:\Jeux"))
        # sens inversé : même résultat
        self.assertEqual(history.diff(sc[0]["id"], sc[1]["id"])["grew"], history.diff(sc[1]["id"], sc[0]["id"])["grew"])

    def test_tendance(self):
        now, G = time.time(), 1024 ** 3
        pts = [{"time": now - 86400 * d, "disk": {"used": (400 - d) * G, "free": (100 + d) * G}} for d in (0, 10, 20, 30)]
        t = history.trend(pts, now)
        self.assertAlmostEqual(t["days_left"], 100, delta=1)
        self.assertIsNone(history.trend(pts[:2], now))


class Applis(unittest.TestCase):
    def test_steam_epic(self):
        d = tempfile.mkdtemp(prefix="tomap-steam-")
        try:
            lib2 = os.path.join(d, "Biblio 2")
            os.makedirs(os.path.join(d, "Steam", "steamapps"))
            os.makedirs(os.path.join(lib2, "steamapps"))
            esc = lambda p: p.replace("\\", "\\\\")
            with open(os.path.join(d, "Steam", "steamapps", "libraryfolders.vdf"), "w", encoding="utf-8") as f:
                f.write('"libraryfolders"\n{\n "0"\n {\n  "path" "%s"\n }\n "1"\n {\n  "path"\t\t"%s"\n  "apps" { "730" "1" }\n }\n}' % (esc(os.path.join(d, "Steam")), esc(lib2)))
            with open(os.path.join(lib2, "steamapps", "appmanifest_730.acf"), "w", encoding="utf-8") as f:
                f.write('"AppState"\n{\n "appid" "730"\n "name" "Counter-Strike 2"\n "installdir" "cs2"\n "SizeOnDisk" "36000000000"\n "LastPlayed" "1760000000"\n "UserConfig" { "language" "french" }\n}')
            g = apps.steam_games(os.path.join(d, "Steam"))
            self.assertEqual([(x["name"], x["declared"], x["last_used"]) for x in g], [("Counter-Strike 2", 36000000000, 1760000000)])
            self.assertEqual(g[0]["path"], os.path.join(lib2, "steamapps", "common", "cs2"))
            os.makedirs(os.path.join(d, "epic"))
            with open(os.path.join(d, "epic", "A.item"), "w", encoding="utf-8") as f:
                f.write('{"DisplayName":"Fortnite","InstallLocation":"D:\\\\Fortnite","InstallSize":5,"AppName":"F","AppCategories":["public","games"]}')
            self.assertEqual(apps.epic_games(os.path.join(d, "epic"))[0]["name"], "Fortnite")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_derniere_ouverture(self):
        import codecs
        import struct
        t = 1760000000
        blob = b"\0" * 60 + struct.pack("<Q", int((t + 11644473600) * 1e7)) + b"\0" * 4
        u = apps.parse_userassist([(codecs.encode("{6D809377-6AF0-444B-8957-A3773F02200E}\\Truc\\truc.exe", "rot13"), blob), ("court", b"x")], {"ProgramW6432": "C:\\Program Files"})
        self.assertEqual(int(apps.last_opened("C:\\Program Files\\Truc", u)), t)
        self.assertIsNone(apps.last_opened("C:\\Program Files\\Tru", u))

    def test_dossiers_trop_larges(self):
        for p in ("C:\\", "C:\\Program Files", "C:\\Windows\\System32", "C:\\Users\\a", "C:\\Users\\a\\AppData\\Local", "C:\\Users\\a\\Downloads", "C:\\ProgramData\\Package Cache\\{1}"):
            self.assertTrue(apps.TOO_WIDE.match(p), p)
        for p in ("C:\\Program Files\\VLC", "C:\\Users\\a\\AppData\\Local\\Discord", "D:\\Jeux"):
            self.assertFalse(apps.TOO_WIDE.match(p), p)

    @unittest.skipUnless(IS_WIN, "Windows")
    def test_vrai_registre(self):
        j = apps.AppsJob()
        j.run()
        self.assertEqual(j.state, "done", j.error)
        self.assertGreater(len(j.items), 3)


@unittest.skipUnless(IS_WIN, "Windows")
class VraiWindows(unittest.TestCase):
    def test_dossier_windows(self):
        """Dans C:\\Windows, un fichier à plusieurs noms n'est compté qu'une fois ; les deux lecteurs sont d'accord."""
        p = os.path.join(os.environ["SystemRoot"], "System32", "drivers")
        a, b = scan(p), scan(p, native_on=False)
        self.assertEqual((a.root.size, a.files, a.hard_files, a.denied), (b.root.size, b.files, b.hard_files, b.denied))

    def test_jonction(self):
        import subprocess
        d = tempfile.mkdtemp(prefix="tomap-jonction-")
        try:
            write(os.path.join(d, "vrai", "a.bin"), 50000)
            subprocess.check_call(["cmd", "/c", "mklink", "/J", os.path.join(d, "lien"), os.path.join(d, "vrai")], stdout=subprocess.DEVNULL)
            for nat in (True, False):
                s = scan(d, nat)
                self.assertEqual((s.root.size, s.links), (50000, 1))
        finally:
            subprocess.call(["cmd", "/c", "rmdir", os.path.join(d, "lien")])
            shutil.rmtree(d, ignore_errors=True)

    def test_fichier_creux(self):
        d = tempfile.mkdtemp(prefix="tomap-creux-")
        try:
            import subprocess
            p = os.path.join(d, "disque.img")
            open(p, "wb").close()
            subprocess.check_call(["fsutil", "sparse", "setflag", p])
            with open(p, "r+b") as f:
                f.truncate(500 * MB)
            for nat in (True, False):
                s = scan(d, nat)
                self.assertLess(s.root.size, 20 * MB)
                self.assertEqual(s.sparse_files, 1)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
