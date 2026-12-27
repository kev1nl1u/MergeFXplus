"""Motore di MergeFX+: sezioni FX (stato dei comandi), audio (rekordbox -> effetti -> uscita) e FLX6 (MIDI).

Ogni rotella Merge FX è una sezione in modo TIME FX (effetto audio stile DJM) o X-PAD (roll e batteria a tempo,
vedi fx_xpad.py).  Thread: audio (callback PortAudio), servizio audio (avvio/riavvio/controlli), MIDI (FLX6), GUI.
I comandi (MIDI e GUI) passano dalle FXUnit; il DSP degli effetti lo tocca solo il thread audio.
"""
import collections
import math
import os
import queue
import threading
import time
import traceback

import numpy as np
import sounddevice as sd

import fx_asio
import fx_paths
from fx_effects import EFFECTS, warm_up
from fx_xpad import DIVS, OLD_DIVS, SOUNDS, BeatTracker, XPad, load_kit, warm_up as xpad_warm_up
from midi_io import mido

# ---------------- audio ----------------
BLOCK = 128                      # ~2,9 ms
ENGINE_S = 0.010                 # WASAPI condiviso: il mixer di Windows, dopo il buffer dell'uscita
DRIVER_GONE_S = 2                # driver MergeFX+ fermo da così tanto: rekordbox è chiuso o ha cambiato uscita
IN_API = "Windows WDM-KS"        # cavo virtuale (VB-CABLE): si usa solo se rekordbox non usa il driver MergeFX+
IN_DEV = "CABLE Output"          # lato "uscita" del cavo virtuale (rekordbox scrive su "CABLE In 16ch")
IN_CHANNELS = 4                  # dal cavo: 1/2 master, 3/4 cuffie di rekordbox (Headphones Output = canali 3/4)
OUTPUTS = {
    # nome: (etichetta, parte del nome dispositivo, host API, canali, WASAPI esclusivo, frequenza con il cavo)
    "flx6": ("DDJ-FLX6", "DDJ-FLX6", "Windows WASAPI", 4, False, 44100),   # FLX6: solo condiviso 4 canali 44,1 kHz
    "pc":   ("PC AUDIO", "Realtek", "Windows WASAPI", 2, True, 48000),     # casse del PC: esclusivo 48 kHz
}
HEADPHONES_FALLBACK = True       # FLX6: finché da rekordbox non arriva niente sui canali cuffie (3/4), in cuffia il master
RETRY_S = 5                      # dispositivo assente / audio fermo: riprova ogni RETRY_S secondi
STALL_S = 1.5                    # nessun blocco per STALL_S secondi = audio fermo

# ---------------- FLX6 ----------------
MIDI_PORT = "FLX6"               # parte del nome della porta MIDI
KNOB_CC, SHIFT_KNOB_CC, SELECT_NOTE, KILL_NOTE = 0x08, 0x28, 47, 46   # Merge FX (canale 5 = sx, 6 = dx)
SELECT_BACK_NOTE = 48            # SHIFT + tasto selezione (MFXnSelectDown nella mappatura FLX6 di rekordbox)
KNOB_TICKS_PER_TURN = 2400       # scatti per giro della rotella Merge FX (misurato)
LEVEL_TURNS = 0.5                # giri di rotella per andare da 0 a 100% di level (SHIFT: 1 giro = tutto il TIME)
CENTER_DETENT = 0.03             # FILTER: "scatto" al centro (spento), come la manopola dei DJM: 3% di corsa


# ---------------- X-PAD ----------------
SAMPLES = str(fx_paths.SAMPLES)   # kick.wav, snare.wav, clap.wav, hihat.wav (in %APPDATA%\\MergeFX+\\samples)
XPAD_TICKS_PER_STEP = 120        # rotella: scatti per passare alla suddivisione successiva (10 in ½ giro)
HOLD_S = 0.3                     # DUB ECHO: ON tenuto più di così = manda solo finché è premuto (tocco = apre/chiude)
RENAMED = {"DUB THROW": "DUB ECHO"}   # effetti salvati con il nome di prima
MODES = ("time", "xpad")


