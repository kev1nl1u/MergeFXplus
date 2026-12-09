"""X-PAD stile RMX-1000: ROLL del master e colpi di batteria (KICK, SNARE, CLAP, HI-HAT) a tempo,
finché il tasto è tenuto.  rekordbox non manda i BPM: BeatTracker li ricava dal master (energia della cassa).

Suoni: sintetizzati stile 909; se in samples/ ci sono kick.wav, snare.wav, clap.wav, hihat.wav si usano quelli.
Tutto il DSP gira nel thread audio; BeatTracker.analyze() in un thread a parte ogni mezzo secondo.
"""
import math
import wave
from pathlib import Path

import numpy as np
from numba import njit

SOUNDS = ("roll", "kick", "snare", "clap", "hihat")
SOUND_LABELS = {"roll": "ROLL", "kick": "KICK", "snare": "SNARE", "clap": "CLAP", "hihat": "HI-HAT"}
DIVS = (16, 8, 4, 2, 1, 1 / 2, 1 / 4, 1 / 8, 1 / 16, 1 / 32)   # durata di un colpo, in beat: BEAT del ROLL dei DJM
DIV_LABELS = ("16", "8", "4", "2", "1", "1/2", "1/4", "1/8", "1/16", "1/32")   # (1/16-16) più 1/32 per la batteria
OLD_DIVS = (1, 1 / 2, 1 / 4, 1 / 8, 1 / 16, 1 / 32)      # suddivisioni delle versioni precedenti (impostazioni salvate)

# ---------------- parametri ----------------
BPM_HINT = 128.0            # tempo atteso: la ricerca automatica sta tra hint/√2 e hint·√2 (×2 / ÷2 nella finestra)
BPM_MIN, BPM_MAX = 50.0, 220.0   # BPM scritti a mano o battuti col TAP
KICK_LP_HZ = 160            # banda della cassa usata per trovare il beat
ENV_HZ = 20                 # inviluppo dell'energia: toglie l'ondulazione della forma d'onda dei bassi
BEAT_WINDOW_S = 6.0         # secondi di audio analizzati
MIN_CONFIDENCE = 0.12       # sotto questa periodicità il tempo resta quello di prima (break senza cassa)
BEAT_DELAY_MS = 13          # la salita dell'energia arriva dopo l'attacco vero della cassa: si compensa (misurato)
ROLL_FADE_MS = 1.5          # sfumatura ai bordi di ogni ripetizione del ROLL (niente click)
ROLL_MAX_S = 4.0            # ripetizione più lunga del ROLL (come il TIME dei DJM: 10-4000 ms)
MAX_VOICES = 8              # colpi che suonano insieme (code comprese)
SAMPLE_FILES = {"kick": "kick.wav", "snare": "snare.wav", "clap": "clap.wav", "hihat": "hihat.wav"}
# -------------------------------------------

HOP = 128                   # campioni per punto della curva di attacco (~2,9 ms)
RISE = 3                    # salita misurata su 3 punti (~9 ms): robusta, e la cassa (più forte) vince sul basso


def lowpass(fc, sr, q=0.7071):
    """Biquad (b0, b1, b2, a1, a2) passa-basso (RBJ)."""
    w = 2 * np.pi * fc / sr
    alpha, c = np.sin(w) / (2 * q), np.cos(w)
    a0 = 1 + alpha
    return np.array([(1 - c) / 2 / a0, (1 - c) / a0, (1 - c) / 2 / a0, -2 * c / a0, (1 - alpha) / a0])


def bandpass(fc, sr, q):
    """Biquad passa-banda (RBJ, guadagno 0 dB al centro)."""
    w = 2 * np.pi * fc / sr
    alpha, c = np.sin(w) / (2 * q), np.cos(w)
    a0 = 1 + alpha
    return np.array([alpha / a0, 0.0, -alpha / a0, -2 * c / a0, (1 - alpha) / a0])


def highpass(fc, sr, q=0.7071):
    w = 2 * np.pi * fc / sr
    alpha, c = np.sin(w) / (2 * q), np.cos(w)
    a0 = 1 + alpha
    return np.array([(1 + c) / 2 / a0, -(1 + c) / a0, (1 + c) / 2 / a0, -2 * c / a0, (1 - alpha) / a0])


