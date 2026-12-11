"""Génère file_version_info.txt (infos « Détails » de Tomap.exe) à partir de version.txt.

Un exe qui déclare un éditeur, un nom de produit et une description est mieux considéré par les antivirus.
"""
import os

here = os.path.dirname(os.path.abspath(__file__))
root = os.path.dirname(here)
with open(os.path.join(root, "version.txt"), encoding="utf-8") as f:
    v = f.read().strip()
parts = [int("".join(c for c in p if c.isdigit()) or 0) for p in v.split(".")][:3]
parts += [0] * (4 - len(parts))
t = tuple(parts)

text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040C04B0', [
      StringStruct('CompanyName', 'Tomatha'),
      StringStruct('FileDescription', 'Tomap - analyseur de disque et check-up du PC'),
      StringStruct('FileVersion', '{v}'),
      StringStruct('InternalName', 'Tomap'),
      StringStruct('LegalCopyright', 'Tomatha'),
      StringStruct('OriginalFilename', 'Tomap.exe'),
      StringStruct('ProductName', 'Tomap'),
      StringStruct('ProductVersion', '{v}')])]),
    VarFileInfo([VarStruct('Translation', [0x040C, 1200])])
  ]
)
"""
with open(os.path.join(root, "file_version_info.txt"), "w", encoding="utf-8") as f:
    f.write(text)
print("file_version_info.txt ->", v)
