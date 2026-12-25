"""Il driver audio "MergeFX+" visto dall'app: rekordbox lo sceglie come uscita e il suo suono arriva da qui.

Il driver (driver/mergefx_asio.cpp) gira dentro rekordbox e mette i blocchi in una memoria condivisa.  Il ritmo lo dà
chi legge: ogni take() lo sveglia e rekordbox prepara il blocco dopo.  Così il clock è uno solo, quello della scheda
audio aperta dall'app: niente deriva e niente campioni da buttare.
Solo Windows (ctypes, nessuna dipendenza); altrove il driver risulta sempre spento.
"""
import os
import sys
import time

import numpy as np

NAME = "MergeFX+"                # come si legge in rekordbox, Preferences > Audio
CHANNELS = 4                     # 1/2 master, 3/4 cuffie

# Memoria condivisa: la stessa disposizione di Shared in driver/mergefx_asio.cpp
MAP, NEED = "Local\\MergeFXplus.asio.v1", "Local\\MergeFXplus.asio.v1.need"
ACCESS = "D:(A;;GA;;;SY)(A;;GA;;;BA)(A;;GA;;;IU)S:(ML;;NW;;;ME)"
MAGIC, VERSION = 0x2B58464D, 1
RING, RING_AT = 16384, 4096                                   # frame; da che byte
RUNNING, RATE, BLOCK, BEATS = 17, 18, 19, 22                  # campi a 32 bit scritti dal driver
ATTACHED, TARGET, LATENCY, APP_PID = 32, 33, 36, 37           # campi a 32 bit scritti dall'app
WRITE, READ = 10, 17                                          # campi a 64 bit: frame scritti e letti, sempre crescenti

if sys.platform == "win32":
    import ctypes
    import winreg
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _adv = ctypes.WinDLL("advapi32", use_last_error=True)

    class _Security(ctypes.Structure):
        _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p),
                    ("bInheritHandle", wintypes.BOOL)]

    _k32.CreateFileMappingW.restype = _k32.CreateEventW.restype = _k32.MapViewOfFile.restype = ctypes.c_void_p
    _k32.CreateFileMappingW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Security), wintypes.DWORD, wintypes.DWORD,
                                        wintypes.DWORD, wintypes.LPCWSTR]
    _k32.CreateEventW.argtypes = [ctypes.POINTER(_Security), wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    _k32.MapViewOfFile.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
    _adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    # PyDLL: chiamata brevissima dal thread audio, non deve lasciare il GIL (riprenderlo può costare 1 ms)
    _set_event = ctypes.PyDLL("kernel32").SetEvent
    _set_event.argtypes = [ctypes.c_void_p]


def installed():
    """Il driver è registrato in Windows (lo fa l'installer), quindi rekordbox lo mostra tra le uscite."""
    if sys.platform != "win32":
        return False
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\ASIO\{NAME}"))
        return True
    except OSError:
        return False


class Driver:
    """Il lato app della memoria condivisa. La crea il primo che arriva, driver o app; l'altro apre la stessa.

    Servizio audio: away(), attach(), detach().  Callback audio: full, take(), more()."""

    def __init__(self):
        self._u32 = self._u64 = self._ring = self._need = None
        self._read = 0
        self._seen = float("-inf")             # ultimo segno di vita
        if sys.platform == "win32":
            self._open()
        self._beats = self._get(BEATS)

    def _open(self):
        sa = _Security(ctypes.sizeof(_Security), None, False)
        sd = ctypes.c_void_p()
        if _adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(ACCESS, 1, ctypes.byref(sd), None):
            sa.lpSecurityDescriptor = sd.value
        size = RING_AT + RING * CHANNELS * 4
        mapping = _k32.CreateFileMappingW(ctypes.c_void_p(-1), ctypes.byref(sa), 0x04, 0, size, MAP)   # PAGE_READWRITE
        view = _k32.MapViewOfFile(mapping, 0x0006, 0, 0, size) if mapping else None                    # lettura e scrittura
        need = _k32.CreateEventW(ctypes.byref(sa), False, False, NEED)
        if not view or not need:               # restano aperti finché l'app è aperta
            print("audio driver memory not available:", ctypes.WinError(ctypes.get_last_error()), file=sys.stderr)
            return
        memory = (ctypes.c_char * size).from_address(view)
        self._u32 = np.frombuffer(memory, np.uint32, RING_AT // 4)
        self._u64 = np.frombuffer(memory, np.uint64, RING_AT // 8)
        self._ring = np.frombuffer(memory, np.float32, RING * CHANNELS, RING_AT).reshape(RING, CHANNELS)
        self._need = need
        self._u32[0], self._u32[1] = MAGIC, VERSION

    def _get(self, field):
        return 0 if self._u32 is None else int(self._u32[field])

    # ---- servizio audio
    def away(self):
        """Secondi dall'ultimo segno di vita del driver: vicino a 0 se rekordbox lo sta usando, inf se non l'ha mai
        usato. Va chiamato spesso: conta vedere il battito che cambia."""
        beats, now = self._get(BEATS), time.monotonic()
        if beats != self._beats and self.running:
            self._seen = now
        self._beats = beats
        return now - self._seen

    @property
    def running(self):
        """rekordbox ha avviato il driver (resta vero se rekordbox si è chiuso male: per quello c'è away())."""
        return self._get(RUNNING) == 1

    @property
    def rate(self):
        return self._get(RATE)

    @property
    def block(self):
        return self._get(BLOCK)

    def attach(self, target, latency=0):
        """Da adesso il ritmo lo dà take(). target: frame da tenere pronti; latency: dell'uscita (la dice a rekordbox)."""
        self._read = int(self._u64[WRITE])     # il suono di prima si butta
        self._u64[READ] = self._read
        self._u32[TARGET], self._u32[LATENCY], self._u32[APP_PID] = target, latency, os.getpid()
        self._u32[ATTACHED] = 1
        _set_event(self._need)

    def detach(self):
        """Il driver va avanti da solo, in silenzio: rekordbox non se ne accorge."""
        if self._u32 is not None:
            self._u32[ATTACHED] = 0

    # ---- callback audio
    @property
    def ready(self):
        """Frame pronti."""
        return int(self._u64[WRITE]) - self._read

    @property
    def full(self):
        """È pronto tutto il suono da tenere pronto: si può cominciare."""
        return self._get(ATTACHED) == 1 and self.ready >= self._get(TARGET)

    def more(self, frames, limit):
        """Da adesso tiene pronto più suono (rekordbox a volte è in ritardo), fino a limit frame. Dice quanti in più."""
        old = self._get(TARGET)
        self._u32[TARGET] = new = max(old, min(limit, old + frames))
        return new - old

    def take(self, n, wait_s=0.0):
        """I prossimi n frame (n x 4 canali), o None se rekordbox non li dà entro wait_s secondi."""
        if self.ready < n:
            _set_event(self._need)
            end = time.perf_counter() + wait_s
            while self.ready < n:
                if time.perf_counter() >= end:
                    return None
                time.sleep(0.0005)
        i = self._read % RING
        x = self._ring[i:i + n]
        x = x.copy() if len(x) == n else np.concatenate((x, self._ring[:n - len(x)]))
        self._read += n
        self._u64[READ] = self._read           # solo adesso il driver può riscrivere quel pezzo
        _set_event(self._need)
        return x