@njit(cache=True, fastmath=True, nogil=True)
def biquad_kernel(x, c):
    """Filtro biquad su un segnale mono (per sintetizzare i suoni)."""
    y = np.empty_like(x)
    z0 = 0.0; z1 = 0.0
    for i in range(x.shape[0]):
        o = c[0] * x[i] + z0
        z0 = c[1] * x[i] - c[3] * o + z1
        z1 = c[2] * x[i] - c[4] * o
        y[i] = o
    return y


@njit(cache=True, fastmath=True, nogil=True)
def onset_kernel(x, lp, a, z, st, ring, ering):
    """Energia della cassa (passa-basso), inviluppo con due poli a ENV_HZ; ogni HOP campioni
    in ering l'inviluppo e in ring la sua salita (curva di attacco), poco compressa.
    z = stato del biquad + dei due poli; st = [campioni nel punto corrente, -, punti scritti]"""
    R = ring.shape[0]
    b0, b1, b2, a1, a2 = lp[0], lp[1], lp[2], lp[3], lp[4]
    for i in range(x.shape[0]):
        m = 0.5 * (x[i, 0] + x[i, 1])
        y = b0 * m + z[0]
        z[0] = b1 * m - a1 * y + z[1]
        z[1] = b2 * m - a2 * y
        z[2] += a * (y * y - z[2])
        z[3] += a * (z[2] - z[3])
        st[0] += 1.0
        if st[0] >= HOP:
            k = int(st[2])
            le = np.log(1.0 + 10.0 * z[3])
            ering[k % R] = le
            d = le - ering[(k - RISE) % R] if k >= RISE else 0.0
            ring[k % R] = d if d > 0.0 else 0.0
            st[2] += 1.0
            st[0] = 0.0


