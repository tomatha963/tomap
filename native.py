"""Accès au lecteur de dossiers rapide (native/tomapscan.c). Absent ou bloqué : l'analyse se fait en Python, plus lentement."""
import ctypes
import os
import struct
import sys

IS_WIN = os.name == "nt"
HEAD = struct.Struct("<12I3Q2I")
_STR = ctypes.c_wchar_p if IS_WIN else ctypes.c_char_p
_lib = False


def library():
    global _lib
    if _lib is False:
        _lib = None
        if not os.environ.get("TOMAP_NO_NATIVE"):
            base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
            name = "tomapscan.dll" if IS_WIN else "tomapscan.so"
            for p in (os.path.join(base, name), os.path.join(base, "native", name)):
                if os.path.isfile(p):
                    try:
                        lib = ctypes.CDLL(p)
                        lib.tm_start.argtypes = [_STR, _STR, ctypes.c_int, ctypes.c_uint32]
                        lib.tm_start.restype = ctypes.c_void_p
                        lib.tm_next.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint64, ctypes.c_uint32]
                        lib.tm_next.restype = ctypes.c_int64
                        lib.tm_cancel.argtypes = [ctypes.c_void_p]
                        lib.tm_free.argtypes = [ctypes.c_void_p, ctypes.c_int]
                        if lib.tm_version() == 1:
                            _lib = lib
                            break
                    except (OSError, AttributeError):
                        pass
    return _lib


def read_dirs(root, windir, threads, cluster, stop):
    """Génère, dossier par dossier : (en-tête, tailles, dates, nombres, noms). Un dossier arrive toujours avant ses sous-dossiers."""
    lib = library()
    enc = (lambda s: s) if IS_WIN else os.fsencode
    if IS_WIN:
        root = root if root.startswith("\\\\?\\") else "\\\\?\\UNC\\" + root[2:] if root.startswith("\\\\") else "\\\\?\\" + root
        windir = "\\\\?\\" + windir if windir else None
    codec, errors, wide = ("utf-16-le", "surrogatepass", 2) if IS_WIN else ("utf-8", "surrogateescape", 1)
    ctx = lib.tm_start(enc(root), enc(windir) if windir else None, threads, cluster)
    if not ctx:
        raise MemoryError("lecteur")
    cap = 4 * 1024 * 1024
    buf = ctypes.create_string_buffer(cap)
    cancelled = False
    try:
        while True:
            if stop() and not cancelled:
                cancelled = True
                lib.tm_cancel(ctx)
            n = lib.tm_next(ctx, buf, cap, 60)
            if n == -1:
                return
            if n < 0:
                cap = -n + 1024
                buf = ctypes.create_string_buffer(cap)
                continue
            if n == 0:
                continue
            data = ctypes.string_at(buf, n)
            view = memoryview(data)
            off = 0
            while off < n:
                h = HEAD.unpack_from(data, off)
                nfile, next_, nhard = h[5], h[6], h[7]
                a = off + 80
                k64, k32 = nfile + next_ + 2 * nhard, nfile + next_ + nhard
                q = view[a:a + 8 * k64].cast("Q").tolist() if k64 else ()
                a += 8 * k64
                i = view[a:a + 4 * k32].cast("I").tolist() if k32 else ()
                a += 4 * k32
                names = data[a:a + h[15] - wide].decode(codec, errors).split("\0") if h[15] else ()
                yield h, q, i, names
                off += h[0]
    finally:
        lib.tm_free(ctx, threads)