class FXUnit:
    """Una sezione FX (una rotella Merge FX), comandata come la sezione Beat FX dei DJM:
    rotella = LEVEL/DEPTH, SHIFT + rotella = TIME, SELEZIONE = BEAT, ON = ON/OFF (in X-PAD: pad tenuto)."""

    def __init__(self, title, side, effect=None, release=None, mode="time", xpad=None, bands=None, tone=None):
        self.title, self.side = title, side           # es. "FX 1", "L"
        self.lock = threading.Lock()
        self.mode = mode if mode in MODES else "time"
        self.sr = None                                # frequenza dell'audio aperto (None = audio fermo)
        self.fx = None                                # istanza DSP dell'effetto
        self.xp = None                                # istanza DSP dell'X-PAD
        self.on = False                               # effetto acceso (tasto ON/OFF)
        self._release = None                          # spegnimento in attesa del thread audio: (level, modo)
        self._press = None                            # DUB ECHO: (istante, era acceso) della pressione di ON
        self.bands = [bool(b) for b in bands] if isinstance(bands, list) and len(bands) == 3 else [True] * 3
        self.tone = min(1.0, max(-1.0, float(tone))) if isinstance(tone, (int, float)) else 0.0
        self.beat_len = None                          # un beat in campioni (dal BeatTracker): per i TIME a BEAT
        xpad = xpad if isinstance(xpad, dict) else {}
        self.xp_sound = xpad.get("sound") if xpad.get("sound") in SOUNDS else "snare"
        self.xp_div = _xpad_div(xpad)
        vol = xpad.get("vol")
        self.xp_vol = min(1.0, max(0.0, vol)) if isinstance(vol, (int, float)) else 0.8
        self.xp_held = False                          # tasto ON (o pad nella finestra) tenuto
        self._xp_ticks = 0
        self._knob = 0.0                              # posizione della rotella per gli effetti bipolari (FILTER)
        self.select(effect, release)

    def set_mode(self, mode):
        """"time" = effetto audio stile DJM; "xpad" = roll e batteria a tempo."""
        with self.lock:
            if mode != "time":
                if self.on:
                    self._release = (self.level, "cut")
                self.on = False
            self.xp_held = False
            self._press = None
            self.mode = mode

    # ---- X-PAD (da MIDI e GUI) ----
    def xpad_turn(self, ticks):
        """Rotella: come scorrere sul pad, ogni XPAD_TICKS_PER_STEP scatti la suddivisione successiva."""
        if ticks * self._xp_ticks < 0:
            self._xp_ticks = 0                        # cambio di verso: si riparte da zero
        self._xp_ticks += ticks
        while abs(self._xp_ticks) >= XPAD_TICKS_PER_STEP:
            step = 1 if self._xp_ticks > 0 else -1
            self._xp_ticks -= step * XPAD_TICKS_PER_STEP
            self.xp_div = min(len(DIVS) - 1, max(0, self.xp_div + step))

    def xpad_volume(self, ticks):
        """SHIFT + rotella: ½ giro = 0 -> 100%."""
        self.xp_vol = min(1.0, max(0.0, self.xp_vol + ticks / (KNOB_TICKS_PER_TURN * LEVEL_TURNS)))

    def xpad_next_sound(self, step=1):
        self.xp_sound = SOUNDS[(SOUNDS.index(self.xp_sound) + step) % len(SOUNDS)]

    # ---- comandi (da MIDI e GUI) ----
    def select(self, name, release=None):
        """Sceglie l'effetto (spento, parametri ai valori iniziali); se l'audio è aperto il vecchio si interrompe."""
        name = RENAMED.get(name, name)
        cls = EFFECTS.get(name) or next(iter(EFFECTS.values()))
        if name in RENAMED.values() and release not in cls.releases:
            release = None
        with self.lock:
            self.effect, self.fx = cls, cls(self.sr) if self.sr else None
            self.release_mode = release if release in cls.releases else cls.releases[0]
            self.level = cls.level_default
            self.time_ms = float(cls.time_default)    # TIME della manopola: ms o % secondo l'effetto
            self.beat = cls.beat_default              # BEAT scelto (indice in effect.beats) o None = TIME in ms
            self.preset = 0
            self.on = False
            self._release = self._press = None
            self._knob = 0.0

    def set_release_mode(self, mode):
        if mode in self.effect.releases:
            self.release_mode = mode

    def set_level(self, v):
        lo, hi = self.effect.level_range
        if lo < 0 and abs(v) < 1e-3:
            v = 0.0                                   # bipolare: il centro è esattamente spento
        with self.lock:
            self.level = min(hi, max(lo, v))

    def set_time(self, v):
        """TIME dalla manopola: valore libero (come la manopola TIME dei DJM, il BEAT scelto si spegne)."""
        lo, hi = self.effect.time_range
        with self.lock:
            self.time_ms = min(hi, max(lo, v))
            self.beat = None

    def set_beat(self, i):
        if self.effect.beats:
            with self.lock:
                self.beat = i % len(self.effect.beats)

    def set_band(self, i, on):
        self.bands[i] = bool(on)

    def set_tone(self, v):
        self.tone = min(1.0, max(-1.0, v))

    def turn_level(self, ticks):
        """Rotella: ½ giro = 0 -> 100% (bipolare: dal centro a un estremo, con lo scatto al centro)."""
        step = ticks / (KNOB_TICKS_PER_TURN * LEVEL_TURNS)
        lo, hi = self.effect.level_range
        if lo >= 0:
            self.set_level(self.level + step)
            return
        dz = CENTER_DETENT
        with self.lock:
            k = self._knob
            if _detent(k, dz) != self.level:          # level cambiato da altro (finestra): si riparte da lì
                k = math.copysign(dz + abs(self.level) * (1 - dz), self.level) if self.level else 0.0
            self._knob = min(hi, max(lo, k + step))
            self.level = _detent(self._knob, dz)

    def turn_time(self, ticks):
        """SHIFT + rotella: TIME fine, 1 giro = tutta la corsa (ms in scala logaritmica: tutta a sinistra = 1 ms)."""
        lo, hi = self.effect.time_range
        if self.effect.time_unit == "ms":
            self.set_time(self.effective_time() * (hi / lo) ** (ticks / KNOB_TICKS_PER_TURN))
        else:
            self.set_time(self.time_ms + ticks * (hi - lo) / KNOB_TICKS_PER_TURN)

    def set_preset(self, i):
        presets = self.effect.time_presets
        with self.lock:
            self.preset = i % len(presets)
            self.time_ms = float(presets[self.preset])

    def next_preset(self):
        """Tasto SELEZIONE: BEAT successivo come il tasto BEAT ▶ dei DJM (da un TIME libero: il primo BEAT più
        lungo), o il preset successivo per gli effetti senza beat."""
        beats = self.effect.beats
        if not beats:
            self.set_preset(self.preset + 1)
        elif self.beat is not None:
            self.set_beat(self.beat + 1)
        else:
            t = self.effective_time() * 1.01
            self.set_beat(next((i for i, b in enumerate(beats) if self._beat_ms(b) > t), 0))

    def prev_preset(self):
        """SHIFT + SELEZIONE: BEAT precedente come il tasto BEAT ◀ dei DJM (da un TIME libero: il primo BEAT più
        corto). ECHO e DELAY dal BEAT più corto vanno al TIME minimo (1 ms, come la manopola TIME tutta a sinistra):
        da 1/16 a 1 ms in un colpo, il build-up di Garrix. Gli effetti senza beat: il preset precedente."""
        eff = self.effect
        if not eff.beats:
            self.set_preset(self.preset - 1)
            return
        if self.beat is not None:
            i = self.beat - 1
        else:
            t = self.effective_time() * 0.99
            i = max((j for j, b in enumerate(eff.beats) if self._beat_ms(b) < t), default=-1)
        if i >= 0:
            self.set_beat(i)
        elif eff.min_time_step:
            self.set_time(eff.time_range[0])

    def _beat_ms(self, b):
        bl, sr = self.beat_len, self.sr
        return b * (bl * 1000 / sr if bl and sr else 500.0)   # senza tempo rilevato: 120 BPM

    def effective_time(self):
        """TIME in uso: dal BEAT scelto e dai BPM del master (limitato alla corsa del TIME), o quello della manopola."""
        beats = self.effect.beats
        if self.beat is None or not beats:
            return self.time_ms
        lo, hi = self.effect.time_range
        return min(hi, max(lo, self._beat_ms(beats[self.beat])))

    def toggle(self):
        """ON/OFF come sui DJM: accende o spegne; allo spegnimento il RELEASE FX scelto (REVERB / CUT / TAIL)."""
        with self.lock:
            if self.on:
                self._release = (self.level, self.release_mode)
            self.on = not self.on

    def on_button(self, pressed):
        """Tasto ON (FLX6 o finestra). X-PAD: suona finché è tenuto. DUB ECHO: tocco = mandata aperta/chiusa,
        tenuto più di HOLD_S = manda solo finché è premuto. Gli altri: ON/OFF a ogni pressione."""
        if self.mode == "xpad":
            self.xp_held = pressed
        elif self.effect.on_mode == "send":
            now = time.monotonic()
            if pressed:
                self._press = (now, self.on)
                self.on = True
            elif self._press is not None:
                t0, was_on = self._press
                self._press = None
                if was_on or now - t0 >= HOLD_S:
                    self.on = False
        elif pressed:
            self.toggle()

    # ---- stato per la GUI ----
    @property
    def active(self):
        """Effetto acceso (ON sullo schermo)."""
        return self.on and self.mode == "time"

    @property
    def releasing(self):
        fx = self.fx
        return fx is not None and fx.tail > 0

    # ---- thread audio / servizio ----
    def stop(self):
        """Audio chiuso: scarta il DSP (code di release comprese); prepare() lo ricrea."""
        with self.lock:
            self.fx = self.xp = None

    def prepare(self, sr, kit):
        """Chiamato con l'audio fermo: (ri)crea il DSP per la frequenza dell'uscita."""
        with self.lock:
            if sr != self.sr or self.fx is None:
                self.sr, self.fx = sr, self.effect(sr)
            self.xp = XPad(sr, kit)

    def process(self, x, clock=0, grid=None):
        """x: blocco del master; clock: campione dell'ingresso a cui inizia; grid: (beat, durata, numero) del tracker."""
        if grid is not None:
            self.beat_len = grid[1]
        with self.lock:
            fx, eff, rel, mode = self.fx, self.effect, self._release, self.mode
            self._release = None
            on = self.on and mode == "time"
            level, time_ms, tone = self.level, self.effective_time(), self.tone
            bands = tuple(self.bands) if eff.bands else None
        if mode == "xpad" and self.xp is not None and grid is not None:
            x = self.xp.process(x, clock, grid, self.xp_held, self.xp_sound, self.xp_div, self.xp_vol)
        if fx is None:
            return x
        if rel:
            fx.release(*rel)
        if eff.on_mode == "send":                     # DUB ECHO: il level (feedback) resta, ON apre la mandata
            return fx.process(x, level, time_ms, on, bands, tone)
        return fx.process(x, level if on else 0.0, time_ms, False, bands, tone)


