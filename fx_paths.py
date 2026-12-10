"""Cartelle di MergeFX+: il codice (in sola lettura una volta installato in Program Files) e i dati dell'utente
(impostazioni, log, suoni dell'X-PAD) in %APPDATA%\\MergeFX+, che restano anche quando il programma si aggiorna."""
import os
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent            # codice del programma
FROZEN = getattr(sys, "frozen", False)                # exe (PyInstaller) invece che avviato dai sorgenti


def _data_dir():
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "MergeFX+"
    return Path.home() / ".mergefx" if FROZEN else APP_DIR   # (fuori da Windows: prove dai sorgenti)


DATA_DIR = _data_dir()
DATA_DIR.mkdir(parents=True, exist_ok=True)

_old = APP_DIR / "samples"                            # suoni messi accanto al programma (versioni dai sorgenti)
SAMPLES = _old if _old.is_dir() and any(_old.iterdir()) else DATA_DIR / "samples"
SAMPLES.mkdir(exist_ok=True)
