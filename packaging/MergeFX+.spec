# PyInstaller: dist/MergeFX+/MergeFX+.exe (una cartella, non un file solo: parte più in fretta e numba tiene la cache).
# Dalla cartella del repo:  pyinstaller --noconfirm --clean packaging/MergeFX+.spec
import glob
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
OURS = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(ROOT, "fx_*.py"))) + ["midi_io"]
ICON = os.path.join(SPECPATH, "MergeFX+.ico")

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],                                   # per trovare le dipendenze del codice di MergeFX+
    hiddenimports=["mido.backends.pygame"],          # backend MIDI scelto per nome (MIDO_BACKEND)
    datas=[(os.path.join(ROOT, f"{m}.py"), "app") for m in OURS] + [
        (os.path.join(ROOT, "MergeFX+.py"), "app"),
        (os.path.join(ROOT, "mapping", "MergeFX+", "DDJ-FLX6.midi.csv"), os.path.join("app", "mapping", "MergeFX+")),
    ],
    excludes=["scipy", "matplotlib", "PIL", "IPython", "pytest"],
)
a.pure = [m for m in a.pure if m[0] not in OURS]     # il codice di MergeFX+ resta in chiaro in app/ (cache di numba)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MergeFX+", console=False,
          icon=ICON if os.path.exists(ICON) else None)
coll = COLLECT(exe, a.binaries, a.datas, name="MergeFX+")
