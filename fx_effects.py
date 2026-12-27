"""Effetti audio di MergeFX+ (DSP con kernel numba, senza scipy: meno RAM e avvio più rapido).

Effetti allineati ai mixer DJM (manuali DJM-A9 e DJM-V10), sul master:
  ECHO e DELAY (Beat FX: TIME 1-4000 ms o BEAT 1/16-16, bande FX FREQUENCY; rekordbox non scende sotto 10 ms),
  DUB ECHO (Send FX del DJM-V10: SIZE/FEEDBACK, TIME, TONE), FILTER (Color FX: COLOR e PARAMETER = risonanza).
Comandi come sulla sezione Beat FX: rotella = LEVEL/DEPTH, SHIFT + rotella = TIME, SELEZIONE = BEAT, ON = ON/OFF.
Per aggiungere un effetto: classe derivata da Effect + voce in EFFECTS (la GUI lo mostra da sola).
Gli oggetti Effect li usa solo il thread audio.
"""
import math

import numpy as np
from numba import njit

# ---------------- ECHO: parametri del suono ----------------
# Misurati sul DJ mix di Martin Garrix (IDEM, RAI 2023), dove fa il build-up "1 ms" su un DJM: ECHO a 1/16
# (29 ms), poi TIME tutto a sinistra (1 ms) fino al drop. Lo stesso eco a 29 ms e a 1 ms: l'originale resta,
# le ripetizioni si sommano (pettine uguale fino a 20 kHz, nessuno smorzamento), feedback 0,6-0,7.
FEEDBACK = 0.67                  # ogni ripetizione al 67% della precedente (più alto = più "robotico"; oltre 0,95 fischia)
WET_MAX = 1.0                    # volume della prima ripetizione a LEVEL/DEPTH 100% (Garrix sta tra 20 e 50%)
DAMP_HZ = 0                      # smorzamento delle ripetizioni: 0 = nessuno, come il DJM (es. 6000 = più scure/morbide)
GLIDE_MS = 40                    # quanto "scivola" il time quando lo cambi (0 = scatto secco)
WET_LOWCUT_HZ = 150              # taglia i bassi dell'eco sotto qui: niente rimbombo (tornano se l'originale sparisce)
LOUDNESS_MATCH = True            # time corti: volume costante (il pettine alzerebbe il volume e il limiter lavorerebbe)
RELEASE_RT60_S = 2.0             # release REVERB: durata della coda del riverbero (secondi)
RELEASE_GAIN = 1.0               # release REVERB: volume del riverbero
RELEASE_FEED_MS = 150            # release REVERB: per quanto l'eco continua a "entrare" nel riverbero

# ---------------- ECHO / DELAY come sui DJM ----------------
BEATS = (1 / 16, 1 / 8, 1 / 4, 1 / 2, 3 / 4, 1.0, 2.0, 4.0, 8.0, 16.0)   # tasti BEAT dei DJM (tasto SELEZIONE)
LONG_FROM_MS, LONG_FULL_MS = 20, 60   # da 20 a 60 ms il volume costante sfuma: l'eco "a beat" non viene compensato
LONG_HEADROOM = 0.3              # (la coda resta quando la musica si ferma), ma salendo di LEVEL/DEPTH tutto scende un po'
DRY_FROM = 0.5                   # LEVEL/DEPTH da cui l'originale sparisce: 100% = solo eco, come i DJM (1 = resta sempre)
PREFILL = True                   # all'ON l'eco di quello che suonava c'è già, come il DJM-900; False = da zero (DJM-800)
FADE_MS = 10                     # ON/OFF senza click: l'effetto entra ed esce in 10 ms
WARM_MS = 150                    # dopo l'ON il volume costante si adatta in fretta (niente picco), poi torna lento
FX_FREQ_HZ = (250, 2500)         # FX FREQUENCY (come il DJM-A9): confini delle bande LOW / MID / HI

# ---------------- FILTER ----------------
FILTER_HP_MAX = 8000.0           # passa-alto con la rotella tutta a destra (Hz)
FILTER_LP_MIN = 80.0             # passa-basso con la rotella tutta a sinistra (Hz)
FILTER_GLIDE_MS = 12             # il taglio scivola: niente "scalini" girando la rotella

# ---------------- DUB ECHO (Send FX del DJM-V10) ----------------
DUB_WET = 0.8                    # volume delle ripetizioni
DUB_FB_MAX = 0.95                # feedback con SIZE/FEEDBACK al massimo (a zero: una ripetizione sola)
DUB_TONE_HZ = ((120, 1200), (300, 3500), (1000, 9000))   # TONE tutto a sinistra / al centro / tutto a destra:
                                 # (taglio bassi, taglio alti) delle ripetizioni: piene e scure ... chiare e sottili
DUB_GLIDE_MS = 120               # cambiando il time le ripetizioni scivolano di tono, come un delay a nastro
# -----------------------------------------------------------


