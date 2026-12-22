"""Tests du check-up et du serveur local."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_DATA = tempfile.mkdtemp(prefix="tomap-test-")
os.environ["LOCALAPPDATA"] = _DATA

import checkup  # noqa: E402
import drives  # noqa: E402
import server  # noqa: E402
import updater  # noqa: E402

IS_WIN = os.name == "nt"
GB = 1024 ** 3


def base(**k):
    d = {"time": time.time(), "admin": True, "os": {"ram_total_kb": 16 * 1024 * 1024}, "disks": [], "volumes": [], "ram": [], "gpus": [], "live": {}}
    d.update(k)
    return d


def keys(d):
    return {f["key"] for f in checkup.analyze(d)}


class Checkup(unittest.TestCase):
    def test_messages_rassurants(self):
        ev = [{"id": 98, "src": "Microsoft-Windows-Ntfs", "lvl": 4, "msg": "Le volume C: est sain."}] * 5 + [{"id": 157, "src": "disk", "lvl": 3}]
        self.assertNotIn("disk_events", keys(base(ev_disk=ev)))
        self.assertIn("disk_events", keys(base(ev_disk=[{"id": 7, "src": "disk", "lvl": 2}])))

    def test_faux_ecran_bleu(self):
        self.assertNotIn("bsod", keys(base(ev_crash=[{"id": 1001, "src": "Microsoft-Windows-Dhcp-Client", "msg": "adresse"}])))
        self.assertIn("bsod", keys(base(ev_crash=[{"id": 1001, "src": "Microsoft-Windows-WER-SystemErrorReporting", "msg": "x"}])))

    def test_un_arret_deux_traces(self):
        ev = [{"id": 41, "t": "2026-12-10T10:00:05.0000000+01:00"}, {"id": 6008, "t": "2026-12-10T10:00:20.0000000+01:00"}, {"id": 41, "t": "2026-12-08T10:00:00.0000000+01:00"}]
        self.assertEqual(len(checkup.hard_stops(base(ev_crash=ev))), 2)

    def test_portable(self):
        g = [{"name": "Intel(R) UHD Graphics", "hres": 1920}, {"name": "NVIDIA GeForce RTX 3050 Laptop GPU", "hres": None}]
        ram = [{"cap": 8 * GB, "conf": 2666, "type": 26, "part": "F4-3200C16", "slot": "A"}, {"cap": 8 * GB, "conf": 2666, "type": 26, "part": "F4-3200C16", "slot": "B"}]
        self.assertTrue({"gpu_mobo", "ram_xmp"} <= keys(base(gpus=g, ram=ram)))
        self.assertFalse({"gpu_mobo", "ram_xmp"} & keys(base(gpus=g, ram=ram, laptop=True)))

    def test_ecrans(self):
        f = [x for x in checkup.analyze(base(displays=[{"name": "ZOWIE XL LCD", "hz": 60, "max_hz": 240}, {"name": "MSI G24C4", "hz": 144, "max_hz": 144}])) if x["key"] == "hz"]
        self.assertEqual(len(f), 1)
        self.assertIn("ZOWIE", f[0]["title"])
        self.assertEqual(f[0]["open"], "display")

    def test_suivi(self):
        d = base()
        a = [checkup.F("bad", "x", "Disque plein", "", key="sys_full"), checkup.F("warn", "x", "60 Hz", "", key="hz")]
        self.assertIsNone(checkup.compare_with_last(d, a))
        p = checkup.compare_with_last(d, [checkup.F("warn", "x", "60 Hz", "", key="hz"), checkup.F("warn", "x", "XMP", "", key="ram_xmp")])
        self.assertEqual((p["score"], p["fixed"], p["new"]), (78, ["Disque plein"], ["XMP"]))

    def test_cibles_connues(self):
        self.assertTrue(all(t in server.OPEN_TARGETS for t, _ in checkup.SETTINGS.values()))
        import insights
        self.assertTrue(all(a is None or a.startswith("view:") or a in server.OPEN_TARGETS for _, _, _, a in insights.ITEMS.values()))

    @unittest.skipUnless(IS_WIN, "Windows")
    def test_vrai_checkup(self):
        j = checkup.CheckupJob()
        j.start()
        t = time.time()
        while j.state == "running" and time.time() - t < 280:
            time.sleep(1)
        self.assertEqual(j.state, "done", j.error)
        self.assertEqual(j.data.get("reached"), "end")
        self.assertIsNotNone(j.data.get("laptop"))
        print("\ncheck-up : %.0f s, score %d" % (j.finished - j.started, checkup.score(j.findings)))
        for f in j.findings:
            print("  [%s] %s" % (f["sev"], f["title"]))
        print("  écrans :", j.data["displays"])
        self.assertIn("Check-up Tomap", checkup.report(j))

    @unittest.skipUnless(IS_WIN, "Windows")
    def test_vrai_enregistrement(self):
        r = checkup.Recorder(15)
        r.start()
        t = time.time()
        while r.state == "running" and time.time() - t < 40:
            time.sleep(1)
        self.assertEqual(r.state, "done", r.error)
        self.assertGreater(len(r.samples), 8)
        print("\nenregistrement :", r.samples[-1]["disks"], r.counters.get("disks"))
        self.assertTrue(r.summary()["findings"])

    @unittest.skipUnless(IS_WIN, "Windows")
    def test_disques(self):
        d = drives.list_drives()
        self.assertTrue(any(x["system"] for x in d))
        print("\ndisques :", [(x["root"], x["type"], x["label"]) for x in d])


class Serveur(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.start_server(0)
        cls.port = cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(_DATA, ignore_errors=True)

    def call(self, path, body=None, headers=None):
        h = {"X-Tomap": "1"} if headers is None else headers
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), data=None if body is None else json.dumps(body).encode(), headers=h)
        try:
            with urllib.request.urlopen(r, timeout=20) as x:
                raw = x.read()
                return x.status, json.loads(raw) if path.startswith("/api") else raw
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_sites_exterieurs_refuses(self):
        self.assertEqual(self.call("/api/quit", {}, {})[0], 403)
        self.assertEqual(self.call("/api/version", None, {"Host": "piege.example:%d" % self.port})[0], 403)
        self.assertEqual(self.call("/api/version", None, {})[1]["app"], "Tomap")

    def test_fichiers(self):
        self.assertEqual(self.call("/")[0], 200)
        self.assertEqual(self.call("/../server.py")[0], 404)
        self.assertEqual(self.call("/..%2fserver.py")[0], 404)

    def test_erreurs_propres(self):
        self.assertEqual(self.call("/api/scan", {"root": "/nexiste/pas"})[0], 400)
        self.assertEqual(self.call("/api/open", {"target": "calc"})[0], 404)
        self.assertEqual(self.call("/api/reveal", {"path": "\\\\serveur\\partage"})[0], 403)
        self.assertEqual(self.call("/api/history/diff?old=x&new=y")[0], 500)

    def test_analyse_complete(self):
        d = tempfile.mkdtemp(prefix="tomap-serveur-")
        try:
            with open(os.path.join(d, "a.txt"), "wb") as f:
                f.write(b"x" * 100000)
            self.assertEqual(self.call("/api/scan", {"root": d})[0], 200)
            for _ in range(100):
                p = self.call("/api/progress")[1]
                if p["state"] != "running":
                    break
                time.sleep(.05)
            self.assertEqual(p["state"], "done", p)
            s = self.call("/api/summary")[1]
            self.assertEqual(s["size"], 100000)
            for path in ("/api/node?id=0", "/api/top", "/api/search?q=a", "/api/apps", "/api/history", "/api/drives", "/api/dupes/result", "/api/prefs"):
                self.assertEqual(self.call(path)[0], 200, path)
            self.assertEqual(self.call("/api/node?id=999999")[0], 404)
            self.assertIn("a.txt", self.call("/api/export", {})[1]["text"])
            # rouverte depuis le disque
            for _ in range(50):
                if server.scanner.snapshot_time(p["root"]):
                    break
                time.sleep(.05)
            server.State.scans.clear()
            self.assertEqual(self.call("/api/scan/open", {"root": d})[0], 200)
            self.assertTrue(self.call("/api/summary")[1]["restored"])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_preferences(self):
        self.call("/api/prefs", {"theme": "light", "intrus": 1})
        p = self.call("/api/prefs")[1]
        self.assertEqual(p["theme"], "light")
        self.assertNotIn("intrus", p)

    def test_deux_tomap(self):
        with self.assertRaises(OSError):
            server.start_server(self.port)


class MiseAJour(unittest.TestCase):
    def test_versions(self):
        v = updater._vt
        self.assertTrue(v("2.0.0") > v("1.1.7") and v("v1.10.0") > v("1.9.9") and v("2.0") == v("2.0.0"))

    def test_script(self):
        t = updater.build_script([1, 2], r"C:\t\n.exe", r"C:\a b\Tomap.exe")
        self.assertIn('move /y "C:\\t\\n.exe" "C:\\a b\\Tomap.exe"', t)


if __name__ == "__main__":
    unittest.main(verbosity=2)
