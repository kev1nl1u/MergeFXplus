r"""Prova del driver MergeFX+ senza rekordbox (la esegue anche GitHub Actions).

    python driver/test_driver.py build\driver\Release\mergefx_asio.dll

Un finto programma JUCE, come rekordbox, carica la DLL e fa le stesse chiamate nello stesso ordine
(juce_ASIO_windows.cpp); un secondo processo fa la parte dell'app, con fx_asio e con le raffiche di una scheda audio.
"""
import ctypes
import faulthandler
import json
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fx_asio  # noqa: E402

CLSID = uuid.UUID("93881513-DEF2-4BF4-8587-8D7DB1025985").bytes_le
IID_FACTORY = uuid.UUID("00000001-0000-0000-C000-000000000046").bytes_le
RATE, WRAP = 44100, 1 << 20                  # il segnale di prova è un contatore: frame % WRAP / WRAP, esatto in float32
c_long, c_double, c_void_p, byref = ctypes.c_long, ctypes.c_double, ctypes.c_void_p, ctypes.byref
SWITCH = ctypes.CFUNCTYPE(None, c_long, c_long)

# posto di ogni metodo nella tabella (prima ci sono i 3 di IUnknown) e argomenti dopo "this"
METHODS = {name: (3 + i, args) for i, (name, args) in enumerate([
    ("init", [c_void_p]), ("getDriverName", [c_void_p]), ("getDriverVersion", []), ("getErrorMessage", [c_void_p]),
    ("start", []), ("stop", []), ("getChannels", [c_void_p] * 2), ("getLatencies", [c_void_p] * 2),
    ("getBufferSize", [c_void_p] * 4), ("canSampleRate", [c_double]), ("getSampleRate", [c_void_p]),
    ("setSampleRate", [c_double]), ("getClockSources", [c_void_p] * 2), ("setClockSource", [c_long]),
    ("getSamplePosition", [c_void_p] * 2), ("getChannelInfo", [c_void_p]),
    ("createBuffers", [c_void_p, c_long, c_long, c_void_p]), ("disposeBuffers", []), ("controlPanel", []),
    ("future", [c_long, c_void_p]), ("outputReady", [])])}
METHODS |= {"QueryInterface": (0, [c_void_p] * 2), "AddRef": (1, []), "Release": (2, [])}


class BufferInfo(ctypes.Structure):
    _pack_ = 4
    _fields_ = [("is_input", c_long), ("channel", c_long), ("buffers", c_void_p * 2)]


class ChannelInfo(ctypes.Structure):
    _pack_ = 4
    _fields_ = [("channel", c_long), ("is_input", c_long), ("active", c_long), ("group", c_long), ("type", c_long),
                ("name", ctypes.c_char * 32)]


class Callbacks(ctypes.Structure):
    _pack_ = 4
    _fields_ = [("buffer_switch", c_void_p), ("rate_changed", c_void_p), ("message", c_void_p),
                ("time_info", c_void_p)]


def method(obj, index, args):
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(c_long, c_void_p, *args)(table[index])


def new_driver(dll):
    """Un driver dalla DLL, senza bisogno che sia installata."""
    factory, obj = c_void_p(), c_void_p()
    dll.DllGetClassObject.argtypes = [ctypes.c_char_p, ctypes.c_char_p, c_void_p]
    check(dll.DllGetClassObject(CLSID, IID_FACTORY, byref(factory)) == 0, "DllGetClassObject")
    create = method(factory, 3, [c_void_p, ctypes.c_char_p, c_void_p])
    check(create(factory, None, CLSID, byref(obj)) == 0 and obj, "CreateInstance")
    return obj