class BeatTracker:
    """BPM e posizione dei beat dal master. feed() nel thread audio (leggerissimo), analyze() ogni ~0,5 s altrove.

    Pubblica grid = (campione di un beat, durata del beat in campioni, numero di quel beat) nel tempo dell'ingresso
    audio, bpm, status: "cerco" (nessun tempo affidabile), "auto" (agganciato), "tieni" (break: tiene l'ultimo), "tap",
    "man" (BPM scelti a mano: il tempo resta quello, il rilevamento segue solo dove cade il beat).
    Il numero del beat continua tra un aggiornamento e l'altro (il campione di riferimento si sposta sull'ultimo beat
    trovato): spie della battuta e suddivisioni lunghe dell'X-PAD non saltano quando il tempo si aggiorna o cambia."""

    def __init__(self, sr, hint=BPM_HINT):
        self.hint = hint
        self.reset(sr)

    def reset(self, sr):
        """Nuovo stream audio: il conto dei campioni riparte da zero (tempo e hint restano)."""
        self.sr = sr
        self.fps = sr / HOP
        self.n = 1 << int(np.log2(BEAT_WINDOW_S * self.fps))       # punti analizzati (potenza di 2)
        self.ring = np.zeros(self.n * 2)
        self.ering = np.zeros(self.n * 2)
        self.st = np.zeros(3)
        self.z = np.zeros(4)
        self.lp = lowpass(KICK_LP_HZ, sr)
        self.a = 1 - math.exp(-2 * math.pi * ENV_HZ / sr)
        bpm = getattr(self, "bpm", 0.0) or self.hint
        self.bpm = bpm
        self.grid = (0.0, 60 * sr / bpm, 0.0)
        self.status = "man" if getattr(self, "status", "") == "man" else "cerco"   # BPM a mano: restano
        self.confidence = 0.0
        self._taps = []
        self._pending = None
        self._jumps = 0                        # stime di fila con fase lontana dalla griglia
        self._edits = 0                        # comandi a mano (TAP, MAN, ×2...): un'analisi già partita si scarta

    # ---- thread audio ----
    def feed(self, x):
        onset_kernel(np.ascontiguousarray(x[:, :2], dtype=np.float32), self.lp, self.a, self.z, self.st,
                     self.ring, self.ering)

    # ---- altri thread ----
    def analyze(self):
        edits = self._edits
        c = int(self.st[2])
        if c < 3 * self.fps:                                         # servono almeno ~3 s di audio
            return
        n = min(c, self.n)
        idx = np.arange(c - n, c) % self.ring.shape[0]
        o, e = self.ring[idx], self.ering[idx]
        seg = int(2 * self.fps)
        recent, older = o[-seg:].mean(), o[:-seg].mean()
        last = o[-int(max(0.75 * self.fps, 1.2 * 60 * self.fps / self.bpm)):].mean()   # ultimo beat e mezzo
        if o.max() <= 0 or recent < 0.3 * older or older < 0.3 * recent or last < 0.35 * o.mean():
            self._hold()                                             # break (o appena finito): griglia ferma
            return
        manual = self.status == "man"
        if manual:
            period = self.grid[1] / HOP                              # tempo scelto a mano: si cerca solo il beat
        else:
            period, conf = self._tempo(o)
            self.confidence = conf
            if period is None or conf < MIN_CONFIDENCE:
                self._hold()
                return
        fit, last = self._refine(o, period, self._onbeat(o, e, period, self._phase(o, period), c - n))
        if not manual:
            period = fit
        if edits != self._edits:                                     # un comando a mano nel frattempo: vince lui
            return
        beat = last + (c - n)                                        # punto dell'ultimo beat
        t_beat, p_samples = beat * HOP - BEAT_DELAY_MS * self.sr / 1000, period * HOP
        self._follow(t_beat) if manual else self._update(t_beat, p_samples)

    def _tempo(self, o):
        """Periodo del beat (in punti) dall'autocorrelazione, con le armoniche 2x e 4x; None se non si trova."""
        x = np.convolve(o, [0.25, 0.5, 0.25], mode="same")          # periodo non intero: picchi non spalmati
        x -= x.mean()
        size = 1 << int(np.ceil(np.log2(2 * len(x))))
        f = np.fft.rfft(x, size)
        acf = np.fft.irfft(f * np.conj(f), size)[:len(x)]
        if acf[0] <= 0:
            return None, 0.0
        acf /= acf[0]
        m = len(acf)
        lo = int(60 * self.fps / (self.hint * math.sqrt(2)))
        hi = int(math.ceil(60 * self.fps / (self.hint / math.sqrt(2))))
        if hi + 4 >= m:
            return None, 0.0
        lags = np.arange(max(lo, 2), hi + 1)
        score = acf[lags].copy()
        for h, w in ((2, 0.5), (4, 0.25)):                           # armoniche: picco più netto
            ok = h * lags < m
            score[ok] += w * acf[h * lags[ok]]
        L = int(lags[np.argmax(score)])
        h = next(h for h in (4, 2, 1) if h * L + 2 * h + 2 < m)      # affina sul picco più lontano: più preciso
        j = h * L - 2 * h + int(np.argmax(acf[h * L - 2 * h:h * L + 2 * h + 1]))
        a, b, cc = acf[j - 1], acf[j], acf[j + 1]
        den = a - 2 * b + cc
        peak = j + (min(max(0.5 * (a - cc) / den, -0.5), 0.5) if den < 0 else 0.0)   # picco sul bordo: niente salti
        if not peak > 0:
            return None, 0.0
        return peak / h, float(acf[L])

    def _phase(self, o, period, around=None, span=8.0):
        """Posizione (in punti, dentro la finestra) dell'ultimo beat: pettine sugli ultimi ~4 s, i beat recenti
        pesano di più. around: cerca solo lì vicino (±span punti)."""
        n = len(o)
        sm = np.convolve(o, [0.25, 0.5, 0.25], mode="same")         # tolleranza di ±1 punto
        k = max(2, int(min(n, 4 * self.fps) / period))
        last = (n - 1) - np.arange(0.0, period, 0.25) if around is None else around + np.arange(-span, span, 0.25)
        pos = last[:, None] - period * np.arange(k)[None, :]
        score = (np.interp(pos, np.arange(n), sm) * (0.85 ** np.arange(k))).sum(axis=1)
        return last[int(np.argmax(score))]

    def _onbeat(self, o, e, period, pos, start):
        """Battere o levare? Nell'EDM la cassa è il colpo più forte in basso: tra il beat trovato e quello
        a mezzo beat di distanza vince quello col picco di energia più alto (es. basso in levare).
        Se sono quasi pari resta dalla parte della griglia attuale (niente salti avanti e indietro)."""
        n, k, w = len(o), max(2, int(len(o) / period)), int(period / 8)

        def peak(p):                                                  # energia lineare (e è in log) vicino ai beat
            v = [np.expm1(e[int(b) - w:int(b) + w].max()) for b in p - period * np.arange(k) if w <= b <= n - w]
            return np.mean(v) if v else 0.0

        alt = pos - period / 2
        pa, pp = peak(alt), peak(pos)
        flip = pa > pp
        if abs(pa - pp) < 0.05 * max(pa, pp) and self.status != "cerco":
            t_ref, cur, _ = self.grid
            g = (t_ref + BEAT_DELAY_MS * self.sr / 1000) / HOP - start  # un beat della griglia, in punti
            flip = 0.25 < ((pos - g) / (cur / HOP)) % 1.0 < 0.75          # pos a mezzo beat dalla griglia
        if flip:
            last = alt + period if alt + period <= n - 1 else alt         # ultimo beat in battere, affinato
            return self._phase(o, period, around=last, span=period / 4)
        return pos

    def _refine(self, o, period, last):
        """Periodo e ultimo beat precisi: il picco di ogni beat (cercato dove la griglia lo prevede)
        e una retta che passa per tutti, scartando i beat fuori posto."""
        n, w = len(o), max(2, int(period / 8))
        sm = np.convolve(o, [0.25, 0.5, 0.25], mode="same")
        js, ps = [], []
        for j in range(int(n / period) + 1):
            b = last - j * period
            lo, hi = int(round(b)) - w, int(round(b)) + w + 1
            if lo < 1 or hi > n - 1:
                continue
            i = lo + int(np.argmax(sm[lo:hi]))
            a, m, c = sm[i - 1], sm[i], sm[i + 1]
            if m <= 0:
                continue
            den = a - 2 * m + c
            js.append(-j)
            ps.append(i + (min(max(0.5 * (a - c) / den, -0.5), 0.5) if den < 0 else 0.0))
        js, ps = np.array(js, dtype=float), np.array(ps)
        for _ in range(2):
            if len(js) < 4:
                return period, last
            slope, cept = np.polyfit(js, ps, 1)
            keep = np.abs(ps - (slope * js + cept)) < 2.5
            if keep.all():
                break
            js, ps = js[keep], ps[keep]
        if len(js) < 4 or abs(slope / period - 1) > 0.02:
            return period, last
        return slope, cept

    def half(self):
        """½: sposta la griglia di mezzo beat (se ha agganciato il levare); le spie vanno avanti di mezzo beat."""
        self._edits += 1
        t_ref, period, nb = self.grid
        self.grid = (t_ref + period / 2, period, nb + 1)

    def _update(self, t_beat, period):
        t_ref, cur, nb = self.grid
        k = round((t_beat - t_ref) / cur)                            # t_beat = beat numero nb + k: il conto continua
        if self.status in ("auto", "tieni", "tap") and abs(period / cur - 1) < 0.02:
            # stesso tempo: corregge piano periodo e fase (niente salti)
            pred = t_ref + k * cur
            err = (t_beat - pred + cur / 2) % cur - cur / 2
            if abs(err) > 0.025 * self.sr and self._jumps < 2:      # salto isolato: si conferma 3 volte
                self._jumps += 1
                return
            self._jumps = 0
            a = 0.7 if self.st[2] < 2 * self.n else 0.3              # finché la finestra si riempie: più svelto
            self.grid = (pred + a * err, (1 - a) * cur + a * period, nb + k)
            self._pending = None
        else:
            # tempo nuovo (o primo aggancio): lo accetta solo se la stima successiva conferma
            if self._pending is not None and abs(period / self._pending - 1) < 0.02:
                self.grid = (t_beat, period, nb + k)
                self._pending = None
            else:
                self._pending = period
                if self.status != "cerco":
                    return
                self.grid = (t_beat, period, nb + k)
        self.bpm = 60 * self.sr / self.grid[1]
        self.status = "auto"

    def _follow(self, t_beat):
        """BPM a mano (MAN): corregge piano solo la fase sul master, il tempo resta quello scelto."""
        t_ref, cur, nb = self.grid
        k = round((t_beat - t_ref) / cur)
        pred = t_ref + k * cur
        err = (t_beat - pred + cur / 2) % cur - cur / 2
        if abs(err) > 0.025 * self.sr and self._jumps < 2:          # salto isolato: si conferma 3 volte
            self._jumps += 1
            return
        self._jumps = 0
        self.grid = (pred + 0.3 * err, cur, nb + k)

    def _hold(self):
        if self.status in ("auto", "tap"):
            self.status = "tieni"

    def set_bpm(self, bpm):
        """BPM scritti o regolati a mano (MAN): restano finché non torni ad AUTO; il beat segue ancora il master."""
        if not BPM_MIN <= bpm <= BPM_MAX:
            return
        self._edits += 1
        t_ref, cur, nb = self.grid
        k = math.floor((self.st[2] * HOP - t_ref) / cur)             # dall'ultimo beat passato: il conto continua
        self.grid = (t_ref + k * cur, 60 * self.sr / bpm, nb + k)
        self.bpm = self.hint = bpm                                   # tornando ad AUTO cerca vicino a questi
        self.status, self._pending, self._jumps = "man", None, 0

    def nudge(self, step):
        """Rotella del mouse sui BPM: ±step, sulla griglia di 0,1 come il display dei DJM (passa a MAN)."""
        self.set_bpm(min(BPM_MAX, max(BPM_MIN, round(self.bpm + step, 1))))

    def auto(self):
        """Di nuovo AUTO dopo MAN: parte dai BPM scelti e li cambia solo se il master ne conferma altri."""
        if self.status == "man":
            self._edits += 1
            self.status, self._pending, self._jumps = "auto", None, 0

    def tap(self, t):
        """TAP (t = campione dell'ingresso a cui corrisponde il colpo): dal 3° colpo fissa tempo e fase."""
        taps = (self._taps if self._taps and t - self._taps[-1] < 2.0 * self.sr else [])[-7:] + [t]
        self._taps = taps                                            # pausa di oltre 2 s: si ricomincia
        if len(taps) >= 3:
            period = float(np.median(np.diff(taps)))
            if 60 * self.sr / BPM_MAX < period < 60 * self.sr / BPM_MIN:
                self._edits += 1
                t_ref, cur, nb = self.grid
                self.grid = (float(t), period, nb + round((t - t_ref) / cur))
                self.bpm = self.hint = 60 * self.sr / period
                self.status, self._pending = "tap", None

    def scale(self, factor):
        """×2 / ÷2: corregge il tempo trovato al doppio o alla metà (anche la ricerca automatica si sposta)."""
        hint = self.hint * factor
        if 55 <= hint <= 230:
            self._edits += 1
            self.hint = hint
            t_ref, period, nb = self.grid
            k = math.floor((self.st[2] * HOP - t_ref) / period)      # dall'ultimo beat passato: il conto continua
            self.grid = (t_ref + k * period, period / factor, nb + k)
            self.bpm = 60 * self.sr / self.grid[1]
            self._pending = None


