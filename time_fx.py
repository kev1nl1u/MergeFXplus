"""Time FX: echo "DJM" con time da 0,5 ms in su, applicato all'audio di rekordbox.

rekordbox (uscita "CABLE In 16ch", master 1/2, cuffie 3/4) -> questo programma -> DDJ-FLX6 (4 canali)
Effetto solo sul MASTER; le cuffie passano invariate.

Comandi (rotella Merge FX DESTRA della FLX6):
  - rotella                 -> LEVEL dell'effetto (0 = spento)
  - SHIFT + rotella         -> TIME fine
  - tasto SELEZIONE         -> TIME preimpostati (1 -> 2 -> 3 -> 5 -> 10 ms)
  - tasto ON                -> spegne l'effetto di colpo (level a zero); rigirando la rotella riparte
    (in rekordbox il tasto è mappato su "annulla Merge FX": mapping\time-fx\DDJ-FLX6.midi.csv)

Uso:  python time_fx.py            (audio + MIDI)
      python time_fx.py --list     (elenca i dispositivi audio)
"""
import collections
import sys
import threading
import time

import numpy as np
import sounddevice as sd
from numba import njit
from scipy.signal import butter, lfilter, sosfilt

from midi_io import mido, open_input

# ---------------- impostazioni ----------------
BLOCK = 128                      # ~2,9 ms
IN_API = "Windows WDM-KS"       # cavo virtuale
IN_DEV = "CABLE Output"          # lato "uscita" del cavo virtuale (rekordbox scrive su "CABLE In 16ch")
IN_CHANNELS = 2                  # dal cavo: master 1/2 (cuffie 3/4 se un giorno servono: metti 4)

# Uscite possibili: python time_fx.py [pc|flx6]   (default: pc)
OUTPUTS = {
    # nome: (parte del nome dispositivo, host API, canali, WASAPI esclusivo, frequenza)
    "pc":   ("Realtek",  "Windows WASAPI", 2, True, 48000),    # casse del PC: esclusivo 48 kHz
    "flx6": ("DDJ-FLX6", "Windows WASAPI", 4, False, 44100),   # FLX6: solo condiviso 4 canali 44,1 kHz
}
OUT_NAME = next((a for a in sys.argv[1:] if a in OUTPUTS), "pc")
OUT_DEV, OUT_API, OUT_CHANNELS, OUT_EXCLUSIVE, SR = OUTPUTS[OUT_NAME]
MASTER_ALSO_ON_34 = True         # FLX6: copia il master anche su 3/4 (cuffie) se non usi le cuffie

TIME_MIN_MS, TIME_MAX_MS = 0.5, 20.0
TIME_PRESETS_MS = [1, 2, 3, 5, 10]
FEEDBACK = 0.82                  # risonanza dell'echo (0..0.95)
WET_GAIN = 3.2                   # volume dell'eco a LEVEL 100% (alza/abbassa se troppo debole/forte)
DRY_DUCK = 0.85                  # a LEVEL 100% il suono originale scende del 85% (stile LEVEL/DEPTH DJM)
DAMP_HZ = 6000                   # smorzamento coda: più basso = ripetizioni più scure/morbide
GLIDE_MS = 40                    # quanto "scivola" il time quando lo cambi (0 = scatto secco)
WET_LOWCUT_HZ = 150              # (DX) taglia i bassi dell'eco sotto questa frequenza: niente rimbombo
LOUDNESS_MATCH = True            # (DX) volume costante: alzando il level il volume totale non sale
RELEASE_MODE = "reverb"          # (DX) tasto ON: "reverb" = l'eco sfuma in un riverbero | "cut" = taglio secco
RELEASE_RT60_S = 2.0             # (DX) durata della coda del riverbero (secondi)
RELEASE_GAIN = 1.0               # (DX) volume del riverbero di release
RELEASE_FEED_MS = 150            # (DX) per quanto l'eco continua a "entrare" nel riverbero dopo il tasto
KNOB_TICKS_PER_TURN = 2400       # scatti per giro della rotella Merge FX (misurato)
LEVEL_TURNS = 0.5                # giri di rotella per andare da 0 a 100% di level
LEVEL_STEP = 1 / (KNOB_TICKS_PER_TURN * LEVEL_TURNS)
TIME_STEP_MS = (TIME_MAX_MS - TIME_MIN_MS) / KNOB_TICKS_PER_TURN  # SHIFT: 1 giro = tutto il time

