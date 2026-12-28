# MergeFX+

DJM-style effects on the **Merge FX** knobs of the **Pioneer DDJ-FLX6**, for **rekordbox**, without modifying
rekordbox: an external Python program reads the controller over MIDI and processes rekordbox's audio.

![MergeFX+: ECHO (Beat FX) for the build-up on FX 1, DUB ECHO (Send FX) tail on FX 2](docs/screenshot-timefx.png)

Each Merge FX knob becomes an effect section with two modes:

- **TIME FX**: effects aligned with the **DJM-A9 / DJM-V10** mixers (ranges, controls, names), on the master.
  **ECHO** and **DELAY** like the Beat FX (TIME 1–4000 ms or BEAT 1/16–16, FX FREQUENCY bands), including the
  ultra-short ≈1 ms time behind the metallic, "robotic" build-up sound of Tiësto / Garrix, which rekordbox can't do
  (its echo stops at 10 ms); **DUB ECHO** like the V10 Send FX; **FILTER** like the Color FX, but on the whole master.
- **X-PAD**: like the RMX-1000 X-PAD: ROLL of the master and KICK / SNARE / CLAP / HI-HAT in time while you hold ON
  (the tempo is detected from the master: rekordbox doesn't send its BPM).

**Download**: the Windows installer is on the [Releases](https://github.com/kev1nl1u/MergeFXplus/releases) page
(`MergeFX+-x.y.z-Setup.exe`). Python, the libraries and the audio driver for rekordbox are included, and MergeFX+
updates itself.

---

## Contents
- [How to use](#how-to-use)
  - [1. Install (once)](#1-install-once)
  - [2. Start](#2-start)
  - [3. The window](#3-the-window)
  - [4. Playing the effects from the FLX6](#4-playing-the-effects-from-the-flx6)
  - [5. The "Garrix" build-up](#5-the-garrix-build-up)
  - [6. X-PAD](#6-x-pad)
  - [7. Tempo (BPM)](#7-tempo-bpm)
  - [8. Overlay](#8-overlay)
  - [9. Updates](#9-updates)
- [Why an external program](#why-an-external-program)
  - [The MergeFX+ audio driver](#the-mergefx-audio-driver)
- [TIME FX mode in detail](#time-fx-mode-in-detail)
- [X-PAD mode in detail](#x-pad-mode-in-detail)
- [Installation](#installation)
- [Usage and command line](#usage-and-command-line)
- [Parameters](#parameters)
- [Adding an effect](#adding-an-effect)
- [Lightweight](#lightweight)
- [Other tools (paused)](#other-tools-paused)
- [What we found out](#what-we-found-out)
- [Troubleshooting](#troubleshooting)
- [Building and releasing](#building-and-releasing)
- [Repository layout](#repository-layout)
- [Roadmap](#roadmap)

---

## How to use

### 1. Install (once)
1. Run **`MergeFX+-x.y.z-Setup.exe`** from the [Releases](https://github.com/kev1nl1u/MergeFXplus/releases) page
   (Windows 11 24H2 or later). Everything is inside, including the audio driver that adds **MergeFX+** to rekordbox's
   audio devices: nothing else to install, and no need to restart Windows.
2. **rekordbox → Preferences → Audio**: audio device **MergeFX+**, Master Output **1/2**, Headphones Output **3/4**.
   If rekordbox was open during the installation, close and reopen it first.

The FLX6 mapping (Merge FX ON buttons = "abort Merge FX", so rekordbox never turns its own Merge FX on) installs
itself the first time MergeFX+ opens rekordbox. Details, and running from the sources: [Installation](#installation).

```
rekordbox ──(audio device "MergeFX+": master 1/2, headphones 3/4)──► MergeFX+
                                                                         │
     DDJ-FLX6 master 1/2 (with the effects) and headphones 3/4 (CUE) ◄───┤  (or PC audio)
     DDJ-FLX6 ──(MIDI: Merge FX knobs/buttons)───────────────────────────┘
```

### 2. Start
Start **MergeFX+** (Start menu or desktop; from the sources: `MergeFX+.bat`). A startup screen shows the loading steps,
and **rekordbox opens too** if it isn't already running. It works the other way round as well: open rekordbox, and its
MergeFX+ audio device opens MergeFX+. The audio starts by itself as soon as both are open.

![Startup screen](docs/screenshot-startup.png)

### 3. The window
Two sections, like the Beat FX section of a DJM: **FX 1** = **left** Merge FX knob, **FX 2** = **right** one.

- **Top bar**: **REKORDBOX** light (click = open it or bring it to the front), **MIDI** light (FLX6 connected; it
  flashes at every command; click = reconnect), **AUDIO** light (output and latency; click = restart the audio) and
  the **OUTPUT** choice: **DDJ-FLX6** or **PC AUDIO**.
- **MODE** (drop-down, per section): **TIME FX** or **X-PAD**. Mix them as you like, e.g. TIME FX on one knob and
  X-PAD on the other.
- **Screen**: the effect and its family on the DJM (BEAT FX, SEND FX, COLOR FX), state (ON / OFF / RELEASE / TAIL),
  TIME and LEVEL/DEPTH, the BEAT buttons with the BPM, FX FREQUENCY or TONE.
- **EFFECT**: ECHO, DELAY, DUB ECHO, FILTER. **RELEASE FX**: what happens when you switch the effect off.
- **Knobs** (named as on the DJM) and the big **ON/OFF** button, lit red when the effect is on.
- **Bottom**: IN/OUT meters, the **OVERLAY** button, buffer counters and a line with the controls of the selected
  effects, hints (hover over anything) and errors.

Everything you choose (modes, effects, release, bands, tone, X-PAD sounds, output, window position) is saved.

### 4. Playing the effects from the FLX6
In TIME FX mode the Merge FX controls work like the Beat FX section of a DJM:

| FLX6 control | Function | In the window |
|---|---|---|
| Merge FX knob | **LEVEL/DEPTH** (FILTER: COLOR; DUB ECHO: SIZE/FEEDBACK) | right knob / bar on the screen (drag, click or mouse wheel) |
| SHIFT + knob | **TIME**, free in ms (1 turn = whole range; FILTER: resonance) | left knob |
| Merge FX SELECT button | **BEAT ▶**: next beat fraction (1/16 … 16) | BEAT buttons on the screen |
| SHIFT + SELECT | **BEAT ◀** (ECHO / DELAY: from 1/16 straight to **1 ms**) | **1ms** button |
| Merge FX ON button | **ON/OFF**; LEVEL/DEPTH stays where it is. DUB ECHO: **tap** = send open/closed, **hold** = send while pressed | ON/OFF button |

Quick tips:
- **ECHO**: the DJM echo, from 1 ms (metallic comb) to 4000 ms or BEAT 1/16–16 (from the master's BPM).
- **DELAY**: one single repeat; at very short times a comb sound that glides when you turn the TIME.
- **DUB ECHO**: open the send for a moment and the repeats keep going over the track, which goes on clean.
  Knob left = shorter tail; **TONE** on the screen = darker or brighter repeats.
- **FILTER**: COLOR right = high-pass (empties the lows in a build-up), left = low-pass, center = off (with a small
  detent, so you find it again easily).
- **FX FREQUENCY** (ECHO, DELAY): on the screen, the effect only works on the lit bands (LOW / MID / HI); e.g. turn
  LOW off to leave the kick alone.

### 5. The "Garrix" build-up
Measured on four build-ups of the DJ mix *Martin Garrix Presents IDEM at RAI Amsterdam* (tracks 07, 12, 19, 21):
he always makes the same move, in the last 1–2 bars before the drop.

1. ECHO at BEAT **1/16** (29 ms on the DJM; from 1 ms one press of SELECT), LEVEL/DEPTH ~25–30%, **ON**
   (0.5–2 s before step 2).
2. **SHIFT + SELECT** → TIME **1 ms** at once, like him (to go down slowly 29 → 28 → 27 … → 1, as in his track 07:
   SHIFT + knob to the left), and hold it for 1–3 s, until the drop.
3. While the tension rises you can turn the knob up: in his build-ups it stays between **20 and 50%** (above that it
   gets more "robotic").
4. At the drop (in the gap right before it) press **ON** → off at once: RELEASE FX = **CUT** (with REVERB or
   TAIL the echo rings on).

Optional: FX FREQUENCY without LOW, to leave the kick alone.

### 6. X-PAD
Like the RMX-1000 X-PAD: while you hold ON (or a PAD in the window) the chosen sound plays in time with the track.

![X-PAD on FX 2, FILTER on FX 1](docs/screenshot-xpad.png)

| FLX6 control | Function |
|---|---|
| Merge FX knob | division: 16 → 8 → 4 → 2 → 1 → 1/2 → 1/4 → 1/8 → 1/16 → 1/32 beat |
| SHIFT + knob | drum volume; for the ROLL, like the DJM LEVEL/DEPTH, how much it covers the track |
| SELECT (SHIFT + SELECT) | sound: ROLL → KICK → SNARE → CLAP → HI-HAT (backwards) |
| ON **held** | play |

**Snare roll for a build-up**: SNARE at 1/4, hold ON and turn the knob while the tension rises: 1/4 → 1/8 → 1/16 →
1/32, then let go on the drop.

### 7. Tempo (BPM)
MergeFX+ finds the tempo by itself from the master (kick energy). The BPM is on the screen; on the X-PAD there are also
4 lights that count 1 → 2 → 3 → 4 in time with what you hear. If it gets it wrong: **TAP** (tap in time at least
3 times), **× 2 / ÷ 2** (it found half or double), **½** (lights on the offbeat). On the BPM: **mouse wheel** = ±0.1,
**right-click** = type them (MAN); **AUTO** goes back to detection. Details in [X-PAD mode in detail](#x-pad-mode-in-detail).

### 8. Overlay
When MergeFX+ is minimized or covered (e.g. by rekordbox full screen), a small always-on-top window shows FX 1 and
FX 2: effect, BEAT or TIME, LEVEL, state, BPM and beat lights. It never takes the focus (keyboard and mouse stay with
rekordbox). **Drag** it anywhere (position saved), **double-click** = reopen MergeFX+, **right-click** = hide it until
you go back to MergeFX+. The **OVERLAY** button in the panel turns it on or off.

![Overlay](docs/screenshot-overlay.png)

### 9. Updates
At startup MergeFX+ checks GitHub for a newer version. When there is one, an **UPDATE x.y.z** button appears at the
bottom of the window: click it and MergeFX+ downloads the new installer, closes, updates and reopens by itself. Your
settings stay: they live in `%APPDATA%\MergeFX+`, not in the program folder.

---

## Why an external program

rekordbox has no plugin/mod API, and:

- the Merge FX knobs of the FLX6 are marked `RO` in the base mapping: they **can't be reassigned**, neither with
  MIDI Learn nor in the user file;
- rekordbox's Beat FX echo, even driven with `FXnAdjustTime`, **doesn't go below 10 ms**: the "1 ms" sound of the DJM
  can't be made inside rekordbox;
- rekordbox **doesn't send** the BPM or the time in ms to controllers (only the beat index, `FXnBeatMultiplier`).

So the controller is read directly (Windows 11 24H2+ lets several programs open the same MIDI port), and rekordbox's
audio goes into the program, which applies the effects and plays it on the FLX6 (or on the PC).

### The MergeFX+ audio driver
rekordbox gives its audio only to an audio device, so MergeFX+ brings its own: a small ASIO driver (`driver/`, one DLL
that rekordbox loads itself; nothing runs in the Windows kernel). It has four outputs, master and headphones, and
passes them to MergeFX+ through shared memory.

- **One clock**: the FLX6 (or the PC) asks MergeFX+ for the next block, and the driver asks rekordbox. With a virtual
  cable there are two clocks that slowly drift apart: more buffer, and a small click now and then.
- **rekordbox never stops**: without MergeFX+ (closed, restarting, changing output) the driver goes on in silence, and
  the sound comes back by itself. If MergeFX+ is closed when rekordbox opens the device, the driver opens it.
- **Made for rekordbox**: 64-bit, 44.1 kHz only (the FLX6's). Other ASIO programs also list it, but they are untested.

ASIO is a trademark and software of Steinberg Media Technologies GmbH.

## TIME FX mode in detail

Effects aligned with the DJM mixers (DJM-A9 and DJM-V10 manuals), computed by the program on the master (the two
sections are in series). They are chosen with the **EFFECT** buttons; screen, labels and knobs change with the
effect, with the DJM names. Controls like the DJM Beat FX section: **knob = LEVEL/DEPTH**, **SHIFT + knob = TIME**,
**SELECT = BEAT ▶**, **SHIFT + SELECT = BEAT ◀**, **ON = ON/OFF** (LEVEL/DEPTH stays where you left it, like the DJM knob).

| Effect | On the DJM | Knob | SHIFT + knob | SELECT | ON button |
|---|---|---|---|---|---|
| **ECHO** | Beat FX ECHO | LEVEL/DEPTH | TIME 1–4000 ms | BEAT (1 ms) → 1/16 → 1/8 → 1/4 → 1/2 → 3/4 → 1 → 2 → 4 → 8 → 16 | ON/OFF (switching off: REVERB, CUT or TAIL) |
| **DELAY** | Beat FX DELAY | LEVEL/DEPTH | TIME 1–4000 ms | BEAT like ECHO | ON/OFF (switching off: REVERB, CUT or TAIL) |
| **DUB ECHO** | Send FX DUB ECHO (V10) | SIZE/FEEDBACK | TIME 10–4000 ms | BEAT 1/16 … 16 (starts at 3/4) | send: **tap** = open/closed, **hold** = while pressed |
| **FILTER** | Color FX FILTER | COLOR: right high-pass, left low-pass, center off | PARAMETER = resonance | 20 → 40 → 60 → 80 % | ON/OFF |

- **BEAT**: like the DJM BEAT ◀▶ buttons, the TIME is a beat fraction computed from the BPM the program detects from
  the master (on the screen: click the BPM = TAP, mouse wheel = ±0.1, right-click = type them; see MAN below).
  Turning SHIFT + knob makes the TIME free in ms (the BEAT turns off), like the DJM TIME knob; a BEAT longer than
  4000 ms stops at 4000 (the range of the DJM TIME). **SHIFT + SELECT** goes back to the previous BEAT (BEAT ◀); in
  ECHO and DELAY, from 1/16 it goes to **1 ms** (the TIME knob fully left) in one go, and SELECT from 1 ms goes back
  to 1/16. There is also a **1ms** button on the screen.
- **ECHO**: repeats that fade (each at 67% of the previous one), tuned on the DJM Martin Garrix uses in his DJ mix
  (see the build-up above). LEVEL/DEPTH works as on the DJM: up to the middle the original stays full and the repeats
  add up; from there on the original fades away, and at 100% only the echo is left. No damping: at 1 ms the metallic
  comb reaches the highs, like on the DJM.
  At short times (up to 20 ms) the volume stays constant; above 60 ms ("beat" echo) it isn't compensated, so the tail
  keeps going when the music stops (at high LEVEL/DEPTH everything drops a little to make room for the repeats).
  The time glides (~40 ms). The echo has no lows until the original fades away. Pressing ON, the echo of what was just
  playing is already there, as on the DJM-900. Switching off: **REVERB** (the original comes back full and
  the echo fades into a ~2 s reverb), **CUT** (out in 10 ms) or **TAIL** (the original comes back full and the repeats
  run out by themselves, as on the DJM).
- **DELAY**: like the DJM DELAY, one single repeat. At very short times, mixed with the original, it gives the "comb"
  sound (hollow, metallic) that glides when you turn the time.
- **FX FREQUENCY** (ECHO and DELAY, like the LOW / MID / HI buttons of the DJM-A9): on the screen, the effect only
  works on the lit bands (crossovers at 250 Hz and 2.5 kHz); the others pass clean, e.g. the echo without touching
  the kick.
- **DUB ECHO**: like the DJM-V10 Send FX, the audio goes into the echo only while the send is open; the repeats keep
  going over the track, which goes on clean. SIZE/FEEDBACK from a single repeat to a very long tail (to shorten it:
  knob to the left), **TONE** on the screen (left: full and dark repeats, right: bright and thin). Repeats without
  lows, darker and darker and with soft saturation; changing the time makes them glide in pitch like tape.
  Compared with the DUB ECHO among rekordbox's Color FX (per channel), it works on the master and in time with the BPM.
- **FILTER**: like the DJM Color FX FILTER but on the whole mix (the FLX6 only has per-channel filters): COLOR to the
  right, the high-pass empties the lows in a build-up; to the left, the low-pass; in the center it's off (with a ~5°
  "detent": you find it easily while turning); the cutoff glides without clicks. ON/OFF leaves COLOR where it is.

Switching on and off never clicks (10 ms fade). The tails (echo, reverb, dub echo) keep going even if you pull the
channel fader down in rekordbox: MergeFX+ works on the master.

## X-PAD mode in detail

Like the RMX-1000 X-PAD: while you hold it, the chosen sound plays in time with the track.
The first hit falls on the next division; a short tap plays a single hit (the ROLL has to be held).

- **ROLL**: repeats a piece of the master as long as the division, like the DJM ROLL (BEAT 1/16–16, at most 4 s like
  their TIME; here 1/32 too); when you let go, the track comes back.
- **KICK, SNARE, CLAP, HI-HAT**: 909-style drums computed by the program, or your own WAVs in `samples/`
  (`kick.wav`, `snare.wav`, `clap.wav`, `hihat.wav`, PCM 16/24/32-bit): they reload by themselves when you change them.

| FLX6 control | In the window | Function |
|---|---|---|
| Merge FX knob | BEAT knob / PAD strip | division: 16 → 8 → 4 → 2 → 1 → 1/2 → 1/4 → 1/8 → 1/16 → 1/32 beat |
| SHIFT + knob | VOLUME knob / bar (ROLL: LEVEL/DEPTH) | hit volume; for the ROLL, like the DJM LEVEL/DEPTH, how much it covers the track |
| Merge FX SELECT button | SOUND buttons | ROLL → KICK → SNARE → CLAP → HI-HAT (SHIFT + SELECT: backwards) |
| Merge FX ON button **held** | ON/OFF button or PAD held down | play |

**The tempo** is found from the master (kick energy): at the top right of the screen there are BPM, state and 4 lights
in time with what you hear, counting 1 → 2 → 3 → 4 without ever going back (even when the tempo changes). Divisions
of 4, 8 and 16 beats start on light 1 (2-beat ones on light 1 or 3) and stay aligned. Light 1 isn't necessarily the
start of the bar: the program doesn't know where the "one" is.

| State | Meaning |
|---|---|
| SEARCH... | it needs a few seconds of kick (after starting or a track change) |
| AUTO | locked, follows the track (even if you change tempo) |
| HOLD | break without a kick: the previous tempo stays, so build-up rolls stay in time |
| TAP | tempo tapped by hand (then detection refines it and goes back to AUTO) |
| MAN | BPM set by hand: they stay until you press AUTO; the beat (lights, X-PAD) still follows the master |

If it gets it wrong: **TAP** (tap in time at least 3 times), **× 2 / ÷ 2** (it found half or double the tempo),
**½** (the lights blink on the offbeat: it happens when an offbeat bass is louder than the kick).

**BPM by hand** (MAN), on the BPM on the screen (X-PAD and TIME FX): **mouse wheel** = ±0.1 BPM, **right-click** =
type them (e.g. 128 or 127.5; empty = AUTO again). The **AUTO** button (TEMPO row of the X-PAD) is lit with automatic
detection and goes off in MAN; pressed, it goes back to detection starting from the chosen BPM. ×2, ÷2 and ½ also work
in MAN, and manual BPM stay if the audio restarts.
On test tracks (synthetic house/EDM, 90–174 BPM) it finds the exact tempo in 4–6 s and the beat within ±10 ms.

## Installation

Tested on: Windows 11 Home **26H2** (build 26300), rekordbox **7.2.17**, Python **3.13**, DDJ-FLX6 (Windows
class-compliant audio driver, without the Pioneer ASIO). **Windows 11 24H2 or later** is required: multi-client MIDI
lets MergeFX+ and rekordbox read the FLX6 at the same time (on 22H2 the port is exclusive to rekordbox →
`PortMidi: Host error`).

### With the installer (recommended)
1. **`MergeFX+-x.y.z-Setup.exe`** from the [Releases](https://github.com/kev1nl1u/MergeFXplus/releases) page:
   it installs MergeFX+ in `Program Files` with Python and all the libraries, registers the
   [audio driver](#the-mergefx-audio-driver) and adds Start menu (and optionally desktop) shortcuts. The installer
   isn't signed: if Windows SmartScreen warns about an unknown app, *More info → Run anyway*.
2. **rekordbox → Preferences → Audio**, as below.
3. The **FLX6 mapping** installs itself: before opening rekordbox, MergeFX+ adds its two rows (the Merge FX ON buttons
   become "abort Merge FX") to rekordbox's user mapping and keeps all your other rows (a copy of your file goes to
   `%APPDATA%\MergeFX+\mapping-backup`). If rekordbox is already open it waits: close rekordbox and restart MergeFX+.

### From the sources
1. **Python 3.13** (with tcl/tk, included by default in the installer; tick "Add python.exe to PATH", or
   `MergeFX+.bat` won't find `pythonw`) and the dependencies:
   ```
   pip install -r requirements.txt
   ```
2. The **audio driver**: it comes with the installer, and it works with the sources too (it only opens the installed
   copy if no MergeFX+ is running). Without it: [VB-CABLE](#vb-cable-instead-of-the-driver).
3. **rekordbox → Preferences → Audio**, as below.
4. The FLX6 mapping installs itself as above; by hand, with rekordbox closed:
   `powershell -ExecutionPolicy Bypass -File mapping\apply.ps1 -Profile MergeFX+`.

### rekordbox audio settings
**rekordbox → Preferences → Audio**:
- audio device: **MergeFX+** (not in the list? Close and reopen rekordbox: it looks for new devices when it starts)
- Master Output: channels **1 / 2** (Master L / R)
- Headphones Output: channels **3 / 4** (Headphones L / R): MergeFX+ sends them to the FLX6 headphones, so CUE works;
  the effects are on the master only

rekordbox remembers these settings. The speakers are chosen in MergeFX+: **DDJ-FLX6** or **PC AUDIO**, top right.

### VB-CABLE instead of the driver
MergeFX+ also takes rekordbox's audio from [VB-CABLE](https://vb-audio.com/Cable/), the free virtual cable by VB-Audio,
as it did before it had a driver: in rekordbox choose the device **CABLE In 16ch (VB-Audio Virtual Cable)**, with the
same channels. MergeFX+ notices by itself which of the two rekordbox is using. The cable adds more delay and a small
click now and then ([why](#the-mergefx-audio-driver)); if you use the driver, you don't need it.

## Usage and command line

- Start **MergeFX+** (installed: Start menu or desktop; from the sources: double-click **`MergeFX+.bat`**): the window
  opens (no console) and **rekordbox opens too** if it isn't already open
  (the most recent version installed in `Program Files\rekordbox`). MergeFX+'s audio starts when rekordbox opens its
  audio device (AUDIO light "REKORDBOX..." in the meantime). Mode of each knob, audio output (**DDJ-FLX6** or
  **PC AUDIO**, top right), effects, release, bands, tone, X-PAD sounds, overlay and window position are saved in
  `%APPDATA%\MergeFX+\settings.json` (it stays when MergeFX+ is updated).
- Only one copy at a time: launching it again brings the open window to the front.
- From the command line (installed: `"C:\Program Files\MergeFX+\MergeFX+.exe"` instead of `python MergeFX+.py`):
  ```
  python MergeFX+.py                 # window (with a console: useful to see errors)
  python MergeFX+.py flx6            # force the FLX6 output (WASAPI shared, 4 channels, 44.1 kHz)
  python MergeFX+.py pc              # force the PC Realtek speakers (WASAPI shared; exclusive only with VB-CABLE)
  python MergeFX+.py --no-rekordbox  # don't open rekordbox (it still follows it if you open it yourself)
  python MergeFX+.py --list          # list the audio devices
  python MergeFX+.py --selftest x.txt  # check imports, effects, audio and MIDI libraries (used by the build)
  ```
- If rekordbox is closed and reopened, the audio comes back by itself. In any case a **click on the AUDIO light**
  restarts MergeFX+'s audio, like closing and reopening the program.
- If the FLX6 is unplugged or missing at startup, the program looks for it every 2 s (click the MIDI light to force it).
- For the X-PAD: your own sounds in `%APPDATA%\MergeFX+\samples` (they reload by themselves).
- Errors end up in `%APPDATA%\MergeFX+\MergeFX+.log`; what rekordbox asks the audio driver, in `driver.log` next to it.

Added latency, shown next to the AUDIO light: about 31 ms with the MergeFX+ driver, on both outputs (computed, not yet
measured); with VB-CABLE ~48 ms (FLX6, WASAPI shared) / ~36 ms (PC audio, WASAPI exclusive).

## Parameters

Effect sound, at the top of `fx_effects.py`. ECHO (and DELAY):

| Parameter | Default | Effect |
|---|---|---|
| `FEEDBACK` | 0.67 | each repeat relative to the previous one (measured on the DJM: 0.6–0.7; higher = more "robotic"; above 0.95 it howls) |
| `WET_MAX` | 1.0 | volume of the first repeat at LEVEL/DEPTH 100% |
| `DAMP_HZ` | 0 | damping of the repeats (0 = none, like the DJM; e.g. 6000 = darker and softer) |
| `GLIDE_MS` | 40 | how fast the time glides |
| `WET_LOWCUT_HZ` | 150 | low cut of the echo (the lows come back as the original fades away) |
| `LOUDNESS_MATCH` | True | constant volume at short times (up to `LONG_FROM_MS`) |
| `RELEASE_RT60_S` | 2.0 | length of the reverb tail (RELEASE FX = REVERB) |
| `RELEASE_GAIN` | 1.0 | reverb volume |
| `RELEASE_FEED_MS` | 150 | how long the echo keeps feeding the reverb after the ON button |

"DJM" behaviour of ECHO and DELAY:

| Parameter | Default | Effect |
|---|---|---|
| `BEATS` | 1/16 … 16 | values of the SELECT button (BEAT) |
| `LONG_FROM_MS` / `LONG_FULL_MS` | 20 / 60 | between these times the constant volume fades out: the "beat" echo isn't compensated (the tail stays) |
| `LONG_HEADROOM` | 0.3 | beat echo: how much everything (original and repeats) drops to make room as LEVEL/DEPTH goes up |
| `DRY_FROM` | 0.5 | LEVEL/DEPTH from which the original fades away: 100% = echo only, as on the DJM (1 = it always stays) |
| `PREFILL` | True | at ON the echo of what was just playing is already there (False = it starts from nothing, as on the DJM-800) |
| `FADE_MS` | 10 | fade of ON/OFF and of the bands (no clicks) |
| `WARM_MS` | 150 | after ON the constant volume adapts quickly (no volume spike) |
| `FX_FREQ_HZ` | 250 / 2500 | FX FREQUENCY band crossovers (Linkwitz-Riley, 24 dB/octave) |

FILTER and DUB ECHO:

| Parameter | Default | Effect |
|---|---|---|
| `FILTER_HP_MAX` / `FILTER_LP_MIN` | 8000 / 80 Hz | where the cutoff gets with COLOR fully right / left |
| `FILTER_GLIDE_MS` | 12 | how much the cutoff glides |
| `DUB_WET` | 0.8 | volume of the repeats |
| `DUB_FB_MAX` | 0.95 | feedback with SIZE/FEEDBACK at maximum |
| `DUB_TONE_HZ` | (120, 1200) / (300, 3500) / (1000, 9000) | TONE fully left / center / fully right: low and high cut of the repeats |
| `DUB_GLIDE_MS` | 120 | pitch glide when the time changes |

Initial values and ranges are in the effect classes (`level_default`, `time_range`, `time_default`, `beat_default`,
`time_presets`). Colors, in `fx_look.py` (for the panel and the startup screen): `THEME = "djm"` (black and greys
with a blue accent like the DJM mixers; red for a lit ON/OFF, green for status lights and meters) or `"arancio"`
(the previous orange theme).

Audio and controller, at the top of `fx_engine.py`:

| Parameter | Default | Effect |
|---|---|---|
| `OUTPUTS` | flx6, pc | selectable outputs (device, host API, channels; only with VB-CABLE: exclusive, sample rate. With the driver it's always shared at 44.1 kHz) |
| `BLOCK` | 128 | samples per block (~2.9 ms) |
| `DRIVER_GONE_S` | 2 | driver silent for this long: rekordbox was closed or uses another device (back to waiting, or to VB-CABLE) |
| `IN_CHANNELS` | 4 | channels read from VB-CABLE: 1/2 master, 3/4 rekordbox headphones (a 2-channel cable also works: headphones = master) |
| `HEADPHONES_FALLBACK` | True | FLX6: until rekordbox sends something on the headphone channels (3/4), the headphones get the master |
| `LEVEL_TURNS` | 0.5 | knob turns for 0 → 100% (TIME FX; FILTER: from the center to one end); SHIFT: 1 turn = the whole TIME |
| `HOLD_S` | 0.3 | DUB ECHO: ON held longer than this = send only while pressed |
| `CENTER_DETENT` | 0.03 | FILTER: dead zone in the middle of the knob (3% of the travel ≈ 5°) |
| `KNOB_TICKS_PER_TURN` | 2400 | ticks per knob turn (measured) |
| `RETRY_S` / `STALL_S` | 5 / 1.5 | new attempt after an audio error / audio considered stopped after this many seconds without a block |

rekordbox, at the top of `fx_rekordbox.py`:

| Parameter | Default | Effect |
|---|---|---|
| `READY_DELAY_S` | 5 | after rekordbox's window appears, wait this long before opening VB-CABLE (the driver doesn't need it) |
| `LAUNCH_TIMEOUT_S` | 90 | if the window isn't seen, rekordbox counts as open anyway after this many seconds |

X-PAD, at the top of `fx_xpad.py` (divisions in `DIVS`) and `XPAD_TICKS_PER_STEP` in `fx_engine.py`:

| Parameter | Default | Effect |
|---|---|---|
| `BPM_HINT` | 128 | starting tempo: the search stays between hint/√2 and hint·√2 (× 2 / ÷ 2 move it, for the session) |
| `BEAT_DELAY_MS` | 13 | compensation for the delay with which the kick attack is "seen" |
| `MIN_CONFIDENCE` | 0.12 | below this regularity the previous tempo stays |
| `ROLL_FADE_MS` | 1.5 | fade at the edges of each ROLL repeat |
| `ROLL_MAX_S` | 4.0 | longest ROLL repeat (like the DJM TIME) |
| `MAX_VOICES` | 8 | hits playing at the same time |
| `XPAD_TICKS_PER_STEP` | 120 | knob ticks to move to the next division |

## Adding an effect

1. In `fx_effects.py`, a class derived from `Effect`: name and family on the DJM (`category`), labels and ranges of
   the two parameters (`level_label` / `level_knob`, `level_range` — bipolar like FILTER — `time_label` /
   `time_knob`, `time_unit` ms or %, `time_range`, `beats` or `time_presets`), behaviour of the ON button
   (`on_mode`: "toggle" or "send", `releases`), `bands` / `tone` if needed, and the methods
   `process(x, level, time, send, bands, tone)` / `release(level, mode)` (process gets the TIME already in ms and
   level 0 when the effect is off); per-sample loops in an `@njit` kernel.
2. Add it to `EFFECTS`. The GUI builds the button, labels, BEAT or presets, FX FREQUENCY / TONE and RELEASE FX buttons
   by itself; `warm_up()` compiles it before the audio opens.

## Lightweight

Made to run next to rekordbox:

- GUI in **tkinter** (included in Python, ~4 MB): everything is drawn on a Canvas, updated 30 times per second only
  where something changes; minimized, it does no work. ~1% of a core.
- **No scipy**: high-pass filter, mix and limiter live in numba kernels.
- Effect off = **the music passes untouched** (ECHO and DELAY only store it for the next ON: ~0.2% of a core, ~0.5%
  with split FX FREQUENCY bands). While working: ECHO / DELAY ~0.8% (~1.2% with split bands), FILTER 0.65%,
  DUB ECHO ~0.45% (the classic version of the echo took ~13%).
  Memory for times up to 4 s: ~2 MB per selected effect, ~1.4 MB for the ROLL.
- X-PAD: tempo detection ~0.2% all the time; while playing 0.15% (ROLL) – 0.9% (snare at 1/32, 8 overlapping hits).
- RAM ~180 MB: ~125 MB are numba/LLVM, the price for processing the audio sample by sample with very little CPU.

(Measured on a Linux ARM server with simulated audio; on Windows the numbers change a bit.)

## Other tools (paused)

### RMX Lite — `rmx_lite.py`, `config.toml`
Merge FX knob as a "lite" RMX-1000: scenes where one knob moves several rekordbox FX slots with different curves
(e.g. echo right away, filter from the middle, reverb at the end), automatic switching of the slots (ON momentary)
and a RELEASE with a fade. It sends CC/notes to rekordbox through a **loopMIDI** port "RMX-Lite" (mapping
`mapping/RMX-Lite.midi.csv`). Mapping profile: `mapping\apply.ps1` (without `-Profile`). Don't use it together with
MergeFX+: they would read the same knob.

### Time Knob — `time_knob.py`
Right Merge FX knob as a TIME knob **inside rekordbox** (`FX1AdjustTime`/`FX2AdjustTime` via loopMIDI); it follows
the last Beat FX section touched, SELECT = snap to the minimum. Limit: rekordbox stops at **10 ms**, which is why
MergeFX+ was born. Profile: `mapping\apply.ps1 -Profile time-knob`.

### Utilities
- `sniff.py` — shows and logs (`sniff.log`) the MIDI messages of the FLX6.
- `midi_io.py` — opening MIDI ports (mido + pygame backend).
- `tools/loopmidi_add_port.py` — creates a port in loopMIDI by driving its window.
- `mapping/apply.ps1` — installs/restores the rekordbox user mappings (`-Restore` for the originals).

## What we found out

| What | Value |
|---|---|
| Left Merge FX knob | CC 8, channel 5 (`B408`) — relative encoder (1..63 right, 65..127 left), ~2400 ticks/turn, velocity sensitive |
| Right Merge FX knob | CC 8, channel 6 (`B508`) |
| SHIFT + knob | CC 40 (`B428` / `B528`) |
| Merge FX ON button | note 46 (`942E` / `952E`) |
| Merge FX SELECT button | note 47 (`942F` / `952F`) |
| SHIFT + SELECT | note 48 (`9430` / `9530`, `MFXnSelectDown` in the rekordbox mapping) |
| Beat FX section 1 / 2 | channel 5 / 6 |
| rekordbox mappings | base in `C:\Program Files\rekordbox\<ver>\MidiMappings\`, user in `%APPDATA%\Pioneer\rekordbox6\MidiMappings\` |
| Merge FX in the mapping | type `RotaryAsKnob`, option `RO` → can't be reassigned |
| Buttons | reassignable, one function per control |
| rekordbox echo | minimum time 10 ms |
| rekordbox audio devices | it also lists third-party ASIO drivers (`HKLM\SOFTWARE\ASIO`) and loads them in its own process: seen in a [FlexASIO log](https://github.com/dechamps/FlexASIO/discussions/167) with rekordbox 6.6.5 |
| FLX6 audio on Windows | device "Line (DDJ-FLX6)" ("Linea (DDJ-FLX6)" on Italian Windows; found by the "DDJ-FLX6" part), 4 channels (1/2 master, 3/4 headphones); only WASAPI shared at 44.1 kHz works (WDM-KS/exclusive don't) |

## Troubleshooting

- **Windows SmartScreen: "Windows protected your PC"** when running the installer → it isn't signed with a paid
  certificate: *More info → Run anyway*.
- **MergeFX+ isn't among rekordbox's audio devices** → close and reopen rekordbox: it looks for new devices when it
  starts. If it still isn't there, run the installer again.
- **"MergeFX+ audio driver not installed"** at the bottom → it comes with the installer: click the message for the
  download page.
- **Red MIDI light with `PortMidi: Host error`** → Windows without multi-client MIDI (24H2+ needed).
- **No audio** → if the AUDIO light says "REKORDBOX..." or the IN meter doesn't move, nothing arrives from rekordbox:
  choose the audio device **MergeFX+** with Master Output on channels 1 / 2 (see
  [rekordbox audio settings](#rekordbox-audio-settings)). If IN moves but you hear nothing: check the **OUTPUT** choice,
  then click the AUDIO light.
- **rekordbox says it can't use the MergeFX+ device** → `%APPDATA%\MergeFX+\driver.log` tells what rekordbox asked and
  what the driver answered: attach it to an [issue](https://github.com/kev1nl1u/MergeFXplus/issues).
- **rekordbox doesn't open** → red REKORDBOX light "NOT FOUND": it isn't in `Program Files\rekordbox\<version>`;
  open it by hand (MergeFX+ follows it anyway).
- **The headphones always play the master / CUE doesn't work** → in rekordbox set Headphones Output to channels
  **3 / 4** (see [rekordbox audio settings](#rekordbox-audio-settings)). Until something arrives on those channels,
  MergeFX+ puts the master in the headphones, so they're never silent; hover the AUDIO light to see where
  the headphones come from ("headphones: rekordbox CUE" or "headphones: master"). The headphone mix is rekordbox's,
  so the master you hear there doesn't have the MergeFX+ effects.
- **Small clicks with the MergeFX+ driver** (the UNDERRUNS counter at the bottom right goes up) → rekordbox was late with
  a block, usually because the PC is busy. Each time, MergeFX+ keeps a little more sound ready (3 ms more delay, up to
  30 ms of sound), so it should stop by itself.
- **Small clicks with VB-CABLE** (DROPS counter) → the clocks of the cable and of the output card drift, and the buffer
  drops a block now and then: use the MergeFX+ driver.
- **"STARTING..." for a few seconds on the first start** → numba compiles the effects (then it takes them from the
  cache); it happens before the audio opens, so the stream doesn't stall.
- **The ON button turns on the real Merge FX** → the FLX6 mapping isn't installed: close rekordbox and MergeFX+, then
  start MergeFX+ again (it installs it before opening rekordbox; the bottom line says so if rekordbox was already open).
- **X-PAD out of time** → look at the lights: if they blink on the offbeat press ½, if they go at double/half speed
  × 2 / ÷ 2, otherwise TAP. With tracks without a regular kick (intros, ambient) the previous tempo stays.
- **X-PAD WAVs not loaded** → PCM only (not float): the bottom line says which file and why.
- **Errors without a console** → see `%APPDATA%\MergeFX+\MergeFX+.log`, or start it from a console.

## Building and releasing

GitHub Actions (`.github/workflows/build.yml`) builds MergeFX+ on Windows: the exe with PyInstaller
(`packaging/MergeFX+.spec`: Python and the libraries inside, MergeFX+'s own code kept as source in `_internal/app`
so numba can cache the compiled effects in `%LOCALAPPDATA%\MergeFX+\numba-cache`), the audio driver with Visual Studio
(`driver/CMakeLists.txt`), then the installer with Inno Setup (`packaging/MergeFX+.iss`). Three tests stop the build if
something is wrong:

- `MergeFX+.exe --selftest`: libraries, effects, audio and MIDI inside the exe;
- `driver/test_driver.py`: loads the driver, makes the same calls as rekordbox and checks every sample that comes out;
- `packaging/test_installer.py`: installs, opens the driver, updates while it's in use, uninstalls. On your own PC it
  would remove your MergeFX+: run it only on a virtual machine.

The driver on your PC (with the Visual Studio Build Tools and CMake):
```
cmake -S driver -B build/driver -A x64
cmake --build build/driver --config Release
python driver/test_driver.py build/driver/Release/mergefx_asio.dll
```

- **Every push to `main`**: a test installer (`x.y.z-dev.N`) among the artifacts of the workflow run.
- **A version**: push a tag, e.g. `git tag v1.0.1 && git push origin v1.0.1`. The workflow writes the version into
  `fx_version.py`, builds, and publishes a GitHub Release with `MergeFX+-1.0.1-Setup.exe`; at their next start the
  installed copies show the UPDATE button.

## Repository layout

```
MergeFX+.py           MergeFX+: startup, settings, window
MergeFX+.bat          quick start from the sources, without console
fx_ui.py              DJM-style GUI (tkinter), TIME FX and X-PAD faces, overlay
fx_look.py            shared look: sizes, fonts, colors (THEME)
fx_splash.py          startup screen (tkinter only: it shows up before numpy, numba and audio)
fx_engine.py          FX sections, audio (rekordbox -> effects -> output), FLX6 MIDI
fx_asio.py            rekordbox's audio from the MergeFX+ driver (memory shared with it)
fx_effects.py         TIME FX effects like the DJM (ECHO, DELAY, DUB ECHO, FILTER, FX FREQUENCY, release reverb), numba kernels
fx_xpad.py            X-PAD: tempo detection, ROLL, drums (synthesized or from samples/)
fx_rekordbox.py       opens rekordbox together with MergeFX+ and notices when it's ready or restarted
fx_mapping.py         installs the FLX6 mapping in rekordbox (before opening it), keeping the user's rows
fx_update.py          update check (GitHub Releases) and download of the new installer
fx_paths.py           program folder and user data folder (%APPDATA%\MergeFX+)
fx_version.py         version number (written by the build for each release)
driver/               MergeFX+ audio driver for rekordbox (ASIO, C++) and its test
packaging/            exe and installer: launcher, PyInstaller spec, Inno Setup script, icon, installer test
.github/workflows/    Windows build, tests, installer and Releases
docs/                 screenshots
rmx_lite.py           RMX Lite (paused)        config.toml  RMX Lite scenes
time_knob.py          Time Knob (paused)
sniff.py, midi_io.py  MIDI utilities
mapping/              rekordbox mappings + apply.ps1
  MergeFX+/           MergeFX+ profile
  time-knob/          Time Knob profile
  *.midi.csv          RMX Lite profile
tools/                loopMIDI utility
```

## Roadmap
- [x] Pick the final version of the effect → the new one (former right Merge FX)
- [x] Window instead of the console, ready for more effects
- [x] RMX-1000-style X-PAD (roll, kick, snare, clap, hi-hat) with the tempo detected from the master
- [x] ECHO tuned on the DJM (measured on Garrix's DJ mix: echo 1/16 → 1 ms)
- [ ] Tune the other effects against the DJM (by ear, on a real DJM)
- [x] DELAY, FILTER on the master, DUB ECHO
- [x] Effects aligned with the DJM-A9 / DJM-V10: ranges, BEAT, ON/OFF, FX FREQUENCY, TONE, names
- [x] Renamed to MergeFX+, English UI
- [x] Windows installer (Python and libraries included) with automatic updates from GitHub Releases
- [x] Our own MergeFX+ audio driver in the installer, instead of VB-CABLE: one device to choose in rekordbox, less delay,
      no clicks from clock drift
- [ ] Try the driver with the real rekordbox 7 and FLX6 (so far with a program that makes the same calls as rekordbox)
- [ ] More DJM effects (SHIMMER, TRIPLET FILTER, TRIPLET ROLL, master isolator) and more release FX
- [ ] Effect choice from the FLX6 (e.g. SHIFT + ON button: note 49, `MFXnAbort` in the rekordbox mapping)
- [ ] Headphone output (channels 3/4) separate from the master