@njit(cache=True, fastmath=True, nogil=True)
def echo_kernel(x, buf, st, target, fb, glide, damp, hp, hz, send, bass, ramp):
    """Echo con delay frazionario che scivola, coda smorzata (damp < 1) e taglio bassi sull'uscita.  x: (n, 2) -> wet (n, 2).
    send = quanto x entra nell'eco (0: restano solo le ripetizioni), bass = quanti bassi restano nell'uscita.
    st = [indice scrittura, delay attuale (campioni), lp sx, lp dx, send, bass attuali]   hp = biquad (b0, b1, b2, a1, a2),
    hz = suo stato"""
    n = x.shape[0]
    mask = buf.shape[1] - 1
    w = int(st[0]); d = st[1]; s = st[4]; k = st[5]
    b0, b1, b2, a1, a2 = hp[0], hp[1], hp[2], hp[3], hp[4]
    wet = np.empty_like(x)
    for i in range(n):
        d += (target - d) * glide                      # il time scivola verso il nuovo valore
        s += (send - s) * ramp; k += (bass - k) * ramp
        pos = w - d
        p0 = int(np.floor(pos)); frac = pos - p0
        for c in range(2):
            a = buf[c, p0 & mask]; b = buf[c, (p0 + 1) & mask]
            y = a + (b - a) * frac                     # lettura interpolata (niente scalini)
            st[2 + c] += damp * (y - st[2 + c])        # smorzamento: ogni ripetizione un po' più scura
            buf[c, w & mask] = x[i, c] * s + fb * st[2 + c]
            o = b0 * y + hz[c, 0]                      # passa-alto sull'eco: niente rimbombo sui bassi
            hz[c, 0] = b1 * y - a1 * o + hz[c, 1]
            hz[c, 1] = b2 * y - a2 * o
            wet[i, c] = o + k * (y - o)
        w = (w + 1) & mask
    st[0] = w; st[1] = d; st[4] = s; st[5] = k
    return wet


@njit(cache=True, fastmath=True, nogil=True)
def feed_kernel(x, buf, st):
    """Effetto spento: x entra soltanto nella linea di ritardo, così all'ON l'eco è già pronta."""
    mask = buf.shape[1] - 1
    w = int(st[0])
    for i in range(x.shape[0]):
        for c in range(2):
            buf[c, w] = x[i, c]
        w = (w + 1) & mask
    st[0] = w


@njit(cache=True, fastmath=True, nogil=True)
def mix_kernel(x, wet, d0, d1, w0, w1):
    """out = x * d + wet * w, con i guadagni che lungo il blocco vanno da d0 a d1 e da w0 a w1 (niente scalini)."""
    out = np.empty_like(x)
    n = x.shape[0]
    for i in range(n):
        r = (i + 1) / n
        d = d0 + (d1 - d0) * r; w = w0 + (w1 - w0) * r
        for c in range(2):
            out[i, c] = x[i, c] * d + wet[i, c] * w
    return out


@njit(cache=True, fastmath=True, nogil=True)
def energy_kernel(x, wet, d, w):
    """Energie medie di x e di x * d + wet * w (per il volume costante)."""
    e_x = 0.0; e_out = 0.0
    for i in range(x.shape[0]):
        for c in range(2):
            o = x[i, c] * d + wet[i, c] * w
            e_x += x[i, c] * x[i, c]; e_out += o * o
    return e_x / x.size, e_out / x.size


@njit(cache=True, fastmath=True, nogil=True)
def limit_kernel(y, gain, th):
    """y *= gain, poi limiter morbido (in place): trasparente sotto th, sopra comprime verso 1.0 (niente clip)."""
    for i in range(y.shape[0]):
        for c in range(y.shape[1]):
            v = y[i, c] * gain
            a = abs(v)
            if a > th:
                v = np.sign(v) * (th + (1 - th) * np.tanh((a - th) / (1 - th)))
            y[i, c] = v
    return y


def highpass(fc, sr):
    """Biquad (b0, b1, b2, a1, a2) passa-alto Butterworth del 2° ordine (come scipy butter(2, fc, "highpass"))."""
    k = np.tan(np.pi * fc / sr)
    norm = 1 / (1 + np.sqrt(2) * k + k * k)
    return np.array([norm, -2 * norm, norm, 2 * (k * k - 1) * norm, (1 - np.sqrt(2) * k + k * k) * norm])


# ---- Riverbero per il RELEASE (stile Freeverb: 6 comb smorzati in parallelo + 2 allpass in serie) ----
REV_COMBS = np.array([1116, 1188, 1277, 1356, 1422, 1491])
REV_APS = np.array([556, 441])
REV_MAKEUP = 12.0                # guadagno interno del riverbero (tarato col test)


@njit(cache=True, fastmath=True, nogil=True)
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
    def __init__(self, sr, rt60_s):
        spread = int(23 * sr / 44100)
        combs, aps = REV_COMBS * sr / 44100, REV_APS * sr / 44100
        clen = np.stack([combs, combs + spread]).astype(np.int64)
        alen = np.stack([aps, aps + spread]).astype(np.int64)
        self.cbuf = np.zeros((2, clen.shape[1], clen.max()), dtype=np.float32)
        self.abuf = np.zeros((2, alen.shape[1], alen.max()), dtype=np.float32)
        self.clen, self.alen = clen, alen
        self.cidx = np.zeros_like(clen); self.aidx = np.zeros_like(alen)
        self.cstore = np.zeros(clen.shape)
        self.cfb = 10 ** (-3 * clen / (rt60_s * sr))       # feedback per comb dal tempo di decadimento
        self.damp = 0.25

    def process(self, x):
        return reverb_kernel(np.ascontiguousarray(x, dtype=np.float32), self.cbuf, self.clen, self.cidx,
                             self.cstore, self.cfb, self.damp, self.abuf, self.alen, self.aidx)


