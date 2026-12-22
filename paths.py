"""Emplacements où Tomap range ses propres données (jamais ailleurs)."""
import json
import os
import threading

_lock = threading.Lock()


def app_dir(*sub):
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    d = os.path.join(base, "Tomap", *sub)
    os.makedirs(d, exist_ok=True)
    return d


def write_atomic(path, data):
    """Écrit à côté puis remplace : une coupure au mauvais moment ne laisse jamais un fichier à moitié écrit."""
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


# ---------------------------------------------------------------- préférences (thème, coches du plan…)
def _prefs_path():
    return os.path.join(app_dir(), "preferences.json")


def load_prefs():
    try:
        with open(_prefs_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_prefs(changes):
    with _lock:
        d = load_prefs()
        for k, v in changes.items():
            if v is None:
                d.pop(k, None)
            else:
                d[k] = v
        try:
            write_atomic(_prefs_path(), json.dumps(d, ensure_ascii=False).encode("utf-8"))
        except OSError:
            pass
        return d
