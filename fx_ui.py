"""GUI di Time FX: pannello stile sezione Beat FX dei mixer DJM (tkinter: leggera e già inclusa in Python).

Tutto è disegnato su un unico Canvas: schermo, tasti illuminati, manopole (fotogrammi con antialias
calcolati con numpy) e meter. Ogni sezione FX ha due facce, TIME FX e X-PAD, scelte con un menu a tendina.
Lo stato si legge FPS volte al secondo e si ridisegna solo ciò che cambia; con la finestra ridotta a icona
la GUI non lavora.
"""
import contextlib
import math
import time
import tkinter as tk
import tkinter.font as tkfont

import numpy as np

from fx_effects import EFFECTS
from fx_engine import OUTPUTS, SAMPLES
from fx_xpad import DIV_LABELS, DIVS, SOUND_LABELS, SOUNDS

W, H = 920, 620                  # finestra in pixel a 100% (scala da sola con i DPI di Windows)
FPS = 30                         # letture dello stato al secondo
DISPLAY_FONTS = ["Bahnschrift SemiBold", "Bahnschrift", "Segoe UI Semibold", "Helvetica"]
LABEL_FONTS = ["Bahnschrift SemiBold Condensed", "Bahnschrift Condensed", "Bahnschrift", "Segoe UI Semibold",
               "Helvetica"]
THEME = "djm"                    # colori: "djm" = nero e grigi con un solo accento blu (come i mixer DJM), "arancio"
THEMES = dict(
    djm=dict(
        bg="#0d0f12", panel="#15181c", edge="#262a31", hi="#2d323a",           # pannello metallico nero
        silk="#d6dde6", silk2="#76818f",                                       # serigrafie
        screen="#02050a", bezel="#08090c", screen_edge="#22364e", grid="#13202f",
        txt="#eef5ff", dim="#61788f", off="#152131",                           # schermo
        accent="#2d8fff", accent_edge="#174b88",                               # barre, spie, tasti accesi
        red="#ff2b1c", red_low="#a3170e", glow1="#4a120c", glow2="#2a0f0c",    # ON/OFF acceso, come sui DJM
        ok="#33d16a", amber="#ffae1f", m_lo="#33d16a", m_mid="#ffd60a", m_hi="#ff2b1c",   # stato; meter verde giallo rosso
        btn="#1e2126", btn_lit="#15233a", btn_edge="#32373f", btn_txt="#9aa5b3", slot="#121417", slot_edge="#1e2227",
    ),
    arancio=dict(
        bg="#111214", panel="#191a1e", edge="#2a2c31", hi="#303238",
        silk="#d6d9de", silk2="#7c818a",
        screen="#040506", bezel="#0a0b0d", screen_edge="#30343b", grid="#1a1e24",
        txt="#f4f5f7", dim="#68707b", off="#262b31",
        accent="#ff6a13", accent_edge="#8a3a0c",
        red="#ff2b1c", red_low="#a3170e", glow1="#4a120c", glow2="#2a0f0c",
        ok="#33d16a", amber="#ffae1f", m_lo="#33d16a", m_mid="#ffae1f", m_hi="#ff2b1c",
        btn="#232529", btn_lit="#2b2622", btn_edge="#373a40", btn_txt="#9ea3ab", slot="#141518", slot_edge="#202227",
    ),
)
C = THEMES[THEME]
RELEASE_LABELS = {"reverb": "REVERB", "cut": "CUT", "send": "SEND"}
LEGEND_XPAD = ("X-PAD:  rotella = beat  ·  SHIFT+rotella = volume  ·  selezione = suono  ·  ON tenuto = suona",
               "X-PAD:  rotella = beat  ·  SHIFT = volume  ·  ON tenuto = suona")      # corta: insieme a un'altra
MODE_CHOICES = (("time", "TIME FX", "TIME FX: effetti come i DJM sulla rotella (echo da 1 ms, delay, dub echo, filter)"),
                ("xpad", "X-PAD", "X-PAD: roll del master e batteria (kick, snare, clap, hi-hat) a tempo"))