CLASSIC_WET_GAIN = 2.1           # versione "di prima" sul Merge FX sinistro (per confronto)
KNOB_CC, SHIFT_KNOB_CC, SELECT_NOTE, KILL_NOTE = 0x08, 0x28, 47, 46   # Merge FX (canale 5 = sx, 6 = dx)
# ----------------------------------------------

BUF = 1 << int(np.ceil(np.log2(TIME_MAX_MS * SR / 1000 + 4)))   # buffer circolare (potenza di 2)
GLIDE = 1 - np.exp(-1 / (GLIDE_MS * SR / 1000))                  # coefficiente di scivolamento del time
DAMP = 1 - np.exp(-2 * np.pi * DAMP_HZ / SR)                     # passa-basso nella coda


@njit(cache=True, fastmath=True)
def echo_kernel(x, buf, st, target, fb, glide, damp):
    """Echo con delay frazionario che scivola e coda smorzata.  x: (n, 2) -> wet (n, 2).
    st = [indice scrittura, delay attuale (campioni), lp sx, lp dx]"""
    n = x.shape[0]
    mask = buf.shape[1] - 1
    w = int(st[0]); d = st[1]
    wet = np.empty_like(x)
    for i in range(n):
        d += (target - d) * glide                      # il time scivola verso il nuovo valore
        pos = w - d
        p0 = int(np.floor(pos)); frac = pos - p0
        for c in range(2):
            a = buf[c, p0 & mask]; b = buf[c, (p0 + 1) & mask]
            y = a + (b - a) * frac                     # lettura interpolata (niente scalini)
            st[2 + c] += damp * (y - st[2 + c])        # smorzamento: ogni ripetizione un po' più scura
            buf[c, w & mask] = x[i, c] + fb * st[2 + c]
            wet[i, c] = y
        w = (w + 1) & mask
    st[0] = w; st[1] = d
    return wet


# ---- Riverbero per il RELEASE (stile Freeverb: 6 comb smorzati in parallelo + 2 allpass in serie) ----
REV_COMBS = np.array([1116, 1188, 1277, 1356, 1422, 1491]) * SR / 44100
REV_APS = np.array([556, 441]) * SR / 44100
REV_SPREAD = int(23 * SR / 44100)
REV_MAKEUP = 12.0                # guadagno interno del riverbero (tarato col test)


@njit(cache=True, fastmath=True)
def reverb_kernel(x, cbuf, clen, cidx, cstore, cfb, damp, abuf, alen, aidx):
    """x: (n, 2) -> (n, 2).  Buffer e indici per canale; tutti gli stati aggiornati in place."""
    n = x.shape[0]
    out = np.zeros_like(x)
    for i in range(n):
        for c in range(2):
            inp = x[i, c] * 0.015
            acc = 0.0
            for k in range(cbuf.shape[1]):
                j = cidx[c, k]
                y = cbuf[c, k, j]
                cstore[c, k] = y * (1 - damp) + cstore[c, k] * damp
                cbuf[c, k, j] = inp + cstore[c, k] * cfb[c, k]
                j += 1
                if j >= clen[c, k]:
                    j = 0
                cidx[c, k] = j
                acc += y
            for k in range(abuf.shape[1]):
                j = aidx[c, k]
                b = abuf[c, k, j]
                abuf[c, k, j] = acc + b * 0.5
                acc = b - acc
                j += 1
                if j >= alen[c, k]:
                    j = 0
                aidx[c, k] = j
            out[i, c] = acc
    return out


class Reverb:
    def __init__(self, rt60_s):
        clen = np.stack([REV_COMBS, REV_COMBS + REV_SPREAD]).astype(np.int64)
        alen = np.stack([REV_APS, REV_APS + REV_SPREAD]).astype(np.int64)
        self.cbuf = np.zeros((2, clen.shape[1], clen.max()), dtype=np.float32)
        self.abuf = np.zeros((2, alen.shape[1], alen.max()), dtype=np.float32)
        self.clen, self.alen = clen, alen
        self.cidx = np.zeros_like(clen); self.aidx = np.zeros_like(alen)
        self.cstore = np.zeros(clen.shape)
        self.cfb = 10 ** (-3 * clen / (rt60_s * SR))       # feedback per comb dal tempo di decadimento
        self.damp = 0.25

    def process(self, x):
        return reverb_kernel(np.ascontiguousarray(x, dtype=np.float32), self.cbuf, self.clen, self.cidx,
                             self.cstore, self.cfb, self.damp, self.abuf, self.alen, self.aidx)


