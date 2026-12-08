# merge-fx-to-time-fx

Trasforma le rotelle **Merge FX** della **Pioneer DDJ-FLX6** in effetti stile mixer **DJM** per **rekordbox**,
senza modificare rekordbox: programmi Python esterni leggono il controller via MIDI ed elaborano l'audio.

> **Stato attuale: test "Tiësto / Garrix build-up FX"**
> Echo con *time* cortissimo (≈1 ms) che produce il tipico suono metallico/"robotico" dei build-up,
> come sul knob TIME della sezione Beat FX dei DJM. Funziona; in fase di taratura del suono
> (confronto tra due versioni dell'effetto sulle due rotelle Merge FX).

---

## Indice
- [Perché un programma esterno](#perché-un-programma-esterno)
- [Time FX (attivo)](#time-fx-attivo)
- [Installazione](#installazione)
- [Uso](#uso)
- [Parametri](#parametri)
- [Altri strumenti (in pausa)](#altri-strumenti-in-pausa)
- [Cosa abbiamo scoperto](#cosa-abbiamo-scoperto)
- [Problemi noti / risoluzione](#problemi-noti--risoluzione)
- [Struttura del repository](#struttura-del-repository)
- [Prossimi passi](#prossimi-passi)

---

## Perché un programma esterno

rekordbox non ha un'API per plugin/mod, e:

- le rotelle Merge FX della FLX6 sono marcate `RO` nella mappatura di base: **non si possono riassegnare** dal MIDI Learn né dal file utente;
- l'echo dei Beat FX di rekordbox, anche comandato con `FXnAdjustTime`, **non scende sotto 10 ms**: il suono "1 ms" dei DJM non si può ottenere dentro rekordbox;
- rekordbox **non comunica** ai controller né i BPM né i ms del time (solo l'indice del beat, `FXnBeatMultiplier`).

Quindi: il controller viene letto direttamente (Windows 11 24H2+ permette a più programmi di aprire la stessa porta MIDI),
e l'audio di rekordbox passa attraverso un cavo virtuale dentro il programma, che applica l'effetto.

## Time FX (attivo)

```
rekordbox ──(uscita audio "CABLE In 16ch")──► VB-CABLE ──► time_fx.py ──► DDJ-FLX6 master (o casse PC)
                                                              ▲
                     DDJ-FLX6 ──(MIDI: rotelle/tasti Merge FX)┘
```

Due versioni dell'effetto, una per lato, per confrontarle (l'audio passa in serie da entrambe):

| | Merge FX **sinistro** | Merge FX **destro** |
|---|---|---|
| Versione | "classica" (prima versione) | **nuova** |
| Echo | delay intero, coda piena | delay frazionario, **coda smorzata** (ripetizioni sempre più scure) |
| Cambio time | a scatti | **scivola** (glide ~40 ms, come lo slittamento di tono dei DJM) |
| Bassi | tutti nell'eco | eco con **taglio bassi** (150 Hz): niente rimbombo |
| Volume a level alto | sale (fino a ~+10 dB con musica ricca di bassi) | **costante** (compensazione automatica) |
| Tasto ON | taglio secco | **release con riverbero** (~2 s) |

### Comandi (per ciascun lato)

| Comando FLX6 | Funzione |
|---|---|
| Rotella Merge FX | **LEVEL** dell'effetto: ½ giro = 0 → 100% (0 = spento) |
| SHIFT + rotella | **TIME** fine: 1 giro = 0,5 → 20 ms |
| Tasto selezione Merge FX | TIME preimpostati: 1 → 2 → 3 → 5 → 10 ms |
| Tasto ON Merge FX | spegne l'effetto (destro: con release a riverbero; sinistro: taglio secco) |

La finestra del programma mostra lo stato in tempo reale:

```
  SX OFF  1.00ms ···············   0%   |   DX ON   1.00ms ████████······· 53%
```

### Come si fa il build-up "Garrix"
1. Tasto selezione → TIME **1 ms** (default all'avvio).
2. Durante il build-up (ultime 8–16 battute) alza la rotella → l'eco risonante prende il sopravvento.
3. Opzionale: SHIFT + rotella per far "salire/scendere" il tono (il time scivola).
4. Al drop: tasto **ON** → l'originale torna pieno e l'effetto sfuma nel riverbero.

## Installazione

Testato su: Windows 11 Home **26H2** (build 26300), rekordbox **7.2.17**, Python **3.13**, DDJ-FLX6 (driver audio di classe Windows, senza ASIO Pioneer).

1. **Windows 11 24H2 o successivo** (serve il MIDI multi-client: con 22H2 la porta della FLX6 è esclusiva di rekordbox → `PortMidi: Host error`).
2. **Python 3.13** e dipendenze:
   ```
   pip install -r requirements.txt
   ```
3. **VB-CABLE** (https://vb-audio.com/Cable/) → installa il driver.
4. **rekordbox → Preferenze → Audio**:
   - dispositivo di uscita: **CABLE In 16ch (VB-Audio Virtual Cable)**
   - Master Output: **Output channel 1 / 2**
5. **Mappatura FLX6** (i tasti ON dei Merge FX diventano "annulla Merge FX", così rekordbox non accende il Merge FX vero):
   chiudi rekordbox, poi
   ```
   powershell -ExecutionPolicy Bypass -File mapping\apply.ps1 -Profile time-fx
   ```
   (rekordbox riscrive il file utente alla chiusura: va sempre applicato a rekordbox chiuso).

## Uso

- Doppio clic su **`Time FX.bat`** (uscita sulla FLX6). Per le casse del PC modifica `flx6` → `pc` nel `.bat`.
- Da riga di comando:
  ```
  python time_fx.py flx6            # uscita FLX6 (WASAPI condiviso, 4 canali, 44,1 kHz)
  python time_fx.py pc              # casse PC Realtek (WASAPI esclusivo, 48 kHz)
  python time_fx.py flx6 --debug    # mostra anche livelli IN/OUT e stato del buffer
  python time_fx.py --list          # elenca i dispositivi audio
  ```
- Se dopo aver riavviato rekordbox non si sente nulla: chiudi e riapri Time FX.

Latenza aggiunta: ~48 ms (FLX6, WASAPI condiviso) / ~36 ms (casse PC).

## Parametri

In cima a `time_fx.py`:

| Parametro | Default | Effetto |
|---|---|---|
| `FEEDBACK` | 0.82 | risonanza dell'eco (più alto = più "robotico"; oltre 0,95 fischia) |
| `WET_GAIN` | 3.2 | volume dell'eco a level 100% (destro) |
| `CLASSIC_WET_GAIN` | 2.1 | idem per il sinistro |
| `DRY_DUCK` | 0.85 | quanto scende l'originale a level 100% (stile LEVEL/DEPTH DJM) |
| `DAMP_HZ` | 6000 | smorzamento della coda (più basso = più scuro) |
| `GLIDE_MS` | 40 | velocità di scivolamento del time |
| `WET_LOWCUT_HZ` | 150 | taglio bassi dell'eco |
| `LOUDNESS_MATCH` | True | volume costante alzando il level |
| `RELEASE_MODE` | `"reverb"` | `"reverb"` o `"cut"` |
| `RELEASE_RT60_S` | 2.0 | durata della coda del riverbero |
| `RELEASE_GAIN` | 1.0 | volume del riverbero |
| `LEVEL_TURNS` | 0.5 | giri di rotella per 0 → 100% |
| `KNOB_TICKS_PER_TURN` | 2400 | scatti per giro della rotella (misurati) |
| `TIME_PRESETS_MS` | 1, 2, 3, 5, 10 | time del tasto selezione |

## Altri strumenti (in pausa)

### RMX Lite — `rmx_lite.py`, `config.toml`
Rotella Merge FX come una RMX-1000 "lite": scene in cui una rotella muove più slot FX di rekordbox con curve diverse
(es. echo subito, filtro dalla metà, reverb nel finale), accensione automatica degli slot (ON momentary) e RELEASE con dissolvenza.
Manda CC/note a rekordbox tramite una porta **loopMIDI** "RMX-Lite" (mappatura `mapping/RMX-Lite.midi.csv`).
Profilo mappature: `mapping\apply.ps1` (senza `-Profile`).

### Time Knob — `time_knob.py`
Rotella Merge FX destra come knob TIME **dentro rekordbox** (`FX1AdjustTime`/`FX2AdjustTime` via loopMIDI),
segue l'ultima sezione Beat FX toccata, tasto selezione = snap al minimo. Limite: rekordbox si ferma a **10 ms**,
da qui la nascita di Time FX. Profilo: `mapping\apply.ps1 -Profile time-knob`.

### Utility
- `sniff.py` — mostra/registra i messaggi MIDI della FLX6 (`sniff.log`).
- `midi_io.py` — apertura porte MIDI (mido + backend pygame).
- `tools/loopmidi_add_port.py` — crea una porta in loopMIDI comandandone la finestra.
- `mapping/apply.ps1` — installa/ripristina le mappature utente di rekordbox (`-Restore` per gli originali).

## Cosa abbiamo scoperto

| Cosa | Valore |
|---|---|
| Rotella Merge FX sinistra | CC 8, canale 5 (`B408`) — encoder relativo (1..63 destra, 65..127 sinistra), ~2400 scatti/giro, sensibile alla velocità |
| Rotella Merge FX destra | CC 8, canale 6 (`B508`) |
| SHIFT + rotella | CC 40 (`B428` / `B528`) |
| Tasto ON Merge FX | nota 46 (`942E` / `952E`) |
| Tasto selezione Merge FX | nota 47 (`942F` / `952F`) |
| Sezione Beat FX 1 / 2 | canale 5 / 6 |
| Mappature rekordbox | base in `C:\Program Files\rekordbox\<ver>\MidiMappings\`, utente in `%APPDATA%\Pioneer\rekordbox6\MidiMappings\` |
| Merge FX nella mappatura | tipo `RotaryAsKnob`, opzione `RO` → non riassegnabile |
| Tasti | riassegnabili, una funzione per comando |
| Echo rekordbox | time minimo 10 ms |
| Audio FLX6 su Windows | dispositivo "Linea (DDJ-FLX6)", 4 canali (1/2 master, 3/4 cuffie); solo WASAPI condiviso 44,1 kHz funziona (WDM-KS/esclusivo no) |

## Problemi noti / risoluzione

- **`PortMidi: Host error`** aprendo la FLX6 → Windows senza MIDI multi-client (serve 24H2+).
- **Nessun audio** → rekordbox non esce su "CABLE In 16ch", oppure Time FX va riavviato dopo aver riavviato rekordbox.
  Con `--debug`: `IN 0.00` = non arriva audio dal cavo.
- **Distorsione / scatti con le casse PC** → usare 48 kHz (già impostato nel profilo `pc`).
- **Piccoli click rari** → i clock di VB-CABLE e della scheda di uscita derivano; il buffer scarta un blocco ogni tanto.
- **Lo stream audio si blocca all'avvio** → il kernel numba va compilato prima di aprire l'audio (già fatto in `main()`).
- **Il tasto ON accende il Merge FX vero** → mappatura `time-fx` non installata (va installata a rekordbox chiuso).

## Struttura del repository

```
time_fx.py            Time FX: echo DJM + release (attivo)
Time FX.bat           avvio rapido
rmx_lite.py           RMX Lite (in pausa)        config.toml  scene RMX Lite
time_knob.py          Time Knob (in pausa)
sniff.py, midi_io.py  utility MIDI
mapping/              mappature rekordbox + apply.ps1
  time-fx/            profilo Time FX
  time-knob/          profilo Time Knob
  *.midi.csv          profilo RMX Lite
tools/                utility loopMIDI
```

## Prossimi passi
- [ ] Scegliere la versione definitiva dell'effetto (sinistra vs destra) e tarare il suono rispetto ai DJM
- [ ] Altri release FX (echo out, filtro HPF, vinyl brake)
- [ ] Ricampionamento adattivo per eliminare i click da deriva dei clock
- [ ] Uscita cuffie (canali 3/4) separata dal master
- [ ] Riprendere RMX Lite / integrarlo con Time FX