@njit(cache=True, fastmath=True, nogil=True)
def filter_kernel(x, out, st, ic, t_hp, t_lp, k_hp, k_lp, a, sr):
    """Passa-alto e passa-basso in serie (SVF "TPT": stabile anche con il taglio che si muove).
    st = [log2 taglio HP, log2 taglio LP, k HP, k LP] attuali, che scivolano verso quelli chiesti; ic = stato."""
    for i in range(x.shape[0]):
        st[0] += a * (t_hp - st[0]); st[1] += a * (t_lp - st[1])
        st[2] += a * (k_hp - st[2]); st[3] += a * (k_lp - st[3])
        g1 = np.tan(np.pi * 2.0 ** st[0] / sr); k1 = st[2]
        g2 = np.tan(np.pi * 2.0 ** st[1] / sr); k2 = st[3]
        a11 = 1.0 / (1.0 + g1 * (g1 + k1)); a12 = g1 * a11; a13 = g1 * a12
        a21 = 1.0 / (1.0 + g2 * (g2 + k2)); a22 = g2 * a21; a23 = g2 * a22
        for c in range(2):
            v0 = x[i, c]
            v3 = v0 - ic[c, 1]                                  # passa-alto
            v1 = a11 * ic[c, 0] + a12 * v3
            v2 = ic[c, 1] + a12 * ic[c, 0] + a13 * v3
            ic[c, 0] = 2.0 * v1 - ic[c, 0]; ic[c, 1] = 2.0 * v2 - ic[c, 1]
            h = v0 - k1 * v1 - v2
            v3 = h - ic[c, 3]                                   # passa-basso
            v1 = a21 * ic[c, 2] + a22 * v3
            v2 = ic[c, 3] + a22 * ic[c, 2] + a23 * v3
            ic[c, 2] = 2.0 * v1 - ic[c, 2]; ic[c, 3] = 2.0 * v2 - ic[c, 3]
            out[i, c] = v2


@njit(cache=True, fastmath=True, nogil=True)
def dub_kernel(x, out, buf, st, target, fb, glide, send_t, send_a, damp, hp, hz, wet):
    """Eco "a mandata": nel delay entra solo l'audio mandato (send); le ripetizioni continuano sopra la traccia,
    che passa pulita. Nel giro: più scuro, senza bassi, saturazione morbida (non esplode con feedback alto).
    st = [scrittura, delay attuale, send attuale, lp sx, lp dx, picco delle ripetizioni nel blocco]"""
    mask = buf.shape[1] - 1
    w = int(st[0]); d = st[1]; s = st[2]
    b0, b1, b2, a1, a2 = hp[0], hp[1], hp[2], hp[3], hp[4]
    peak = 0.0
    for i in range(x.shape[0]):
        d += (target - d) * glide                      # il time scivola: tono che scende/sale, come il nastro
        s += (send_t - s) * send_a                     # mandata con rampa di pochi ms (niente click)
        pos = w - d
        p0 = int(np.floor(pos)); frac = pos - p0
        for c in range(2):
            a = buf[c, p0 & mask]; b = buf[c, (p0 + 1) & mask]
            y = a + (b - a) * frac
            st[3 + c] += damp * (y - st[3 + c])
            v = st[3 + c]
            o = b0 * v + hz[c, 0]
            hz[c, 0] = b1 * v - a1 * o + hz[c, 1]
            hz[c, 1] = b2 * v - a2 * o
            buf[c, w & mask] = x[i, c] * s + np.tanh(fb * o)
            out[i, c] = x[i, c] + wet * o
            if abs(o) > peak:
                peak = abs(o)
        w = (w + 1) & mask
    st[0] = w; st[1] = d; st[2] = s; st[5] = peak


@njit(cache=True, fastmath=True, nogil=True)
def _svf(v0, st, ch, j, a1, a2, a3):
    """Un passo di filtro TPT SVF -> (passa-banda, passa-basso); stato in st[ch, j], st[ch, j + 1]."""
    v3 = v0 - st[ch, j + 1]
    v1 = a1 * st[ch, j] + a2 * v3
    v2 = st[ch, j + 1] + a2 * st[ch, j] + a3 * v3
    st[ch, j] = 2.0 * v1 - st[ch, j]
    st[ch, j + 1] = 2.0 * v2 - st[ch, j + 1]
    return v1, v2


