"""GUI di MergeFX+: pannello stile sezione Beat FX dei mixer DJM (tkinter: leggera e già inclusa in Python).

Tutto è disegnato su un unico Canvas: schermo, tasti illuminati, manopole (fotogrammi con antialias
calcolati con numpy) e meter. Ogni sezione FX ha due facce, TIME FX e X-PAD, scelte con un menu a tendina.
Lo stato si legge FPS volte al secondo e si ridisegna solo ciò che cambia; con la finestra ridotta a icona
la GUI non lavora.
"""
import contextlib
import ctypes
import itertools
import math
import os
import sys
import time
import tkinter as tk
import webbrowser
from tkinter import simpledialog

import numpy as np

import fx_asio
import fx_mapping
from fx_effects import EFFECTS
from fx_engine import OUTPUTS, SAMPLES
from fx_paths import FROZEN
from fx_update import RELEASES, Updater, run_installer
from fx_version import VERSION
from fx_look import DISPLAY_FONTS, LABEL_FONTS, C, H, W, font_maker, window_scale   # colori, caratteri, dimensioni
from fx_xpad import DIV_LABELS, DIVS, SOUND_LABELS, SOUNDS

FPS = 30                         # letture dello stato al secondo
RELEASE_LABELS = {"reverb": "REVERB", "cut": "CUT", "tail": "TAIL", "send": "SEND"}
LEGEND_XPAD = ("X-PAD:  knob = beat  ·  SHIFT+knob = volume  ·  SELECT = sound ▶ (SHIFT ◀)  ·  hold ON = play",
               "X-PAD:  knob = beat  ·  SHIFT = volume  ·  hold ON = play")      # corta: insieme a un'altra
MODE_CHOICES = (("time", "TIME FX", "TIME FX: DJM effects on the knob (echo from 1 ms, delay, dub echo, filter)"),
                ("xpad", "X-PAD", "X-PAD: master roll and drums (kick, snare, clap, hi-hat) in time"))
TEMPO_STATUS = {"auto": ("AUTO", "ok"), "tap": ("TAP", "txt"), "tieni": ("HOLD", "amber"), "cerco": ("SEARCH...", "dim"),
                "man": ("MAN", "txt")}
BPM_HINT = "BPM: click in time = TAP  ·  mouse wheel = ±0.1  ·  right-click = type them (MAN; AUTO to go back)"
CHOOSE = f"in rekordbox Preferences > Audio choose {fx_asio.NAME} (Master Output 1/2, Headphones Output 3/4)"


def _rgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32)


def _photo(master, rgb):
    """Array (h, w, 3) float 0..255 -> PhotoImage (PPM in memoria, niente file né Pillow)."""
    h, w = rgb.shape[:2]
    data = np.clip(rgb + 0.5, 0, 255).astype(np.uint8).tobytes()
    return tk.PhotoImage(master=master, data=b"P6 %d %d 255 " % (w, h) + data, format="PPM")


def _cover(d):
    """Copertura del pixel (antialias) da una distanza con segno in pixel (negativa = dentro)."""
    return np.clip(0.5 - d, 0.0, 1.0)


def _segment(dx, dy, x0, y0, x1, y1):
    """Distanza di ogni pixel dal segmento (x0, y0)-(x1, y1)."""
    vx, vy = x1 - x0, y1 - y0
    t = np.clip(((dx - x0) * vx + (dy - y0) * vy) / (vx * vx + vy * vy), 0.0, 1.0)
    return np.hypot(dx - x0 - t * vx, dy - y0 - t * vy)


def _blend(img, color, alpha):
    img *= 1 - alpha[..., None]
    img += np.asarray(color, dtype=np.float32) * alpha[..., None]


class KnobArt:
    """Fotogrammi di una manopola stile DJM (antialias in numpy), generati al bisogno e riusati."""
    STEPS = 61                   # posizioni dell'indicatore (4,5° l'una)

    def __init__(self, master, px):
        self.master, self.n = master, px
        self.frames = {}
        yy, xx = np.mgrid[0:px, 0:px].astype(np.float32) + 0.5
        self.dx, self.dy = xx - px / 2, yy - px / 2
        r = np.hypot(self.dx, self.dy)
        n, R, rc = px, px * 0.34, px * 0.265
        img = np.empty((px, px, 3), dtype=np.float32)
        img[:] = _rgb(C["panel"])
        for k in range(11):                                        # scala serigrafata
            a = math.radians(-135 + 27 * k)
            sx, sy = math.sin(a), -math.cos(a)
            d = _segment(self.dx, self.dy, sx * n * 0.415, sy * n * 0.415, sx * n * 0.47, sy * n * 0.47)
            _blend(img, _rgb(C["silk2"]), _cover(d - max(0.7, n * 0.012)))
        _blend(img, (0, 0, 0), 0.6 * np.clip((R + 2.5 - np.hypot(self.dx, self.dy - n * 0.03)) / 4, 0, 1))  # ombra
        top = np.clip(-self.dy / np.maximum(r, 1e-3), 0, 1)        # 1 in alto, 0 dai lati in giù
        _blend(img, _rgb("#0c0d0f"), _cover(r - R))                # ghiera
        _blend(img, _rgb("#4a4d54"), _cover(np.abs(r - R + 1.0) - 0.6) * top * 0.8)
        t = np.clip((self.dy + rc) / (2 * rc), 0, 1)[..., None]    # cappello con luce dall'alto
        cap = _rgb("#43464d") * (1 - t) + _rgb("#1b1d21") * t
        a = _cover(r - rc)[..., None]
        img = img * (1 - a) + cap * a
        _blend(img, _rgb("#08090a"), _cover(np.abs(r - rc) - 0.5) * 0.9)
        _blend(img, _rgb("#6b6f77"), _cover(np.abs(r - rc + 1.3) - 0.5) * top ** 2 * 0.6)
        self.base, self.R = img, R

    def frame(self, v):
        i = round(min(1.0, max(0.0, v)) * (self.STEPS - 1))
        if i not in self.frames:
            a = math.radians(-135 + 270 * i / (self.STEPS - 1))
            sx, sy = math.sin(a), -math.cos(a)
            d = _segment(self.dx, self.dy, sx * self.n * 0.05, sy * self.n * 0.05, sx * self.R * 0.93, sy * self.R * 0.93)
            img = self.base.copy()
            _blend(img, _rgb("#f2f3f5"), _cover(d - self.n * 0.022))
            self.frames[i] = _photo(self.master, img)
        return self.frames[i]


def app_icon(master, px=64):
    """Icona: manopola con anello del colore d'accento (calcolata, niente file)."""
    yy, xx = np.mgrid[0:px, 0:px].astype(np.float32) + 0.5
    dx, dy = xx - px / 2, yy - px / 2
    r, ang = np.hypot(dx, dy), np.degrees(np.arctan2(dx, -dy))
    img = np.empty((px, px, 3), dtype=np.float32)
    img[:] = _rgb(C["bg"])
    _blend(img, _rgb(C["accent"]), _cover(np.abs(r - px * 0.4) - px * 0.05) * (np.abs(ang) <= 135))
    _blend(img, _rgb("#2b2d33"), _cover(r - px * 0.3))
    _blend(img, _rgb("#f2f3f5"), _cover(_segment(dx, dy, 0, 0, px * 0.19, -px * 0.19) - px * 0.035))
    return _photo(master, img)


class Panel(tk.Canvas):
    """Canvas con coordinate "a 100%" (moltiplicate per la scala DPI) e poche primitive."""

    def __init__(self, root, scale, size=(W, H)):
        super().__init__(root, width=round(size[0] * scale), height=round(size[1] * scale), bg=C["bg"],
                         highlightthickness=0, bd=0)
        self.S = scale
        self.on_hint = lambda text: None
        self._wheel = {}
        self._group = None
        self.dropdown = None                                         # menu a tendina aperto (si chiude cliccando fuori)
        self.bind("<ButtonPress-1>", self._click_outside, add="+")
        root.bind("<MouseWheel>", lambda e: self._wheel_event(1 if e.delta > 0 else -1))    # Windows
        self.bind("<Button-4>", lambda e: self._wheel_event(1))                              # Linux
        self.bind("<Button-5>", lambda e: self._wheel_event(-1))

    @contextlib.contextmanager
    def group(self, tag):
        """Gli elementi creati qui dentro ricevono anche questo tag (per mostrarli/nasconderli insieme)."""
        old, self._group = self._group, tag
        try:
            yield
        finally:
            self._group = old

    def _tags(self, tags):
        return tuple(tags) + ((self._group,) if self._group else ())

    def p(self, *v):
        return [round(a * self.S) for a in v]

    def rect(self, x0, y0, x1, y1, fill="", outline="", tags=()):
        return self.create_rectangle(*self.p(x0, y0, x1, y1), fill=fill, outline=outline,
                                     width=max(1, round(self.S)) if outline else 0, tags=self._tags(tags))

    def line(self, x0, y0, x1, y1, fill, tags=()):
        return self.create_line(*self.p(x0, y0, x1, y1), fill=fill, width=max(1, round(self.S)), tags=self._tags(tags))

    def text(self, x, y, s, font, fill, anchor="w", tags=()):
        return self.create_text(*self.p(x, y), text=s, font=font, fill=fill, anchor=anchor, tags=self._tags(tags))

    def image(self, x, y, img, tags=()):
        return self.create_image(*self.p(x, y), image=img, tags=self._tags(tags))

    def clickable(self, tag, on_click, hint="", cursor="hand2"):
        self.tag_bind(tag, "<Button-1>", lambda e: on_click())
        self.hover(tag, hint, cursor)

    def hover(self, tag, hint, cursor="hand2"):
        """Cursore e suggerimento nella barra di stato (hint: testo o funzione che lo restituisce)."""
        self.tag_bind(tag, "<Enter>", lambda e: (self.config(cursor=cursor), self.on_hint(hint() if callable(hint) else hint)))
        self.tag_bind(tag, "<Leave>", lambda e: (self.config(cursor=""), self.on_hint("")))

    def _click_outside(self, e):
        dd = self.dropdown
        if dd is not None and not set(self.gettags("current")) & {dd.tag, dd.list_tag}:
            dd.close()

    def on_wheel(self, tag, fn):
        """Rotella del mouse sugli elementi con quel tag: fn(+1 | -1).  (Il Canvas non la lega ai singoli elementi.)"""
        self._wheel[tag] = fn

    def _wheel_event(self, sign):
        for tag in self.gettags("current"):
            if tag in self._wheel:
                self._wheel[tag](sign)
                return