TEMPO_STATUS = {"auto": ("AUTO", "ok"), "tap": ("TAP", "txt"), "tieni": ("TIENE", "amber"), "cerco": ("CERCO...", "dim")}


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

    def __init__(self, root, scale):
        super().__init__(root, width=round(W * scale), height=round(H * scale), bg=C["bg"],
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


class LitButton:
    """Tasto gommato con LED, come i tasti FX dei DJM: acceso = selezionato.  led: "top" o "left" (tasti bassi)."""

    def __init__(self, cv, x, y, w, h, label, font, on_click, hint="", tags=(), led="top"):
        self.cv, self.lit = cv, None
        tag = f"b{id(self)}"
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
        self.tag, self.list_tag = f"dd{id(self)}", f"dd{id(self)}l"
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
        tag = f"k{id(self)}"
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

        cv.rect(x, y, x + UW, y + self.UH, fill=C["panel"], outline=C["edge"])
        cv.line(x + 1, y + 1, x + UW - 1, y + 1, C["hi"])
        cv.text(x + 16, y + 20, unit.title, F["unit"], C["silk"])
        cv.text(x + 72, y + 21, "MERGE FX " + ("SINISTRA" if unit.side == "L" else "DESTRA"), F["silk"], C["silk2"])
        cv.text(x + UW - 146, y + 20, "MODO", F["tag"], C["silk2"], anchor="e")
        self.mode_dd = Dropdown(cv, x + UW - 136, y + 8, 120, 24, MODE_CHOICES, lambda: unit.mode, unit.set_mode,
                                F["btn"], "Modo di questa rotella: TIME FX o X-PAD")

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
        cv.hover(f"on{index}", lambda: "ON/OFF: tieni premuto per suonare, come toccare il pad" if unit.mode == "xpad"
                 else "ON/OFF: tocca = mandata aperta/chiusa, tieni = manda finché premi" if unit.effect.on_mode == "send"
                 else "ON/OFF: accende e spegne l'effetto (spegnendo: il RELEASE FX scelto)")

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
        cv.hover(f"lv{i}", lambda: f"{unit.effect.level_label.split()[0]}: clic, trascina o rotella del mouse sulla barra")
        self.preset_label = cv.text(sx + 14, sy + 160, "", F["label"], C["dim"], tags=(f"bpm{i}",))
        cv.clickable(f"bpm{i}", self._tap, lambda: "BPM rilevati dal master (per i BEAT): clicca a tempo per il TAP"
                     if unit.effect.beats else "")
        self.chips = []
        self._section(self.yb, "EFFETTO")
        self.fx_buttons = {name: LitButton(cv, self._slot_x(k), self.yb + 10, 84, 30, name, F["btn"],
                                           lambda n=name: self._pick_effect(n), cls.hint or f"Effetto {name}")
                           for k, (name, cls) in enumerate(EFFECTS.items())}
        self._section(self.yr, "RELEASE FX", "(TASTO ON)")
        self.rel_buttons = {}
        self.knob_time = Knob(cv, self.app.knob_art, self.x + 62, self.ky, "", F["silk"], self._time_norm,
                              self._put_time, 0.02, lambda: f"{unit.effect.time_knob}: trascina o usa la rotella del mouse")
        self.knob_level = Knob(cv, self.app.knob_art, self.x + 168, self.ky, "", F["silk"], self._level_norm,
                               self._put_level, 0.01,
                               lambda: f"{unit.effect.level_knob}: trascina o usa la rotella del mouse")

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
        n = len(values)
        gap = 4 if n > 6 else 6
        w = (sw - 28 - gap * (n - 1)) / n
        self.chips, self.band_boxes, self.tone_bar = [], [], None
        with cv.group(f"T{self.index}"):
            for k, v in enumerate(values):
                x0, y0 = sx + 14 + k * (w + gap), sy + 172
                ctag = f"chip{self.index}_{k}"
                label = eff.fmt_preset(v)
                box = cv.rect(x0, y0, x0 + w, y0 + 24, outline=C["off"], tags=(tag, ctag))
                txt = cv.text(x0 + w / 2, y0 + 13, label, F["chip"], C["dim"], anchor="center", tags=(tag, ctag))
                if eff.beats:
                    cv.clickable(ctag, lambda k=k: self.unit.set_beat(k), f"BEAT {label}: TIME = {label} di beat (dai BPM)")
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
                                 f"FX FREQUENCY {name}: l'effetto lavora su questa banda (spenta = passa pulita)")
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
                cv.hover(ttag, "TONE: a sinistra ripetizioni piene e scure, a destra chiare e sottili (clic, trascina, rotella)")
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
        return {"reverb": "RELEASE REVERB: spegnendo, l'originale torna pieno e l'eco sfuma in un riverbero (~2 s)",
                "cut": "RELEASE CUT: spegnendo, l'effetto si ferma subito",
                "send": "SEND: tocca ON = mandata aperta/chiusa, tienilo = manda finché premi; le ripetizioni continuano",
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
            self.app.save_tempo()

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
                sel = key == tm[1] if eff.beats else abs(tm[0] - key) < 1e-6
                cv.itemconfig(box, fill=C["txt"] if sel else "", outline=C["txt"] if sel else C["off"])
                cv.itemconfig(txt, fill=C["screen"] if sel else C["dim"])
        if eff.beats:
            bpm = round(self.app.engine.tracker.bpm, 1)
            if bpm != self._bpm:
                self._bpm = bpm
                cv.itemconfig(self.preset_label, text=f"BEAT   ·   {bpm:.1f} BPM")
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
        cv.text(sx + 14, sy + 58, "SUONO", F["label"], C["dim"])
        self.x_sound = cv.text(sx + 14, sy + 82, "", F["fx"], C["txt"])
        cv.text(cx, sy + 58, "TEMPO", F["label"], C["dim"])
        self.x_status = cv.text(sx + sw - 14, sy + 58, "", F["label"], C["dim"], anchor="e")
        self.x_bpm = cv.text(cx + 84, sy + 82, "", F["fx"], C["txt"], anchor="e")
        cv.text(cx + 90, sy + 86, "BPM", F["label"], C["dim"])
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
        cv.hover(f"xv{i}", lambda: ("LEVEL/DEPTH del ROLL (originale ↔ ripetizione)" if unit.xp_sound == "roll"
                                    else "VOLUME della batteria") + ": clic, trascina o rotella del mouse (SHIFT + rotella)")
        cv.text(sx + 14, sy + 142, "PAD  (tieni premuto per suonare, trascina per cambiare beat)", F["label"], C["dim"])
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
        cv.hover(f"xp{i}", "PAD: tieni premuto per suonare (parte sulla suddivisione successiva), trascina per cambiare beat")
        self._section(self.yb, "SUONO", "(TASTO SELEZIONE)")
        self._slots(self.yb + 10, n=len(SOUNDS), w=72, step=77)
        hint = f"Suoni: batteria stile 909, oppure i tuoi WAV in {SAMPLES} (kick.wav, snare.wav, clap.wav, hihat.wav)"
        self.x_sound_buttons = {
            snd: LitButton(cv, self._slot_x(k, 77), self.yb + 10, 72, 30, SOUND_LABELS[snd], F["btn"],
                           lambda snd=snd: setattr(unit, "xp_sound", snd),
                           "ROLL: ripete un pezzo del master, come il ROLL dei DJM" if snd == "roll" else hint)
            for k, snd in enumerate(SOUNDS)}
        self._section(self.yr, "TEMPO", "(RILEVATO DAL MASTER)")
        self._slots(self.yr + 10)
        for k, (label, fn, tip) in enumerate((
                ("TAP", eng.tap, "TAP: batti a tempo almeno 3 volte (fissa tempo e beat)"),
                ("× 2", lambda: eng.tracker.scale(2), "× 2: il tempo trovato è la metà di quello vero"),
                ("÷ 2", lambda: eng.tracker.scale(0.5), "÷ 2: il tempo trovato è il doppio di quello vero"),
                ("½", eng.tracker.half, "½: le spie lampeggiano in levare? sposta il beat di mezzo"))):
            LitButton(cv, self._slot_x(k), self.yr + 10, 84, 30, label, F["btn"],
                      lambda fn=fn: (fn(), self.app.save_tempo()), tip)
        self.knob_div = Knob(cv, self.app.knob_art, self.x + 62, self.ky, "BEAT", F["silk"],
                             lambda: unit.xp_div / (len(DIVS) - 1),
                             lambda v: setattr(unit, "xp_div", round(min(1.0, max(0.0, v)) * (len(DIVS) - 1))),
                             1 / (len(DIVS) - 1), "BEAT: suddivisione del roll (rotella sulla FLX6)")
        self.knob_vol = Knob(cv, self.app.knob_art, self.x + 168, self.ky, "VOLUME", F["silk"],
                             lambda: unit.xp_vol, self._put_vol, 0.02, "VOLUME: trascina o usa la rotella del mouse")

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
        beat = self.app.engine.heard_beat()
        led = -1 if beat is None or tr.status == "cerco" else int(math.floor(beat)) % 4
        flash = beat is not None and beat - math.floor(beat) < 0.2
        status, color = TEMPO_STATUS.get(tr.status, ("", "dim"))
        now = (u.xp_sound, u.xp_div, u.xp_vol, u.xp_held, round(tr.bpm, 1), status, led, flash)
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
                cv.itemconfig(self.x_bpm, text=f"{tr.bpm:.1f}", fill=C["dim"] if tr.status == "cerco" else C["txt"])
                cv.itemconfig(self.x_status, text=status, fill=C[color])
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


class App:
    """Finestra principale: intestazione (MIDI, audio, uscita), due sezioni FX, meter e barra di stato."""

    def __init__(self, root, units, engine, midi, settings):
        self.root, self.units, self.engine, self.midi, self.settings = root, units, engine, midi, settings
        S = max(1.0, round(root.winfo_fpixels("1i") / 96 * 4) / 4)                  # zoom di Windows
        S = min(S, (root.winfo_screenheight() - 90) / H, (root.winfo_screenwidth() - 20) / W)   # schermi piccoli
        self.cv = cv = Panel(root, S)
        cv.pack()
        cv.on_hint = self._set_hint
        self._hint = ""
        have = {f.lower() for f in tkfont.families(root)}

        def font(families, px, bold=True):
            fam = next((f for f in families if f.lower() in have), families[-1])
            weight = "bold" if bold and "semibold" not in fam.lower() else "normal"
            return tkfont.Font(root, family=fam, size=-max(1, round(px * S)), weight=weight)

        self.fonts = F = dict(
            title=font(DISPLAY_FONTS, 22), unit=font(DISPLAY_FONTS, 17), fx=font(DISPLAY_FONTS, 26),
            num=font(DISPLAY_FONTS, 48), unit_px=font(DISPLAY_FONTS, 16), chip=font(DISPLAY_FONTS, 13),
            label=font(LABEL_FONTS, 11), silk=font(LABEL_FONTS, 11), tag=font(LABEL_FONTS, 10),
            btn=font(LABEL_FONTS, 12), status=font(DISPLAY_FONTS, 13), small=font(LABEL_FONTS, 11, bold=False),
        )
        self.knob_art = KnobArt(root, round(64 * S))

        # ---- intestazione ----
        cv.text(20, 25, "TIME FX", F["title"], C["txt"])
        cv.text(21, 47, "MERGE FX  ·  DDJ-FLX6", F["tag"], C["silk2"])
        rb = engine.rekordbox
        self.rb_led, self.rb_txt = self._status(190, "REKORDBOX", "rekordbox", rb.front if rb else lambda: None,
                                                "REKORDBOX: clic per aprirlo o portarlo in primo piano")
        self.midi_led, self.midi_txt = self._status(350, "MIDI", "midi", self.midi.reconnect,
                                                    "MIDI: clic per ricollegare la FLX6")
        self.audio_led, self.audio_txt = self._status(510, "AUDIO", "audio", self.engine.restart, self._audio_hint)
        cv.text(742 - 10, 34, "USCITA", F["silk"], C["silk2"], anchor="e")
        self.out_buttons = {name: LitButton(cv, 742 + i * 82, 17, 76, 30, OUTPUTS[name][0], F["btn"],
                                            lambda n=name: self._pick_output(n), f"Uscita audio: {OUTPUTS[name][0]}")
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
        self.info_txt = cv.text(20, fy + 32, "", F["small"], C["silk2"])
        self._last = {}

        root.title("Time FX")
        root.configure(bg=C["bg"])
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

    def _legend(self):
        """Comandi FLX6 delle sezioni, in basso: per effetto e per l'X-PAD (in forma corta se sono due)."""
        effects = list(dict.fromkeys(u.effect for u in self.units if u.mode == "time"))
        xpad = any(u.mode == "xpad" for u in self.units)
        short = len(effects) + xpad > 1
        parts = [eff.legend(short) for eff in effects] + [LEGEND_XPAD[short]] * xpad
        return "          ".join(parts)

    def _audio_hint(self):
        route = f"{self.engine.route}   ·   " if self.engine.state == "ok" else ""
        return f"AUDIO: {route}clic per riavviare (es. dopo aver riavviato rekordbox)"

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

    def save_tempo(self):
        self.settings.data["bpm_hint"] = round(self.engine.tracker.hint, 2)
        self.settings.save()

    def close(self):
        for i in range(len(self.units)):                             # volume X-PAD e il resto
            self.save_unit(i)
        self.settings.data["bpm_hint"] = round(self.engine.tracker.hint, 2)
        self.settings.data["window"] = [self.root.winfo_x(), self.root.winfo_y()]
        self.settings.save()
        self.engine.close()
        self.midi.stop()
        self.root.destroy()

    # ---- refresh ----
    def _tick(self):
        try:
            if self.root.state() != "iconic":
                self._refresh()
        finally:
            self.root.after(1000 // FPS, self._tick)

    def _refresh(self):
        now = time.monotonic()
        blink = int(now * 2) % 2 == 0
        for v in self.views:
            v.refresh(blink)
        e, m = self.engine, self.midi

        # rekordbox: verde = aperto, ambra = si sta aprendo (l'audio aspetta), grigio = chiuso, rosso = non installato
        rb = e.rekordbox
        led, txt, color = {
            "pronto": (C["ok"], "APERTO", C["txt"]),
            "avvio": (C["amber"] if blink else C["off"], "IN AVVIO...", C["amber"]),
            "spento": (C["off"], "CHIUSO", C["dim"]),
        }.get(rb.status if rb else "", (C["red"], "NON TROVATO", C["red"]))
        self._set(self.rb_led, fill=led)
        self._set(self.rb_txt, text=txt, fill=color)

        # MIDI: verde = FLX6 collegata (lampeggia chiaro a ogni comando Merge FX), rosso = non trovata
        if m.connected:
            self._set(self.midi_led, fill=C["txt"] if now - m.last_msg < 0.08 else C["ok"])
            self._set(self.midi_txt, text=m.port_name[:16] or "FLX6", fill=C["txt"])
        else:
            self._set(self.midi_led, fill=C["red"])
            self._set(self.midi_txt, text="NON TROVATA", fill=C["red"])

        led, txt, color = {
            "ok": (C["ok"], f"{OUTPUTS[e.profile][0]}  ·  {e.latency_ms:.0f} ms" if e.profile else "", C["txt"]),
            "avvio": (C["amber"], "AVVIO...", C["amber"]),
            "attesa": (C["amber"], "REKORDBOX...", C["amber"]),
            "errore": (C["red"], "ERRORE", C["red"]),
        }.get(e.state, (C["off"], "SPENTO", C["dim"]))
        self._set(self.audio_led, fill=led)
        self._set(self.audio_txt, text=txt, fill=color)
        for name, b in self.out_buttons.items():
            b.set(name == e.profile)

        peak_in, peak_out = e.peak_in, e.peak_out
        e.peak_in = e.peak_out = 0.0
        self.meter_in.push(peak_in if e.state == "ok" else 0.0)
        self.meter_out.push(peak_out if e.state == "ok" else 0.0)
        self._set(self.stats_txt, text=f"VUOTI {e.underruns}   ·   SCARTI {e.drops}" if e.state == "ok" else "")

        # riga informazioni: suggerimento sotto il mouse > errori > avvisi > legenda comandi
        if self._hint:
            info, color = self._hint, C["txt"]
        elif e.state == "errore":
            info, color = f"AUDIO: {e.error}  —  nuovo tentativo tra pochi secondi", C["red"]
        elif e.fx_error:
            info, color = f"EFFETTO IN ERRORE (passa il suono pulito): {e.fx_error}", C["red"]
        elif not m.connected and m.error:
            info, color = f"MIDI: {m.error}  (serve Windows 11 24H2+ per condividere la FLX6 con rekordbox)", C["red"]
        elif not m.connected:
            info, color = "FLX6 non trovata: collegala (la cerco da solo ogni 2 s)", C["amber"]
        elif e.kit_errors and any(u.mode == "xpad" for u in self.units):
            info, color = f"X-PAD: WAV non caricati ({'; '.join(e.kit_errors)}): uso i suoni interni", C["amber"]
        elif e.state == "attesa":
            info, color = "Aspetto rekordbox: l'audio parte appena ha aperto il cavo (qualche secondo dopo la sua finestra)", C["amber"]
        elif e.state == "avvio":
            info, color = "Avvio audio... (al primo avvio compila gli effetti: qualche secondo)", C["amber"]
        elif rb is not None and rb.status == "non trovato":
            info, color = "rekordbox non trovato in Program Files\\rekordbox: aprilo a mano (Time FX funziona lo stesso)", C["amber"]
        else:
            info, color = self._legend(), C["silk2"]
        self._set(self.info_txt, text=info, fill=color)
