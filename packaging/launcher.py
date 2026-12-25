"""Avvio dell'exe di MergeFX+ (PyInstaller). Python e le librerie sono dentro l'exe; il codice di MergeFX+ resta in
chiaro in _internal/app, perché numba ha bisogno dei sorgenti per tenere in cache gli effetti compilati. La cache va
nei dati dell'utente (la cartella del programma, in Program Files, non è scrivibile)."""
import os
import runpy
import sys


def _deps():
    """Mai chiamata: elenca a PyInstaller cosa importa il codice in app/ (così lo include nell'exe)."""
    import ctypes, faulthandler, json, shutil, traceback, tkinter.messagebox, winreg  # noqa: F401,E401
    import fx_asio, fx_engine, fx_mapping, fx_paths, fx_splash, fx_ui, fx_update, fx_version, midi_io  # noqa: F401,E401
    import mido.backends.pygame  # noqa: F401


base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
app = os.path.join(base, "app")
local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
os.environ.setdefault("NUMBA_CACHE_DIR", os.path.join(local, "MergeFX+", "numba-cache"))
sys.path.insert(0, app)
sys.argv[0] = os.path.join(app, "MergeFX+.py")
runpy.run_path(sys.argv[0], run_name="__main__")
