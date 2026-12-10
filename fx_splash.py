"""Schermata di avvio di MergeFX+: stessa finestra (dimensioni, colori, caratteri) del pannello, così quando il
pannello è pronto prende il suo posto senza salti. Mostra il logo, la barra che avanza a ogni fase del caricamento
e lo stato di rekordbox (che si apre insieme). Solo tkinter: compare subito, prima di numpy, numba e dell'audio."""
import math
import sys
import tkinter as tk

from fx_look import DISPLAY_FONTS, LABEL_FONTS, C, H, W, font_maker, window_scale
from fx_version import VERSION

SEGS = 30                        # segmenti della barra di caricamento
REKORDBOX = {"avvio": ("OPENING", "amber"), "pronto": ("ALREADY OPEN", "ok"), "non trovato": ("NOT FOUND", "red")}


def _hex(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _cover(d):
    """Copertura del pixel (antialias) da una distanza con segno in pixel (negativa = dentro)."""
    return 0.0 if d >= 0.5 else 1.0 if d <= -0.5 else 0.5 - d


def logo(master, px, bg):
    """La manopola dell'icona (anello d'accento, disco, indice), con antialias, calcolata in Python puro:
    serve prima che numpy sia caricato (stesso disegno di fx_ui.app_icon)."""
    back, ring, disc, white = _hex(bg), _hex(C["accent"]), _hex("#2b2d33"), _hex("#f2f3f5")
    h, R, rw, rd = px / 2, px * 0.4, px * 0.05, px * 0.3
    ex, ey, pw = px * 0.19, -px * 0.19, px * 0.035                  # indice: dal centro verso l'alto a destra
    ll = ex * ex + ey * ey
    rows = []
    for y in range(px):
        dy = y + 0.5 - h
        row = []
        for x in range(px):
            dx = x + 0.5 - h
            r = math.hypot(dx, dy)
            col = back
            if r < R + rw + 1:
                layers = (ring, _cover(abs(r - R) - rw) if abs(math.degrees(math.atan2(dx, -dy))) <= 135 else 0.0), \
                         (disc, _cover(r - rd))
                t = min(1.0, max(0.0, (dx * ex + dy * ey) / ll))
                layers += ((white, _cover(math.hypot(dx - t * ex, dy - t * ey) - pw)),)
                for c, a in layers:
                    if a > 0.0:
                        col = tuple(p * (1 - a) + q * a for p, q in zip(col, c))
            row.append("#%02x%02x%02x" % tuple(min(255, round(v)) for v in col))
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(master=master, width=px, height=px)
    img.put(" ".join(rows))
    return img


class Splash:
    """Sta sotto il pannello (che, creato dopo, lo copre appena è pronto): step() fa avanzare la barra."""

    def __init__(self, root, rekordbox=None):
        self.root = root
        S = window_scale(root)
        w, h = round(W * S), round(H * S)
        self.cv = cv = tk.Canvas(root, width=w, height=h, bg=C["bg"], highlightthickness=0, bd=0)
        cv.place(x=0, y=0)
        root.configure(width=w, height=h)            # già grande come il pannello: nessun salto quando compare
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self._quit)
        self.icon = logo(root, 64, C["bg"])
        root.iconphoto(True, self.icon)              # icona giusta subito (il pannello la rifà uguale)

        font = font_maker(root, S)
        title, sub, small, status = (font(DISPLAY_FONTS, 50), font(LABEL_FONTS, 13), font(LABEL_FONTS, 12),
                                     font(DISPLAY_FONTS, 13))

        def p(*v):
            return [round(a * S) for a in v]

        cv.create_rectangle(*p(250, 92, 670, 452), fill=C["bezel"], outline=C["edge"])        # schermo dei DJM
        cv.create_rectangle(*p(258, 100, 662, 444), fill=C["screen"], outline=C["screen_edge"])
        self.logo = logo(root, round(84 * S), C["screen"])
        cv.create_image(*p(460, 176), image=self.logo)
        cv.create_text(*p(460, 258), text="MergeFX+", font=title, fill=C["txt"])
        cv.create_text(*p(460, 296), text=f"DDJ-FLX6  ·  REKORDBOX  ·  v{VERSION}", font=sub, fill=C["dim"])
        x0, x1, y = 300, 620, 344
        step = (x1 - x0 + 2) / SEGS
        self.segs = [cv.create_rectangle(*p(x0 + j * step, y, x0 + (j + 1) * step - 2, y + 10), fill=C["off"], width=0)
                     for j in range(SEGS)]
        self.text = cv.create_text(*p(460, 384), text="", font=small, fill=C["dim"])
        self.k = 0
        state = REKORDBOX.get(getattr(rekordbox, "status", None))
        if state:                                    # rekordbox si apre insieme a MergeFX+
            label, color = state
            parts = ((None, 10), ("REKORDBOX", small.measure("REKORDBOX") / S), (label, status.measure(label) / S))
            x = 460 - (sum(wd for _, wd in parts) + 2 * 10) / 2
            cv.create_rectangle(*p(x, 491, x + 10, 501), fill=C[color], width=0)
            x += 20
            cv.create_text(*p(x, 496), text="REKORDBOX", font=small, fill=C["silk2"], anchor="w")
            cv.create_text(*p(x + parts[1][1] + 10, 496), text=label, font=status, fill=C[color], anchor="w")

    def step(self, text, done):
        """Fase che inizia (text) e parte già fatta (0..1); ridisegna subito, anche se poi il caricamento blocca."""
        k = round(min(1.0, max(0.0, done)) * SEGS)
        for j in range(self.k, k):
            self.cv.itemconfig(self.segs[j], fill=C["accent"])
        self.k = max(self.k, k)
        self.cv.itemconfig(self.text, text=text)
        self.root.update()

    def close(self):
        """Il pannello è pronto (e lo copre già, ed è grande uguale): si toglie senza ridisegnare la finestra."""
        self.cv.destroy()

    def _quit(self):
        """Finestra chiusa durante il caricamento: esce (rekordbox resta aperto)."""
        self.root.destroy()
        sys.exit(0)