def find_device(name, kind, api, channels):
    for i, d in enumerate(sd.query_devices()):
        if name in d["name"] and sd.query_hostapis(d["hostapi"])["name"] == api \
                and d[f"max_{kind}_channels"] >= channels:
            return i
    raise RuntimeError(f"{'input' if kind == 'input' else 'output'} \"{name}\" ({api}) not found")


def find_cable():
    """(dispositivo, canali) del cavo virtuale: 4 canali, o 2 (niente cuffie da rekordbox); None se non c'è."""
    for channels in (IN_CHANNELS, 2):
        try:
            return find_device(IN_DEV, "input", IN_API, channels), channels
        except RuntimeError:
            pass
    return None


def _xpad_div(xpad):
    """Suddivisione X-PAD salvata ("beats"; le versioni precedenti salvavano l'indice "div" in OLD_DIVS)."""
    beats = xpad.get("beats")
    if beats not in DIVS and xpad.get("div") in range(len(OLD_DIVS)):
        beats = OLD_DIVS[xpad["div"]]
    return DIVS.index(beats) if beats in DIVS else DIVS.index(1 / 4)


def _detent(k, dz):
    """Posizione della rotella -> level bipolare: zona morta di ±dz al centro, poi tutta la corsa fino a ±1."""
    return 0.0 if abs(k) <= dz else math.copysign((abs(k) - dz) / (1 - dz), k)


