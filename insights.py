"""Plan de nettoyage : repère ce qu'on peut alléger. Tomap ne fait que montrer, il ne supprime jamais rien.

Trois niveaux :
- safe : se recrée tout seul ou ne sert plus, peut partir sans risque ;
- sort : tes affaires, à trier toi-même ;
- know : bon à savoir (réglage de Windows ou d'un logiciel, à faire en connaissance de cause).
"""
import re
import time

MB = 1024 * 1024
GB = 1024 * MB
YEAR = 365 * 86400

# clé : (niveau, titre, explication, bouton : cible de la liste blanche de server.OPEN_TARGETS)
ITEMS = {
    "recycle": ("safe", "Corbeille", "Des fichiers déjà supprimés qui prennent encore de la place. Clic droit sur la Corbeille › Vider la corbeille.", "recycle"),
    "temp": ("safe", "Fichiers temporaires", "Laissés par Windows et tes applis. Dans les paramètres de stockage : Fichiers temporaires › Supprimer les fichiers.", "storage"),
    "winold": ("safe", "Ancienne version de Windows", "Copie gardée après une grosse mise à jour de Windows. À retirer avec « Nettoyage de disque » › Nettoyer les fichiers système. Ensuite, tu ne pourras plus revenir à l'ancienne version.", "cleanmgr"),
    "winupdate": ("safe", "Mises à jour Windows déjà installées", "Fichiers téléchargés par Windows Update. « Nettoyage de disque » › Nettoyer les fichiers système.", "cleanmgr"),
    "adobe_cache": ("safe", "Caches Adobe", "Aperçus de Premiere, After Effects et Camera Raw. À vider depuis le logiciel : Préférences › Cache multimédia. Ils se recréent à l'ouverture d'un projet.", None),
    "video_previews": ("safe", "Rendus d'aperçu vidéo", "Rendus temporaires de Premiere ou DaVinci Resolve. Utiles seulement pour un projet en cours, ils se recalculent.", None),
    "gpu_cache": ("safe", "Cache de la carte graphique", "Shaders préparés par les jeux. « Nettoyage de disque » › Cache de nuanceurs DirectX. Il se reconstruit en jouant.", "cleanmgr"),
    "gpu_setup": ("safe", "Anciens installeurs de pilotes graphiques", "Fichiers d'installation laissés par NVIDIA ou AMD après une mise à jour du pilote.", None),
    "browser_cache": ("safe", "Cache des navigateurs", "Pages et images gardées par Chrome, Edge, Opera, Firefox… À vider dans le navigateur : Ctrl+Maj+Suppr, en ne cochant que « Images et fichiers en cache ».", None),
    "app_cache": ("safe", "Cache des applis", "Images et sons gardés par Discord, Spotify, Teams… Ferme l'appli avant de vider le dossier, elle le recrée.", None),
    "dumps": ("safe", "Rapports de plantage", "Fichiers de diagnostic écrits quand une appli ou Windows plante.", "cleanmgr"),
    "dev_cache": ("safe", "Caches de développement", "Paquets npm, pip, NuGet, Gradle… déjà téléchargés. Ils se retéléchargent au besoin.", None),
    "downloads": ("sort", "Téléchargements", "Souvent plein d'installeurs et de fichiers déjà utilisés. Trie-le par taille.", None),
    "desktop": ("sort", "Bureau", "Les gros rushs et projets seraient mieux sur un autre disque.", None),
    "old_files": ("sort", "Gros fichiers oubliés", "Tes fichiers de plus de 100 Mo qui n'ont pas changé depuis plus d'un an.", "view:old"),
    "adobe_old": ("sort", "Anciennes versions d'Adobe", "Plusieurs versions du même logiciel sont installées. À désinstaller depuis Creative Cloud.", None),
    "node_modules": ("sort", "Dossiers node_modules", "Dépendances de projets de code. « npm install » les recrée pour les projets que tu reprends.", None),
    "iphone": ("sort", "Sauvegardes d'iPhone ou d'iPad", "Faites par iTunes ou l'app Appareils Apple. Garde la plus récente si tu n'as pas de sauvegarde iCloud.", None),
    "steam_dl": ("sort", "Téléchargements Steam inachevés", "Jeux ou mises à jour en cours de téléchargement. Termine-les ou annule-les dans Steam.", None),
    "hiber": ("know", "Fichier de veille prolongée", "Windows y range la mémoire quand le PC s'éteint, pour redémarrer plus vite. Il disparaît si tu désactives la veille prolongée.", None),
    "wsl": ("know", "Disques virtuels Docker et Linux", "Ces fichiers grossissent mais ne rétrécissent jamais tout seuls, même après un ménage dans Docker ou WSL.", None),
}
LEVELS = {"safe": "Sans risque", "sort": "À trier", "know": "Bon à savoir"}
ORDER = {"safe": 0, "sort": 1, "know": 2}