class Echo:
    """Echo stile DJM: delay frazionario con glide, feedback smorzato."""

    def __init__(self):
        self.level = 0.0
        self.time_ms = TIME_PRESETS_MS[0]
        self.buf = np.zeros((2, BUF), dtype=np.float32)
        self.st = np.array([0.0, self.time_ms * SR / 1000, 0.0, 0.0])
        self.kill = False
        self.raw = 0
        self.preset = 0
        self.lock = threading.Lock()
        self.hp_sos = butter(2, WET_LOWCUT_HZ, "highpass", fs=SR, output="sos")
        self.hp_zi = np.zeros((self.hp_sos.shape[0], 2, 2))
        self.e_in = self.e_out = 1e-6       # energie medie (per il volume costante)
        self.gain = 1.0
        self.reverb = Reverb(RELEASE_RT60_S)
        self.rel_amp = 0.0                  # ampiezza dell'eco al momento del release
        self.rel_env = 0.0                  # inviluppo che fa sfumare l'eco dentro il riverbero
        self.rev_on = 0                     # blocchi di coda del riverbero ancora da elaborare

    def release(self):
        """Tasto ON: l'originale torna pieno subito, l'eco sfuma in un riverbero (o taglio secco)."""
        with self.lock:
            if RELEASE_MODE == "reverb" and self.level > 0:
                self.rel_amp = self.level * WET_GAIN * np.sqrt(1 - FEEDBACK ** 2) * self.gain
                self.rel_env = 1.0
                self.rev_on = int(RELEASE_RT60_S * 1.5 * SR / BLOCK) + 1
            else:
                self.kill = True
            self.level = 0.0

    def process(self, master):
        """master: array (n, 2) -> array (n, 2)."""
        with self.lock:
            level = self.level
            target = min(max(self.time_ms, TIME_MIN_MS), TIME_MAX_MS) * SR / 1000
            if self.kill:
                self.buf[:] = 0.0
                self.st[2:] = 0.0
                self.hp_zi[:] = 0.0
                self.kill = False
        wet = echo_kernel(np.ascontiguousarray(master, dtype=np.float32), self.buf, self.st,
                          target, FEEDBACK, GLIDE, DAMP)
        wet, self.hp_zi = sosfilt(self.hp_sos, wet, axis=0, zi=self.hp_zi)   # niente rimbombo sui bassi
        if level <= 0.0:
            self.gain = 1.0
            if self.rev_on <= 0:
                return master
            # RELEASE: l'eco sfuma (RELEASE_FEED_MS) e intanto riempie il riverbero, che decade da solo.
            n = len(master)
            k = np.exp(-1 / (RELEASE_FEED_MS / 1000 * SR / 5))
            env = self.rel_env * k ** np.arange(1, n + 1)
            self.rel_env = float(env[-1])
            fade = (wet * (self.rel_amp * env)[:, None]).astype(np.float32)
            self.rev_on -= 1
            return soft_limit(master + fade + self.reverb.process(fade) * (RELEASE_GAIN * REV_MAKEUP))
        # Come il LEVEL/DEPTH dei DJM: salendo, l'eco prende il sopravvento e l'originale si abbassa.
        out = master * (1 - DRY_DUCK * level) + wet * (level * WET_GAIN * np.sqrt(1 - FEEDBACK ** 2))
        if LOUDNESS_MATCH:
            # Volume costante: confronta l'energia media (≈0,3 s) con e senza effetto e compensa (solo in giù).
            a = np.exp(-len(master) / (0.3 * SR))
            self.e_in = a * self.e_in + (1 - a) * float(np.mean(master ** 2))
            self.e_out = a * self.e_out + (1 - a) * float(np.mean(out ** 2))
            g = min(1.0, max(0.25, np.sqrt(self.e_in / max(self.e_out, 1e-9))))
            self.gain += (g - self.gain) * 0.05
            out = out * self.gain
        return soft_limit(out)


