"""Scrive la versione in fx_version.py (GitHub Actions, prima di costruire l'exe).  Uso: python set_version.py 1.2.3"""
import sys
from pathlib import Path

version = sys.argv[1].lstrip("vV")
path = Path(__file__).resolve().parent.parent / "fx_version.py"
text = path.read_text(encoding="utf-8").splitlines()
path.write_text("\n".join(f'VERSION = "{version}"' if line.startswith("VERSION =") else line for line in text) + "\n",
                encoding="utf-8")
print("VERSION =", version)
