"""Aspetto di MergeFX+, comune alla finestra (fx_ui.py) e alla schermata di avvio (fx_splash.py): dimensioni,
caratteri e colori. Solo tkinter (niente numpy): si carica subito, prima di tutto il resto."""
import tkinter.font as tkfont

W, H = 920, 620                  # finestra in pixel a 100% (scala da sola con i DPI di Windows)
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


def window_scale(root):
    """Scala della finestra: lo zoom di Windows (a passi del 25%), ridotta se lo schermo è troppo piccolo."""
    s = max(1.0, round(root.winfo_fpixels("1i") / 96 * 4) / 4)
    return min(s, (root.winfo_screenheight() - 90) / H, (root.winfo_screenwidth() - 20) / W)


def font_maker(root, scale):
    """font(famiglie, px, bold=True): la prima famiglia installata, px a 100% (moltiplicati per la scala)."""
    have = {f.lower() for f in tkfont.families(root)}

    def font(families, px, bold=True):
        fam = next((f for f in families if f.lower() in have), families[-1])
        weight = "bold" if bold and "semibold" not in fam.lower() else "normal"
        return tkfont.Font(root, family=fam, size=-max(1, round(px * scale)), weight=weight)
    return font