class Host:
    """rekordbox in piccolo: JUCE riempie il blocco dentro buffer_switch(), con un lock preso, poi outputReady()."""

    def __init__(self, obj):
        self.obj = obj
        self.lock = threading.Lock()          # callbackLock di JUCE
        self.started = self.playing = False   # isStarted; c'è un audio callback
        self.frames = self.switches = self.last = 0
        self.called = threading.Event()
        self.slow = 0.0                       # rekordbox in ritardo: durata in più del prossimo blocco
        self.halves = None
        self._switch = SWITCH(self._buffer_switch)
        self._callbacks = Callbacks(ctypes.cast(self._switch, c_void_p), None, None, None)

    def __getattr__(self, name):
        index, args = METHODS[name]
        f = method(self.obj, index, args)
        setattr(self, name, lambda *a: f(self.obj, *a))
        return getattr(self, name)

    def _buffer_switch(self, half, direct):
        self.switches += 1
        if self.started:
            with self.lock:
                time.sleep(self.slow)
                self.slow = 0.0
                if self.playing:
                    n = self.halves[half][0].size
                    x = ((self.frames + np.arange(n)) % WRAP / WRAP).astype(np.float32)
                    for c, a in enumerate(self.halves[half]):   # canali tutti diversi
                        a[:] = x * (1, -1, 0.5, -0.5)[c]
                    self.frames += n
                else:
                    for a in self.halves[half]:
                        a[:] = 0
        self.outputReady()
        self.called.set()

    def longs(self, name, n):
        v = [c_long() for _ in range(n)]
        check(getattr(self, name)(*[byref(x) for x in v]) == 0, name)
        return [x.value for x in v]

    def create(self, channels, block):
        infos = (BufferInfo * channels)(*[BufferInfo(0, c) for c in range(channels)])
        self.halves = None
        if self.createBuffers(infos, channels, block, byref(self._callbacks)):
            return False
        self.halves = [[np.ctypeslib.as_array((ctypes.c_float * block).from_address(i.buffers[h])) for i in infos]
                       for h in range(2)]
        return True

    def open_device(self):
        """JUCE openDevice(): la prima volta che si sceglie il driver, con un avvio di prova di 80 ms."""
        name = ctypes.create_string_buffer(256)
        check(self.init(None) == 1, "init")
        self.getDriverName(name)
        check(name.value == b"MergeFX+", "name")
        check(self.longs("getChannels", 2) == [0, 4], "0 inputs, 4 outputs")
        low, high, self.preferred, step = self.longs("getBufferSize", 4)
        check((low, high, self.preferred, step) == (64, 512, 256, -1), "block sizes")
        self.outputReady()
        check(self.create(2, self.preferred), "createBuffers (trial)")
        check(self.start() == 0, "start (trial)")
        time.sleep(0.08)
        check(self.stop() == 0, "stop (trial)")
        check(self.disposeBuffers() == 0, "disposeBuffers (trial)")

    def open(self, block):
        """JUCE open(): restituisce il blocco usato."""
        rates = [r for r in (8000, 11025, 16000, 22050, 32000, 44100, 48000, 88200, 96000, 176400, 192000)
                 if self.canSampleRate(float(r)) == 0]
        check(rates == [RATE], "only 44100 Hz")
        clock, count, rate = ctypes.create_string_buffer(48 * 32), c_long(32), c_double()
        check(self.getClockSources(clock, byref(count)) == 0 and count.value == 1, "one clock")
        check(self.getSampleRate(byref(rate)) == 0 and rate.value == RATE, "sample rate")
        low, high, preferred, _ = self.longs("getBufferSize", 4)
        block = block if low <= block <= high else preferred
        self.future(0x24042012, None)
        self.disposeBuffers()
        check(self.create(4, block), "createBuffers")
        for c, wanted in enumerate((b"Master L", b"Master R", b"Headphones L", b"Headphones R")):
            info = ChannelInfo(channel=c, is_input=0)
            check(self.getChannelInfo(byref(info)) == 0 and info.name == wanted and info.type == 19 and info.active,
                  "channel " + wanted.decode())
        check(block < self.longs("getLatencies", 2)[1] < RATE // 5, "latency")
        self.called.clear()
        check(self.start() == 0, "start")
        check(self.called.wait(3), "first block within 3 s")
        self.started = self.playing = True
        return block

    def close(self):
        """JUCE close(): stop() con il lock preso, mentre il callback magari lo sta aspettando. Durata in secondi."""
        with self.lock:
            self.playing = False
        t = time.perf_counter()
        with self.lock:
            self.started = False
            time.sleep(0.02)
            check(self.stop() == 0, "stop")
            time.sleep(0.01)
            check(self.disposeBuffers() == 0, "disposeBuffers")
            time.sleep(0.01)
        return time.perf_counter() - t

    def release(self):
        check(self.Release() == 0, "Release")


def check(ok, what):
    if not ok:
        raise AssertionError(what)


def app(seconds, mode):
    """La parte dell'app, in un altro processo: legge a blocchi di 128 con le raffiche di WASAPI condiviso (10 ms)."""
    driver = fx_asio.Driver()
    end = time.monotonic() + 5
    while driver.away() > 1 and time.monotonic() < end:
        time.sleep(0.05)
    r = {"alive": driver.away() < 1, "rate": driver.rate, "block": driver.block, "blocks": 0, "late": 0}
    target, parts = 640, []
    driver.attach(target, 441)
    while driver.ready < target and time.monotonic() < end:
        time.sleep(0.001)
    r["filled"] = driver.ready
    t0, asked = time.perf_counter(), 0
    while (t := time.perf_counter() - t0) < seconds:
        while asked + 128 <= (int(t * 100) + 1) * RATE // 100:
            x = driver.take(128, 0.005)
            if x is None:
                r["late"] += 1
                break
            asked += 128
            parts.append(x)
        time.sleep(0.001)
    r["seconds"] = t
    if mode == "crash":                       # senza salutare: il driver deve accorgersene da solo
        print(json.dumps(r), flush=True)
        import os
        os._exit(0)
    driver.detach()
    x = np.concatenate(parts).astype(np.float64)
    n = np.round(x[:, 0] * WRAP).astype(np.int64)
    r["blocks"] = len(parts)
    r["gaps"] = int(np.count_nonzero(np.diff(n) % WRAP != 1))
    r["channels"] = bool(np.array_equal(x, x[:, :1] * [1, -1, 0.5, -0.5]))
    print(json.dumps(r), flush=True)


def with_app(seconds, mode=""):
    p = subprocess.run([sys.executable, __file__, "--app", str(seconds), mode], capture_output=True, text=True,
                       timeout=60)
    check(p.returncode == 0, f"app process: {p.returncode} {p.stderr}")
    return json.loads(p.stdout)


def on_time(r):
    """Quasi nessun blocco in ritardo: le macchine di GitHub ogni tanto si fermano un attimo."""
    return r["late"] <= r["blocks"] // 20


def speed(host, block, seconds):
    """Velocità del driver rispetto al tempo vero."""
    n, t = host.switches, time.perf_counter()
    time.sleep(seconds)
    return (host.switches - n) * block / RATE / (time.perf_counter() - t)


def main(path):
    faulthandler.dump_traceback_later(120, exit=True)
    dll = ctypes.WinDLL(str(Path(path).resolve()))

    def done(text):
        print("ok  ", text, flush=True)

    host = Host(new_driver(dll))
    host.open_device()
    done("rekordbox chooses the driver")
    check(host.open(1024) == 256, "too large a block: the preferred one")
    done("opens it (4 outputs, 44100 Hz, 256 frames)")

    v = speed(host, 256, 2)
    check(0.85 < v < 1.1, f"without the app: {v:.3f}x real time")
    done(f"without the app it runs on its own: {v:.3f}x real time")

    r = with_app(4)
    check(r["alive"] and r["rate"] == RATE and r["block"] == 256, f"app: {r}")
    check(r["filled"] >= 640, f"filled: {r}")
    check(r["channels"] and r["gaps"] == 0, f"sound changed on the way: {r}")
    check(on_time(r), f"late blocks: {r}")
    done(f"with the app: {r['blocks']} blocks, {r['late']} late, no gaps")

    r = with_app(1, "crash")
    v = speed(host, 256, 2)
    check(0.8 < v < 1.1, f"after an app crash: {v:.3f}x real time")
    done(f"the app disappears: it goes on alone, {v:.3f}x real time")

    t = host.close()
    check(t < 0.6, f"close took {t:.2f} s")
    done(f"closes in {t * 1000:.0f} ms")
    for block in (64, 128, 512):
        check(host.open(block) == block, f"{block} frames")
        r = with_app(1.5)
        check(r["block"] == block and r["gaps"] == 0 and on_time(r), f"{block} frames: {r}")
        host.close()
    done("reopens with 64, 128 and 512 frames")

    host.open(256)                            # stop() mentre il callback è fermo ad aspettare: niente blocchi, niente crash
    host.slow = 0.6
    time.sleep(0.05)
    t0 = time.perf_counter()
    host.stop()
    t = time.perf_counter() - t0
    check(t < 0.5, f"stop() with a busy callback took {t:.2f} s")
    host.disposeBuffers()
    host.started = False
    done(f"stop() doesn't wait for a busy callback ({t * 1000:.0f} ms)")

    second = Host(new_driver(dll))            # impostazioni audio: JUCE può crearne un altro prima di lasciare il primo
    host.open(256)
    second.open_device()
    second.open(256)
    r = with_app(1.5)
    check(r["gaps"] == 0 and on_time(r) and r["channels"], f"two at once: {r}")
    second.close()
    second.release()
    r = with_app(1.5)
    check(r["alive"] and r["gaps"] == 0 and on_time(r), f"back to the first: {r}")
    done("two at once: the last one started plays, then back to the first")

    host.playing = host.started = False       # lasciato senza stop()
    host.release()
    end = time.monotonic() + 2
    while dll.DllCanUnloadNow() and time.monotonic() < end:
        time.sleep(0.02)
    check(dll.DllCanUnloadNow() == 0, "everything released")
    done("released")
    print("OK")


if __name__ == "__main__":
    if sys.argv[1] == "--app":
        app(float(sys.argv[2]), sys.argv[3])
    else:
        main(sys.argv[1])