@njit(cache=True, fastmath=True, nogil=True)
def bands_kernel(x, sel, rest, st, g, tg, cm, c, step):
    """FX FREQUENCY: x diviso in LOW / MID / HI con crossover Linkwitz-Riley (24 dB/ottava; sommate le bande
    danno x solo sfasato, con volume piatto).  sel = bande scelte, rest = le altre (passano pulite).
    g -> tg: guadagni delle bande; cm = [attuale, obiettivo]: dissolvenza tra x intero (0) e x diviso (1)."""
    k = 1.4142135623730951                                   # Butterworth: due in fila = Linkwitz-Riley
    for i in range(x.shape[0]):
        for b in range(3):
            g[b] = min(tg[b], g[b] + step) if g[b] < tg[b] else max(tg[b], g[b] - step)
        cm[0] = min(cm[1], cm[0] + step) if cm[0] < cm[1] else max(cm[1], cm[0] - step)
        for ch in range(2):
            v0 = x[i, ch]
            b1, l1 = _svf(v0, st, ch, 0, c[0], c[1], c[2])      # primo confine (LOW | MID+HI)
            h1 = v0 - k * b1 - l1
            _, low = _svf(l1, st, ch, 2, c[0], c[1], c[2])
            b3, l3 = _svf(h1, st, ch, 4, c[0], c[1], c[2])
            up = h1 - k * b3 - l3
            b4, l4 = _svf(up, st, ch, 6, c[3], c[4], c[5])      # secondo confine (MID | HI)
            h4 = up - k * b4 - l4
            _, mid = _svf(l4, st, ch, 8, c[3], c[4], c[5])
            b6, l6 = _svf(h4, st, ch, 10, c[3], c[4], c[5])
            high = h4 - k * b6 - l6
            b7, _ = _svf(low, st, ch, 12, c[3], c[4], c[5])     # LOW sfasato come le altre (allpass)
            low = low - 2.0 * k * b7
            s = g[0] * low + g[1] * mid + g[2] * high
            sel[i, ch] = cm[0] * s + (1.0 - cm[0]) * v0
            rest[i, ch] = cm[0] * (low + mid + high - s)


def _svf_lowpass(fc, sr):
    """Coefficienti (a1, a2, a3) di un filtro TPT SVF Butterworth del 2° ordine."""
    g = math.tan(math.pi * fc / sr)
    a1 = 1 / (1 + g * (g + math.sqrt(2)))
    return a1, g * a1, g * g * a1


class Bands:
    """FX FREQUENCY (come il DJM-A9): l'effetto lavora solo sulle bande scelte, le altre passano pulite."""

    def __init__(self, sr):
        self.c = np.array(_svf_lowpass(FX_FREQ_HZ[0], sr) + _svf_lowpass(FX_FREQ_HZ[1], sr))
        self.st = np.zeros((2, 14))
        self.g, self.tg = np.ones(3), np.ones(3)
        self.cm = np.zeros(2)                # [attuale, obiettivo]: 0 = x intero, 1 = diviso in bande
        self.step = 1000 / (FADE_MS * sr)

    def _targets(self, bands):
        self.tg[:] = [1.0 if b else 0.0 for b in bands] if bands is not None else 1.0
        self.cm[1] = 0.0 if self.tg.min() >= 1.0 else 1.0

    def reset(self, bands):
        """Effetto che riparte (entra già in dissolvenza): bande subito come scelte."""
        self._targets(bands)
        self.g[:] = self.tg
        self.cm[0] = self.cm[1]
        self.st[:] = 0.0

    def split(self, x, bands):
        """(parte da elaborare, parte che passa pulita); (x, None) se l'effetto lavora su tutte le bande."""
        self._targets(bands)
        if self.cm[0] <= 0.0:
            if self.cm[1] <= 0.0:
                return x, None
            self.g[:] = self.tg              # si comincia a dividere: entra in dissolvenza da x intero
            self.st[:] = 0.0
        sel, rest = np.empty_like(x), np.empty_like(x)
        bands_kernel(x, sel, rest, self.st, self.g, self.tg, self.cm, self.c, self.step)
        return sel, rest


def _fraction(v):
    """0.75 -> "3/4" (valori in beat sullo schermo)."""
    for den in (1, 2, 4, 8, 16):
        num = v * den
        if abs(num - round(num)) < 1e-6:
            return f"{round(num)}" if den == 1 else f"{round(num)}/{den}"
    return f"{v:.2f}"


