import os, sys, time
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(1, os.getcwd())
kind, root, n, sw = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4])
sys.setswitchinterval(sw)
if kind == "old":
    import scanner_old as sc; s = sc.Scan(root)
else:
    import scanner as sc; s = sc.Scan(root, n)
t = time.time(); s.start().join(); el = time.time() - t
print("BENCH", kind, "lecteurs", n, "switch", sw, s.state, s.error, "files", s.files, "dirs", s.dirs, "Go %.2f" % (s.bytes / 2**30), "%.1fs" % el,
      "hard", getattr(s, "hard_files", None), "Go %.2f" % (getattr(s, "hard_saved", 0) / 2**30), "denied", s.denied, flush=True)