# Tag unici per gli elementi del Canvas: id(self) no, perché un tasto non conservato viene liberato e il successivo
# può riusarne l'indirizzo (stesso tag: il clic su uno farebbe partire il comando dell'altro).
_TAG_IDS = itertools.count(1)


class LitButton:
    """Tasto gommato con LED, come i tasti FX dei DJM: acceso = selezionato.  led: "top" o "left" (tasti bassi)."""

    def __init__(self, cv, x, y, w, h, label, font, on_click, hint="", tags=(), led="top"):
        self.cv, self.lit = cv, None
        tag = f"b{next(_TAG_IDS)}"
        t = (tag,) + tuple(tags)
        self.body = cv.rect(x, y, x + w, y + h, fill=C["btn"], outline=C["btn_edge"], tags=t)
        if led == "left":
            self.led = cv.rect(x + 6, y + 6, x + 9, y + h - 6, fill=C["off"], tags=t)
            self.label = cv.text(x + w / 2 + 4, y + h / 2 + 1, label, font, C["btn_txt"], anchor="center", tags=t)
        else:
            self.led = cv.rect(x + 10, y + 5, x + w - 10, y + 8, fill=C["off"], tags=t)
            self.label = cv.text(x + w / 2, y + h / 2 + 2, label, font, C["btn_txt"], anchor="center", tags=t)
        cv.clickable(tag, on_click, hint)
        self.set(False)

    def set(self, lit):
        if lit == self.lit:
            return
        self.lit = lit
        self.cv.itemconfig(self.body, fill=C["btn_lit"] if lit else C["btn"],
                           outline=C["accent_edge"] if lit else C["btn_edge"])
        self.cv.itemconfig(self.led, fill=C["accent"] if lit else C["off"])
        self.cv.itemconfig(self.label, fill=C["txt"] if lit else C["btn_txt"])


class Dropdown:
    """Menu a tendina disegnato sul Canvas, nello stile del pannello: mostra la scelta, al clic apre l'elenco.
    options: [(valore, etichetta, suggerimento)]."""

    def __init__(self, cv, x, y, w, h, options, get, put, font, hint=""):
        self.cv, self.options, self.get, self.put, self.font = cv, options, get, put, font
        self.x, self.y, self.w, self.h = x, y, w, h
        n = next(_TAG_IDS)
        self.tag, self.list_tag = f"dd{n}", f"dd{n}l"
        self.value = None
        cv.rect(x, y, x + w, y + h, fill=C["btn"], outline=C["btn_edge"], tags=(self.tag,))
        cv.rect(x + 6, y + 6, x + 9, y + h - 6, fill=C["accent"], tags=(self.tag,))
        self.label = cv.text(x + 16, y + h / 2 + 1, "", font, C["txt"], tags=(self.tag,))
        cv.text(x + w - 9, y + h / 2 + 1, "▾", font, C["accent"], anchor="e", tags=(self.tag,))
        cv.clickable(self.tag, self.toggle, hint)

    def show(self, value):
        if value != self.value:
            self.value = value
            self.cv.itemconfig(self.label, text=next(label for v, label, _ in self.options if v == value))

    def toggle(self):
        if self.cv.dropdown is self:
            self.close()
            return
        if self.cv.dropdown is not None:
            self.cv.dropdown.close()
        cv, y, h = self.cv, self.y + self.h + 2, self.h + 6
        for v, label, tip in self.options:
            t = f"{self.list_tag}{v}"
            sel = v == self.get()
            cv.rect(self.x, y, self.x + self.w, y + h, fill=C["btn_lit"] if sel else C["btn"],
                    outline=C["accent_edge"] if sel else C["btn_edge"], tags=(self.list_tag, t))
            cv.text(self.x + 16, y + h / 2 + 1, label, self.font, C["txt"] if sel else C["btn_txt"],
                    tags=(self.list_tag, t))
            cv.clickable(t, lambda v=v: (self.put(v), self.close()), tip)
            y += h
        cv.tag_raise(self.list_tag)
        cv.dropdown = self

    def close(self):
        self.cv.delete(self.list_tag)
        self.cv.config(cursor="")
        self.cv.on_hint("")
        self.cv.dropdown = None


class Knob:
    """Manopola: trascina in verticale o usa la rotella del mouse.  get/put lavorano in 0..1."""

    def __init__(self, cv, art, cx, cy, label, font, get, put, step, hint):
        self.cv, self.art, self.get, self.put, self.step = cv, art, get, put, step
        self.i = None
        tag = f"k{next(_TAG_IDS)}"
        self.item = cv.image(cx, cy, art.frame(0), tags=(tag,))
        self.label = cv.text(cx, cy + art.n / cv.S / 2 + 6, label, font, C["silk"], anchor="center")
        cv.tag_bind(tag, "<ButtonPress-1>", self._press)
        cv.tag_bind(tag, "<B1-Motion>", self._drag)
        cv.on_wheel(tag, lambda sign: self.put(self.get() + self.step * sign))
        cv.hover(tag, hint, "sb_v_double_arrow")

    def _press(self, e):
        self._y, self._v = e.y, self.get()

    def _drag(self, e):
        self.put(self._v + (self._y - e.y) / (200 * self.cv.S))     # 200 px = tutta la corsa

    def show(self, v):
        i = round(min(1.0, max(0.0, v)) * (KnobArt.STEPS - 1))
        if i != self.i:
            self.i = i
            self.cv.itemconfig(self.item, image=self.art.frame(v))


class Meter:
    """Meter a segmenti (come quelli dei DJM): dBFS da -30 a 0, caduta morbida."""

    def __init__(self, cv, x, y, w, h, n=30):
        self.cv, self.n, self.lit, self.v = cv, n, 0, 0.0
        step = w / n
        self.colors, self.items = [], []
        for k in range(n):
            db = -30 + 30 * (k + 1) / n
            self.colors.append(C["m_hi"] if db > -3 else C["m_mid"] if db > -9 else C["m_lo"])
            self.items.append(cv.rect(x + k * step, y, x + (k + 1) * step - 2, y + h, fill=C["off"]))

    def push(self, peak):
        self.v = max(peak, self.v * 0.92)
        k = max(0, min(self.n, round((20 * math.log10(max(self.v, 1e-6)) + 30) / 30 * self.n)))
        if k != self.lit:
            for j in range(min(k, self.lit), max(k, self.lit)):
                self.cv.itemconfig(self.items[j], fill=self.colors[j] if j < k else C["off"])
            self.lit = k


class Bar:
    """Barra a segmenti sullo schermo (LEVEL/DEPTH, volume X-PAD)."""

    def __init__(self, cv, x0, x1, y, h, n, color, tags=()):
        self.cv, self.n, self.color, self.k = cv, n, color, 0
        step = (x1 - x0 + 2) / n
        self.items = [cv.rect(x0 + j * step, y, x0 + (j + 1) * step - 2, y + h, fill=C["off"], tags=tags)
                      for j in range(n)]

    def show(self, v):
        k = round(min(1.0, max(0.0, v)) * self.n)
        if k != self.k:
            changed = range(self.n) if not isinstance(self.k, int) else range(min(k, self.k), max(k, self.k))
            for j in changed:
                self.cv.itemconfig(self.items[j], fill=self.color if j < k else C["off"])
            self.k = k

    def show_bipolar(self, v):
        """-1..1 dal centro: a destra (positivo) o a sinistra (negativo); il segmento centrale segna lo zero."""
        half = self.n // 2
        k = round(min(1.0, max(-1.0, v)) * half)
        span = (half, half + k) if k >= 0 else (half + k, half)
        if span != self.k:
            for j, item in enumerate(self.items):
                fill = self.color if span[0] <= j < span[1] else C["dim"] if j == half else C["off"]
                self.cv.itemconfig(item, fill=fill)
            self.k = span                                            # show() poi ridisegna tutto