class Effect:
    """Base degli effetti, comandati come la sezione Beat FX dei DJM. Sulla FLX6: rotella = primo parametro
    (LEVEL/DEPTH), SHIFT + rotella = TIME, SELEZIONE = BEAT (o preset), ON = ON/OFF.
    process() riceve il TIME già in ms (dai BPM se è scelto un BEAT) e level = 0 quando l'effetto è spento."""
    name = "FX"                  # nome sullo schermo (e sul tasto)
    hint = ""                    # spiegazione breve (barra di stato)
    category = "BEAT FX"         # famiglia sui DJM: BEAT FX / SEND FX / COLOR FX
    level_label = "LEVEL/DEPTH"  # primo parametro (rotella): sullo schermo...
    level_knob = "LEVEL/DEPTH"   # ...sotto la manopola (nome del comando sui DJM)...
    level_short = "LEVEL/DEPTH"  # ...e nella legenda dei comandi FLX6
    level_range = (0.0, 1.0)     # (-1, 1) = bipolare, spento al centro (FILTER)
    level_default = 0.5          # valore quando si sceglie l'effetto
    time_label, time_unit, time_knob = "TIME", "ms", "TIME"   # secondo parametro (SHIFT + rotella)
    time_range = (1.0, 4000.0)
    time_default = 1.0
    beats = BEATS                # valori del tasto SELEZIONE (frazioni di beat, come BEAT ◀▶); None = preset
    beat_default = None          # BEAT all'avvio (indice in beats; None = time_default in ms)
    min_time_step = False        # BEAT ◀ dal BEAT più corto: TIME al minimo (tasto in più sullo schermo, prima dei BEAT)
    time_presets = ()            # tasto SELEZIONE per gli effetti senza beat
    releases = ("cut",)          # cosa succede allo spegnimento (il primo è il default)
    on_mode = "toggle"           # "toggle": ON accende e spegne; "send": tocco = accesa/spenta, tenuto = finché premi
    on_legend = "ON = on/off"    # nella legenda dei comandi FLX6
    bands = False                # bande FX FREQUENCY (LOW / MID / HI)
    tone = False                 # manopola TONE (filtro sulle ripetizioni)
    tail_label = "RELEASE"       # stato sullo schermo mentre suona la coda

    def __init__(self, sr):
        self.sr = sr
        self.tail = 0            # coda ancora da suonare (> 0 = tail_label sullo schermo)

    def process(self, x, level, time, send=False, bands=None, tone=0.0):
        """x: (n, 2) float32 -> (n, 2).  time in ms (o % ...); send = mandata (DUB ECHO); bands = (LOW, MID, HI)."""
        return x

    def release(self, level, mode):
        """Spegnimento: level = valore che aveva l'effetto."""
        self.tail = 0

    # ---- per la GUI ----
    @classmethod
    def legend(cls, short=False):
        """Comandi FLX6 per la riga in basso (short: insieme alla legenda dell'altra sezione)."""
        if short:
            return f"{cls.name}:  knob = {cls.level_short}  ·  SHIFT = {cls.time_label}  ·  {cls.on_legend}"
        return (f"{cls.name}:  knob = {cls.level_short}  ·  SHIFT+knob = {cls.time_label}  ·  "
                f"SELECT = {'BEAT' if cls.beats else 'preset'} ▶ (SHIFT ◀)  ·  {cls.on_legend}")

    @classmethod
    def fmt_level(cls, v):
        """(numero, unità) del primo parametro sullo schermo."""
        return f"{v * 100:.0f}", "%"

    @classmethod
    def fmt_time(cls, v):
        if cls.time_unit == "ms":
            return (f"{v:.2f}" if v < 10 else f"{v:.1f}" if v < 100 else f"{v:.0f}"), "ms"
        return f"{v:.0f}", cls.time_unit

    @classmethod
    def fmt_preset(cls, v):
        """Etichetta corta di un BEAT o di un preset (3/4, 16, 20...)."""
        return _fraction(v) if cls.beats else f"{v:g}"

    @classmethod
    def time_norm(cls, v):
        """Posizione 0..1 della manopola TIME (ms in scala logaritmica: più corsa ai valori corti)."""
        lo, hi = cls.time_range
        if cls.time_unit == "ms":
            return math.log(v / lo) / math.log(hi / lo)
        return (v - lo) / (hi - lo)

    @classmethod
    def time_from_norm(cls, p):
        p = min(1.0, max(0.0, p))
        lo, hi = cls.time_range
        if cls.time_unit == "ms":
            return lo * (hi / lo) ** p
        return lo + (hi - lo) * p