def soft_limit(x, th=0.8):
    """Trasparente sotto th; sopra comprime morbidamente verso 1.0 (niente clip digitale)."""
    a = np.abs(x)
    over = a > th
    if over.any():
        x = x.copy()
        x[over] = np.sign(x[over]) * (th + (1 - th) * np.tanh((a[over] - th) / (1 - th)))
    return x


class EchoClassic(Echo):
    """Versione precedente (per confronto): delay intero, nessuno smorzamento, nessuno scivolamento."""

    def __init__(self):
        super().__init__()
        self.dmax = int(TIME_MAX_MS * SR / 1000) + 1
        self.zi = np.zeros((2, self.dmax))

    def release(self):
        with self.lock:                                  # versione di prima: taglio secco
            self.level = 0.0
            self.kill = True

    def process(self, master):
        with self.lock:
            level = self.level
            d = int(round(min(max(self.time_ms, TIME_MIN_MS), TIME_MAX_MS) * SR / 1000))
            if self.kill:
                self.zi[:] = 0.0
                self.kill = False
        b = np.zeros(self.dmax + 1); b[d] = 1.0
        a = np.zeros(self.dmax + 1); a[0] = 1.0; a[d] = -FEEDBACK
        wet, self.zi = lfilter(b, a, master.T, axis=1, zi=self.zi)
        if level <= 0.0:
            return master
        out = master * (1 - DRY_DUCK * level) + wet.T * (level * CLASSIC_WET_GAIN * np.sqrt(1 - FEEDBACK ** 2))
        return soft_limit(out)


def find_device(name, kind, api):
    for i, d in enumerate(sd.query_devices()):
        if name in d["name"] and sd.query_hostapis(d["hostapi"])["name"] == api \
                and d[f"max_{kind}_channels"] >= (IN_CHANNELS if kind == "input" else OUT_CHANNELS):
            return i
    raise SystemExit(f"Dispositivo {kind} '{name}' ({api}) non trovato. Usa --list.")


def midi_loop(echoes, stop):
    """echoes: {canale MIDI (0-based): Echo}  -> ch 4 = Merge FX sinistro, ch 5 = Merge FX destro."""
    port = open_input("FLX6")
    try:
        while not stop.is_set():
            for m in port.iter_pending():
                echo = echoes.get(getattr(m, "channel", -1))
                if echo is None:
                    continue
                if m.type == "control_change" and m.control in (KNOB_CC, SHIFT_KNOB_CC):
                    d = m.value if m.value < 64 else m.value - 128
                    if m.control == KNOB_CC:
                        echo.raw += d                     # contatore scatti grezzi (per tarare la sensibilità)
                    with echo.lock:
                        if m.control == KNOB_CC:
                            echo.level = min(1.0, max(0.0, echo.level + d * LEVEL_STEP))
                        else:
                            echo.time_ms = min(TIME_MAX_MS, max(TIME_MIN_MS, echo.time_ms + d * TIME_STEP_MS))
                elif m.type == "note_on" and m.velocity and m.note == KILL_NOTE:
                    echo.release()                        # DX: release con riverbero / SX: taglio secco
                elif m.type == "note_on" and m.velocity and m.note == SELECT_NOTE:
                    echo.preset = (echo.preset + 1) % len(TIME_PRESETS_MS)
                    with echo.lock:
                        echo.time_ms = TIME_PRESETS_MS[echo.preset]
            time.sleep(0.001)
    finally:
        port.close()