class UnitView:
    """Sezione FX (una rotella Merge FX) con due facce: TIME FX (effetto audio stile DJM) e X-PAD (roll e batteria
    a tempo), scelte col menu a tendina. In comune: pannello, schermo e tasto ON/OFF."""
    UW, UH = 432, 472
    SEGS = 40                    # segmenti delle barre grandi
    SLOTS = 4                    # tasti per fila (gli slot liberi restano vuoti, pronti per altri effetti)

    def __init__(self, app, unit, index, x, y):
        self.app, self.cv, self.unit, self.index = app, app.cv, unit, index
        self.x, self.y = x, y
        cv, F, UW = self.cv, app.fonts, self.UW
        self._mode = self._state = None
        self._effect = self._lv = self._tm = self._rel = None             # faccia TIME FX
        self._xp = None                                                   # faccia X-PAD
        self._beat_shown = None                                           # beat delle spie (non torna indietro)

        cv.rect(x, y, x + UW, y + self.UH, fill=C["panel"], outline=C["edge"])
        cv.line(x + 1, y + 1, x + UW - 1, y + 1, C["hi"])
        cv.text(x + 16, y + 20, unit.title, F["unit"], C["silk"])
        cv.text(x + 72, y + 21, "MERGE FX " + ("LEFT" if unit.side == "L" else "RIGHT"), F["silk"], C["silk2"])
        cv.text(x + UW - 146, y + 20, "MODE", F["tag"], C["silk2"], anchor="e")
        self.mode_dd = Dropdown(cv, x + UW - 136, y + 8, 120, 24, MODE_CHOICES, lambda: unit.mode, unit.set_mode,
                                F["btn"], "Mode of this knob: TIME FX or X-PAD")

        # ---- schermo, file di tasti e ON/OFF (comuni) ----
        sx, sy, sw, sh = x + 12, y + 36, UW - 24, 206
        self.sx, self.sy, self.sw = sx, sy, sw
        cv.rect(sx - 3, sy - 3, sx + sw + 3, sy + sh + 3, fill=C["bezel"])
        cv.rect(sx, sy, sx + sw, sy + sh, fill=C["screen"], outline=C["screen_edge"])
        self.badge = cv.rect(0, 0, 0, 0, outline=C["dim"])
        self.badge_txt = cv.text(0, 0, "", F["tag"], C["dim"], anchor="center")
        cv.line(sx + 1, sy + 42, sx + sw - 1, sy + 42, C["grid"])
        self.yb, self.yr = sy + sh + 20, sy + sh + 82                # file di tasti
        self.ky = self.yr + 92                                       # manopole
        ox0, ox1, oy0, oy1 = x + UW - 156, x + UW - 18, self.ky - 28, self.ky + 24
        self.glow = [cv.rect(ox0 - g, oy0 - g, ox1 + g, oy1 + g, outline=C["panel"]) for g in (6, 3)]
        self.on_btn = cv.rect(ox0, oy0, ox1, oy1, fill=C["btn"], outline=C["btn_edge"], tags=(f"on{index}",))
        self.on_txt = cv.text((ox0 + ox1) / 2, (oy0 + oy1) / 2 + 1, "ON/OFF", F["btn"], C["btn_txt"],
                              anchor="center", tags=(f"on{index}",))
        cv.tag_bind(f"on{index}", "<ButtonPress-1>", lambda e: self._on_press())
        cv.tag_bind(f"on{index}", "<ButtonRelease-1>", lambda e: self._on_release())
        cv.hover(f"on{index}", lambda: "ON/OFF: hold to play, like touching the pad" if unit.mode == "xpad"
                 else "ON/OFF: tap = send open/closed, hold = send while pressed" if unit.effect.on_mode == "send"
                 else "ON/OFF: switches the effect on and off (switching off: the chosen RELEASE FX)")

        with cv.group(f"T{index}"):
            self._build_time()
        with cv.group(f"X{index}"):
            self._build_xpad()

    # ---- parti comuni ----
    def _slot_x(self, i, step=92):
        return self.x + 16 + i * step

    def _slots(self, y, n=SLOTS, w=84, step=92):
        """Alloggiamenti incassati di una fila di tasti: i tasti ci vanno sopra, quelli liberi restano vuoti."""
        for i in range(n):
            x = self._slot_x(i, step)
            self.cv.rect(x, y, x + w, y + 30, fill=C["slot"], outline=C["slot_edge"])
            self.cv.line(x + 1, y + 1, x + w - 1, y + 1, C["bezel"])

    def _section(self, y, label, note=""):
        """Titolo serigrafato di una fila di tasti, con la riga che arriva al bordo come sui DJM."""
        cv, F = self.cv, self.app.fonts
        x = self.x + 16 + F["silk"].measure(label) / cv.S + 8
        cv.text(self.x + 16, y, label, F["silk"], C["silk"])
        if note:
            cv.text(x, y + 1, note, F["silk"], C["silk2"])
            x += F["silk"].measure(note) / cv.S + 8
        cv.line(x, y + 1, self._slot_x(self.SLOTS) - 8, y + 1, C["edge"])

    def _screen_tag(self, label, w):
        """Riquadro fisso in alto a destra sullo schermo (MASTER / REKORDBOX); lo stato va alla sua sinistra."""
        cv, F, sx, sy, sw = self.cv, self.app.fonts, self.sx, self.sy, self.sw
        cv.rect(sx + sw - 12 - w, sy + 11, sx + sw - 12, sy + 31, outline=C["dim"])
        cv.text(sx + sw - 12 - w / 2, sy + 22, label, F["tag"], C["dim"], anchor="center")
        return sx + sw - 20 - w                                      # bordo destro del riquadro di stato

    def _apply_mode(self):
        mode = self.unit.mode
        for m, g in (("time", "T"), ("xpad", "X")):
            self.cv.itemconfig(f"{g}{self.index}", state="normal" if mode == m else "hidden")
        right = self._badge_right[mode]
        self.cv.coords(self.badge, *self.cv.p(right - 72, self.sy + 11, right, self.sy + 31))
        self.cv.coords(self.badge_txt, *self.cv.p(right - 36, self.sy + 22))
        self.mode_dd.show(mode)
        self._state = None

    def _on_press(self):
        self.unit.on_button(True)

    def _on_release(self):
        self.unit.on_button(False)

    # ---- faccia TIME FX ----
    def _build_time(self):
        cv, F, unit, i = self.cv, self.app.fonts, self.unit, self.index
        sx, sy, sw = self.sx, self.sy, self.sw
        self.fx_name = cv.text(sx + 14, sy + 21, "", F["fx"], C["txt"])
        self.fx_cat = cv.text(sx + 14, sy + 24, "", F["tag"], C["dim"])       # BEAT FX / SEND FX / COLOR FX
        self._badge_right = {"time": self._screen_tag("MASTER", 70)}
        self._slots(self.yb + 10)
        self._slots(self.yr + 10)
        cv.line(sx + sw / 2, sy + 52, sx + sw / 2, sy + 116, C["grid"])
        base = sy + 104                                              # linea di base dei numeri grandi
        self.tm_label, self.tm_txt, self.tm_unit = self._number(sx + 14, base)
        self.lv_label, self.lv_txt, self.lv_unit = self._number(sx + sw / 2 + 14, base)
        bx0, bx1, by = sx + 14, sx + sw - 14, sy + 126
        cv.rect(bx0 - 4, by - 4, bx1 + 4, by + 18, fill=C["screen"], tags=(f"lv{i}",))      # area cliccabile
        self.lv_bar = Bar(cv, bx0, bx1, by, 14, self.SEGS, C["accent"], tags=(f"lv{i}",))
        self.lv_span = (bx0, bx1)
        cv.tag_bind(f"lv{i}", "<ButtonPress-1>", self._level_click)
        cv.tag_bind(f"lv{i}", "<B1-Motion>", self._level_click)
        cv.on_wheel(f"lv{i}", lambda sign: unit.set_level(unit.level + 0.02 * sign))
        cv.hover(f"lv{i}", lambda: f"{unit.effect.level_label.split()[0]}: click, drag or mouse wheel on the bar")
        self.preset_label = cv.text(sx + 14, sy + 160, "", F["label"], C["dim"], tags=(f"bpm{i}",))
        cv.clickable(f"bpm{i}", self._tap, lambda: BPM_HINT if unit.effect.beats else "")
        cv.on_wheel(f"bpm{i}", lambda sign: unit.effect.beats and self.app.engine.tracker.nudge(0.1 * sign))
        cv.tag_bind(f"bpm{i}", "<Button-3>", lambda e: unit.effect.beats and self.app.ask_bpm())
        self.chips = []
        self._section(self.yb, "EFFECT")
        self.fx_buttons = {name: LitButton(cv, self._slot_x(k), self.yb + 10, 84, 30, name, F["btn"],
                                           lambda n=name: self._pick_effect(n), cls.hint or f"Effect {name}")
                           for k, (name, cls) in enumerate(EFFECTS.items())}
        self._section(self.yr, "RELEASE FX", "(ON BUTTON)")
        self.rel_buttons = {}
        self.knob_time = Knob(cv, self.app.knob_art, self.x + 62, self.ky, "", F["silk"], self._time_norm,
                              self._put_time, 0.02, lambda: f"{unit.effect.time_knob}: drag or use the mouse wheel")
        self.knob_level = Knob(cv, self.app.knob_art, self.x + 168, self.ky, "", F["silk"], self._level_norm,
                               self._put_level, 0.01,
                               lambda: f"{unit.effect.level_knob}: drag or use the mouse wheel")

    def _number(self, x, base):
        """Etichetta + numero grande allineato a destra + unità, sulla stessa linea di base (testi impostati dopo)."""
        cv, F = self.cv, self.app.fonts
        label = cv.text(x, base - 46, "", F["label"], C["dim"])
        unit = cv.text(x + 142, base + F["unit_px"].metrics("descent") / cv.S, "", F["unit_px"], C["dim"], anchor="sw")
        return label, cv.text(x + 136, base + F["num"].metrics("descent") / cv.S, "", F["num"], C["txt"], anchor="se"), unit

    def _build_effect(self):
        """Parti che dipendono dall'effetto: BEAT o preset, FX FREQUENCY o TONE, modi del tasto ON, etichette."""
        cv, F, eff, tag, i = self.cv, self.app.fonts, self.unit.effect, f"dT{self.index}", self.index
        cv.delete(tag)
        sx, sy, sw = self.sx, self.sy, self.sw
        values = eff.beats or eff.time_presets
        first = 1 if eff.beats and eff.min_time_step else 0          # ECHO/DELAY: tasto "1 ms" prima dei BEAT
        n = len(values) + first
        gap = 4 if n > 6 else 6
        w = (sw - 28 - gap * (n - 1)) / n
        self.chips, self.band_boxes, self.tone_bar = [], [], None
        with cv.group(f"T{self.index}"):
            if first:
                lo = eff.time_range[0]
                x0, y0, ctag = sx + 14, sy + 172, f"chip{self.index}_min"
                label = f"{lo:g}ms"
                box = cv.rect(x0, y0, x0 + w, y0 + 24, outline=C["off"], tags=(tag, ctag))
                txt = cv.text(x0 + w / 2, y0 + 13, label, F["chip"], C["dim"], anchor="center", tags=(tag, ctag))
                cv.clickable(ctag, lambda lo=lo: self.unit.set_time(lo),
                             f"TIME {lo:g} ms (TIME knob fully left): from the FLX6, SHIFT + SELECT from 1/16")
                self.chips.append((box, txt, "min"))
            for k, v in enumerate(values):
                x0, y0 = sx + 14 + (k + first) * (w + gap), sy + 172
                ctag = f"chip{self.index}_{k}"
                label = eff.fmt_preset(v)
                box = cv.rect(x0, y0, x0 + w, y0 + 24, outline=C["off"], tags=(tag, ctag))
                txt = cv.text(x0 + w / 2, y0 + 13, label, F["chip"], C["dim"], anchor="center", tags=(tag, ctag))
                if eff.beats:
                    cv.clickable(ctag, lambda k=k: self.unit.set_beat(k), f"BEAT {label}: TIME = {label} beat (from the BPM)")
                    self.chips.append((box, txt, k))
                else:
                    cv.clickable(ctag, lambda k=k: self.unit.set_preset(k), f"{eff.time_label} {label} {eff.time_unit}")
                    self.chips.append((box, txt, float(v)))
            if eff.bands:                                            # FX FREQUENCY, come i tasti del DJM-A9
                for k, name in enumerate(("LOW", "MID", "HI")):
                    x1 = sx + sw - 14 - (2 - k) * 38
                    btag = f"band{i}_{k}"
                    box = cv.rect(x1 - 34, sy + 152, x1, sy + 168, outline=C["off"], tags=(tag, btag))
                    txt = cv.text(x1 - 17, sy + 160, name, F["tag"], C["dim"], anchor="center", tags=(tag, btag))
                    cv.clickable(btag, lambda k=k: self._toggle_band(k),
                                 f"FX FREQUENCY {name}: the effect works on this band (off = it passes clean)")
                    self.band_boxes.append((box, txt))
                cv.text(sx + sw - 14 - 3 * 38, sy + 160, "FX FREQ", F["tag"], C["dim"], anchor="e", tags=(tag,))
            if eff.tone:                                             # TONE, come le Send FX del DJM-V10
                bx0, bx1 = sx + sw - 14 - 150, sx + sw - 14
                ttag = f"tone{i}"
                cv.text(bx0 - 8, sy + 160, "TONE", F["tag"], C["dim"], anchor="e", tags=(tag,))
                cv.rect(bx0 - 3, sy + 152, bx1 + 3, sy + 168, fill=C["screen"], tags=(tag, ttag))
                self.tone_bar = Bar(cv, bx0, bx1, sy + 155, 10, 21, C["accent"], tags=(tag, ttag))
                self.tone_span = (bx0, bx1)
                cv.tag_bind(ttag, "<ButtonPress-1>", self._tone_click)
                cv.tag_bind(ttag, "<B1-Motion>", self._tone_click)
                cv.on_wheel(ttag, lambda sign: self._put_tone(self.unit.tone + 0.05 * sign))
                cv.hover(ttag, "TONE: left = full, dark repeats, right = bright, thin repeats (click, drag, wheel)")
            self.rel_buttons = {m: LitButton(cv, self._slot_x(k), self.yr + 10, 84, 30, RELEASE_LABELS.get(m, m.upper()),
                                             F["btn"], lambda m=m: self._pick_release(m), self._release_hint(m),
                                             tags=(tag,))
                                for k, m in enumerate(eff.releases)}
        cv.itemconfig(self.fx_name, text=eff.name)
        cv.coords(self.fx_cat, *cv.p(sx + 14 + F["fx"].measure(eff.name) / cv.S + 10, sy + 24))
        cv.itemconfig(self.fx_cat, text=eff.category)
        cv.itemconfig(self.tm_label, text=eff.time_label)
        cv.itemconfig(self.lv_label, text=eff.level_label)
        if not eff.beats:
            cv.itemconfig(self.preset_label, text=f"PRESET {eff.time_label} ({eff.time_unit})")
        cv.itemconfig(self.knob_time.label, text=eff.time_knob)
        cv.itemconfig(self.knob_level.label, text=eff.level_knob)
        self._effect = eff
        self._tm = self._lv = self._rel = self._bpm = self._bands = self._tone = None
        self._apply_mode()

    @staticmethod
    def _release_hint(mode):
        return {"reverb": "RELEASE REVERB: switching off, the original comes back full and the echo fades into a reverb (~2 s)",
                "cut": "RELEASE CUT: switching off, the effect stops at once",
                "tail": "RELEASE TAIL: switching off, the original comes back full, the repeats run out by themselves",
                "send": "SEND: tap ON = send open/closed, hold it = send while pressed; the repeats keep going",
                }.get(mode, mode)

    def _pick_effect(self, name):
        if name != self.unit.effect.name:
            self.unit.select(name)
            self.app.save_unit(self.index)

    def _pick_release(self, mode):
        self.unit.set_release_mode(mode)
        self.app.save_unit(self.index)

    def _toggle_band(self, k):
        self.unit.set_band(k, not self.unit.bands[k])
        self.app.save_unit(self.index)

    def _put_tone(self, v):
        self.unit.set_tone(0.0 if abs(v) < 0.03 else v)              # scatta al centro
        self.app.save_unit(self.index)

    def _tone_click(self, e):
        x0, x1 = self.tone_span
        self._put_tone(2 * (e.x / self.cv.S - x0) / (x1 - x0) - 1)

    def _tap(self):
        if self.unit.effect.beats:
            self.app.engine.tap()

    def _level_norm(self):
        lo, hi = self.unit.effect.level_range
        return (self.unit.level - lo) / (hi - lo)

    def _put_level(self, p):
        lo, hi = self.unit.effect.level_range
        p = min(1.0, max(0.0, p))
        self.unit.set_level(0.0 if lo < 0 and abs(p - 0.5) < 0.01 else lo + (hi - lo) * p)   # bipolare: scatta al centro

    def _level_click(self, e):
        x0, x1 = self.lv_span
        self._put_level((e.x / self.cv.S - x0) / (x1 - x0))

    def _time_norm(self):
        """Manopola TIME (ms in scala logaritmica: più corsa ai valori corti)."""
        return self.unit.effect.time_norm(self.unit.effective_time())

    def _put_time(self, v):
        self.unit.set_time(self.unit.effect.time_from_norm(v))

    def _refresh_time(self):
        u, cv = self.unit, self.cv
        if u.effect is not self._effect:
            self._build_effect()
        lv, rel, eff = u.level, u.release_mode, u.effect
        tm = (u.effective_time(), u.beat)
        if lv != self._lv:
            self._lv = lv
            num, unit = eff.fmt_level(lv)
            cv.itemconfig(self.lv_txt, text=num)
            cv.itemconfig(self.lv_unit, text=unit)
            self.lv_bar.show_bipolar(lv) if eff.level_range[0] < 0 else self.lv_bar.show(lv)
            self.knob_level.show(self._level_norm())
        if tm != self._tm:
            self._tm = tm
            num, unit = eff.fmt_time(tm[0])
            cv.itemconfig(self.tm_txt, text=num)
            cv.itemconfig(self.tm_unit, text=unit)
            self.knob_time.show(eff.time_norm(tm[0]))
            for box, txt, key in self.chips:
                if key == "min":                                     # tasto "1 ms": TIME libero al minimo
                    sel = tm[1] is None and tm[0] <= eff.time_range[0] * 1.001
                else:
                    sel = key == tm[1] if eff.beats else abs(tm[0] - key) < 1e-6
                cv.itemconfig(box, fill=C["txt"] if sel else "", outline=C["txt"] if sel else C["off"])
                cv.itemconfig(txt, fill=C["screen"] if sel else C["dim"])
        if eff.beats:
            bpm = (self.app.shown_bpm(), self.app.engine.tracker.status == "man")
            if bpm != self._bpm:
                self._bpm = bpm
                cv.itemconfig(self.preset_label, text=f"BEAT   ·   {bpm[0]:.1f} BPM" + ("   ·   MAN" if bpm[1] else ""))
        if self.band_boxes and u.bands != self._bands:
            self._bands = list(u.bands)
            for (box, txt), on in zip(self.band_boxes, u.bands):
                cv.itemconfig(box, fill=C["accent"] if on else "", outline=C["accent"] if on else C["off"])
                cv.itemconfig(txt, fill=C["txt"] if on else C["dim"])
        if self.tone_bar is not None and u.tone != self._tone:
            self._tone = u.tone
            self.tone_bar.show_bipolar(u.tone)
        if rel != self._rel:
            self._rel = rel
            for m, b in self.rel_buttons.items():
                b.set(m == rel)
        for name, b in self.fx_buttons.items():
            b.set(name == u.effect.name)
        return "ON" if u.active else "RELEASE" if u.releasing else "OFF"

    # ---- faccia X-PAD ----
    def _build_xpad(self):
        cv, F, unit, i = self.cv, self.app.fonts, self.unit, self.index
        sx, sy, sw = self.sx, self.sy, self.sw
        eng = self.app.engine
        cv.text(sx + 14, sy + 21, "X-PAD", F["fx"], C["txt"])
        self._badge_right["xpad"] = self._screen_tag("MASTER", 70)
        cx = sx + sw / 2 + 14
        cv.line(sx + sw / 2, sy + 52, sx + sw / 2, sy + 96, C["grid"])
        cv.text(sx + 14, sy + 58, "SOUND", F["label"], C["dim"])
        self.x_sound = cv.text(sx + 14, sy + 82, "", F["fx"], C["txt"])
        cv.text(cx, sy + 58, "TEMPO", F["label"], C["dim"])
        self.x_status = cv.text(sx + sw - 14, sy + 58, "", F["label"], C["dim"], anchor="e")
        self.x_bpm = cv.text(cx + 84, sy + 82, "", F["fx"], C["txt"], anchor="e", tags=(f"xbpm{i}",))
        cv.text(cx + 90, sy + 86, "BPM", F["label"], C["dim"], tags=(f"xbpm{i}",))
        cv.clickable(f"xbpm{i}", eng.tap, BPM_HINT)
        cv.on_wheel(f"xbpm{i}", lambda sign: eng.tracker.nudge(0.1 * sign))
        cv.tag_bind(f"xbpm{i}", "<Button-3>", lambda e: self.app.ask_bpm())
        self.x_leds = [cv.rect(sx + sw - 68 + k * 14, sy + 77, sx + sw - 58 + k * 14, sy + 87, fill=C["off"])
                       for k in range(4)]                            # spie del beat (si accendono a tempo)
        self.x_vol_label = cv.text(sx + 14, sy + 108, "VOLUME", F["label"], C["dim"])
        self.x_vol_txt = cv.text(sx + sw - 14, sy + 108, "", F["label"], C["txt"], anchor="e")
        bx0, bx1, by = sx + 14, sx + sw - 14, sy + 116
        cv.rect(bx0 - 4, by - 4, bx1 + 4, by + 14, fill=C["screen"], tags=(f"xv{i}",))      # area cliccabile
        self.x_vol = Bar(cv, bx0, bx1, by, 10, self.SEGS, C["accent"], tags=(f"xv{i}",))
        self.x_vspan = (bx0, bx1)
        cv.tag_bind(f"xv{i}", "<ButtonPress-1>", self._vol_click)
        cv.tag_bind(f"xv{i}", "<B1-Motion>", self._vol_click)
        cv.on_wheel(f"xv{i}", lambda sign: self._put_vol(unit.xp_vol + 0.02 * sign))
        cv.hover(f"xv{i}", lambda: ("ROLL LEVEL/DEPTH (original ↔ repeat)" if unit.xp_sound == "roll"
                                    else "Drum VOLUME") + ": click, drag or mouse wheel (SHIFT + knob)")
        cv.text(sx + 14, sy + 142, "PAD  (hold to play, drag to change beat)", F["label"], C["dim"])
        n, gap = len(DIVS), 4
        w = (sw - 28 - gap * (n - 1)) / n
        self.x_pad, self.x_pad_geo = [], (sx + 14, w, gap)
        for k, label in enumerate(DIV_LABELS):
            x0 = sx + 14 + k * (w + gap)
            box = cv.rect(x0, sy + 152, x0 + w, sy + 192, fill=C["screen"], outline=C["off"], tags=(f"xp{i}",))
            txt = cv.text(x0 + w / 2, sy + 173, label, F["chip"], C["dim"], anchor="center", tags=(f"xp{i}",))
            self.x_pad.append((box, txt))
        cv.tag_bind(f"xp{i}", "<ButtonPress-1>", lambda e: self._pad(e, True))
        cv.tag_bind(f"xp{i}", "<B1-Motion>", lambda e: self._pad(e, True))
        cv.tag_bind(f"xp{i}", "<ButtonRelease-1>", lambda e: self._pad(e, False))
        cv.hover(f"xp{i}", "PAD: hold to play (starts on the next division), drag to change beat")
        self._section(self.yb, "SOUND", "(SELECT BUTTON)")
        self._slots(self.yb + 10, n=len(SOUNDS), w=72, step=77)
        hint = f"Sounds: 909-style drums, or your own WAVs in {SAMPLES} (kick.wav, snare.wav, clap.wav, hihat.wav)"
        self.x_sound_buttons = {
            snd: LitButton(cv, self._slot_x(k, 77), self.yb + 10, 72, 30, SOUND_LABELS[snd], F["btn"],
                           lambda snd=snd: setattr(unit, "xp_sound", snd),
                           "ROLL: repeats a piece of the master, like the DJM ROLL" if snd == "roll" else hint)
            for k, snd in enumerate(SOUNDS)}
        self._section(self.yr, "TEMPO", "(FROM THE MASTER OR BY HAND)")
        self._slots(self.yr + 10, n=5, w=72, step=77)
        for k, (label, fn, tip) in enumerate((
                ("TAP", eng.tap, "TAP: tap in time at least 3 times (sets tempo and beat, then detection refines them)"),
                ("AUTO", lambda: eng.tracker.auto(), "AUTO: BPM from the master (lit). Off = MAN, BPM set by hand: "
                                                     "mouse wheel or right-click on the BPM"),
                ("× 2", lambda: eng.tracker.scale(2), "× 2: the tempo found is half the real one"),
                ("÷ 2", lambda: eng.tracker.scale(0.5), "÷ 2: the tempo found is double the real one"),
                ("½", lambda: eng.tracker.half(), "½: lights blinking on the offbeat? shifts the beat by half"))):
            b = LitButton(cv, self._slot_x(k, 77), self.yr + 10, 72, 30, label, F["btn"], lambda fn=fn: fn(), tip)
            if label == "AUTO":
                self.x_auto = b
        self.knob_div = Knob(cv, self.app.knob_art, self.x + 62, self.ky, "BEAT", F["silk"],
                             lambda: unit.xp_div / (len(DIVS) - 1),
                             lambda v: setattr(unit, "xp_div", round(min(1.0, max(0.0, v)) * (len(DIVS) - 1))),
                             1 / (len(DIVS) - 1), "BEAT: division (knob on the FLX6)")
        self.knob_vol = Knob(cv, self.app.knob_art, self.x + 168, self.ky, "VOLUME", F["silk"],
                             lambda: unit.xp_vol, self._put_vol, 0.02, "VOLUME: drag or use the mouse wheel")

    def _put_vol(self, v):
        self.unit.xp_vol = min(1.0, max(0.0, v))

    def _vol_click(self, e):
        x0, x1 = self.x_vspan
        self._put_vol((e.x / self.cv.S - x0) / (x1 - x0))

    def _pad(self, e, held):
        """Striscia PAD: la zona sotto il mouse è la suddivisione; tenere premuto = suonare."""
        x0, w, gap = self.x_pad_geo
        self.unit.xp_div = min(len(DIVS) - 1, max(0, int((e.x / self.cv.S - x0) // (w + gap))))
        self.unit.xp_held = held

    def _refresh_xpad(self):
        u, cv, tr = self.unit, self.cv, self.app.engine.tracker
        beat, last = self.app.engine.heard_beat(), self._beat_shown
        if beat is not None and last is not None and last - 0.5 < beat < last:
            beat = last                    # piccole correzioni all'indietro (fase, audio a raffiche): le spie aspettano
        self._beat_shown = beat
        led = -1 if beat is None or tr.status == "cerco" else int(math.floor(beat)) % 4
        flash = beat is not None and beat - math.floor(beat) < 0.2
        status, color = TEMPO_STATUS.get(tr.status, ("", "dim"))
        bpm = self.app.shown_bpm()
        now = (u.xp_sound, u.xp_div, u.xp_vol, u.xp_held, bpm, status, led, flash)
        if now != self._xp:
            old = self._xp or (None,) * len(now)
            self._xp = now
            if now[0] != old[0]:
                cv.itemconfig(self.x_sound, text=SOUND_LABELS[u.xp_sound])
                vol = "LEVEL/DEPTH" if u.xp_sound == "roll" else "VOLUME"     # ROLL: come sui DJM
                cv.itemconfig(self.x_vol_label, text=vol)
                cv.itemconfig(self.knob_vol.label, text=vol)
                for snd, b in self.x_sound_buttons.items():
                    b.set(snd == u.xp_sound)
                if old[0] is not None:
                    self.app.save_unit(self.index)
            if now[1] != old[1] or now[3] != old[3]:
                for k, (box, txt) in enumerate(self.x_pad):
                    sel, on = k == u.xp_div, k == u.xp_div and u.xp_held
                    fill = C["red"] if on else C["txt"] if sel else C["screen"]
                    cv.itemconfig(box, fill=fill, outline=fill if sel else C["off"])
                    cv.itemconfig(txt, fill=C["txt"] if on else C["screen"] if sel else C["dim"])
                self.knob_div.show(u.xp_div / (len(DIVS) - 1))
            if now[2] != old[2]:
                cv.itemconfig(self.x_vol_txt, text=f"{u.xp_vol * 100:.0f} %")
                self.x_vol.show(u.xp_vol)
                self.knob_vol.show(u.xp_vol)
            if now[4:6] != old[4:6]:
                cv.itemconfig(self.x_bpm, text=f"{bpm:.1f}", fill=C["dim"] if tr.status == "cerco" else C["txt"])
                cv.itemconfig(self.x_status, text=status, fill=C[color])
                self.x_auto.set(tr.status != "man")
            if now[6:] != old[6:]:
                for k, r in enumerate(self.x_leds):
                    cv.itemconfig(r, fill=(C["accent"] if flash else C["accent_edge"]) if k == led else C["off"])
        return "ON" if u.xp_held else "OFF"

    # ---- refresh ----
    def refresh(self, blink):
        cv, mode = self.cv, self.unit.mode
        if mode != self._mode:
            self._apply_mode()
            if self._mode is not None:
                self.app.save_unit(self.index)
            self._mode = mode
        state = self._refresh_xpad() if mode == "xpad" else self._refresh_time()
        send = self.unit.effect.on_mode == "send"
        key = (state, blink and state == "ON" and mode != "xpad" and not send,
               self.unit.effect)                                     # X-PAD e DUB ECHO: acceso fisso (mandata)
        if key != self._state:
            self._state = key
            color = {"ON": C["red"], "RELEASE": C["accent"], "OFF": ""}[state]
            cv.itemconfig(self.badge, fill=color, outline=color or C["dim"])
            text = self.unit.effect.tail_label if state == "RELEASE" and mode == "time" else state
            cv.itemconfig(self.badge_txt, text=text, fill=C["txt"] if color else C["dim"])
            bright = key[1] or mode == "xpad" or send                       # pad e mandata: rosso pieno
            fill = (C["red"] if bright else C["red_low"]) if state == "ON" else C["accent"] if state == "RELEASE" else C["btn"]
            cv.itemconfig(self.on_btn, fill=fill, outline=fill if state != "OFF" else C["btn_edge"])
            cv.itemconfig(self.on_txt, fill=C["txt"] if state != "OFF" else C["btn_txt"])
            for g, c in zip(self.glow, (C["glow2"], C["glow1"]) if state == "ON" else (C["panel"],) * 2):
                cv.itemconfig(g, outline=c)


def _user32():
    """user32 di Windows con i prototipi giusti (handle a 64 bit), preparato una volta sola."""
    if not hasattr(_user32, "dll"):
        import ctypes.wintypes as wt
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        u32.GetForegroundWindow.restype = wt.HWND
        u32.GetWindowThreadProcessId.argtypes = (wt.HWND, ctypes.POINTER(wt.DWORD))
        u32.GetClassNameW.argtypes = (wt.HWND, wt.LPWSTR, ctypes.c_int)
        u32.GetWindowRect.argtypes = (wt.HWND, ctypes.POINTER(wt.RECT))
        _user32.dll = u32
    return _user32.dll


class Overlay:
    """Finestrella sempre in primo piano quando MergeFX+ è ridotto a icona o coperto (es. da rekordbox a tutto schermo):
    FX 1 e FX 2 con effetto, TIME o BEAT, LEVEL e stato ON, più BPM e spie del beat. Non prende il focus (tastiera
    e mouse restano a rekordbox); si trascina dove vuoi (posizione ricordata); doppio clic = riapre MergeFX+;
    clic destro = la nasconde finché non torni su MergeFX+."""
    OW, OH = 400, 92                 # misure a 100% (scalano come il pannello)

    def __init__(self, app):
        self.app, root = app, app.root
        self.top = top = tk.Toplevel(root)
        top.withdraw()
        top.overrideredirect(True)                                   # niente bordi né barra del titolo
        top.attributes("-topmost", True)                             # sopra rekordbox
        top.attributes("-alpha", 0.94)
        self.cv = cv = Panel(top, app.cv.S, (self.OW, self.OH))
        cv.pack()
        cv.config(cursor="fleur")
        font = font_maker(root, app.cv.S)
        F, name_font = app.fonts, font(DISPLAY_FONTS, 15)
        cv.rect(0, 0, self.OW - 1, self.OH - 1, fill=C["screen"], outline=C["screen_edge"])
        cv.text(10, 12, "MergeFX+", F["tag"], C["silk2"])
        self.leds = [cv.rect(64 + k * 12, 8, 72 + k * 12, 16, fill=C["off"]) for k in range(4)]
        self.bpm = cv.text(self.OW - 58, 12, "", F["label"], C["txt"], anchor="e")
        self.status = cv.text(self.OW - 10, 12, "", F["tag"], C["dim"], anchor="e")
        cv.line(1, 23, self.OW - 2, 23, C["grid"])
        self.rows = []
        for i in range(len(app.units)):
            y = 27 + i * 31
            cv.text(10, y + 13, f"FX {i + 1}", F["tag"], C["silk2"])
            self.rows.append(dict(
                name=cv.text(42, y + 13, "", name_font, C["txt"]),
                detail=cv.text(138, y + 13, "", F["label"], C["silk"]),
                bar=Bar(cv, 226, 312, y + 9, 9, 12, C["accent"]),
                lv=cv.text(318, y + 13, "", F["label"], C["txt"]),
                badge=cv.rect(354, y + 4, 390, y + 22, outline=C["dim"]),
                badge_txt=cv.text(372, y + 14, "", F["tag"], C["dim"], anchor="center"),
                last=None))
        self.shown = self.dismissed = False
        self._head = self._led = self._beat = None
        self._grab, self._moved = (0, 0), None
        cv.bind("<ButtonPress-1>", self._press)
        cv.bind("<B1-Motion>", self._drag)
        cv.bind("<ButtonRelease-1>", lambda e: self._save_position())
        cv.bind("<Double-Button-1>", lambda e: app.restore())
        cv.bind("<Button-3>", lambda e: self._dismiss())

    def sync(self, wanted):
        """Ogni fotogramma: mostra/nasconde (wanted = MergeFX+ nascosto e overlay acceso) e aggiorna."""
        if not wanted:
            self.dismissed = False                                   # la prossima volta che MergeFX+ sparisce ricompare
        wanted = wanted and not self.dismissed
        if wanted != self.shown:
            self.shown = wanted
            if wanted:
                self.top.geometry("+%d+%d" % self._position())
                self.top.deiconify()
                self.top.update_idletasks()
                self._no_activate()
            else:
                self.top.withdraw()
        if wanted:
            self.refresh()

    def refresh(self):
        app, cv = self.app, self.cv
        tr = app.engine.tracker
        status, color = TEMPO_STATUS.get(tr.status, ("", "dim"))
        head = (app.shown_bpm(), status, color)
        if head != self._head:
            self._head = head
            cv.itemconfig(self.bpm, text=f"{head[0]:.1f} BPM", fill=C["dim"] if tr.status == "cerco" else C["txt"])
            cv.itemconfig(self.status, text=status, fill=C[color])
        beat, last = app.engine.heard_beat(), self._beat
        if beat is not None and last is not None and last - 0.5 < beat < last:
            beat = last                                              # come le spie del pannello: mai indietro
        self._beat = beat
        led = (-1 if beat is None or tr.status == "cerco" else int(math.floor(beat)) % 4,
               beat is not None and beat - math.floor(beat) < 0.2)
        if led != self._led:
            self._led = led
            for k, r in enumerate(self.leds):
                cv.itemconfig(r, fill=(C["accent"] if led[1] else C["accent_edge"]) if k == led[0] else C["off"])
        for u, row in zip(app.units, self.rows):
            st = self._unit_state(u)
            if st == row["last"]:
                continue
            row["last"] = st
            name, detail, level, lv_text, state = st
            cv.itemconfig(row["name"], text=name)
            cv.itemconfig(row["detail"], text=detail)
            row["bar"].show(level)
            cv.itemconfig(row["lv"], text=lv_text)
            fill = {"ON": C["red"], "OFF": ""}.get(state, C["accent"])  # acceso rosso, coda blu
            cv.itemconfig(row["badge"], fill=fill, outline=fill or C["dim"])
            cv.itemconfig(row["badge_txt"], text=state, fill=C["txt"] if fill else C["dim"])

    @staticmethod
    def _unit_state(u):
        """(nome, TIME/BEAT o suono, level 0..1, testo del level, ON/OFF/coda) di una sezione."""
        if u.mode == "xpad":
            return ("X-PAD", f"{SOUND_LABELS[u.xp_sound]}  {DIV_LABELS[u.xp_div]}", u.xp_vol,
                    f"{u.xp_vol * 100:.0f}%", "ON" if u.xp_held else "OFF")
        eff = u.effect
        if eff.beats and u.beat is not None:
            detail = eff.fmt_preset(eff.beats[u.beat])               # BEAT scelto (es. 1/16)
        else:
            num, unit = eff.fmt_time(u.effective_time())
            detail = f"{num} ms" if unit == "ms" else f"{eff.time_label[:3]} {num}{unit}"
        num, unit = eff.fmt_level(u.level)
        lv_text = f"{num}%" if unit == "%" else f"{unit} {num}".strip()
        tail = "REL" if eff.tail_label == "RELEASE" else eff.tail_label[:4]
        state = "ON" if u.active else tail if u.releasing else "OFF"
        return eff.name, detail, round(abs(u.level), 3), lv_text, state

    # ---- posizione e mouse ----
    def _position(self):
        """Dove l'hai lasciato (se è ancora su uno schermo), altrimenti in basso a destra sopra la barra di Windows."""
        top, S = self.top, self.app.cv.S
        w, h = round(self.OW * S), round(self.OH * S)
        vx, vy, vw, vh = 0, 0, top.winfo_screenwidth(), top.winfo_screenheight()
        if sys.platform == "win32":
            import ctypes
            m = ctypes.windll.user32.GetSystemMetrics
            vx, vy, vw, vh = m(76), m(77), m(78), m(79)                  # desktop virtuale (tutti i monitor)
        xy = self.app.settings.data.get("overlay_xy")
        if isinstance(xy, list) and len(xy) == 2 and vx <= xy[0] <= vx + vw - 60 and vy <= xy[1] <= vy + vh - 30:
            return tuple(xy)
        return top.winfo_screenwidth() - w - round(24 * S), top.winfo_screenheight() - h - round(72 * S)

    def _no_activate(self):
        """Windows: cliccando o trascinando l'overlay il focus resta a rekordbox; niente pulsante sulla barra."""
        if sys.platform != "win32":
            return
        import ctypes
        u32 = ctypes.windll.user32
        hwnd = int(self.top.wm_frame(), 16)
        ex = u32.GetWindowLongW(hwnd, -20)                               # GWL_EXSTYLE
        u32.SetWindowLongW(hwnd, -20, ex | 0x08000000 | 0x80)             # WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW

    def _press(self, e):
        self._grab, self._moved = (e.x_root - self.top.winfo_x(), e.y_root - self.top.winfo_y()), None

    def _drag(self, e):
        self._moved = [e.x_root - self._grab[0], e.y_root - self._grab[1]]
        self.top.geometry("+%d+%d" % tuple(self._moved))

    def _save_position(self):
        """Fine del trascinamento: si ricorda dove l'hai messo (quella calcolata: Windows può non averla ancora)."""
        if self._moved and self.app.settings.data.get("overlay_xy") != self._moved:
            self.app.settings.data["overlay_xy"] = self._moved
            self.app.settings.save()

    def _dismiss(self):
        self.dismissed = True


class App:
    """Finestra principale: intestazione (MIDI, audio, uscita), due sezioni FX, meter e barra di stato."""

    def __init__(self, root, units, engine, midi, settings):
        self.root, self.units, self.engine, self.midi, self.settings = root, units, engine, midi, settings
        S = window_scale(root)                                                       # zoom di Windows
        self.cv = cv = Panel(root, S)
        cv.pack()
        cv.on_hint = self._set_hint
        self._hint = ""
        self._bpm_shown = 0.0
        font = font_maker(root, S)
        self.fonts = F = dict(
            title=font(DISPLAY_FONTS, 22), unit=font(DISPLAY_FONTS, 17), fx=font(DISPLAY_FONTS, 26),
            num=font(DISPLAY_FONTS, 48), unit_px=font(DISPLAY_FONTS, 16), chip=font(DISPLAY_FONTS, 13),
            label=font(LABEL_FONTS, 11), silk=font(LABEL_FONTS, 11), tag=font(LABEL_FONTS, 10),
            btn=font(LABEL_FONTS, 12), status=font(DISPLAY_FONTS, 13), small=font(LABEL_FONTS, 11, bold=False),
        )
        self.knob_art = KnobArt(root, round(64 * S))

        # ---- intestazione ----
        cv.text(20, 25, "MergeFX+", F["title"], C["txt"])
        cv.text(20 + F["title"].measure("MergeFX+") / cv.S + 7, 29, f"v{VERSION}", F["tag"], C["silk2"])
        cv.text(21, 47, "DDJ-FLX6  ·  REKORDBOX", F["tag"], C["silk2"])
        rb = engine.rekordbox
        self.rb_led, self.rb_txt = self._status(190, "REKORDBOX", "rekordbox", rb.front if rb else lambda: None,
                                                "REKORDBOX: click to open it or bring it to the front")
        self.midi_led, self.midi_txt = self._status(350, "MIDI", "midi", self.midi.reconnect,
                                                    "MIDI: click to reconnect the FLX6")
        self.audio_led, self.audio_txt = self._status(510, "AUDIO", "audio", self.engine.restart, self._audio_hint)
        cv.text(742 - 10, 34, "OUTPUT", F["silk"], C["silk2"], anchor="e")
        self.out_buttons = {name: LitButton(cv, 742 + i * 82, 17, 76, 30, OUTPUTS[name][0], F["btn"],
                                            lambda n=name: self._pick_output(n), f"Audio output: {OUTPUTS[name][0]}")
                            for i, name in enumerate(OUTPUTS)}
        cv.line(0, 62, W, 62, C["edge"])

        # ---- sezioni FX ----
        self.views = [UnitView(self, u, i, 16 + i * (UnitView.UW + 24), 72) for i, u in enumerate(units)]

        # ---- meter e stato ----
        fy = 72 + UnitView.UH + 14
        cv.text(20, fy + 7, "IN", F["silk"], C["silk2"])
        self.meter_in = Meter(cv, 46, fy + 2, 190, 10)
        cv.text(256, fy + 7, "OUT", F["silk"], C["silk2"])
        self.meter_out = Meter(cv, 290, fy + 2, 190, 10)
        self.stats_txt = cv.text(W - 20, fy + 7, "", F["small"], C["silk2"], anchor="e")
        self.info_txt = cv.text(20, fy + 32, "", F["small"], C["silk2"], tags=("info",))
        self._info_link = None                                       # pagina da aprire con un clic sulla riga
        cv.tag_bind("info", "<Button-1>", lambda e: self._info_link and webbrowser.open(self._info_link))
        cv.tag_bind("info", "<Enter>", lambda e: cv.config(cursor="hand2" if self._info_link else ""))
        cv.tag_bind("info", "<Leave>", lambda e: cv.config(cursor=""))
        self._heard = False                                          # arrivato audio da rekordbox (da quando è aperto)
        self._driver = fx_asio.installed()                           # rekordbox può scegliere l'uscita MergeFX+
        self.updater = Updater(FROZEN or os.environ.get("MERGEFX_UPDATE_CHECK") == "1")   # dai sorgenti: git
        self.up_button, self._up_fy = None, fy
        self._last = {}
        self.overlay_on = settings.data.get("overlay", True) is not False
        self.ov_button = LitButton(cv, 508, fy - 5, 92, 22, "OVERLAY", F["tag"], self._toggle_overlay,
                                   "OVERLAY: when MergeFX+ is minimized or covered (e.g. by rekordbox) a small always-on-top "
                                   "window shows FX 1 and FX 2 (drag it; double-click = reopens "
                                   "MergeFX+)", led="left")
        self.ov_button.set(self.overlay_on)
        self.overlay = Overlay(self)

        root.title("MergeFX+")
        root.configure(bg=C["bg"])
        if root.resizable() != (0, 0):           # a finestra visibile Windows ridisegnerebbe la cornice (sfarfallio)
            root.resizable(False, False)
        self.icon = app_icon(root)
        root.iconphoto(True, self.icon)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._tick()

    def _status(self, x, label, tag, on_click, hint):
        cv, F = self.cv, self.fonts
        cv.rect(x - 6, 12, x + 130, 52, fill=C["bg"], tags=(tag,))
        led = cv.rect(x, 28, x + 10, 38, fill=C["off"], tags=(tag,))
        cv.text(x + 18, 22, label, F["tag"], C["silk2"], tags=(tag,))
        txt = cv.text(x + 18, 41, "", F["status"], C["txt"], tags=(tag,))
        cv.clickable(tag, on_click, hint)
        return led, txt

    def _set(self, item, **kw):
        """itemconfig solo se cambia qualcosa (evita ridisegni inutili)."""
        if self._last.get(item) != kw:
            self._last[item] = kw
            self.cv.itemconfig(item, **kw)

    def _set_hint(self, text):
        self._hint = text

    def shown_bpm(self):
        """BPM sullo schermo: cambiano solo se il tempo si sposta di almeno 0,1 (mentre il rilevamento corregge
        piano non sfarfallano tra due decimali)."""
        bpm = self.engine.tracker.bpm
        if abs(bpm - self._bpm_shown) > 0.095 or self.engine.tracker.status == "man":
            self._bpm_shown = round(bpm, 1)
        return self._bpm_shown

    def ask_bpm(self):
        """Clic destro sui BPM: si scrivono a mano (MAN); vuoto = di nuovo AUTO."""
        tr = self.engine.tracker
        s = simpledialog.askstring("BPM", "Master BPM (50–220), empty = AUTO:", parent=self.root,
                                   initialvalue=f"{tr.bpm:.1f}")
        if s is None:
            return
        s = s.strip().replace(",", ".")
        if not s:
            tr.auto()
            return
        try:
            tr.set_bpm(float(s))
        except ValueError:
            pass

    def _legend(self):
        """Comandi FLX6 delle sezioni, in basso: per effetto e per l'X-PAD (in forma corta se sono due)."""
        effects = list(dict.fromkeys(u.effect for u in self.units if u.mode == "time"))
        xpad = any(u.mode == "xpad" for u in self.units)
        short = len(effects) + xpad > 1
        parts = [eff.legend(short) for eff in effects] + [LEGEND_XPAD[short]] * xpad
        return "          ".join(parts)

    def _audio_hint(self):
        e = self.engine
        route = f"{e.route}   ·   " if e.state == "ok" else ""
        if e.state == "ok" and OUTPUTS[e.profile][3] >= 4:                  # FLX6: da dove arrivano le cuffie
            route += ("headphones: rekordbox CUE   ·   " if e.hp_live else
                      "headphones: nothing from rekordbox yet (Headphones Output -> channels 3/4)   ·   ")
        return f"AUDIO: {route}click to restart (e.g. after restarting rekordbox)"

    # ---- comandi ----
    def _pick_output(self, name):
        if name != self.engine.profile or self.engine.state == "errore":
            self.settings.data["output"] = name
            self.settings.save()
            self.engine.start(name)

    def save_unit(self, i):
        u = self.units[i]
        units = self.settings.data.get("units")
        if not isinstance(units, list) or len(units) != len(self.units):
            units = self.settings.data["units"] = [{} for _ in self.units]
        units[i] = {"mode": u.mode, "effect": u.effect.name, "release": u.release_mode,
                    "bands": list(u.bands), "tone": round(u.tone, 3),
                    "xpad": {"sound": u.xp_sound, "beats": DIVS[u.xp_div], "vol": round(u.xp_vol, 3)}}
        self.settings.save()

    def close(self):
        for i in range(len(self.units)):                             # volume X-PAD e il resto
            self.save_unit(i)
        self.settings.data["window"] = [self.root.winfo_x(), self.root.winfo_y()]
        self.settings.save()
        self.engine.close()
        self.midi.stop()
        self.root.destroy()

    # ---- refresh ----
    def _tick(self):
        try:
            iconic = self.root.state() == "iconic"
            if not iconic:
                self._refresh()
            self.overlay.sync(self.overlay_on and (iconic or self._covered()))   # MergeFX+ non si vede: overlay
        finally:
            self.root.after(1000 // FPS, self._tick)

    def _covered(self):
        """Windows: un'altra applicazione in primo piano (es. rekordbox a tutto schermo) copre almeno metà di
        MergeFX+. Le finestre di MergeFX+ stesso (es. i BPM da scrivere), il desktop e la barra non contano."""
        if sys.platform != "win32":
            return False
        from ctypes import wintypes as wt
        u32 = _user32()
        fg = u32.GetForegroundWindow()
        pid = wt.DWORD()
        u32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
        if not fg or pid.value == os.getpid():
            return False
        cls = ctypes.create_unicode_buffer(64)
        u32.GetClassNameW(fg, cls, 64)
        if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return False
        a, b = wt.RECT(), wt.RECT()
        u32.GetWindowRect(fg, ctypes.byref(a))
        u32.GetWindowRect(int(self.root.wm_frame(), 16), ctypes.byref(b))
        w = max(0, min(a.right, b.right) - max(a.left, b.left))
        h = max(0, min(a.bottom, b.bottom) - max(a.top, b.top))
        return w * h >= 0.5 * max(1, (b.right - b.left) * (b.bottom - b.top))

    def _toggle_overlay(self):
        self.overlay_on = not self.overlay_on
        self.ov_button.set(self.overlay_on)
        self.settings.data["overlay"] = self.overlay_on
        self.settings.save()

    def restore(self):
        """Doppio clic sull'overlay: riapre MergeFX+ in primo piano."""
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _refresh(self):
        now = time.monotonic()
        blink = int(now * 2) % 2 == 0
        for v in self.views:
            v.refresh(blink)
        e, m = self.engine, self.midi

        # rekordbox: verde = aperto, ambra = si sta aprendo (l'audio aspetta), grigio = chiuso, rosso = non installato
        rb = e.rekordbox
        led, txt, color = {
            "pronto": (C["ok"], "OPEN", C["txt"]),
            "avvio": (C["amber"] if blink else C["off"], "STARTING...", C["amber"]),
            "spento": (C["off"], "CLOSED", C["dim"]),
        }.get(rb.status if rb else "", (C["red"], "NOT FOUND", C["red"]))
        self._set(self.rb_led, fill=led)
        self._set(self.rb_txt, text=txt, fill=color)

        # MIDI: verde = FLX6 collegata (lampeggia chiaro a ogni comando Merge FX), rosso = non trovata
        if m.connected:
            self._set(self.midi_led, fill=C["txt"] if now - m.last_msg < 0.08 else C["ok"])
            self._set(self.midi_txt, text=m.port_name[:16] or "FLX6", fill=C["txt"])
        else:
            self._set(self.midi_led, fill=C["red"])
            self._set(self.midi_txt, text="NOT FOUND", fill=C["red"])

        led, txt, color = {
            "ok": (C["ok"], f"{OUTPUTS[e.profile][0]}  ·  {e.latency_ms:.0f} ms" if e.profile else "", C["txt"]),
            "avvio": (C["amber"], "STARTING...", C["amber"]),
            "attesa": (C["amber"], "REKORDBOX...", C["amber"]),
            "errore": (C["red"], "ERROR", C["red"]),
        }.get(e.state, (C["off"], "OFF", C["dim"]))
        self._set(self.audio_led, fill=led)
        self._set(self.audio_txt, text=txt, fill=color)
        for name, b in self.out_buttons.items():
            b.set(name == e.profile)

        peak_in, peak_out = e.peak_in, e.peak_out
        e.peak_in = e.peak_out = 0.0
        if peak_in > 1e-4:
            self._heard = True
        self.meter_in.push(peak_in if e.state == "ok" else 0.0)
        self.meter_out.push(peak_out if e.state == "ok" else 0.0)
        drops = f"   ·   DROPS {e.drops}" if e.source == "cable" else ""
        self._set(self.stats_txt, text=f"UNDERRUNS {e.underruns}{drops}" if e.state == "ok" else "")

        # aggiornamento (solo exe): tasto UPDATE; scaricato l'installer, lo avvia e si chiude (lui riapre MergeFX+)
        up = self.updater
        if up.state == "ready":
            up.state = "installing"
            run_installer(up.path)
            self.close()
            return
        if up.state in ("available", "downloading"):
            if self.up_button is None:
                self.up_button = LitButton(self.cv, 612, self._up_fy - 5, 120, 22, "", self.fonts["tag"], up.download,
                                           f"New version {up.info['version']}: click to download and install it "
                                           "(MergeFX+ closes and reopens by itself)", led="left")
                self.up_button.set(True)
            self._set(self.up_button.label,
                      text="DOWNLOADING..." if up.state == "downloading" else f"UPDATE {up.info['version']}")

        # riga informazioni: suggerimento sotto il mouse > errori > avvisi > legenda comandi
        link = None
        if self._hint:
            info, color = self._hint, C["txt"]
        elif e.state == "errore":
            info, color = f"AUDIO: {e.error}  —  retrying in a few seconds", C["red"]
        elif e.fx_error:
            info, color = f"EFFECT ERROR (the clean sound passes through): {e.fx_error}", C["red"]
        elif not m.connected and m.error:
            info, color = f"MIDI: {m.error}  (Windows 11 24H2+ is needed to share the FLX6 with rekordbox)", C["red"]
        elif not m.connected:
            info, color = "FLX6 not found: connect it (looking for it every 2 s)", C["amber"]
        elif e.kit_errors and any(u.mode == "xpad" for u in self.units):
            info, color = f"X-PAD: WAVs not loaded ({'; '.join(e.kit_errors)}): using the built-in sounds", C["amber"]
        elif e.state == "attesa" and rb is not None and rb.waiting:
            info, color = "Waiting for rekordbox: audio starts as soon as it is open", C["amber"]
        elif e.state == "attesa" and not self._driver:
            info, color = "MergeFX+ audio driver not installed: click here to download the installer, then run it", C["red"]
            link = RELEASES
        elif e.state == "attesa" and rb is not None and rb.status == "spento":
            info, color = "rekordbox is closed: click REKORDBOX to open it", C["amber"]
        elif e.state == "attesa":
            info, color = f"No audio from rekordbox yet: {CHOOSE}", C["amber"]
        elif e.state == "avvio":
            info, color = "Starting audio... (on the very first start the effects are compiled: a few seconds)", C["amber"]
        elif rb is not None and rb.status == "non trovato":
            info, color = "rekordbox not found in Program Files\\rekordbox: open it by hand (MergeFX+ works anyway)", C["amber"]
        elif up.state == "error":
            info, color = f"Update not downloaded ({up.error}): click here for the download page", C["amber"]
            link = up.info["page"] if up.info else None
        elif fx_mapping.STATUS == "pending":
            info, color = ("FLX6 mapping not installed yet (rekordbox was already open): close rekordbox and MergeFX+, "
                           "then start MergeFX+ again"), C["amber"]
        elif (e.state == "ok" and e.source == "cable" and not self._heard and (rb is None or rb.status == "pronto")
              and now - e._ok_since > 20):
            choose = CHOOSE if self._driver else CHOOSE.replace(fx_asio.NAME, "CABLE In 16ch")
            info, color = f"No audio from rekordbox yet: {choose}", C["amber"]
        elif e.state == "ok" and e.source == "cable" and self._driver and self._heard and now - e._ok_since < 60:
            info, color = f"Now without VB-CABLE, less delay: {CHOOSE}", C["amber"]
        else:
            info, color = self._legend(), C["silk2"]
        self._info_link = link
        self._set(self.info_txt, text=info, fill=color)
