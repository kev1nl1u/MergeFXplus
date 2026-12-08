"""Crea una porta in loopMIDI (già aperto) scrivendo il nome e premendo '+'.  Uso: python loopmidi_add_port.py RMX-Lite"""
import ctypes
import sys
import time
from ctypes import wintypes

u = ctypes.windll.user32
name = sys.argv[1] if len(sys.argv) > 1 else "RMX-Lite"
EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def text(h):
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.SendMessageW(h, 0x000D, 256, buf)  # WM_GETTEXT (funziona anche su edit di altri processi)
    return buf.value


tops = []
u.EnumWindows(EnumProc(lambda h, _: tops.append(h) or True), 0)
main = next(h for h in tops if text(h).startswith("loopMIDI"))
kids = []
u.EnumChildWindows(main, EnumProc(lambda h, _: kids.append(h) or True), 0)
by = {text(h): h for h in kids}
edit, plus = by["loopMIDI Port"], by["+"]
u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPVOID]
u.SendMessageW(edit, 0x000C, 0, ctypes.c_wchar_p(name))   # WM_SETTEXT
u.SendMessageW(plus, 0x0201, 1, 0x00050005)                # WM_LBUTTONDOWN
u.SendMessageW(plus, 0x0202, 0, 0x00050005)                # WM_LBUTTONUP
time.sleep(0.5)
print("ok")
