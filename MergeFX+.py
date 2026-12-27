r"""MergeFX+: DJM-style effects on the DDJ-FLX6 Merge FX knobs, applied to rekordbox's audio.

rekordbox (output "MergeFX+", its own audio driver) -> MergeFX+ -> DDJ-FLX6 / PC speakers   (effects on the MASTER only)

Two sections: left Merge FX knob = FX 1, right = FX 2. Each one, chosen in the window:
  TIME FX   DJM effects (ECHO and DELAY from 1 ms, DUB ECHO, FILTER):
              knob = LEVEL/DEPTH, SHIFT + knob = TIME, SELECT = BEAT ▶ (SHIFT: BEAT ◀, from 1/16 to 1 ms),
              ON = ON/OFF (switching off: RELEASE FX REVERB, CUT or TAIL; DUB ECHO: send, tap or hold)
  X-PAD     like the RMX-1000: master ROLL or KICK / SNARE / CLAP / HI-HAT in time (BPM from the master):
              knob = beat (16 ... 1/32), SHIFT + knob = volume, SELECT = sound, hold ON = play
rekordbox mapping: mapping\apply.ps1 -Profile MergeFX+ (ON buttons = "abort Merge FX").

It also opens rekordbox, if it isn't open yet, and starts the audio as soon as rekordbox plays through it.
Without the driver (it comes with the installer) rekordbox can use VB-CABLE instead: output "CABLE In 16ch".

Usage:  MergeFX+.bat                      (window without console; the audio output is chosen in the program)
        python MergeFX+.py [flx6|pc]      (force the output)
        python MergeFX+.py --no-rekordbox (don't open rekordbox)
        python MergeFX+.py --list         (list the audio devices)
"""
import json
import shutil
import sys
from pathlib import Path

from fx_paths import APP_DIR, DATA_DIR

SETTINGS = DATA_DIR / "settings.json"        # dati dell'utente: restano anche quando il programma si aggiorna
LOG = DATA_DIR / "MergeFX+.log"
TITLE = "MergeFX+"


class Settings:
    """Impostazioni ricordate tra un avvio e l'altro (settings.json nei dati dell'utente)."""

    def __init__(self, path):
        self.path = path
        try:
            self.data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}
        if not isinstance(self.data, dict):
            self.data = {}

    def save(self):
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as e:
            print("settings not saved:", e, file=sys.stderr)


def single_instance():
    """Una sola copia alla volta (due copie manderebbero l'audio due volte): se c'è già, la porta in primo piano."""
    if sys.platform != "win32":
        return True
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    single_instance.mutex = k32.CreateMutexW(None, False, "kev1nl1u.MergeFX+")   # resta aperto fino all'uscita
    if ctypes.get_last_error() != 183:                                          # ERROR_ALREADY_EXISTS
        return True
    u32 = ctypes.windll.user32
    hwnd = u32.FindWindowW(None, TITLE)
    if hwnd:
        u32.ShowWindow(hwnd, 9)                                                 # SW_RESTORE
        u32.SetForegroundWindow(hwnd)
    return False


def windows_setup():
    """Finestra nitida con lo zoom di Windows e icona propria nella barra delle applicazioni."""
    if sys.platform != "win32":
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("kev1nl1u.MergeFX+")
    except (AttributeError, OSError):
        pass