# ---------------- suoni ----------------
def synth_kit(sr):
    """Batteria stile 909 calcolata (niente file): {suono: array (n, 2) float32}."""
    rng = np.random.default_rng(909)

    def t(dur):
        return np.arange(int(dur * sr)) / sr

    def noise(m):
        return rng.standard_normal(m)

    kit = {}
    tt = t(0.45)                                                    # KICK: sinusoide che scende + click
    freq = 48 + 140 * np.exp(-tt / 0.03)
    kick = np.sin(2 * np.pi * np.cumsum(freq) / sr) * np.exp(-tt / 0.3)
    m = int(0.003 * sr)
    click = biquad_kernel(noise(m), highpass(2000, sr))
    kick[:m] += click / max(1e-9, np.abs(click).max()) * np.linspace(0.25, 0, m)
    kit["kick"] = kick
    tt = t(0.3)                                                     # SNARE: corpo + rumore
    body = (np.sin(2 * np.pi * 185 * tt) + 0.6 * np.sin(2 * np.pi * 330 * tt)) * np.exp(-tt / 0.05)
    snap = biquad_kernel(noise(len(tt)), bandpass(2500, sr, 0.6)) * np.exp(-tt / 0.11)
    kit["snare"] = 0.6 * body + 1.4 * snap
    tt = t(0.4)                                                     # CLAP: tre colpi ravvicinati + coda
    env = sum(np.where(tt >= d, np.exp(-(tt - d) / 0.006), 0.0) for d in (0.0, 0.011, 0.023))
    env += 0.7 * np.where(tt >= 0.034, np.exp(-(tt - 0.034) / 0.12), 0.0)
    kit["clap"] = biquad_kernel(noise(len(tt)), bandpass(1300, sr, 1.1)) * env
    tt = t(0.12)                                                    # HI-HAT chiuso: rumore acuto + metallo
    metal = sum(np.sign(np.sin(2 * np.pi * f * tt)) for f in (205.3, 304.4, 369.6, 522.7, 540.0, 800.0))
    hat = biquad_kernel(0.5 * noise(len(tt)) + 0.15 * metal, highpass(7000, sr))
    kit["hihat"] = hat * np.exp(-tt / 0.03)
    return {k: _stereo(v / max(1e-9, np.abs(v).max()) * 0.85) for k, v in kit.items()}