INSTALLERS = {".exe", ".msi", ".msix", ".iso", ".zip", ".rar", ".7z", ".dmg", ".img"}
USER_CATS = {"Vidéos", "Images", "Audio", "Archives & images disque", "Projets créatifs", "Documents", "Autres"}
ADOBE_YEAR = re.compile(r"^(adobe .+?) (?:cc )?(20\d\d)$")
APP_CACHE = {"cache", "code cache", "gpucache", "browsercache", "cacheddata"}


def _ancestors(n, k=6):
    out = []
    p = n.parent
    while p is not None and len(out) < k:
        out.append(p.name.lower().rstrip("\\/"))
        p = p.parent
    return out + [""] * (k - len(out))


def _key(n):
    """Clé du plan pour ce dossier, ou None."""
    nm = n.name.lower()
    if nm not in _NAMES and not nm.endswith((".noindex", "video previews", "audio previews")):
        return None
    a = _ancestors(n)
    p1, p2, p3 = a[0], a[1], a[2]
    if nm in ("downloads", "téléchargements"):
        return "downloads" if p2 == "users" else None
    if nm in ("desktop", "bureau"):
        return "desktop" if p2 == "users" or (p1.startswith("onedrive") and p3 == "users") else None
    if nm == "temp":
        return "temp" if p1 in ("local", "windows") else None
    if nm == "$recycle.bin":
        return "recycle" if n.depth == 1 else None
    if nm in ("windows.old", "$windows.~bt", "$windows.~ws", "$getcurrent"):
        return "winold" if n.depth == 1 else None
    if nm == "download":
        return "winupdate" if p1 == "softwaredistribution" else None
    if nm == "deliveryoptimization":
        return "winupdate"
    if nm in ("media cache files", "media cache", "peak files"):
        return "adobe_cache"
    if nm.endswith(".noindex"):
        return "adobe_cache" if nm.startswith("disk cache") else None
    if nm.endswith((" video previews", " audio previews")) or nm == "cacheclip":
        return "video_previews"
    if nm in ("dxcache", "glcache", "nv_cache", "d3dscache", "dxccache"):
        return "gpu_cache"
    if nm == "shadercache":
        return "gpu_cache" if p1 == "steamapps" else None
    if nm == "displaydriver":
        return "gpu_setup" if p1 == "nvidia" else None
    if nm == "downloader":
        return "gpu_setup" if p1 == "nvidia corporation" else None
    if nm == "amd":
        return "gpu_setup" if n.depth == 1 else None
    if nm in ("crashdumps", "livekernelreports", "minidump"):
        return "dumps"
    if nm == "downloading":
        return "steam_dl" if p1 == "steamapps" else None
    if nm == "backup":
        return "iphone" if p1 == "mobilesync" else None
    if nm == "node_modules":
        return "node_modules"
    if nm in ("npm-cache", "_cacache"):
        return "dev_cache"
    if nm == "packages":
        return "dev_cache" if p1 == ".nuget" else None
    if nm == "caches":
        return "dev_cache" if p1 == ".gradle" else None
    if nm == "registry":
        return "dev_cache" if p1 == ".cargo" else None
    if nm == "huggingface":
        return "dev_cache" if p1 == ".cache" else None
    if nm in ("storage", "data") and p1 == "spotify":
        return "app_cache" if p2 == "local" else None
    if nm == "cache" and p1 == "cameraraw":
        return "adobe_cache"
    if nm == "cache" and p1 in ("pip", "yarn"):
        return "dev_cache"
    if nm == "cache2" and "profiles" in a:
        return "browser_cache"
    if nm in APP_CACHE:
        if any(x in ("user data", "opera software") for x in a) or p1.startswith("opera "):
            return "browser_cache"
        if p2 in ("roaming", "local") and "appdata" in a:
            return "app_cache"
    return None


