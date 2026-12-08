"""Setup comune MIDI: mido con backend pygame (portmidi), compatibile con Python 3.13 su Windows."""
import os
import warnings

os.environ.setdefault("MIDO_BACKEND", "mido.backends.pygame")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
warnings.filterwarnings("ignore", category=UserWarning, module="pygame")

import mido  # noqa: E402


def find_port(names, wanted, kind):
    """Restituisce il primo nome porta che contiene `wanted` (case-insensitive)."""
    for n in names:
        if wanted.lower() in n.lower():
            return n
    raise SystemExit(
        f"Porta {kind} contenente '{wanted}' non trovata.\nDisponibili: {names}"
    )


def open_input(wanted):
    return mido.open_input(find_port(mido.get_input_names(), wanted, "input"))


def open_output(wanted):
    return mido.open_output(find_port(mido.get_output_names(), wanted, "output"))
