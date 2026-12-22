"""Disques du PC : espace, type (SSD ou disque dur). Un lecteur réseau injoignable ne bloque pas l'interface."""
import os
import re
import shutil
import string
import threading

IS_WIN = os.name == "nt"
_ssd = {}


def usage(root):
    try:
        u = shutil.disk_usage(root)
        return {"total": u.total, "used": u.used, "free": u.free}
    except OSError:
        return None


def is_ssd(root):
    """True = SSD, False = disque dur, None = inconnu. Windows le sait par la « pénalité de recherche » du disque."""
    if not IS_WIN or not re.match(r"[A-Za-z]:", root):
        return None
    letter = root[0].upper()
    if letter not in _ssd:
        _ssd[letter] = _seek_penalty(letter)
    return _ssd[letter]


def _seek_penalty(letter):
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                  ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    f = k.CreateFileW("\\\\.\\%s:" % letter, 0, 3, None, 3, 0, None)     # aucun droit demandé : simple question au pilote
    if f == wintypes.HANDLE(-1).value:
        return None
    try:
        query = (ctypes.c_uint32 * 3)(7, 0, 0)            # StorageDeviceSeekPenaltyProperty
        out = (ctypes.c_uint32 * 3)()
        n = wintypes.DWORD()
        if k.DeviceIoControl(f, 0x2D1400, query, 12, out, 12, ctypes.byref(n), None) and n.value >= 9:
            return (out[2] & 0xFF) == 0
        return None
    finally:
        k.CloseHandle(f)


def _windows_drive(letter, sysdrive):
    import ctypes
    k32 = ctypes.windll.kernel32
    root = letter + ":\\"
    types = {2: "Amovible", 3: "Disque", 4: "Réseau", 6: "RAM"}
    dtype = k32.GetDriveTypeW(root)
    if dtype not in types:
        return None
    u = usage(root)
    if not u or not u["total"]:
        return None
    label, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
    k32.GetVolumeInformationW(root, label, 261, None, None, None, fs, 261)
    ssd = is_ssd(root) if dtype == 3 else None
    return dict(u, root=root, label=label.value, fs=fs.value, type="SSD" if ssd else "Disque dur" if ssd is False else types[dtype],
                ssd=ssd, system=root[:2].upper() == sysdrive)


def list_drives(timeout=2.5):
    if not IS_WIN:
        out = []
        for root in ["/"] + [os.path.join("/mnt", d) for d in (os.listdir("/mnt") if os.path.isdir("/mnt") else [])]:
            u = usage(root)
            if u:
                out.append(dict(u, root=root, label="", fs="", type="Disque", ssd=None, system=root == "/"))
        return out
    import ctypes
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    sysdrive = os.environ.get("SystemDrive", "C:").upper()
    found, threads = {}, []

    def probe(letter):
        try:
            d = _windows_drive(letter, sysdrive)
            if d:
                found[letter] = d
        except OSError:
            pass
    for i, letter in enumerate(string.ascii_uppercase):
        if mask & (1 << i):
            t = threading.Thread(target=probe, args=(letter,), daemon=True)
            t.start()
            threads.append(t)
    for t in threads:
        t.join(timeout)
    return [found[k] for k in sorted(found)]