class Echo(Effect):
    """ECHO dei DJM (Beat FX): ripetizioni che si attenuano, TIME 1-4000 ms o BEAT 1/16-16, LEVEL/DEPTH = quanto eco.
    Come sui DJM fino a metà corsa l'originale resta e le ripetizioni si sommano (misurato, vedi FEEDBACK), a 1 ms
    (pettine metallico dei build-up) come a beat; da lì in su l'originale sparisce (DRY_FROM). A time corti volume
    costante. Delay frazionario con glide, taglio bassi, release: riverbero, coda dell'eco o taglio netto."""
    name = "ECHO"
    hint = "ECHO (DJM Beat FX): TIME from 1 ms (rekordbox: from 10) to 4000 ms or BEAT; SHIFT+SELECT from 1/16 = 1 ms"
    releases = ("reverb", "cut", "tail")
    bands = True
    min_time_step = True         # BEAT ◀ da 1/16 = 1 ms (il build-up di Garrix: 1/16 e poi 1 ms di colpo)
    feedback, wet_max = FEEDBACK, WET_MAX

    def __init__(self, sr):
        super().__init__(sr)
        size = 1 << int(np.ceil(np.log2(self.time_range[1] * sr / 1000 + 4)))   # buffer circolare (potenza di 2)
        self.buf = np.zeros((2, size), dtype=np.float32)
        self.st = np.zeros(6)
        self.hp, self.hz = highpass(WET_LOWCUT_HZ, sr), np.zeros((2, 2))
        self.glide = 1 - np.exp(-1000 / (GLIDE_MS * sr)) if GLIDE_MS > 0 else 1.0
        self.damp = 1 - np.exp(-2 * np.pi * DAMP_HZ / sr) if DAMP_HZ > 0 else 1.0   # 1 = nessuno smorzamento
        self.ramp = 1 - np.exp(-1000 / (4 * sr))
        self.wet_g = self.wet_max           # volume delle ripetizioni a LEVEL/DEPTH 100% (in uso: scende a time lunghi)
        self.e_in = self.e_out = 1e-6       # energie medie (per il volume costante)
        self.gain = 1.0
        self.reverb = Reverb(sr, RELEASE_RT60_S)
        self.rev = 0                        # campioni di riverbero ancora da suonare
        self.ring = False                   # release TAIL: nell'eco non entra più niente, le ripetizioni finiscono da sole
        self.rel_amp = 0.0                  # ampiezza dell'eco al momento del release
        self.rel_env = 0.0                  # inviluppo che fa sfumare l'eco dentro il riverbero
        self.rel_k = np.exp(-5000 / (RELEASE_FEED_MS * sr))
        self.band = Bands(sr)
        self.m = 0.0                        # quanto effetto esce (ON/OFF in FADE_MS)...
        self.run = 0.0                      # ...e il LEVEL/DEPTH con cui esce (resta mentre sfuma allo spegnimento)
        self.fade = 1000 / (FADE_MS * sr)
        self.g_dry, self.g_wet, self.g_rev = 1.0, 0.0, 0.0   # guadagni a fine blocco: originale, eco, eco nel riverbero
        self.warm = 0                       # campioni di adattamento veloce rimasti (dopo l'ON)
        self.cold = True                    # spento e fermo: alla prossima accensione si riparte da capo

    def release(self, level, mode):
        """REVERB: l'originale torna pieno, l'eco sfuma in un riverbero.  TAIL: l'originale torna pieno e le ripetizioni
        finiscono da sole, come sui DJM.  CUT: l'effetto esce in FADE_MS."""
        self.ring = mode == "tail" and level > 0
        self.rel_env = 0.0
        self.rel_amp = self.run * self.wet_g * self.gain if mode != "cut" and level > 0 else 0.0
        if self.ring:
            self.tail = int(self.st[1] + 0.3 * self.sr)   # almeno un giro: la prossima ripetizione può non essere uscita
        elif self.rel_amp > 0:
            self.rel_env = 1.0
            self.tail = self.rev = int(RELEASE_RT60_S * 1.5 * self.sr)
        else:
            self.tail = self.rev = 0

    def process(self, x, level, time, send=False, bands=None, tone=0.0):
        on = level > 0
        n = len(x)
        if not on and self.m <= 0 and self.tail <= 0:   # spento: nessun calcolo, la musica entra solo nel ritardo
            if not self.cold:
                self.buf[:] = 0.0; self.hz[:] = 0.0; self.st[2:] = 0.0   # via le ripetizioni rimaste
                self.gain, self.run, self.ring = 1.0, 0.0, False
                self.g_dry, self.g_wet, self.g_rev = 1.0, 0.0, 0.0
                self.cold = True
            if PREFILL:
                feed_kernel(np.ascontiguousarray(self.band.split(x, bands)[0], dtype=np.float32), self.buf, self.st)
            return x
        lo, hi = self.time_range
        t = min(max(time, lo), hi)
        target = float(round(t * self.sr / 1000))   # campioni interi: tra due campioni ogni ripetizione perde acuti
        if self.cold:
            self.st[1], self.st[4] = target, 1.0
            if not PREFILL:
                self.band.reset(bands)
            self.e_in = self.e_out = 1e-9
            self.warm = int(WARM_MS * self.sr / 1000)
            self.cold = False
        x = np.ascontiguousarray(x, dtype=np.float32)
        xs, rest = self.band.split(x, bands)      # FX FREQUENCY: elabora solo le bande scelte
        m0 = self.m
        if on:                                    # LEVEL/DEPTH scivola: niente scatti con un clic sulla barra
            step = n * self.fade
            self.run = min(max(level, self.run - step), self.run + step) if m0 > 0 else level
        self.m = m = min(1.0, m0 + n * self.fade) if on else max(0.0, m0 - n * self.fade)
        # LEVEL/DEPTH dei DJM: fino a DRY_FROM l'originale resta pieno e le ripetizioni salgono, da lì in su l'originale
        # sparisce (100% = solo eco) e i suoi bassi passano all'eco. Seno e coseno: a metà strada il volume non cala.
        lv = self.run
        q = 0.5 * np.pi * max(0.0, lv - DRY_FROM) / (1.0 - DRY_FROM) if DRY_FROM < 1 else 0.0
        dry, bass = np.cos(q), np.sin(q)
        wet = echo_kernel(xs, self.buf, self.st, target, self.feedback, self.glide, self.damp, self.hp, self.hz,
                          1.0 if on or not self.ring else 0.0, m * bass, self.ramp)
        # w: 0 = time corti (pettine: volume costante), 1 = eco "a beat" (niente compensazione, se no la coda si
        # abbassa: a LEVEL/DEPTH alto tutto scende un po' per fare spazio a quello che si somma), in mezzo una via di mezzo.
        w = min(1.0, max(0.0, (t - LONG_FROM_MS) / (LONG_FULL_MS - LONG_FROM_MS)))
        h = 1.0 - lv * (LONG_HEADROOM * dry + self.feedback ** 2 * (1.0 - dry)) * w
        self.wet_g = h * self.wet_max
        if LOUDNESS_MATCH and (m > 0 or m0 > 0):
            # Volume costante: confronta l'energia media (≈0,3 s) con e senza effetto e compensa (solo in giù).
            e_x, e_out = energy_kernel(xs, wet, h * dry, lv * self.wet_g)
            fast = self.warm > 0                # subito dopo l'ON: medie corte, niente picco di volume
            a = np.exp(-n / ((0.03 if fast else 0.3) * self.sr))
            self.e_in = a * self.e_in + (1 - a) * e_x
            self.e_out = a * self.e_out + (1 - a) * e_out
            g = min(1.0, max(0.25, np.sqrt(self.e_in / max(self.e_out, 1e-9))))
            g = 1.0 + (g - 1.0) * (1.0 - w)    # eco a beat: niente compensazione, se no la coda si abbassa
            self.gain += (g - self.gain) * (0.3 if fast else 0.05)
            self.warm -= n
        # ON/OFF in dissolvenza con l'originale; allo spegnimento l'eco resta (TAIL) o sfuma in RELEASE_FEED_MS (REVERB)
        self.rel_env *= self.rel_k ** n
        rel = (1.0 - m) * self.rel_amp * (1.0 if self.ring else self.rel_env)
        d0, w0, r0 = self.g_dry, self.g_wet, self.g_rev
        self.g_dry = 1.0 + m * (h * dry * self.gain - 1.0)
        self.g_wet = m * lv * self.wet_g * self.gain + rel
        out = mix_kernel(xs, wet, d0, self.g_dry, w0, self.g_wet)
        if rest is not None:                      # bande non scelte: passano pulite
            out += rest
        if self.rev > 0:
            # REVERB: l'eco che sfuma riempie il riverbero, che poi decade da solo (anche se l'effetto si riaccende).
            self.g_rev = 0.0 if self.ring else rel if on else self.g_wet
            out += self.reverb.process(mix_kernel(xs, wet, 0.0, 0.0, r0, self.g_rev)) * np.float32(RELEASE_GAIN * REV_MAKEUP)
            self.rev -= n
        if self.ring and on and m >= 1:
            self.ring, self.tail = False, 0
        if self.ring and max(abs(wet.max()), abs(wet.min())) * self.g_wet > 1e-3:   # -60 dB: sotto non si sente
            self.tail = int(target + 0.3 * self.sr)
        elif self.tail > 0:
            self.tail = max(self.tail - n, self.rev)
        return limit_kernel(out, 1.0, 0.8)        # out è un array nuovo: x non viene toccato