def place(root, xy):
    """Rimette la finestra dov'era (se quel punto è ancora su uno schermo), altrimenti la centra."""
    root.update_idletasks()
    vx, vy, vw, vh = 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()
    if sys.platform == "win32":
        import ctypes
        m = ctypes.windll.user32.GetSystemMetrics
        vx, vy, vw, vh = m(76), m(77), m(78), m(79)                              # desktop virtuale (tutti i monitor)
    if isinstance(xy, list) and len(xy) == 2 and vx <= xy[0] <= vx + vw - 120 and vy <= xy[1] <= vy + vh - 120:
        x, y = xy
    else:
        x = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2
        y = max(0, (root.winfo_screenheight() - root.winfo_reqheight()) // 3)
    root.geometry(f"+{x}+{y}")


def selftest(out):
    """Prova della build (GitHub Actions, senza finestra né audio): import di tutto, effetti compilati, PortAudio e
    MIDI inizializzati. Scrive il risultato in out; 0 = tutto bene."""
    import traceback
    lines = []
    try:
        import numba
        import numpy
        import sounddevice as sd
        import fx_asio, fx_mapping, fx_ui, fx_update  # noqa: F401
        from fx_effects import warm_up
        from fx_xpad import warm_up as xpad_warm_up
        from midi_io import mido
        warm_up()
        xpad_warm_up()
        lines += [f"numpy {numpy.__version__}, numba {numba.__version__}", sd.get_portaudio_version()[1],
                  f"audio devices: {len(sd.query_devices())}", f"midi inputs: {mido.get_input_names()}",
                  f"audio driver installed: {fx_asio.installed()}"]
        ok = True
    except Exception:
        lines.append(traceback.format_exc())
        ok = False
    Path(out).write_text("\n".join(["OK" if ok else "FAILED"] + lines) + "\n", encoding="utf-8")
    return 0 if ok else 1


def main():
    if "--list" in sys.argv:
        import sounddevice as sd
        print(sd.query_devices())
        return 0
    if "--selftest" in sys.argv:
        i = sys.argv.index("--selftest")
        return selftest(sys.argv[i + 1] if i + 1 < len(sys.argv) else DATA_DIR / "selftest.txt")
    if sys.stderr is None:                   # pythonw (niente console): errori nel log
        sys.stderr = sys.stdout = open(LOG, "a", encoding="utf-8", buffering=1)
    import faulthandler
    faulthandler.enable(sys.stderr)
    if not single_instance():
        return 0
    sys.setswitchinterval(0.001)             # il thread audio riprende subito il GIL (GUI e MIDI non lo trattengono)
    windows_setup()
    old = APP_DIR / "settings.json"          # versioni dai sorgenti: impostazioni accanto al programma
    if DATA_DIR != APP_DIR and not SETTINGS.exists() and old.exists():
        shutil.copy2(old, SETTINGS)
    import fx_mapping
    from fx_rekordbox import Rekordbox, rekordbox_pids
    fx_mapping.ensure(bool(rekordbox_pids()))   # tasti ON dei Merge FX: va fatto prima che rekordbox si apra
    rekordbox = Rekordbox()
    launch = "--no-rekordbox" not in sys.argv
    if launch:
        rekordbox.launch()                   # subito: si carica mentre si carica MergeFX+
    settings = Settings(SETTINGS)

    import tkinter as tk
    from fx_look import C
    from fx_splash import Splash
    root = tk.Tk()
    root.withdraw()
    root.title(TITLE)
    root.configure(bg=C["bg"])
    splash = Splash(root, rekordbox if launch else None)   # grande come il pannello, che poi prende il suo posto
    place(root, settings.data.get("window"))
    root.deiconify()

    try:                                     # numpy, numba, PortAudio, MIDI: qualche istante (di più al primo avvio)
        splash.step("LOADING THE AUDIO ENGINE", 0.04)
        import numba  # noqa: F401           (con numpy: la parte più lunga)
        splash.step("LOOKING FOR AUDIO DEVICES", 0.6)
        import sounddevice  # noqa: F401
        splash.step("PREPARING EFFECTS, X-PAD AND FLX6", 0.75)
        from fx_engine import OUTPUTS, AudioEngine, Flx6, FXUnit
        from fx_ui import App
    except Exception as e:                   # senza console l'errore va mostrato
        from tkinter import messagebox
        messagebox.showerror(TITLE, f"{type(e).__name__}: {e}\n\nDependencies: pip install -r requirements.txt")
        raise
    splash.step("OPENING THE PANEL", 0.9)

    saved = settings.data.get("units")
    saved = [s if isinstance(s, dict) else {} for s in saved] if isinstance(saved, list) else []
    saved += [{}] * (2 - len(saved))
    units = [FXUnit(f"FX {i + 1}", side, saved[i].get("effect"), saved[i].get("release"),
                    saved[i].get("mode", "time"), saved[i].get("xpad"), saved[i].get("bands"), saved[i].get("tone"))
             for i, side in enumerate("LR")]
    settings.data.pop("bpm_hint", None)       # ×2 / ÷2 / TAP valgono per la sessione: un 64 salvato dimezzava ogni pezzo
    engine = AudioEngine(units, None, rekordbox)
    midi = Flx6({4: units[0], 5: units[1]})                    # canali MIDI: 5 = Merge FX sinistro, 6 = destro
    app = App(root, units, engine, midi, settings)             # creato sopra la schermata di avvio: la copre
    splash.close()
    if "window" not in settings.data:
        place(root, None)
    profile = next((a for a in sys.argv[1:] if a in OUTPUTS), settings.data.get("output"))
    midi.start()
    engine.start(profile if profile in OUTPUTS else next(iter(OUTPUTS)))
    try:
        root.mainloop()
    except KeyboardInterrupt:
        app.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
