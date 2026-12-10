"""Mappatura della FLX6 per rekordbox: i tasti ON dei Merge FX diventano "abort Merge FX", così rekordbox non accende
il Merge FX vero (quei tasti li usa MergeFX+). Si installa da sola prima di aprire rekordbox: va scritta a rekordbox
chiuso, perché alla chiusura rekordbox riscrive il file. Le altre righe della mappatura utente restano com'erano."""
import os
from pathlib import Path

from fx_paths import APP_DIR, DATA_DIR

SOURCE = APP_DIR / "mapping" / "MergeFX+" / "DDJ-FLX6.midi.csv"
USER_DIR = (Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox6" / "MidiMappings") if os.environ.get("APPDATA") else None
STATUS = "unknown"           # "ok" | "installed" | "pending" (rekordbox era aperto) | "unavailable"


def _is_row(line):
    return bool(line.strip()) and not line.startswith(("@", "#"))


def _input(line):
    """Comando della FLX6 di una riga (quarta colonna, es. 942E)."""
    fields = line.split(",")
    return fields[3].strip().upper() if len(fields) > 3 else ""


def _read(path):
    raw = path.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    return text.splitlines(), bom, "\r\n" if "\r\n" in text else "\n"


def ensure(rekordbox_running):
    """Controlla e, se serve, installa la mappatura. Restituisce (e salva in STATUS) lo stato."""
    global STATUS
    STATUS = _ensure(rekordbox_running)
    return STATUS


def _ensure(rekordbox_running):
    if USER_DIR is None or not SOURCE.exists():
        return "unavailable"
    source, _, _ = _read(SOURCE)
    ours = [line for line in source if _is_row(line)]
    target = USER_DIR / "DDJ-FLX6.midi.csv"
    try:
        current, bom, nl = _read(target) if target.exists() else (None, False, "\n")
    except (OSError, UnicodeDecodeError):
        return "unavailable"
    if current is not None and all(row in current for row in ours):
        return "ok"
    if rekordbox_running:
        return "pending"                       # rekordbox riscriverebbe il file alla chiusura
    keys = {_input(row) for row in ours}
    if current is None:                         # nessuna mappatura utente: la nostra, con le sue intestazioni
        lines = [line for line in source if not _is_row(line)] + ours
    else:
        backup = DATA_DIR / "mapping-backup" / target.name
        if not backup.exists():                 # la prima volta: copia della mappatura dell'utente
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(target.read_bytes())
        lines = [line for line in current if not (_is_row(line) and _input(line) in keys)] + ours
    try:
        USER_DIR.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(("﻿" if bom else "").encode() + (nl.join(lines) + nl).encode("utf-8"))
        tmp.replace(target)
    except OSError:
        return "unavailable"
    return "installed"