class Delay(Echo):
    """DELAY dei DJM (Beat FX): una ripetizione sola, TIME 1-4000 ms o BEAT. A time cortissimi, mescolata
    all'originale, dà il suono "a pettine" (vuoto, metallico) che scivola cambiando il time."""
    name = "DELAY"
    hint = "DELAY (DJM Beat FX): a single repeat; at very short times a gliding comb sound"
    feedback = 0.0


class DubEcho(Effect):
    """DUB ECHO come le Send FX del DJM-V10: l'audio entra nell'eco solo finché la mandata è aperta (tasto ON)
    e le ripetizioni continuano sopra la traccia, che va avanti pulita. SIZE/FEEDBACK, TIME (o BEAT dai BPM), TONE.
    Nel giro: senza bassi, più scuro a ogni ripetizione, saturazione morbida, time che scivola come un nastro."""
    name = "DUB ECHO"
    hint = "DUB ECHO (DJM-V10 Send FX): tap ON = send open/closed, hold it = send while pressed"
    category = "SEND FX"
    level_label = level_short = "FEEDBACK"
    level_knob = "SIZE/FEEDBACK"
    level_default = 0.6
    time_range = (10.0, 4000.0)
    time_default = 375.0
    beat_default = BEATS.index(3 / 4)       # croma col punto: il classico del dub
    releases = ("send",)
    on_mode = "send"
    on_legend = "ON = send (tap or hold)"
    tone = True
    tail_label = "TAIL"

    def __init__(self, sr):
        super().__init__(sr)
        size = 1 << int(np.ceil(np.log2(self.time_range[1] * sr / 1000 + 4)))
        self.buf = np.zeros((2, size), dtype=np.float32)
        self.st = np.zeros(6)
        self.hz = np.zeros((2, 2))
        self.tone_v = None
        self._tone(0.0)
        self.glide = 1 - math.exp(-1000 / (DUB_GLIDE_MS * sr))
        self.send_a = 1 - math.exp(-1000 / (4 * sr))
        self.cold = True

    def _tone(self, v):
        """TONE: al centro ripetizioni tra DUB_TONE_HZ[1]; a sinistra più piene e scure, a destra chiare e sottili."""
        if v == self.tone_v:
            return
        self.tone_v = v
        (lo_c, hi_c), side = DUB_TONE_HZ[1], DUB_TONE_HZ[2 if v > 0 else 0]
        k = abs(v)
        self.hp = highpass(lo_c * (side[0] / lo_c) ** k, self.sr)
        self.damp = 1 - math.exp(-2 * math.pi * hi_c * (side[1] / hi_c) ** k / self.sr)

    def process(self, x, level, time, send=False, bands=None, tone=0.0):
        if not send and self.tail <= 0:
            self.cold = True                 # niente da mandare né da far suonare: nessun calcolo
            return x
        lo, hi = self.time_range
        target = min(max(time, lo), hi) * self.sr / 1000
        if self.cold:
            self.buf[:] = 0.0; self.hz[:] = 0.0; self.st[:] = 0.0
            self.st[1] = target
            self.cold = False
        self._tone(round(min(max(tone, -1.0), 1.0), 3))
        fb = DUB_FB_MAX * min(max(level, 0.0), 1.0)          # SIZE/FEEDBACK: quanto durano le ripetizioni
        x = np.ascontiguousarray(x, dtype=np.float32)
        out = np.empty_like(x)
        dub_kernel(x, out, self.buf, self.st, target, fb, self.glide, 1.0 if send else 0.0, self.send_a,
                   self.damp, self.hp, self.hz, DUB_WET)
        if send or self.st[2] > 1e-3 or self.st[5] > 1e-3:   # -60 dB: sotto non si sente
            self.tail = int(target + 0.3 * self.sr)
        else:
            self.tail -= len(x)
        return limit_kernel(out, 1.0, 0.8)


