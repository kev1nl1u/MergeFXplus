r"""Prova dell'installer (la esegue GitHub Actions): installa MergeFX+, apre il driver come fa rekordbox, reinstalla
mentre è in uso, disinstalla.  Su un PC con MergeFX+ installato alla fine lo toglie.

    python packaging/test_installer.py dist\installer\MergeFX+-1.2.3-Setup.exe
"""
import ctypes
import os
import shutil
import subprocess
import sys
import time
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "driver")]
import fx_asio  # noqa: E402
from test_driver import CLSID, Host, check  # noqa: E402

APP = Path(os.environ["ProgramFiles"]) / "MergeFX+"
k32, ole32 = ctypes.windll.kernel32, ctypes.windll.ole32


def done(text):
    print("ok  ", text, flush=True)


def silent(exe):
    code = subprocess.run([exe, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=300).returncode
    check(code == 0, f"{exe}: exit code {code}")


def registry(key, name):
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
        return winreg.QueryValueEx(k, name)[0]


def wait(condition, seconds, what):
    end = time.monotonic() + seconds
    while not condition():
        check(time.monotonic() < end, what)
        time.sleep(0.2)


def app_open():
    mutex = k32.OpenMutexW(0x00100000, False, "kev1nl1u.MergeFX+")             # vedi single_instance() in MergeFX+.py
    return bool(mutex and k32.CloseHandle(mutex))


def app_opened(who):
    """MergeFX+ si è aperta da sola; poi la chiude."""
    wait(app_open, 60, f"MergeFX+ not opened by {who}")
    subprocess.run(["taskkill", "/F", "/IM", "MergeFX+.exe"], capture_output=True)
    wait(lambda: not app_open(), 10, "MergeFX+ still open")


def main(setup):
    silent(setup)
    app_opened("the installer")
    done("installed")

    check(fx_asio.installed(), "driver not in the ASIO list")
    clsid = registry(r"SOFTWARE\ASIO\MergeFX+", "CLSID")                       # come JUCE: dal registro al driver
    dll = Path(registry(rf"SOFTWARE\Classes\CLSID\{clsid}\InprocServer32", None))
    obj, iid = ctypes.c_void_p(), ctypes.create_string_buffer(16)
    check(ole32.CLSIDFromString(clsid, iid) == 0 and iid.raw == CLSID, f"CLSID {clsid}")
    ole32.CoInitialize(None)
    check(ole32.CoCreateInstance(iid, None, 1, iid, ctypes.byref(obj)) == 0, "CoCreateInstance")
    rekordbox = Host(obj)
    rekordbox.open_device()
    rekordbox.open(256)
    app_opened("the driver")
    done("rekordbox opens the driver, the driver opens MergeFX+")

    old = dll.parent.with_name("00000000")                                     # un driver di prima, ancora caricato
    shutil.copytree(dll.parent, old)
    loaded = ctypes.WinDLL(str(old / dll.name))
    silent(setup)
    app_opened("the installer")
    n = rekordbox.switches
    time.sleep(0.5)
    check(rekordbox.switches > n and old.exists(), "the driver in use stopped")
    done("updates while rekordbox is using the driver")

    rekordbox.close()
    rekordbox.release()
    ole32.CoUninitialize()
    k32.FreeLibrary(ctypes.c_void_p(loaded._handle))
    shutil.rmtree(old)
    silent(APP / "unins000.exe")
    wait(lambda: not APP.exists(), 15, f"{APP} still there")
    check(not fx_asio.installed(), "driver still in the ASIO list")
    try:
        registry(rf"SOFTWARE\Classes\CLSID\{clsid}", None)
        check(False, "CLSID still in the registry")
    except FileNotFoundError:
        done("uninstalled, nothing left")
    print("OK")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