def _stereo(v):
    return np.ascontiguousarray(np.repeat(np.asarray(v, dtype=np.float32)[:, None], 2, axis=1))


def load_wav(path, sr, max_s=2.0):
    """WAV PCM 8/16/24/32 bit, mono o stereo -> array (n, 2) float32 alla frequenza sr (niente librerie)."""
    with wave.open(str(path), "rb") as w:
        ch, width, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(min(frames, int(max_s * rate)))
    if width == 1:
        a = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif width == 2:
        a = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        a = (np.where(v >= 1 << 23, v - (1 << 24), v)).astype(np.float32) / (1 << 23)
    elif width == 4:
        a = np.frombuffer(raw, "<i4").astype(np.float32) / 2 ** 31
    else:
        raise ValueError(f"{width * 8} bit non supportati")
    a = a.reshape(-1, ch)
    a = np.repeat(a, 2, axis=1) if ch == 1 else a[:, :2]
    if rate != sr:                                                  # ricampionamento lineare
        pos = np.arange(int(len(a) * sr / rate)) * rate / sr
        a = np.stack([np.interp(pos, np.arange(len(a)), a[:, c]) for c in range(2)], axis=1)
    return np.ascontiguousarray(a, dtype=np.float32)


def load_kit(sr, folder):
    """Suoni sintetizzati, sostituiti dai WAV che ci sono in folder. -> (kit, nomi caricati da file, errori)."""
    kit, loaded, errors = synth_kit(sr), [], []
    for name, fname in SAMPLE_FILES.items():
        path = Path(folder) / fname
        if path.exists():
            try:
                kit[name] = load_wav(path, sr)
                loaded.append(name)
            except (OSError, ValueError, EOFError, wave.Error) as e:
                errors.append(f"{fname}: {e}")
    return kit, loaded, errors