def main():
    if "--list" in sys.argv:
        print(sd.query_devices())
        return
    left, right = EchoClassic(), Echo()          # sinistro = versione di prima, destro = nuova
    right.process(np.zeros((BLOCK, 2), dtype=np.float32))   # compila il kernel PRIMA di aprire l'audio
    right.process(np.zeros((BLOCK, 2), dtype=np.float32))
    right.reverb.process(np.zeros((BLOCK, 2), dtype=np.float32))
    i_in, i_out = find_device(IN_DEV, "input", IN_API), find_device(OUT_DEV, "output", OUT_API)

    # Due flussi separati (WDM-KS non fa duplex tra dispositivi diversi) collegati da un buffer FIFO.
    fifo = collections.deque()
    buffered = [0]
    # Le due schede danno blocchi di dimensioni diverse: obiettivo e limite si adattano ai blocchi visti.
    stats = {"under": 0, "drop": 0, "in": BLOCK, "out": BLOCK, "playing": False}
    lock = threading.Lock()

    WASAPI_PERIOD = SR // 100                    # WASAPI condiviso lavora a raffiche di 10 ms

    def target():
        return stats["in"] + stats["out"] + WASAPI_PERIOD

    def in_cb(indata, frames, t, status):
        out = np.zeros((frames, OUT_CHANNELS), dtype="float32")
        out[:, :IN_CHANNELS] = indata
        out[:, :2] = right.process(left.process(indata[:, :2]))
        if MASTER_ALSO_ON_34 and OUT_CHANNELS >= 4:
            out[:, 2:4] = out[:, :2]
        with lock:
            stats["peak_in"] = max(stats.get("peak_in", 0.0), float(np.abs(indata).max()))
            stats["in"] = max(stats["in"], frames)
            fifo.append(out)
            buffered[0] += frames
            while buffered[0] - len(fifo[0]) > 2 * target():   # troppo pieno (deriva clock): scarta il più vecchio
                buffered[0] -= len(fifo.popleft())
                stats["drop"] += 1

    def out_cb(outdata, frames, t, status):
        n = 0
        with lock:
            stats["out"] = max(stats["out"], frames)
            if not stats["playing"] and buffered[0] >= target():
                stats["playing"] = True           # buffer pronto: si parte
            if not stats["playing"] or buffered[0] < frames:
                outdata[:] = 0                    # vuoto: silenzio e si aspetta di riempire fino all'obiettivo
                if stats["playing"]:
                    stats["under"] += 1
                stats["playing"] = False
                return
            while n < frames:
                blk = fifo[0]
                take = min(len(blk), frames - n)
                outdata[n:n + take] = blk[:take]
                if take == len(blk):
                    fifo.popleft()
                else:
                    fifo[0] = blk[take:]
                n += take
            buffered[0] -= frames
            stats["peak_out"] = max(stats.get("peak_out", 0.0), float(np.abs(outdata).max()))

    stop = threading.Event()
    threading.Thread(target=midi_loop, args=({4: left, 5: right}, stop), daemon=True).start()
    kw = dict(samplerate=SR, blocksize=BLOCK, dtype="float32", latency="low")
    with sd.InputStream(device=i_in, channels=IN_CHANNELS, callback=in_cb, **kw) as si, \
            sd.OutputStream(device=i_out, channels=OUT_CHANNELS, callback=out_cb,
                            extra_settings=sd.WasapiSettings(exclusive=True) if OUT_EXCLUSIVE else None, **kw) as so:
        lat = (si.latency + so.latency + target() / SR) * 1000
        print(f"Time FX attivo  ({sd.query_devices(i_in)['name']} -> {sd.query_devices(i_out)['name']}, "
              f"latenza aggiunta ~{lat:.0f} ms)   Ctrl+C per uscire")
        print("  rotella = LEVEL | SHIFT+rotella = TIME | SELEZIONE = time preset | ON = spegni")
        print("  SX = versione di prima   DX = nuova (coda smorzata + time che scivola)\n")
        debug = "--debug" in sys.argv

        def show(tag, e):
            lv = e.level
            n = round(lv * 15)
            return f"{tag} {'ON ' if lv > 0 else 'OFF'} {e.time_ms:5.2f}ms {'█' * n}{'·' * (15 - n)} {lv * 100:3.0f}%"

        try:
            while True:
                line = f"\r  {show('SX', left)}   |   {show('DX', right)}   "
                if debug:
                    line += (f"IN {stats.pop('peak_in', 0):.2f} OUT {stats.pop('peak_out', 0):.2f} "
                             f"buf {buffered[0]}/{target()} vuoti {stats['under']} scarti {stats['drop']}  ")
                print(line, end="", flush=True)
                time.sleep(0.05)
        except KeyboardInterrupt:
            stop.set()
            print("\nFine.")


if __name__ == "__main__":
    main()