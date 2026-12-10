"""Icona di MergeFX+.exe (.ico con PNG da 16 a 256 px): la manopola del logo (anello d'accento, disco, indice) su
sfondo trasparente, stesso disegno di fx_splash.logo. Solo Python: niente librerie esterne.
Uso: python make_icon.py MergeFX+.ico"""
import math
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fx_look import C  # noqa: E402

SIZES = (16, 24, 32, 48, 64, 128, 256)


def _hex(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _cover(d):
    return min(1.0, max(0.0, 0.5 - d))


def render(px):
    """Pixel RGBA (bytes) della manopola, con antialias e trasparenza."""
    ring, disc, white = _hex(C["accent"]), _hex("#2b2d33"), _hex("#f2f3f5")
    h, R, rw, rd = px / 2, px * 0.4, px * 0.05, px * 0.3
    ex, ey, pw = px * 0.19, -px * 0.19, max(0.6, px * 0.035)
    ll = ex * ex + ey * ey
    out = bytearray()
    for y in range(px):
        out.append(0)                                               # filtro PNG "nessuno" per ogni riga
        dy = y + 0.5 - h
        for x in range(px):
            dx = x + 0.5 - h
            r = math.hypot(dx, dy)
            col, alpha = (0.0, 0.0, 0.0), 0.0
            t = min(1.0, max(0.0, (dx * ex + dy * ey) / ll))
            layers = ((ring, _cover(abs(r - R) - rw) if abs(math.degrees(math.atan2(dx, -dy))) <= 135 else 0.0),
                      (disc, _cover(r - rd)), (white, _cover(math.hypot(dx - t * ex, dy - t * ey) - pw)))
            for c, a in layers:                                     # "sopra" con trasparenza (alfa premoltiplicato)
                if a > 0.0:
                    col = tuple(p * (1 - a) + q * a for p, q in zip(col, c))
                    alpha = alpha * (1 - a) + a
            rgb = tuple(min(255, round(v / alpha)) if alpha > 0 else 0 for v in col)
            out += bytes(rgb) + bytes((round(alpha * 255),))
    return bytes(out)


def png(px):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", px, px, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(render(px), 9)) + chunk(b"IEND", b""))


def ico(path):
    images = [png(px) for px in SIZES]
    head = struct.pack("<HHH", 0, 1, len(images))
    offset = len(head) + 16 * len(images)
    entries = b""
    for px, data in zip(SIZES, images):
        entries += struct.pack("<BBBBHHII", px % 256, px % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    Path(path).write_bytes(head + entries + b"".join(images))


if __name__ == "__main__":
    ico(sys.argv[1] if len(sys.argv) > 1 else "MergeFX+.ico")