# ---------------- X-PAD ----------------
@njit(cache=True, fastmath=True, nogil=True)
def _roll_read(cap, p, d, fade):
    """Campione del ROLL: ripete i primi d campioni registrati, con sfumatura ai bordi di ogni ripetizione."""
    i = int(p) % d
    g = min(1.0, (d - i) / fade)
    if p >= d:
        g = min(g, i / fade)
    return cap[i, 0] * g, cap[i, 1] * g


@njit(cache=True, fastmath=True, nogil=True)
def roll_kernel(x, out, cap, rs, clock, start, d_new, held, vol, fade):
    """ROLL: dal campione 'start' registra il master in cap e ne ripete d campioni finché è tenuto.
    rs = [attivo, inizio, d attuale, d precedente, dissolvenza tra d rimasta, guadagno]"""
    capn = cap.shape[0]
    xf = 4.0 * fade
    d_new = min(max(d_new, 4.0 * fade), capn)
    for i in range(x.shape[0]):
        t = clock + i
        if rs[0] == 0.0:
            if held and start >= 0.0 and t >= start:
                rs[0] = 1.0; rs[1] = t; rs[2] = d_new; rs[3] = d_new; rs[4] = 0.0; rs[5] = 1.0
            else:
                out[i, 0] = x[i, 0]; out[i, 1] = x[i, 1]
                continue
        p = t - rs[1]
        if p < capn:
            cap[int(p), 0] = x[i, 0]; cap[int(p), 1] = x[i, 1]
        if held and abs(d_new - rs[2]) > 2.0 and rs[4] <= 0.0:        # nuova suddivisione: dissolvenza tra le due
            rs[3] = rs[2]; rs[2] = d_new; rs[4] = xf
        y0, y1 = _roll_read(cap, p, int(rs[2]), fade)
        if rs[4] > 0.0:
            z0, z1 = _roll_read(cap, p, int(rs[3]), fade)
            a = rs[4] / xf
            y0 = a * z0 + (1.0 - a) * y0; y1 = a * z1 + (1.0 - a) * y1
            rs[4] -= 1.0
        rs[5] = min(1.0, rs[5] + 1.0 / fade) if held else rs[5] - 1.0 / fade
        if rs[5] <= 0.0:                                               # rilasciato: torna il master
            rs[0] = 0.0
            out[i, 0] = x[i, 0]; out[i, 1] = x[i, 1]
            continue
        g = rs[5] * vol
        out[i, 0] = x[i, 0] + g * (y0 - x[i, 0])
        out[i, 1] = x[i, 1] + g * (y1 - x[i, 1])


