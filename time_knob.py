"""Time Knob: rotella Merge FX DESTRA della FLX6 = knob TIME stile DJM.

Agisce sull'unità Beat FX che stai usando: segue l'ultima sezione FX toccata sulla FLX6
(FX1 = sezione sinistra, FX2 = sezione destra). Si parte da FX1.
  - rotella Merge FX dx      -> FXn Adjust Time (a sinistra accorcia)
  - tasto SELEZIONE Merge dx -> "snap": time al minimo in un colpo
  - l'effetto si accende con il normale tasto ON della sezione Beat FX (come sul DJM)
  - NON premere il tasto ON del Merge FX destro (attiverebbe il Merge FX su quella rotella)

Uso:  python time_knob.py [--dry]
"""
import sys
import time

from midi_io import mido, open_input, open_output

KNOB_CH, KNOB_CC, SNAP_NOTE = 5, 8, 47   # Merge FX destro: canale 6 (0-based 5), CC 8, nota 47
FX_CH = {4: 1, 5: 2}                     # canale FLX6 (0-based) -> unità FX (FX1 = ch5, FX2 = ch6)
MERGE_NOTES = range(0x2A, 0x32)          # tasti/led Merge FX (stessi canali delle sezioni FX): ignorati
MERGE_CCS = {0x08, 0x28}                 # rotelle Merge FX: ignorate per la scelta dell'unità
OUT_CH = 0
OUT_CC = {1: 30, 2: 31}                  # RMX-Lite: CC 30 -> FX1AdjustTime, CC 31 -> FX2AdjustTime
SPEED = 1                                # moltiplicatore della rotella
SNAP_MSGS = 80                           # scatti "tutto a sinistra" mandati dallo snap


class Dry:
    def send(self, m):
        print("  ->", m)

    def close(self):
        pass


def delta(v):
    """Encoder relativo FLX6: 1..63 = destra, 65..127 = sinistra."""
    return v if v < 64 else v - 128


def enc(d):
    d = max(-63, min(63, d))
    return d if d >= 0 else d + 128


def fx_touched(m):
    """Se il messaggio viene da un controllo della sezione Beat FX, ritorna l'unità (1/2)."""
    if m.channel not in FX_CH:
        return None
    if m.type == "note_on" and m.velocity and m.note not in MERGE_NOTES:
        return FX_CH[m.channel]
    if m.type == "control_change" and m.control not in MERGE_CCS:
        return FX_CH[m.channel]
    return None


class TimeKnob:
    def __init__(self, out):
        self.out, self.unit = out, 1

    def time_cc(self, d):
        self.out.send(mido.Message("control_change", channel=OUT_CH, control=OUT_CC[self.unit], value=enc(d)))

    def handle(self, m):
        if m.type == "control_change" and m.channel == KNOB_CH and m.control == KNOB_CC:
            self.time_cc(delta(m.value) * SPEED)
        elif m.type == "note_on" and m.velocity and m.channel == KNOB_CH and m.note == SNAP_NOTE:
            for _ in range(SNAP_MSGS):
                self.time_cc(-63)
            print(f"SNAP FX{self.unit} -> time minimo")
        else:
            u = fx_touched(m)
            if u and u != self.unit:
                self.unit = u
                print(f"TIME -> FX{u}")


def main():
    dry = "--dry" in sys.argv
    inp = open_input("FLX6")
    out = Dry() if dry else open_output("RMX-Lite")
    tk = TimeKnob(out)
    print(f"Time Knob attivo: {inp.name} -> {'DRY' if dry else 'RMX-Lite'}   TIME -> FX1   (Ctrl+C per uscire)")
    try:
        while True:
            for m in inp.iter_pending():
                tk.handle(m)
            time.sleep(0.001)
    except KeyboardInterrupt:
        print("\nFine.")
    finally:
        inp.close()
        out.close()


if __name__ == "__main__":
    main()