class Filter(Effect):
    """FILTER come il Color FX dei DJM (sul master): COLOR a destra passa-alto (svuota i bassi nel build-up),
    a sinistra passa-basso, al centro spento; PARAMETER = risonanza. Il taglio scivola: niente click."""
    name = "FILTER"
    hint = "FILTER (DJM Color FX) on the whole master: COLOR right = high-pass, left = low-pass"
    category = "COLOR FX"
    level_label = "COLOR    LPF ◄  ► HPF"
    level_knob = level_short = "COLOR"
    level_range = (-1.0, 1.0)
    level_default = 0.0
    time_label, time_unit, time_knob = "RESONANCE", "%", "PARAMETER"
    time_range = (0.0, 100.0)
    time_default = 20.0
    beats = None
    time_presets = (20, 40, 60, 80)
    HP_OFF, LP_OFF = 15.0, 21000.0           # tagli "neutri" (inudibili) quando un lato non lavora

    def __init__(self, sr):
        super().__init__(sr)
        self.st = np.zeros(4)
        self.ic = np.zeros((2, 4))
        self.a = 1 - math.exp(-1000 / (FILTER_GLIDE_MS * sr))
        self.lp_off = min(self.LP_OFF, 0.45 * sr)
        self.mix = 0.0                       # filtrato <-> originale (entrata e uscita senza scatti)
        self.cold = True

    @classmethod
    def fmt_level(cls, v):
        if abs(v) < 0.005:
            return "OFF", ""
        return f"{abs(v) * 100:.0f}", "HPF" if v > 0 else "LPF"

    def _targets(self, v, res):
        k_on, k_off = 1.414 * (1 - 0.88 * min(max(res, 0.0), 100.0) / 100), 1.414   # risonanza sul lato attivo
        hp, lp = math.log2(self.HP_OFF), math.log2(self.lp_off)
        if v > 0:
            return math.log2(self.HP_OFF * (FILTER_HP_MAX / self.HP_OFF) ** v), lp, k_on, k_off
        if v < 0:
            return hp, math.log2(self.lp_off * (FILTER_LP_MIN / self.lp_off) ** -v), k_off, k_on
        return hp, lp, k_off, k_off

    def process(self, x, level, time, send=False, bands=None, tone=0.0):
        t_hp, t_lp, k_hp, k_lp = self._targets(level, time)
        settled = abs(self.st[0] - t_hp) < 0.02 and abs(self.st[1] - t_lp) < 0.02
        if level == 0 and (self.cold or settled and self.mix <= 0):
            self.cold = True                 # al centro (o spento) e fermo: nessun calcolo
            return x
        if self.cold:
            self.st[:] = (t_hp, t_lp, k_hp, k_lp) if level == 0 else self._targets(0, time)
            self.ic[:] = 0.0
            self.mix, self.cold = 0.0, False
        x = np.ascontiguousarray(x, dtype=np.float32)
        out = np.empty_like(x)
        filter_kernel(x, out, self.st, self.ic, t_hp, t_lp, k_hp, k_lp, self.a, self.sr)
        mix = 0.0 if level == 0 and settled else 1.0
        n = len(x)
        m = np.linspace(self.mix, mix, n, dtype=np.float32)[:, None] if mix != self.mix else mix
        self.mix = mix
        res = min(max(time, 0.0), 100.0) / 100
        out = x + m * (out * (1 - 0.3 * res * min(1.0, abs(level) * 4)) - x)   # con la risonanza alta: un po' più basso
        return limit_kernel(np.ascontiguousarray(out, dtype=np.float32), 1.0, 0.8)


EFFECTS = {cls.name: cls for cls in (Echo, Delay, DubEcho, Filter)}   # ordine = tasti nella GUI


def warm_up():
    """Compila i kernel numba prima di aprire l'audio (al primo avvio qualche secondo, poi dalla cache)."""
    x = np.zeros((128, 2), dtype=np.float32)
    for cls in EFFECTS.values():
        fx = cls(44100)
        t = cls.time_default
        fx.process(x, 0.0, t, False, (True, False, True), 0.5)
        fx.process(x, cls.level_range[1], t, True, (True, False, True), 0.5)
        fx.release(1.0, cls.releases[0])
        fx.process(x, 0.0, t, False, (True, True, True), 0.0)
