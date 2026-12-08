"""RMX Lite: trasforma la rotella Merge FX della DDJ-FLX6 in una "RMX-1000 lite".

Legge la rotella dalla FLX6 e, in base alla scena attiva, manda più CC con curve
personalizzate verso una porta virtuale (loopMIDI) che rekordbox mappa sugli effetti.

Uso:  python rmx_lite.py [config.toml] [--dry]
      --dry  stampa gli output invece di mandarli (per provare senza loopMIDI/rekordbox)
"""
import sys
import time
import tomllib
from pathlib import Path

from midi_io import mido, open_input, open_output


def interp(points, x):
    """Interpolazione lineare a tratti; points = [[x, y], ...] ordinati per x."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def on_threshold(points):
    """Posizione oltre la quale la curva smette di essere 0 (lo slot FX va acceso)."""
    th = 0.0
    for (_, y0), (x1, y1) in zip(points, points[1:]):
        if y0 == 0 and y1 == 0:
            th = x1
        else:
            break
    return th


class DryOutput:
    def send(self, msg):
        print("  ->", msg)


class RmxLite:
    def __init__(self, cfg, out):
        self.inp_cfg, self.out_cfg, self.beh = cfg["input"], cfg["output"], cfg["behaviour"]
        self.scenes = cfg["scene"]
        self.out = out
        self.och = self.out_cfg["channel"] - 1
        self.bipolar = self.beh["layout"] == "bipolar"
        self.knob = 0.5 if self.bipolar else 0.0
        self.msb = 0
        self.scene_idx = 0
        self.sent_cc = {}      # cc -> ultimo valore inviato
        self.fx_on = set()     # on_note attualmente "accese"
        self.gain = 1.0        # 1 = normale, scende a 0 durante il RELEASE
        self.release_start = None
        self.latched = False   # dopo il RELEASE resta muto finché la rotella non torna a riposo

    # ---------- input ----------
    def handle(self, msg):
        ic = self.inp_cfg
        if msg.type == "control_change" and msg.channel == ic["channel"] - 1:
            if msg.control == ic["knob_cc"]:
                if ic["mode"] == "relative":
                    delta = msg.value if msg.value < 64 else msg.value - 128
                    self.knob = min(1.0, max(0.0, self.knob + delta * ic["relative_step"]))
                elif ic["knob_lsb_cc"] >= 0:
                    self.msb = msg.value
                    return  # aspetta l'LSB
                else:
                    self.knob = msg.value / 127
                self.update()
            elif msg.control == ic["knob_lsb_cc"]:
                self.knob = ((self.msb << 7) | msg.value) / 16383
                self.update()
        elif msg.type == "note_on" and msg.velocity > 0 and msg.channel == ic["buttons_channel"] - 1:
            if msg.note == ic["scene_next_note"]:
                self.change_scene(+1)
            elif msg.note == ic["scene_prev_note"]:
                self.change_scene(-1)
            elif msg.note == ic["release_note"]:
                self.release()

    # ---------- logica ----------
    def side_positions(self):
        """Ritorna {'cw': x, 'ccw': x} con x 0..1 dopo la zona morta."""
        dz = self.beh["deadzone"]
        if self.bipolar:
            d = (self.knob - 0.5) * 2
            cw, ccw = max(0.0, d), max(0.0, -d)
        else:
            cw, ccw = self.knob, 0.0
        norm = lambda x: 0.0 if x <= dz else (x - dz) / (1 - dz)
        return {"cw": norm(cw), "ccw": norm(ccw)}

    def at_rest(self):
        pos = self.side_positions()
        return pos["cw"] == 0 and pos["ccw"] == 0

    def update(self):
        if self.latched:
            if not self.at_rest():
                return
            self.latched = False
        pos = self.side_positions()
        for o in self.scenes[self.scene_idx]["output"]:
            x = pos[o.get("side", "cw")]
            active = x > 0
            y = interp(o["points"], x) if active else 0.0
            if "steps" in o and active:
                n = o["steps"]
                y = round(y * (n - 1)) / (n - 1)
            self.send_cc(o["cc"], round(y * self.gain * 127))
            if "on_note" in o:
                self.set_fx(o["on_note"], x > on_threshold(o["points"]) and self.gain > 0)

    def send_cc(self, cc, value):
        if self.sent_cc.get(cc) != value:
            self.sent_cc[cc] = value
            self.out.send(mido.Message("control_change", channel=self.och, control=cc, value=value))

    def press(self, note):
        self.out.send(mido.Message("note_on", channel=self.och, note=note, velocity=127))
        self.out.send(mido.Message("note_off", channel=self.och, note=note, velocity=0))

    def set_fx(self, note, on):
        """Mappato su FXx-yOnMomentary: note_on = acceso, note_off = spento (niente toggle)."""
        if on and note not in self.fx_on:
            self.fx_on.add(note)
            self.out.send(mido.Message("note_on", channel=self.och, note=note, velocity=127))
        elif not on and note in self.fx_on:
            self.fx_on.discard(note)
            self.out.send(mido.Message("note_off", channel=self.och, note=note, velocity=0))

    def all_off(self):
        for o in self.scenes[self.scene_idx]["output"]:
            self.send_cc(o["cc"], 0)
        for note in list(self.fx_on):
            self.set_fx(note, False)

    def change_scene(self, step):
        self.all_off()
        self.scene_idx = (self.scene_idx + step) % len(self.scenes)
        print(f"Scena: {self.scenes[self.scene_idx]['name']}")
        self.update()

    def release(self):
        if self.release_start is None and not self.latched:
            print("RELEASE")
            if self.beh["release_out_note"] >= 0:
                self.press(self.beh["release_out_note"])
            self.release_start = time.monotonic()

    def tick(self):
        """Chiamato in loop: gestisce la dissolvenza del RELEASE."""
        if self.release_start is None:
            return
        t = (time.monotonic() - self.release_start) * 1000 / max(1, self.beh["release_ms"])
        self.gain = max(0.0, 1.0 - t)
        self.update()
        if self.gain == 0:
            self.all_off()
            self.release_start = None
            self.gain = 1.0
            if self.inp_cfg["mode"] == "relative":
                self.knob = 0.5 if self.bipolar else 0.0  # encoder infinito: si riparte da zero
            else:
                self.latched = not self.at_rest()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry" in sys.argv
    cfg_path = Path(args[0]) if args else Path(__file__).with_name("config.toml")
    cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8"))

    inp = open_input(cfg["input"]["port"])
    out = DryOutput() if dry else open_output(cfg["output"]["port"])
    rmx = RmxLite(cfg, out)
    print(f"RMX Lite attivo: {inp.name} -> {'DRY' if dry else cfg['output']['port']}")
    print(f"Scena: {rmx.scenes[0]['name']}   (Ctrl+C per uscire)")
    try:
        while True:
            for msg in inp.iter_pending():
                rmx.handle(msg)
            rmx.tick()
            time.sleep(0.001)
    except KeyboardInterrupt:
        rmx.all_off()
        print("\nFine.")
    finally:
        inp.close()
        if not dry:
            out.close()


if __name__ == "__main__":
    main()
