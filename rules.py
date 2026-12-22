"""Classement des dossiers et fichiers par catégorie."""
import os
import re

SYSTEM_DRIVE = os.environ.get("SystemDrive", "C:").lower()
RULES_VERSION = 2     # à augmenter quand les règles changent : l'onglet Évolution le signale

CATEGORIES = [
    "Jeux", "Adobe & création", "Programmes", "Données d'applis", "Windows & système", "Corbeille",
    "Caches & temporaires", "Dev & code", "Vidéos", "Images", "Audio",
    "Archives & images disque", "Projets créatifs", "Documents", "Autres",
]

DIR_RULES = [  # (fragment de chemin en minuscules, catégorie) — le premier qui correspond gagne
    ("\\$recycle.bin", "Corbeille"),
    ("/.trash", "Corbeille"),
    ("\\steamapps\\shadercache", "Caches & temporaires"),
    ("\\steamapps\\", "Jeux"), ("\\steamlibrary", "Jeux"), ("\\riot games", "Jeux"),
    ("\\epic games", "Jeux"), ("\\xboxgames", "Jeux"), ("\\ubisoft game launcher\\games", "Jeux"),
    ("\\ea games", "Jeux"), ("\\electronic arts", "Jeux"), ("\\gog galaxy\\games", "Jeux"),
    ("\\gog games", "Jeux"), ("\\battle.net", "Jeux"), ("\\blizzard", "Jeux"),
    ("\\curseforge", "Jeux"), ("\\.minecraft", "Jeux"), ("\\roblox", "Jeux"),
    ("\\rockstar games", "Jeux"), ("\\hoyoplay", "Jeux"), ("\\ankama", "Jeux"),
    ("\\my games\\", "Jeux"), ("\\saved games\\", "Jeux"), ("\\games\\", "Jeux"), ("\\jeux\\", "Jeux"),
    ("\\windowsapps", "Programmes"),
    ("\\npm-cache", "Caches & temporaires"), ("\\_cacache", "Caches & temporaires"),
    ("\\node_modules", "Dev & code"), ("\\.git\\", "Dev & code"), ("\\.venv", "Dev & code"),
    ("\\site-packages", "Dev & code"), ("\\.gradle", "Dev & code"), ("\\.nuget", "Dev & code"),
    ("\\.cargo", "Dev & code"), ("\\.rustup", "Dev & code"), ("\\android\\sdk", "Dev & code"),
    ("\\.vscode", "Dev & code"), ("\\docker\\", "Dev & code"), ("\\wsl\\", "Dev & code"),
    ("\\.cache", "Caches & temporaires"), ("\\temp\\", "Caches & temporaires"), ("\\tmp\\", "Caches & temporaires"),
    ("\\cache", "Caches & temporaires"), ("\\code cache", "Caches & temporaires"), ("\\gpucache", "Caches & temporaires"),
    ("\\crashdumps", "Caches & temporaires"), ("\\dxcache", "Caches & temporaires"), ("\\glcache", "Caches & temporaires"),
    ("\\d3dscache", "Caches & temporaires"), ("\\shadercache", "Caches & temporaires"), ("\\media cache", "Caches & temporaires"),
    ("\\softwaredistribution\\download", "Caches & temporaires"),
    ("\\adobe\\", "Adobe & création"), ("\\maxon", "Adobe & création"),
    ("\\blender foundation", "Adobe & création"), ("\\blackmagic design", "Adobe & création"),
    ("\\program files", "Programmes"), ("\\appdata\\local\\programs", "Programmes"),
    ("\\appdata\\", "Données d'applis"), ("\\programdata\\", "Données d'applis"),
]
ROOT_RULES = [  # chemins qui commencent par…
    (SYSTEM_DRIVE + "\\windows", "Windows & système"),
    (SYSTEM_DRIVE + "\\programdata\\microsoft", "Windows & système"),
    (SYSTEM_DRIVE + "\\system volume information", "Windows & système"),
    (SYSTEM_DRIVE + "\\recovery", "Windows & système"),
    (SYSTEM_DRIVE + "\\windows.old", "Windows & système"),
]
SYSTEM_FILES = {"pagefile.sys", "hiberfil.sys", "swapfile.sys", "dumpstack.log", "dumpstack.log.tmp", "memory.dmp"}

EXT_CATS = {}
for _cat, _exts in {
    "Vidéos": "mp4 mov mkv avi webm m4v mxf wmv flv mts m2ts vob braw r3d insv",
    "Images": "jpg jpeg png gif bmp webp heic heif avif tif tiff raw cr2 cr3 nef arw dng raf orf svg ico exr hdr",
    "Audio": "mp3 wav flac aac ogg m4a wma aiff aif opus mid",
    "Archives & images disque": "zip rar 7z tar gz bz2 xz zst iso img dmg vhd vhdx cab msi msix",
    "Projets créatifs": "psd psb ai aep prproj indd indt idml blend c4d fbx obj max ma mb spp sbs xd fig kra clip afphoto afdesign afpub mogrt drp als flp",
    "Documents": "pdf doc docx xls xlsx ppt pptx odt ods odp txt md csv rtf epub pages numbers key",
    "Dev & code": "py js ts tsx jsx json pdb lib dll cs cpp h hpp java class jar go rs php sql",
}.items():
    for _e in _exts.split():
        EXT_CATS["." + _e] = _cat

# Catégories héritées qu'un sous-dossier peut encore préciser
_APP = {"Jeux", "Adobe & création", "Caches & temporaires", "Dev & code"}
REFINABLE = {
    "Programmes": _APP,
    "Données d'applis": _APP | {"Programmes", "Windows & système"},
    "Adobe & création": {"Caches & temporaires"},
}

_LONGEST = max(len(f) for f, _ in DIR_RULES)
_ANY = re.compile("|".join(re.escape(f) for f, _ in DIR_RULES))


def classify_dir(path_lower, parent_cat):
    """Catégorie d'un dossier. Une catégorie héritée est définitive, sauf celles de REFINABLE
    (ex. Program Files\\Adobe -> Adobe, Program Files (x86)\\Steam\\steamapps -> Jeux)."""
    if parent_cat and parent_cat not in REFINABLE:
        return parent_cat
    p = path_lower.replace("/", "\\") + "\\"
    if not parent_cat or parent_cat == "Données d'applis":
        for prefix, cat in ROOT_RULES:
            if p.startswith(prefix + "\\"):
                return cat
    # Les dossiers parents ont déjà été examinés : seul le bout du chemin peut apporter du nouveau.
    tail = p[max(0, p.rfind("\\", 0, len(p) - 1) - _LONGEST):]
    if not _ANY.search(tail):
        return parent_cat
    allowed = REFINABLE.get(parent_cat)
    for frag, cat in DIR_RULES:
        if frag in tail and (allowed is None or cat in allowed):
            return cat
    return parent_cat


def classify_file(name_lower, ext, dir_cat):
    if dir_cat and dir_cat != "Données d'applis":
        return dir_cat
    if name_lower in SYSTEM_FILES:
        return "Windows & système"
    if dir_cat:
        return dir_cat
    return EXT_CATS.get(ext, "Autres")


def classify_path(path):
    """Catégorie d'un chemin complet, en redescendant depuis la racine (utile quand l'analyse part d'un sous-dossier)."""
    p = path.lower().replace("/", "\\").rstrip("\\")
    cat, i = None, p.find("\\")
    while i != -1:
        j = p.find("\\", i + 1)
        cat = classify_dir(p[:j] if j != -1 else p, cat)
        i = j
    return cat
