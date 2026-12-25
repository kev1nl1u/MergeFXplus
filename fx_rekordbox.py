"""rekordbox insieme a MergeFX+: trova l'installazione, lo apre e si accorge di quando è pronto o viene riavviato.

Con il driver MergeFX+ (fx_asio) l'audio si collega da solo.  Il cavo virtuale invece va aperto DOPO che lo ha aperto
rekordbox (se rekordbox parte dopo, dal cavo arriva silenzio finché non si riapre l'audio): per questo AudioEngine
aspetta che qui risulti "pronto".
Solo Windows (ctypes, nessuna dipendenza); altrove rekordbox risulta sempre "non trovato".
"""
import glob
import os
import re
import subprocess
import sys
import time

READY_DELAY_S = 5           # finestra principale comparsa: tempo perché rekordbox apra l'audio
LAUNCH_TIMEOUT_S = 90       # la finestra non si vede: l'audio parte comunque
MAIN_WINDOW_MIN = (900, 500)   # più grande dello splash di avvio

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _ProcEntry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _k32.Process32FirstW.argtypes = _k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcEntry)]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _u32 = ctypes.WinDLL("user32")                                   # istanza propria: tipi dichiarati (64 bit)
    _u32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
    _u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _u32.IsWindowVisible.argtypes = [wintypes.HWND]
    _u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _u32.SetForegroundWindow.argtypes = [wintypes.HWND]


def find_rekordbox():
    """rekordbox.exe della versione più recente installata (le cartelle hanno la versione nel nome)."""
    root = os.environ.get("ProgramFiles", r"C:\Program Files")
    found = glob.glob(os.path.join(root, "rekordbox", "*", "rekordbox.exe")) + \
        glob.glob(os.path.join(root, "Pioneer", "rekordbox*", "rekordbox.exe"))

    def version(path):
        return tuple(int(n) for n in re.findall(r"\d+", os.path.basename(os.path.dirname(path))))
    return max(found, key=version) if found else None


def rekordbox_pids():
    """Processi rekordbox.exe aperti (istantanea dei processi: niente programmi esterni)."""
    if sys.platform != "win32":
        return set()
    snap = _k32.CreateToolhelp32Snapshot(0x2, 0)                    # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return set()
    pids, e = set(), _ProcEntry()
    e.dwSize = ctypes.sizeof(e)
    ok = _k32.Process32FirstW(snap, ctypes.byref(e))
    while ok:
        if e.szExeFile.lower() == "rekordbox.exe":
            pids.add(e.th32ProcessID)
        ok = _k32.Process32NextW(snap, ctypes.byref(e))
    _k32.CloseHandle(snap)
    return pids


def main_window(pids):
    """Finestra principale di rekordbox (visibile e grande, non lo splash), o None."""
    if sys.platform != "win32" or not pids:
        return None
    found = []

    def check(hwnd, _):
        pid = wintypes.DWORD()
        _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and _u32.IsWindowVisible(hwnd):
            r = wintypes.RECT()
            _u32.GetWindowRect(hwnd, ctypes.byref(r))
            if r.right - r.left >= MAIN_WINDOW_MIN[0] and r.bottom - r.top >= MAIN_WINDOW_MIN[1]:
                found.append(hwnd)
                return False
        return True
    _u32.EnumWindows(_WNDENUMPROC(check), 0)
    return found[0] if found else None


class Rekordbox:
    """Stato di rekordbox per MergeFX+.  status: "spento" | "avvio" | "pronto" | "non trovato".

    poll() va chiamato ogni ~2 s (dal thread di servizio dell'audio): restituisce True quando rekordbox
    è appena diventato pronto (aperto ora o riaperto), cioè quando il cavo virtuale va (ri)aperto."""

    def __init__(self):
        self.path = find_rekordbox()
        self.status = "spento" if self.path else "non trovato"
        self._launched = None                  # quando lo ha aperto MergeFX+
        self._ready_at = None                  # quando sarà "pronto" (finestra vista + READY_DELAY_S)

    @property
    def waiting(self):
        """rekordbox si sta aprendo: il cavo virtuale deve aspettare."""
        return self.status == "avvio"

    def launch(self):
        """Apre rekordbox se non è già aperto (se è aperto e ha la finestra, è subito pronto)."""
        pids = rekordbox_pids()
        if pids:                               # già aperto: pronto, o in apertura (con lo stesso limite di attesa)
            self.status = "pronto" if main_window(pids) else "avvio"
            self._launched, self._ready_at = time.monotonic(), None
            return
        if not self.path:
            self.status = "non trovato"
            return
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:                                   # fuori dal job di MergeFX+: chiudendo MergeFX+ rekordbox resta aperto
            subprocess.Popen([self.path], cwd=os.path.dirname(self.path), creationflags=flags | 0x01000000)
        except OSError:
            try:
                subprocess.Popen([self.path], cwd=os.path.dirname(self.path), creationflags=flags)
            except OSError:
                self.status = "non trovato"
                return
        self._launched, self._ready_at, self.status = time.monotonic(), None, "avvio"

    def front(self):
        """Clic sulla spia: porta rekordbox in primo piano, o lo apre se è chiuso."""
        hwnd = main_window(rekordbox_pids())
        if hwnd:
            _u32.ShowWindow(hwnd, 9)                                   # SW_RESTORE
            _u32.SetForegroundWindow(hwnd)
        elif self.status in ("spento", "non trovato"):
            self.path = self.path or find_rekordbox()
            self.launch()

    def poll(self):
        pids = rekordbox_pids()
        now = time.monotonic()
        if not pids:
            if self.status != "avvio" or self._launched is None or now - self._launched > LAUNCH_TIMEOUT_S:
                self.status = "spento" if self.path else "non trovato"
                self._ready_at = None
            return False
        if self.status == "pronto":
            return False
        if self.status in ("spento", "non trovato"):                   # riaperto a mano: si aspetta che sia pronto
            self.status, self._launched, self._ready_at = "avvio", now, None
        if self._ready_at is None and main_window(pids):
            self._ready_at = now + READY_DELAY_S
        if (self._ready_at is not None and now >= self._ready_at) or \
                (self._launched is not None and now - self._launched > LAUNCH_TIMEOUT_S):
            self.status = "pronto"
            return True
        return False
