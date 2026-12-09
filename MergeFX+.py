r"""MergeFX+: effetti stile DJM sulle rotelle Merge FX della DDJ-FLX6, applicati all'audio di rekordbox.

rekordbox (uscita "CABLE In 16ch") -> VB-CABLE -> MergeFX+ -> DDJ-FLX6 / casse PC   (effetti solo sul MASTER)

Due sezioni: rotella Merge FX sinistra = FX 1, destra = FX 2. Ognuna, a scelta nella finestra:
  TIME FX   effetti come i DJM (ECHO e DELAY da 1 ms, DUB ECHO, FILTER):
              rotella = LEVEL/DEPTH, SHIFT + rotella = TIME, SELEZIONE = BEAT ▶ (SHIFT: BEAT ◀, da 1/16 a 1 ms),
              ON = ON/OFF (spegnendo: RELEASE FX REVERB o CUT; DUB ECHO: mandata, tocca o tieni)
  X-PAD     come sull'RMX-1000: ROLL del master o KICK / SNARE / CLAP / HI-HAT a tempo (BPM dal master):
              rotella = beat (16 ... 1/32), SHIFT + rotella = volume, SELEZIONE = suono, ON tenuto = suona
Mappature rekordbox: mapping\apply.ps1 -Profile MergeFX+ (tasti ON = "annulla Merge FX").

Apre anche rekordbox, se non è già aperto, e apre l'audio quando rekordbox è pronto.

Uso:  MergeFX+.bat                 (finestra senza console; l'uscita audio si sceglie nel programma)
      python MergeFX+.py [flx6|pc]   (forza l'uscita)
      python MergeFX+.py --no-rekordbox   (non aprire rekordbox)
      python MergeFX+.py --list    (elenca i dispositivi audio)
"""
import json
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
SETTINGS = APP_DIR / "settings.json"
LOG = APP_DIR / "MergeFX+.log"
TITLE = "MergeFX+"


class Settings:
    """Impostazioni ricordate tra un avvio e l'altro (settings.json accanto al programma)."""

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
            print("impostazioni non salvate:", e, file=sys.stderr)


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


def main():
    if "--list" in sys.argv:
        import sounddevice as sd
        print(sd.query_devices())
        return
    if sys.stderr is None:                   # pythonw (niente console): errori nel log
        sys.stderr = sys.stdout = open(LOG, "a", encoding="utf-8", buffering=1)
    import faulthandler
    faulthandler.enable(sys.stderr)
    if not single_instance():
        return
    sys.setswitchinterval(0.001)             # il thread audio riprende subito il GIL (GUI e MIDI non lo trattengono)
    windows_setup()
    from fx_rekordbox import Rekordbox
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
        splash.step("CARICO IL MOTORE AUDIO", 0.04)
        import numba  # noqa: F401           (con numpy: la parte più lunga)
        splash.step("CERCO LE SCHEDE AUDIO", 0.6)
        import sounddevice  # noqa: F401
        splash.step("PREPARO EFFETTI, X-PAD E FLX6", 0.75)
        from fx_engine import OUTPUTS, AudioEngine, Flx6, FXUnit
        from fx_ui import App
    except Exception as e:                   # senza console l'errore va mostrato
        from tkinter import messagebox
        messagebox.showerror(TITLE, f"{type(e).__name__}: {e}\n\nDipendenze: pip install -r requirements.txt")
        raise
    splash.step("APRO IL PANNELLO", 0.9)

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


if __name__ == "__main__":
    main()