class AudioEngine:
    """rekordbox -> unità FX in serie -> uscita (WASAPI).

    Il suono di rekordbox arriva (source) dal driver MergeFX+ (fx_asio) se rekordbox lo sta usando, altrimenti dal cavo
    virtuale (WDM-KS) se c'è: si passa dall'uno all'altro da soli.  Con il driver il ritmo lo dà l'uscita, che chiede
    ogni blocco a rekordbox; con il cavo gli stream sono due, con in mezzo un buffer per la differenza tra i clock.
    Avvio, riavvio e controlli girano in un thread di servizio, così la GUI non si blocca mai.
    Se il dispositivo manca o l'audio si ferma riprova da solo ogni RETRY_S secondi.
    Con rekordbox (fx_rekordbox.Rekordbox) il cavo si apre solo quando rekordbox è pronto, e si riapre
    da solo se rekordbox viene riavviato (altrimenti dal cavo arriverebbe silenzio).
    state: "avvio" | "attesa" (di rekordbox) | "ok" | "errore" | "stop"."""

    def __init__(self, units, bpm_hint=None, rekordbox=None):
        self.units = units
        self.rekordbox = rekordbox
        self.driver = fx_asio.Driver()
        self.source = ""                      # "driver" | "cable" | "" = ancora da nessuno dei due
        self._rb_check = 0.0
        self.profile = None
        self.state, self.error, self.fx_error = "stop", "", ""
        self.route = ""                       # nomi dei dispositivi aperti
        self.hp_live = False                  # FLX6: cuffie di rekordbox in arrivo (3/4), altrimenti il master
        self._in_ch = self._out_ch = 2
        self.latency_ms = 0.0
        self.peak_in = self.peak_out = 0.0    # picchi dall'ultima lettura (li azzera la GUI)
        self.drops = self.underruns = 0
        self.tracker = BeatTracker(44100, *([bpm_hint] if bpm_hint else []))   # BPM e beat del master (X-PAD)
        self.kit_loaded, self.kit_errors = [], []   # suoni X-PAD presi da samples/ ed eventuali errori
        self._kit_sig, self._kit_check = None, 0.0
        self._clock = 0                       # campioni ricevuti da rekordbox da quando l'audio è aperto
        self._mark = None                     # (campione, ora in cui si sente) dell'ultimo blocco: per TAP e spie del beat
        self._cmds = queue.Queue()
        self._streams = ()
        self._compiled = False
        self._fresh = True                    # elenco dispositivi appena letto (import di sounddevice)
        self._retry_at = self._ok_since = 0.0
        self._lock = threading.Lock()
        self._done = threading.Event()
        threading.Thread(target=self._service, name="audio-service", daemon=True).start()

    def start(self, profile):
        """Apre (o riapre) l'audio sull'uscita indicata (chiave di OUTPUTS)."""
        self._cmds.put(profile)

    def restart(self):
        if self.profile:
            self._cmds.put(self.profile)

    def close(self, timeout=2.0):
        self._cmds.put("quit")
        self._done.wait(timeout)

    def _now_heard(self):
        """Campione dell'ingresso che si sente adesso."""
        mark = self._mark
        if self.state != "ok" or mark is None:
            return None
        c, t = mark
        return c + (time.monotonic() - t) * self._sr

    def tap(self):
        """TAP dalla GUI, a tempo con quello che si sente."""
        c = self._now_heard()
        if c is not None:
            self.tracker.tap(c)

    def heard_beat(self):
        """Beat (con la frazione) che si sente adesso, per le spie della GUI; None se l'audio è fermo."""
        c = self._now_heard()
        if c is None:
            return None
        t_ref, period, nb = self.tracker.grid
        return nb + (c - t_ref) / period

    # ---- thread di servizio ----
    def _service(self):
        while True:
            try:
                cmd = self._cmds.get(timeout=0.5)
            except queue.Empty:
                if self.state == "ok":
                    _safe(self.tracker.analyze)          # tempo e beat del master, ogni mezzo secondo
                    _safe(self._check_samples)
                cmd = self._driver_tick() or self._rekordbox_tick() or self._watchdog()
                if cmd is None:
                    continue
            self._close_streams()
            if cmd == "quit":
                self.state = "stop"
                self._done.set()
                return
            self._open(cmd)

    def _driver_tick(self):
        """rekordbox ha cominciato a usare il driver MergeFX+, o ha smesso: l'audio si riapre da lì, o senza."""
        away = self.driver.away()
        return self.profile if (away > DRIVER_GONE_S if self.source == "driver" else away < 1) else None

    def _rekordbox_tick(self):
        """Ogni 2 s: rekordbox appena pronto (aperto o riaperto) -> riapre il cavo; finita l'attesa -> lo apre."""
        rb = self.rekordbox
        now = time.monotonic()
        if rb is None or now < self._rb_check:
            return None
        self._rb_check = now + 2
        waited = rb.waiting
        try:
            ready = rb.poll()
        except Exception:
            traceback.print_exc()
            return None
        if self.source != "driver" and (ready or self.state == "attesa" and waited and not rb.waiting):
            return self.profile
        return None

    def _watchdog(self):
        """Profilo da riaprire, oppure None se va tutto bene."""
        now = time.monotonic()
        if self.state == "errore":
            return self.profile if now >= self._retry_at else None
        if self.state != "ok":
            return None
        if not all(s.active for s in self._streams):
            problem = "audio stream interrupted"
        elif now - self._t_in > STALL_S:
            problem = "the audio output has stopped" if self.source == "driver" else "no audio from the virtual cable"
        else:
            return None
        if now - self._ok_since > 10:        # prima volta: riapre subito
            return self.profile
        self._close_streams()                # si è già fermato da poco: errore e nuovo tentativo tra RETRY_S
        self._fail(problem)
        return None

    def _open(self, profile):
        self.profile = profile
        self.state, self.error, self.fx_error = "avvio", "", ""
        try:
            _, dev, api, out_ch, exclusive, sr = OUTPUTS[profile]
            if not self._compiled:
                warm_up()                        # compila i kernel PRIMA di aprire l'audio
                xpad_warm_up()
                self._compiled = True
            self.source = "driver" if self.driver.away() < 1 else ""
            if not self.source and self.rekordbox is not None and self.rekordbox.waiting:
                self.state = "attesa"            # rekordbox si sta aprendo: il driver parte da solo, il cavo va aperto dopo
                return
            if not self._fresh:
                sd._terminate(); sd._initialize()   # rilegge i dispositivi (FLX6 ricollegata, rekordbox riavviato...)
            self._fresh = False
            cable = None if self.source else find_cable()
            if cable:
                self.source = "cable"
            elif not self.source:
                self.state = "attesa"            # niente cavo: si aspetta che rekordbox usi il driver
                return
            i_out = find_device(dev, "output", api, out_ch)
            if self.source == "driver":
                sr = self.driver.rate
            kit = self._load_kit(sr)
            for u in self.units:
                u.prepare(sr, kit)
            self.tracker.reset(sr)
            self._clock, self._mark = 0, None
            self._in_ch, self._out_ch, self._sr = cable[1] if cable else fx_asio.CHANNELS, out_ch, sr
            self.hp_live = False                 # cuffie di rekordbox arrivate (3/4): da lì seguono il CUE
            self._playing = False
            self.drops = self.underruns = 0
            self._t_in = time.monotonic()
            if cable:
                self._open_cable(cable[0], i_out, exclusive)
            else:
                self._open_driver(i_out, exclusive)
            self._ok_since = self._t_in = time.monotonic()
            self.state = "ok"
        except Exception as e:
            self._close_streams()
            self._fail(str(e) or type(e).__name__)

    def _open_driver(self, i_out, exclusive):
        """Un solo stream, l'uscita: il suo callback chiede i blocchi al driver."""
        so, exclusive = self._open_output(i_out, exclusive, self._driver_cb)
        self._streams = (so,)
        self._shared, self._out_s = not exclusive, so.latency + (0 if exclusive else ENGINE_S)
        so.start()                               # in silenzio finché il driver non ha pronto il primo suono
        ready = (4 if exclusive else 3) * BLOCK  # da tenere pronto: in esclusivo il buffer dell'uscita è più corto
        self.driver.attach(ready, round(self._out_s * self._sr))
        self.latency_ms = (so.latency + ready / self._sr) * 1000
        self.route = f"rekordbox ({fx_asio.NAME} driver)  ->  {sd.query_devices(i_out)['name']}"

    def _open_cable(self, i_in, i_out, exclusive):
        """Due stream separati (WDM-KS non fa duplex tra dispositivi diversi) con in mezzo _fifo."""
        self._fifo = collections.deque()
        self._buffered = 0
        self._blk_in = self._blk_out = BLOCK
        si = sd.InputStream(device=i_in, channels=self._in_ch, callback=self._in_cb, **self._stream_args())
        self._streams = (si,)
        so, _ = self._open_output(i_out, exclusive, self._out_cb)
        self._streams = (si, so)
        si.start(); so.start()
        self.latency_ms = (si.latency + so.latency + self._target() / self._sr) * 1000
        self.route = f"{sd.query_devices(i_in)['name']}  ->  {sd.query_devices(i_out)['name']}"

    def _stream_args(self):
        return dict(samplerate=self._sr, blocksize=BLOCK, dtype="float32", latency="low")

    def _open_output(self, device, exclusive, callback):
        """(stream, esclusivo). Se la scheda non accetta così (frequenza, o esclusivo vietato in Windows) si passa dal
        mixer di Windows, che converte: più ritardo, ma suona."""
        extra = sd.WasapiSettings(exclusive=True) if exclusive else None
        kw = dict(device=device, channels=self._out_ch, callback=callback, **self._stream_args())
        try:
            return sd.OutputStream(extra_settings=extra, **kw), exclusive
        except sd.PortAudioError:
            traceback.print_exc()
            return sd.OutputStream(extra_settings=sd.WasapiSettings(auto_convert=True), **kw), False

    def _fail(self, msg):
        self.error = msg
        self.state = "errore"
        self._retry_at = time.monotonic() + RETRY_S

    def _samples_sig(self):
        try:
            return sorted((e.name, e.stat().st_mtime, e.stat().st_size) for e in os.scandir(SAMPLES)
                          if e.name.lower().endswith(".wav"))
        except OSError:
            return []

    def _load_kit(self, sr):
        self._kit_sig = self._samples_sig()
        kit, self.kit_loaded, self.kit_errors = load_kit(sr, SAMPLES)
        return kit

    def _check_samples(self):
        """WAV aggiunti o cambiati in samples/: ricarica i suoni dell'X-PAD senza riavviare (ogni ~2 s)."""
        now = time.monotonic()
        if now < self._kit_check:
            return
        self._kit_check = now + 2
        if self._samples_sig() != self._kit_sig:
            kit = self._load_kit(self._sr)
            for u in self.units:
                if u.xp is not None:
                    u.xp.kit = kit

    def _close_streams(self):
        self.driver.detach()
        for s in self._streams:
            try:
                s.close()
            except Exception:
                pass
        self._streams = ()
        for u in self.units:
            u.stop()

    # ---- callback audio ----
    def _target(self):
        """Riempimento obiettivo del buffer: blocchi più grandi visti (le due schede ne usano di diversi)
        + 10 ms (WASAPI condiviso lavora a raffiche di 10 ms)."""
        return self._blk_in + self._blk_out + self._sr // 100

    def _render(self, indata, heard):
        """Un blocco di rekordbox (master 1/2, cuffie 3/4) con gli effetti, per l'uscita. heard: ora in cui si sentirà."""
        clock = self._clock
        self._clock += len(indata)
        self._mark = (clock, heard)
        out = np.zeros((len(indata), self._out_ch), dtype=np.float32)
        x = indata[:, :2]
        try:
            self.tracker.feed(x)                 # il tempo si ricava dal master pulito
            grid = self.tracker.grid
            for u in self.units:
                x = u.process(x, clock, grid)
        except Exception as e:                   # un effetto in errore non deve fermare l'audio: passa il suono pulito
            if not self.fx_error:
                self.fx_error = f"{type(e).__name__}: {e}"
                traceback.print_exc()
            x = indata[:, :2]
        out[:, :2] = x
        if self._out_ch >= 4:                    # FLX6: canali 3/4 = cuffie
            if self._in_ch >= 4:
                hp = indata[:, 2:4]              # cuffie di rekordbox (CUE / MIX), senza gli effetti del master
                if not self.hp_live and hp.any():
                    self.hp_live = True
                out[:, 2:4] = hp if self.hp_live or not HEADPHONES_FALLBACK else out[:, :2]
            elif HEADPHONES_FALLBACK:
                out[:, 2:4] = out[:, :2]
        self.peak_in = max(self.peak_in, float(np.abs(indata[:, :2]).max()))
        return out

    def _driver_cb(self, outdata, frames, t, status):
        """Uscita con il driver MergeFX+: chiede a rekordbox il prossimo blocco."""
        self._t_in = now = time.monotonic()
        d = self.driver
        if self._shared:                         # suono già dato a Windows: si può aspettare rekordbox finché non finisce
            left = t.outputBufferDacTime - t.currentTime
            wait, heard = min(0.010, left - 0.003), now + left + ENGINE_S
        else:
            wait, heard = 0.0015, now + self._out_s
        if not self._playing:
            self._playing = d.full
        x = d.take(frames, wait) if self._playing else None
        if x is None:
            outdata[:] = 0
            if self._playing and d.running:      # rekordbox in ritardo: da adesso più suono pronto
                self.underruns += 1
                self.latency_ms += d.more(BLOCK, self._sr // 33) / self._sr * 1000
            self._playing = False
            return
        outdata[:] = self._render(x, heard)
        self.peak_out = max(self.peak_out, float(np.abs(outdata).max()))

    def _in_cb(self, indata, frames, t, status):
        self._t_in = now = time.monotonic()
        out = self._render(indata, now + self.latency_ms / 1000)
        with self._lock:
            self._blk_in = max(self._blk_in, frames)
            self._fifo.append(out)
            self._buffered += frames
            while self._buffered - len(self._fifo[0]) > 2 * self._target():   # troppo pieno (deriva clock): scarta
                self._buffered -= len(self._fifo.popleft())
                self.drops += 1

    def _out_cb(self, outdata, frames, t, status):
        with self._lock:
            self._blk_out = max(self._blk_out, frames)
            if not self._playing and self._buffered >= self._target():
                self._playing = True                   # buffer pronto: si parte
            if not self._playing or self._buffered < frames:
                outdata[:] = 0                         # vuoto: silenzio finché il buffer non torna all'obiettivo
                if self._playing:
                    self.underruns += 1
                self._playing = False
                return
            n = 0
            while n < frames:
                blk = self._fifo[0]
                take = min(len(blk), frames - n)
                outdata[n:n + take] = blk[:take]
                if take == len(blk):
                    self._fifo.popleft()
                else:
                    self._fifo[0] = blk[take:]
                n += take
            self._buffered -= frames
        self.peak_out = max(self.peak_out, float(np.abs(outdata).max()))


class Flx6:
    """Legge rotelle e tasti Merge FX della FLX6 in un thread. Se la FLX6 non c'è (o sparisce) riprova da sola.

    units: {canale MIDI (0-based): FXUnit} -> 4 = Merge FX sinistro, 5 = destro.
    pygame legge l'elenco dei dispositivi solo all'avvio: per vedere la FLX6 appena collegata lo rilegge."""

    def __init__(self, units):
        self.units = units
        self.connected, self.port_name = False, ""
        self.error = ""                       # porta trovata ma non apribile (es. MIDI non multi-client)
        self.last_msg = 0.0                   # ultimo comando Merge FX ricevuto (spia MIDI della GUI)
        self._port = None
        self._stop = threading.Event()
        self._rescan_at = 0.0                 # prossima rilettura dei dispositivi
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, name="midi", daemon=True)
        self._thread.start()

    def stop(self, timeout=1.0):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def reconnect(self):
        """Chiude e riapre la porta (es. FLX6 scollegata e ricollegata)."""
        self._rescan_at = 0.0

    def handle(self, m):
        unit = self.units.get(getattr(m, "channel", -1))
        if unit is None:
            return
        if m.type == "control_change" and m.control in (KNOB_CC, SHIFT_KNOB_CC):
            d = m.value if m.value < 64 else m.value - 128    # encoder relativo: 1..63 destra, 65..127 sinistra
            if unit.mode == "xpad":                           # X-PAD: suddivisione / volume
                (unit.xpad_turn if m.control == KNOB_CC else unit.xpad_volume)(d)
            else:                                             # TIME FX: LEVEL / TIME
                (unit.turn_level if m.control == KNOB_CC else unit.turn_time)(d)
        elif m.type in ("note_on", "note_off") and m.note == KILL_NOTE:
            unit.on_button(m.type == "note_on" and m.velocity > 0)   # rilascio: note_off o velocity 0
        elif m.type == "note_on" and m.velocity and m.note == SELECT_NOTE:
            unit.xpad_next_sound() if unit.mode == "xpad" else unit.next_preset()
        elif m.type == "note_on" and m.velocity and m.note == SELECT_BACK_NOTE:   # SHIFT + selezione: indietro
            unit.xpad_next_sound(-1) if unit.mode == "xpad" else unit.prev_preset()
        else:
            return
        self.last_msg = time.monotonic()

    def _run(self):
        busy_until = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if now >= self._rescan_at:
                _safe(self._rescan)
            msgs = ()
            if self._port is not None:
                try:
                    msgs = list(self._port.iter_pending())
                except Exception:             # porta in errore (FLX6 scollegata): si riapre
                    self._rescan_at = 0.0
                for m in msgs:
                    _safe(self.handle, m)
            if msgs:
                busy_until = now + 1.0
            # in uso: ogni 2 ms (un blocco audio dura ~2,9 ms); a riposo ogni 5 ms (metà CPU, primo scatto +3 ms al massimo)
            time.sleep(0.002 if now < busy_until else 0.005)
        _close(self._port)

    def _rescan(self):
        _close(self._port)
        self._port, error = None, ""
        try:
            if mido.backend.name.endswith("pygame"):
                from pygame import midi
                midi.quit()                   # alla prossima richiesta pygame rilegge l'elenco dei dispositivi
            name = _find(mido.get_input_names(), MIDI_PORT)
            self._port = mido.open_input(name) if name else None
        except Exception as e:
            name, error = None, str(e) or type(e).__name__
        self.connected, self.port_name, self.error = self._port is not None, name or "", error
        self._rescan_at = float("inf") if self.connected else time.monotonic() + 2   # FLX6 assente: ogni 2 s


def _safe(fn, *args):
    """Un errore (es. una scena scritta male) non deve fermare il thread MIDI: finisce nel log."""
    try:
        fn(*args)
    except Exception:
        traceback.print_exc()


def _find(names, wanted):
    return next((n for n in names if wanted.lower() in n.lower()), None)


def _close(port):
    if port is None:
        return
    try:
        port.close()
    except Exception:
        pass
