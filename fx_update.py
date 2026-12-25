"""Aggiornamenti dell'exe: all'avvio legge l'ultima Release su GitHub; se è più nuova, la GUI mostra UPDATE, che
scarica l'installer e lo avvia (aggiorna senza domande e riapre MergeFX+). Dai sorgenti si aggiorna con git."""
import json
import os
import subprocess
import tempfile
import threading
import urllib.request

from fx_version import VERSION

REPO = "kev1nl1u/MergeFXplus"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES = f"https://github.com/{REPO}/releases/latest"        # la pagina, da aprire nel browser
INSTALLER_SUFFIX = "-Setup.exe"


def version_tuple(v):
    """"v1.2.3" -> (1, 2, 3); le parti non numeriche contano 0."""
    parts = []
    for part in str(v).strip().lstrip("vV").replace("-", ".").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _get(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": f"MergeFX+/{VERSION}",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def latest(timeout=8):
    """Ultima Release più nuova di questa versione: {"version", "url" (installer), "page"}, oppure None."""
    data = json.loads(_get(LATEST, timeout))
    tag = data.get("tag_name") or ""
    if data.get("draft") or data.get("prerelease") or version_tuple(tag) <= version_tuple(VERSION):
        return None
    asset = next((a for a in data.get("assets", []) if a.get("name", "").endswith(INSTALLER_SUFFIX)), None)
    if asset is None:
        return None
    return {"version": tag.lstrip("vV"), "url": asset["browser_download_url"], "page": data.get("html_url", "")}


class Updater:
    """Controllo e download in thread (l'avvio non aspetta la rete).
    state: "idle" -> "available" -> "downloading" -> "ready" (installer scaricato in path) | "error"."""

    def __init__(self, enabled):
        self.info, self.state, self.error, self.path = None, "idle", "", None
        if enabled:
            threading.Thread(target=self._check, name="update-check", daemon=True).start()

    def _check(self):
        try:
            self.info = latest()
            if self.info:
                self.state = "available"
        except Exception:                       # niente rete o GitHub irraggiungibile: nessun avviso
            pass

    def download(self):
        if self.state != "available":
            return
        self.state = "downloading"
        threading.Thread(target=self._download, name="update-download", daemon=True).start()

    def _download(self):
        try:
            path = os.path.join(tempfile.gettempdir(), f"MergeFX+-{self.info['version']}{INSTALLER_SUFFIX}")
            data = _get(self.info["url"], 180)
            with open(path, "wb") as f:
                f.write(data)
            self.path, self.state = path, "ready"
        except Exception as e:
            self.state, self.error = "error", f"{type(e).__name__}: {e}"


def run_installer(path):
    """Installer senza domande: aggiorna e riapre MergeFX+ (vedi [Run] in packaging/MergeFX+.iss)."""
    subprocess.Popen([path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], close_fds=True)