_NAMES = {
    "downloads", "téléchargements", "desktop", "bureau", "temp", "$recycle.bin", "windows.old", "$windows.~bt", "$windows.~ws",
    "$getcurrent", "download", "deliveryoptimization", "media cache files", "media cache", "peak files", "cacheclip", "dxcache",
    "glcache", "nv_cache", "d3dscache", "dxccache", "shadercache", "displaydriver", "downloader", "amd", "crashdumps",
    "livekernelreports", "minidump", "downloading", "backup", "node_modules", "npm-cache", "_cacache", "packages", "caches",
    "registry", "huggingface", "storage", "data", "cache2",
} | APP_CACHE


def compute(scan, min_size=100 * MB, now=None):
    now = now or time.time()
    found = {}      # clé -> [dossiers]
    taken = {}      # id du dossier -> clé (pour ne jamais compter deux fois un dossier dans un autre)
    for n in scan.nodes:            # un parent passe toujours avant ses enfants
        if n.size < MB:
            continue
        k = _key(n)
        if k is None:
            continue
        lvl, p, skip = ITEMS[k][0], n.parent, False
        while p is not None:
            pk = taken.get(p.id)
            if pk == k or (pk and lvl == "safe" and ITEMS[pk][0] == "safe"):
                skip = True
                break
            p = p.parent
        if skip:
            continue
        taken[n.id] = k
        found.setdefault(k, []).append(n)

    out = {}
    for k, nodes in found.items():
        nodes.sort(key=lambda n: n.size, reverse=True)
        out[k] = _entry(k, sum(n.size for n in nodes), sum(n.nfiles for n in nodes), len(nodes), nodes[0].path(), nodes[0].id,
                        [{"path": n.path(), "size": n.size, "id": n.id} for n in nodes[:6]])

    if "downloads" in out:
        old = [0, 0]
        for d in found["downloads"]:
            stack = [d]
            while stack:
                n = stack.pop()
                stack.extend(n.children)
                for s, name, last in n.files:
                    i = name.rfind(".")
                    if i > 0 and name[i:].lower() in INSTALLERS and now - last > 30 * 86400:
                        old[0] += s
                        old[1] += 1
        if old[0] >= 50 * MB:
            out["downloads"]["installers"] = {"size": old[0], "count": old[1]}

    old = [f for f in scan.big if f[0] >= 100 * MB and f[3] in USER_CATS and now - f[2] > YEAR and not _inside_safe(f[4], taken)]
    if old:
        out["old_files"] = _entry("old_files", sum(f[0] for f in old), len(old), 1, None, None, [])

    adobe = {}
    for n in scan.nodes:
        m = ADOBE_YEAR.match(n.name.lower())
        if m and n.size > 50 * MB and n.parent is not None and n.parent.name.lower() == "adobe":
            adobe.setdefault(m.group(1), []).append((int(m.group(2)), n))
    olds = [n for v in adobe.values() if len(v) > 1 for _, n in sorted(v, key=lambda x: x[0])[:-1]]
    if olds:
        olds.sort(key=lambda n: n.size, reverse=True)
        out["adobe_old"] = _entry("adobe_old", sum(n.size for n in olds), sum(n.nfiles for n in olds), len(olds), olds[0].path(), olds[0].id,
                                  [{"path": n.path(), "size": n.size, "id": n.id} for n in olds[:6]])

    for s, name, last, cat, node in scan.big:
        nl = name.lower()
        k = "hiber" if nl == "hiberfil.sys" and node.parent is None else "wsl" if nl in ("ext4.vhdx", "docker_data.vhdx") else \
            "dumps" if nl == "memory.dmp" else None
        if k and not (k == "dumps" and _inside_safe(node, taken)):
            e = out.get(k) or _entry(k, 0, 0, 0, None, node.id, [])
            e["size"] += s
            e["nfiles"] += 1
            e["count"] += 1
            e["path"] = e["path"] or scan._join(node, name)
            out[k] = e

    items = [e for e in out.values() if e["size"] >= min_size]
    items.sort(key=lambda e: (ORDER[e["level"]], -e["size"]))
    return {"items": items, "safe": sum(e["size"] for e in out.values() if e["level"] == "safe"),
            "sort": sum(e["size"] for e in out.values() if e["level"] == "sort" and e["key"] not in ("old_files",))}


def _inside_safe(n, taken):
    while n is not None:
        k = taken.get(n.id)
        if k and ITEMS[k][0] == "safe":
            return True
        n = n.parent
    return False


def _entry(key, size, nfiles, count, path, nid, where):
    lvl, title, text, action = ITEMS[key]
    return {"key": key, "level": lvl, "title": title, "text": text, "action": action, "size": size, "nfiles": nfiles,
            "count": count, "path": path, "id": nid, "where": where}