class XPad:
    """Una sezione in modo X-PAD (solo thread audio). Il primo colpo cade sulla suddivisione successiva
    all'arrivo del comando; un colpo breve suona comunque una volta (il ROLL invece va tenuto)."""

    def __init__(self, sr, kit):
        self.sr, self.kit = sr, kit
        self.voices = []                       # [suono, posizione]
        self.next_hit = -1.0                   # campione del prossimo colpo (-1 = fermo)
        self.first = False                     # primo colpo dovuto anche se il tasto è già stato lasciato
        self.sound = None                      # suono della pressione in corso
        self.held = False
        self.cap = np.zeros((int(sr * ROLL_MAX_S) + 64, 2), dtype=np.float32)
        self.rs = np.zeros(6)
        self.start = -1.0
        self.div = -1                          # suddivisione dell'ultimo colpo programmato
        self.last_hit = -1e18
        self.fade = max(1.0, ROLL_FADE_MS * sr / 1000)

    @property
    def active(self):
        return self.held or self.rs[0] != 0.0 or bool(self.voices)

    @staticmethod
    def _after(hit, org, d):
        """Punto della griglia (attuale) dopo il colpo hit: segue gli aggiornamenti del tempo senza colpi doppi."""
        nxt = org + round((hit + d - org) / d) * d
        return nxt + d if nxt <= hit + d / 2 else nxt

    def process(self, x, clock, grid, held, sound, div, vol):
        t_ref, beat, nb = grid
        d = max(64.0, beat * DIVS[div])
        org = t_ref - (nb % DIVS[div]) * beat                           # griglia sui numeri dei beat: 2, 4… beat
        nxt = org + math.ceil((clock - org) / d) * d                    # partono con la spia 1 e restano allineati
        if held and not self.held:                                      # pressione
            self.sound = sound
            if sound == "roll":
                self.start = nxt
            else:
                self.next_hit, self.first = nxt, True
        elif not held and self.held:                                    # rilascio
            self.start = -1.0
            if not self.first:
                self.next_hit = -1.0
        self.held = held
        out = x
        if self.sound == "roll" and (held or self.rs[0] != 0.0):
            out = np.empty_like(x)
            roll_kernel(np.ascontiguousarray(x, dtype=np.float32), out, self.cap, self.rs, float(clock),
                        self.start, d, held, vol, self.fade)
        n = len(x)
        if self.next_hit >= 0 and div != self.div and not self.first:  # cambiata suddivisione: subito la nuova
            self.next_hit = max(nxt, self._after(self.last_hit, org, d))
        self.div = div
        if self.next_hit >= 0:
            snd = sound if sound != "roll" else self.sound              # tra suoni di batteria si cambia al volo
            while self.next_hit < clock + n:
                hit = self.next_hit
                self.voices.append([self.kit[snd], -max(0, int(hit - clock))])
                self.voices = self.voices[-MAX_VOICES:]
                self.first, self.last_hit = False, hit
                if not held:
                    self.next_hit = -1.0
                    break
                self.next_hit = self._after(hit, org, d)
        if self.voices:
            if out is x:
                out = np.array(x, dtype=np.float32)
            for v in self.voices:
                s, pos = v
                a, b = max(0, -pos), min(n, len(s) - pos)
                if b > a:
                    out[a:b] += s[pos + a:pos + b] * vol
                v[1] = pos + n
            self.voices = [v for v in self.voices if v[1] < len(v[0])]
        return out


def warm_up():
    """Compila i kernel dell'X-PAD prima di aprire l'audio."""
    sr = 44100
    kit = synth_kit(sr)
    tr = BeatTracker(sr)
    x = np.zeros((128, 2), dtype=np.float32)
    tr.feed(x)
    xp = XPad(sr, kit)
    for held, sound in ((True, "roll"), (False, "roll"), (True, "snare"), (False, "snare")):
        xp.process(x, 0, (0.0, sr / 2, 0.0), held, sound, DIVS.index(1 / 4), 0.8)
