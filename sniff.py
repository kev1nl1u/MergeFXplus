"""Mostra i messaggi MIDI in arrivo dalla FLX6, per scoprire cosa manda la rotella Merge FX.

Uso:  python sniff.py            (porta che contiene "FLX6")
      python sniff.py "altro"    (altra porta)

Gira la rotella Merge FX, premi i tasti che ti interessano e annota channel / control / note.
I messaggi CC ripetuti dallo stesso controllo vengono riassunti su una riga.
"""
import sys
import time
from pathlib import Path

from midi_io import mido, open_input

wanted = sys.argv[1] if len(sys.argv) > 1 else "FLX6"
print("Input disponibili:", mido.get_input_names())
port = open_input(wanted)
print(f"In ascolto su '{port.name}' - Ctrl+C per uscire\n")

log = open(Path(__file__).with_name("sniff.log"), "w", encoding="utf-8", buffering=1)
last_key = None
try:
    while True:
        for msg in port.iter_pending():
            log.write(f"{time.strftime('%H:%M:%S')} {msg}\n")
            if msg.type == "control_change":
                key = ("cc", msg.channel, msg.control)
                line = f"CC   ch={msg.channel + 1:<2} control={msg.control:<3} value={msg.value}"
            elif msg.type in ("note_on", "note_off"):
                key = None
                line = f"NOTE ch={msg.channel + 1:<2} note={msg.note:<3} vel={msg.velocity} ({msg.type})"
            else:
                key = None
                line = str(msg)
            if key is not None and key == last_key:
                print("\r" + line + "   ", end="", flush=True)
            else:
                print("\n" + line, end="", flush=True)
            last_key = key
        time.sleep(0.001)
except KeyboardInterrupt:
    print("\nFine.")
finally:
    port.close()
