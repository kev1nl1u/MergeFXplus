# merge-fx-to-time-fx

Trasforma le rotelle **Merge FX** della **Pioneer DDJ-FLX6** in effetti stile mixer **DJM** per **rekordbox**,
senza modificare rekordbox: un programma Python esterno legge il controller via MIDI ed elabora l'audio.

> **Stato attuale: Time FX con finestra stile sezione Beat FX dei DJM, due modi per rotella**
> - **TIME FX**: effetti allineati ai mixer **DJM-A9 / DJM-V10** (range, comandi, nomi), sul master.
>   **ECHO** e **DELAY** come i Beat FX (TIME 1–4000 ms o BEAT 1/16–16, bande FX FREQUENCY) con il *time* cortissimo
>   (≈1 ms) del tipico suono metallico/"robotico" dei build-up di Tiësto / Garrix, che rekordbox non fa (si ferma a 10 ms);
>   **DUB ECHO** come le Send FX del V10; **FILTER** come il Color FX, ma su tutto il master.
> - **X-PAD**: come l'X-PAD dell'RMX-1000: ROLL del master e KICK / SNARE / CLAP / HI-HAT a tempo, finché tieni ON
>   (il tempo lo ricava dal master: rekordbox non manda i BPM).

---

## Indice
- [Perché un programma esterno](#perché-un-programma-esterno)
- [Time FX (attivo)](#time-fx-attivo)
- [Modo TIME FX](#modo-time-fx)
- [Modo X-PAD](#modo-x-pad)
- [Installazione](#installazione)
- [Uso](#uso)
- [Parametri](#parametri)
- [Aggiungere un effetto](#aggiungere-un-effetto)
- [Leggerezza](#leggerezza)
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
rekordbox ──(uscita audio "CABLE In 16ch")──► VB-CABLE ──► Time FX ──► DDJ-FLX6 master (o casse PC)
                                                              ▲
                     DDJ-FLX6 ──(MIDI: rotelle/tasti Merge FX)┘
```

Una finestra (niente console) fatta come la sezione **Beat FX** di un mixer DJM, con due sezioni:
**FX 1** = rotella Merge FX **sinistra**, **FX 2** = rotella Merge FX **destra**.
Ogni sezione ha in alto il menu a tendina **MODO** (TIME FX o X-PAD, ricordato al prossimo avvio),
uno **schermo**, due file di tasti illuminati, le manopole e il tasto **ON/OFF**, che si accende rosso quando l'effetto è attivo.
Si possono combinare a piacere: per esempio TIME FX su una rotella e X-PAD sull'altra, o lo stesso modo su entrambe.

In alto: spia **REKORDBOX** (aperto / in avvio; clic = aprilo o portalo in primo piano), spia **MIDI**
(FLX6 collegata; lampeggia a ogni comando), spia **AUDIO** (uscita e latenza) e scelta dell'**USCITA**.
In basso: meter IN/OUT, contatori di vuoti/scarti del buffer e una riga con legenda comandi, suggerimenti ed errori.

All'avvio compare subito una **schermata di caricamento** grande come il pannello, nello stesso stile: logo, barra che
avanza a ogni fase (motore audio, schede audio, effetti) e stato di rekordbox, che si apre insieme. Quando il pannello è
pronto prende il suo posto senza salti né sfarfallii. Chiudendo la finestra durante il caricamento il programma esce.

**Overlay**: quando Time FX non si vede, perché è ridotto a icona o perché un'altra applicazione in primo piano lo copre
per almeno metà (per esempio rekordbox a tutto schermo), compare una finestrella sempre in primo piano con **FX 1** e
**FX 2**: effetto (o X-PAD), BEAT o TIME (o suono e suddivisione),
barra e valore del LEVEL (o del volume), stato **ON** (rosso; blu mentre suona la coda), più BPM, stato del tempo e le
4 spie del beat. Non prende il focus: tastiera e mouse restano a rekordbox. Si **trascina** dove vuoi (la posizione
resta ricordata), **doppio clic** = riapre Time FX, **clic destro** = la nasconde finché non torni su Time FX. Il tasto
**OVERLAY** in basso nel pannello la accende o spegne (ricordato al prossimo avvio).

## Modo TIME FX

Effetti allineati ai mixer DJM (manuali DJM-A9 e DJM-V10), calcolati dal programma sul master (le due sezioni sono in
serie). Si scelgono con i tasti **EFFETTO**; schermo, etichette e manopole cambiano con l'effetto, con i nomi dei DJM.
Comandi come la sezione Beat FX dei DJM: **rotella = LEVEL/DEPTH**, **SHIFT + rotella = TIME**,
**tasto selezione = BEAT ▶**, **SHIFT + tasto selezione = BEAT ◀**, **tasto ON = ON/OFF** (il LEVEL/DEPTH resta dove
l'hai lasciato, come la manopola del DJM).

| Effetto | Sul DJM | Rotella | SHIFT + rotella | Selezione | Tasto ON |
|---|---|---|---|---|---|
| **ECHO** | Beat FX ECHO | LEVEL/DEPTH | TIME 1–4000 ms | BEAT (1 ms) → 1/16 → 1/8 → 1/4 → 1/2 → 3/4 → 1 → 2 → 4 → 8 → 16 | ON/OFF (spegnendo: REVERB o CUT) |
| **DELAY** | Beat FX DELAY | LEVEL/DEPTH | TIME 1–4000 ms | BEAT come ECHO | ON/OFF (spegnendo: REVERB o CUT) |
| **DUB ECHO** | Send FX DUB ECHO (V10) | SIZE/FEEDBACK | TIME 10–4000 ms | BEAT 1/16 … 16 (all'inizio 3/4) | mandata: **tocca** = aperta/chiusa, **tieni** = finché premi |
| **FILTER** | Color FX FILTER | COLOR: destra passa-alto, sinistra passa-basso, centro spento | PARAMETER = risonanza | 20 → 40 → 60 → 80 % | ON/OFF |

- **BEAT**: come i tasti BEAT ◀▶ dei DJM, il TIME è una frazione di beat calcolata dai BPM che il programma ricava
  dal master (sullo schermo: clic sui BPM = TAP, rotella del mouse = ±0,1, clic destro = scrivili; vedi sotto, MAN).
  Girando SHIFT + rotella il TIME diventa libero in ms (il BEAT si spegne),
  come la manopola TIME dei DJM; un BEAT più lungo di 4000 ms si ferma a 4000 (la corsa del TIME dei DJM).
  **SHIFT + selezione** torna al BEAT precedente (BEAT ◀); in ECHO e DELAY, da 1/16 va a **1 ms** (la manopola TIME
  tutta a sinistra) in un colpo solo, e la selezione da 1 ms riporta a 1/16. Sullo schermo c'è anche il tasto **1ms**.
- **ECHO**: ripetizioni che si attenuano (ognuna al 67% della precedente), tarate sul DJM usato da Martin Garrix nel
  suo DJ mix (vedi sotto): l'originale resta pieno e le ripetizioni si sommano, salendo col LEVEL/DEPTH (100% = la
  prima forte quanto l'originale). Nessuno smorzamento: a 1 ms il pettine metallico arriva fino agli alti, come sul DJM.
  A time corti (fino a 20 ms) il volume resta costante; sopra i 60 ms (eco "a beat") non viene compensato, così la
  coda continua quando la musica si ferma (a LEVEL/DEPTH alto tutto scende un po' per fare spazio alle ripetizioni).
  Time che scivola (glide ~40 ms), eco senza bassi.
  Spegnendo: **REVERB** (l'originale torna pieno e l'eco sfuma in un riverbero ~2 s) o **CUT** (esce in 10 ms).
- **DELAY**: come il DELAY dei DJM, una ripetizione sola. A time cortissimi, mescolata all'originale, dà il suono
  "a pettine" (vuoto, metallico) che scivola girando il time.
- **FX FREQUENCY** (ECHO e DELAY, come i tasti LOW / MID / HI del DJM-A9): sullo schermo, l'effetto lavora solo sulle
  bande accese (confini 250 Hz e 2,5 kHz); quelle spente passano pulite, per esempio l'eco senza toccare la cassa.
- **DUB ECHO**: come le Send FX del DJM-V10, l'audio entra nell'eco solo mentre la mandata è aperta; le ripetizioni
  continuano sopra la traccia, che intanto va avanti pulita. SIZE/FEEDBACK da una ripetizione sola a una coda lunghissima
  (per accorciarla: rotella a sinistra), **TONE** sullo schermo (a sinistra ripetizioni piene e scure, a destra chiare e
  sottili). Ripetizioni senza bassi, sempre più scure e con saturazione morbida; cambiando il time scivolano di tono
  come un nastro. Rispetto al DUB ECHO dei Color FX di rekordbox (per canale) lavora sul master e a tempo coi BPM.
- **FILTER**: come il Color FX FILTER dei DJM ma su tutto il mix (sulla FLX6 ci sono solo i filtri per canale):
  COLOR a destra il passa-alto svuota i bassi nel build-up, a sinistra il passa-basso, al centro è spento (con uno
  "scatto" di ~5°: ci torni facilmente girando); il taglio scivola senza click. ON/OFF lascia il COLOR dov'è.

Accendere e spegnere non fa click (dissolvenza di 10 ms). Le code (eco, riverbero, dub echo) continuano anche se
abbassi il fader del canale in rekordbox: Time FX lavora sul master.

| Comando FLX6 | Nella finestra |
|---|---|
| Rotella Merge FX | manopola destra / barra sullo schermo (trascina, clic o rotella del mouse) |
| SHIFT + rotella | manopola sinistra (TIME / PARAMETER) |
| Tasto selezione Merge FX | tasti BEAT (o preset) sullo schermo: il successivo |
| SHIFT + tasto selezione | il precedente (ECHO/DELAY: da 1/16 a 1 ms, tasto **1ms**) |
| Tasto ON Merge FX | tasto ON/OFF |
| — | tasti EFFETTO e RELEASE FX, FX FREQUENCY, TONE (ricordati al prossimo avvio) |

### Come si fa il build-up "Garrix"
Misurato su quattro build-up del suo DJ mix *Martin Garrix Presents IDEM at RAI Amsterdam* (tracce 07, 12, 19, 21):
fa sempre la stessa mossa, nelle ultime 1–2 battute prima del drop.
1. ECHO a BEAT **1/16** (sul DJM 29 ms; da 1 ms basta un tocco di selezione), LEVEL/DEPTH ~25–30%, tasto **ON**
   (0,5–2 s prima del passo 2).
2. **SHIFT + selezione** → TIME **1 ms** di colpo, come lui (per scendere piano 29 → 28 → 27… → 1, come nel suo 07:
   SHIFT + rotella a sinistra), e lo tiene 1–3 s, fino al drop.
3. Mentre sale la tensione può alzare la rotella: nei suoi build-up sta tra il **20 e il 50%** (oltre è più "robotico").
4. Al drop (nel buco prima del drop) tasto **ON** → spento di colpo: RELEASE FX = **CUT** (con REVERB resta una coda).

Opzionale: FX FREQUENCY senza LOW per non toccare la cassa.

## Modo X-PAD

Come l'X-PAD dell'RMX-1000: finché tieni premuto suona, a tempo con il pezzo, il suono scelto.
Il primo colpo cade sulla suddivisione successiva; un tocco breve fa un colpo solo (il ROLL invece va tenuto).

- **ROLL**: ripete un pezzo del master lungo quanto la suddivisione, come il ROLL dei DJM (BEAT 1/16–16, al massimo
  4 s come il loro TIME; qui anche 1/32); lasciando, torna il pezzo.
- **KICK, SNARE, CLAP, HI-HAT**: batteria stile 909 calcolata dal programma, oppure i tuoi WAV in `samples/`
  (`kick.wav`, `snare.wav`, `clap.wav`, `hihat.wav`, PCM 16/24/32 bit): si ricaricano da soli quando li cambi.

| Comando FLX6 | Nella finestra | Funzione |
|---|---|---|
| Rotella Merge FX | manopola BEAT / zona del PAD | suddivisione: 16 → 8 → 4 → 2 → 1 → 1/2 → 1/4 → 1/8 → 1/16 → 1/32 di beat |
| SHIFT + rotella | manopola / barra VOLUME (ROLL: LEVEL/DEPTH) | volume dei colpi; per il ROLL, come il LEVEL/DEPTH dei DJM, quanto copre il pezzo |
| Tasto selezione Merge FX | tasti SUONO | ROLL → KICK → SNARE → CLAP → HI-HAT (SHIFT + selezione: all'indietro) |
| Tasto ON Merge FX **tenuto** | tasto ON/OFF o PAD tenuti premuti | suona |

**Snare roll da build-up**: SNARE a 1/4, tieni ON e gira la rotella mentre sale la tensione: 1/4 → 1/8 → 1/16 → 1/32, poi lascia sul drop.

**Il tempo** lo trova da solo dal master (energia della cassa): in alto a destra sullo schermo BPM, stato e 4 spie che
si accendono a tempo con quello che senti, contando 1 → 2 → 3 → 4 senza mai tornare indietro (anche quando il tempo
cambia). Le suddivisioni da 4, 8 e 16 beat partono sulla spia 1 (quelle da 2 sulla 1 o sulla 3) e restano allineate. La spia 1 non è per forza
l'inizio della battuta del pezzo: il programma non sa dov'è il "primo".

| Stato | Significato |
|---|---|
| CERCO... | servono qualche secondo di cassa (dopo l'avvio o un cambio pezzo) |
| AUTO | agganciato e segue il pezzo (anche se cambi tempo) |
| TIENE | break senza cassa: resta il tempo di prima, così i roll del build-up restano a tempo |
| TAP | tempo battuto a mano (poi il rilevamento lo affina e torna AUTO) |
| MAN | BPM scelti a mano: restano quelli finché premi AUTO; il beat (spie, X-PAD) segue ancora il master |

Se sbaglia: **TAP** (batti almeno 3 volte a tempo), **× 2 / ÷ 2** (ha trovato la metà o il doppio),
**½** (le spie lampeggiano in levare: succede se il basso in levare è più forte della cassa).

**BPM a mano** (MAN), sui BPM dello schermo (X-PAD e TIME FX): **rotella del mouse** = ±0,1 BPM, **clic destro** =
scrivili (es. 128 o 127,5; vuoto = di nuovo AUTO). Il tasto **AUTO** (fila TEMPO dell'X-PAD) è acceso col rilevamento
automatico e si spegne in MAN; premuto, torna al rilevamento partendo dai BPM scelti. ×2, ÷2 e ½ funzionano anche in MAN,
e i BPM a mano restano se l'audio si riavvia.
Sui pezzi di prova (house/EDM sintetici 90–174 BPM) trova il tempo esatto in 4–6 s e il beat entro ±10 ms.

## Installazione

Testato su: Windows 11 Home **26H2** (build 26300), rekordbox **7.2.17**, Python **3.13**, DDJ-FLX6 (driver audio di classe Windows, senza ASIO Pioneer).

1. **Windows 11 24H2 o successivo** (serve il MIDI multi-client: con 22H2 la porta della FLX6 è esclusiva di rekordbox → `PortMidi: Host error`).
2. **Python 3.13** (con tcl/tk, incluso di default nell'installer) e dipendenze:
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

- Doppio clic su **`Time FX.bat`**: si apre la finestra (senza console) e **si apre anche rekordbox** se non è già aperto
  (la versione più recente installata in `Program Files\rekordbox`). L'audio di Time FX parte quando rekordbox è pronto
  (spia AUDIO "REKORDBOX..." nel frattempo): se partisse prima, dal cavo arriverebbe silenzio. Modo di ogni rotella, uscita audio
  (**DDJ-FLX6** o **CASSE PC**, in alto a destra), effetti, release, suoni X-PAD, tempo e posizione della finestra
  restano salvati in `settings.json`.
- Una sola copia alla volta: rilanciandolo, la finestra già aperta torna in primo piano.
- Da riga di comando:
  ```
  python time_fx.py              # finestra (con console: utile per vedere eventuali errori)
  python time_fx.py flx6         # forza l'uscita FLX6 (WASAPI condiviso, 4 canali, 44,1 kHz)
  python time_fx.py pc           # forza le casse PC Realtek (WASAPI esclusivo, 48 kHz)
  python time_fx.py --no-rekordbox   # non aprire rekordbox (lo segue comunque se lo apri tu)
  python time_fx.py --list       # elenca i dispositivi audio
  ```
- Se rekordbox viene chiuso e riaperto, Time FX riapre l'audio da solo quando è pronto (prima andava fatto a mano).
  In ogni caso un **clic sulla spia AUDIO** riavvia l'audio, come chiudere e riaprire il programma.
- Se la FLX6 viene scollegata o non c'è all'avvio, il programma la cerca da solo ogni 2 s (clic sulla spia MIDI per forzare).
- Per l'X-PAD: suoni tuoi in `samples/` accanto al programma (si ricaricano da soli).
- Avviato da `Time FX.bat` gli errori finiscono in `time_fx.log`.

Latenza aggiunta: ~48 ms (FLX6, WASAPI condiviso) / ~36 ms (casse PC).

## Parametri

Suono degli effetti, in cima a `fx_effects.py`. ECHO (e DELAY):

| Parametro | Default | Effetto |
|---|---|---|
| `FEEDBACK` | 0.67 | ogni ripetizione rispetto alla precedente (misurato sul DJM: 0,6–0,7; più alto = più "robotico"; oltre 0,95 fischia) |
| `WET_MAX` | 1.0 | volume della prima ripetizione a LEVEL/DEPTH 100% (l'originale resta pieno) |
| `DAMP_HZ` | 0 | smorzamento delle ripetizioni (0 = nessuno, come il DJM; es. 6000 = più scure e morbide) |
| `GLIDE_MS` | 40 | velocità di scivolamento del time |
| `WET_LOWCUT_HZ` | 150 | taglio bassi dell'eco |
| `LOUDNESS_MATCH` | True | volume costante a time corti (fino a `LONG_FROM_MS`) |
| `RELEASE_RT60_S` | 2.0 | durata della coda del riverbero (RELEASE FX = REVERB) |
| `RELEASE_GAIN` | 1.0 | volume del riverbero |
| `RELEASE_FEED_MS` | 150 | per quanto l'eco continua a entrare nel riverbero dopo il tasto ON |

Comportamento "da DJM" di ECHO e DELAY:

| Parametro | Default | Effetto |
|---|---|---|
| `BEATS` | 1/16 … 16 | valori del tasto selezione (BEAT) |
| `LONG_FROM_MS` / `LONG_FULL_MS` | 20 / 60 | tra questi time il volume costante sfuma: l'eco "a beat" non viene compensato (la coda resta) |
| `LONG_HEADROOM` | 0.3 | eco a beat a LEVEL/DEPTH 100%: quanto scende tutto (originale e ripetizioni) per fare spazio |
| `FADE_MS` | 10 | dissolvenza di ON/OFF e delle bande (niente click) |
| `WARM_MS` | 150 | dopo l'ON il volume costante si adatta in fretta (niente picco di volume) |
| `FX_FREQ_HZ` | 250 / 2500 | confini delle bande FX FREQUENCY (crossover Linkwitz-Riley 24 dB/ottava) |

FILTER e DUB ECHO:

| Parametro | Default | Effetto |
|---|---|---|
| `FILTER_HP_MAX` / `FILTER_LP_MIN` | 8000 / 80 Hz | dove arriva il taglio con il COLOR tutto a destra / a sinistra |
| `FILTER_GLIDE_MS` | 12 | quanto scivola il taglio |
| `DUB_WET` | 0.8 | volume delle ripetizioni |
| `DUB_FB_MAX` | 0.95 | feedback con SIZE/FEEDBACK al massimo |
| `DUB_TONE_HZ` | (120, 1200) / (300, 3500) / (1000, 9000) | TONE tutto a sinistra / al centro / tutto a destra: taglio bassi e alti delle ripetizioni |
| `DUB_GLIDE_MS` | 120 | scivolamento di tono cambiando il time |

Valori iniziali e intervalli sono nelle classi degli effetti (`level_default`, `time_range`, `time_default`,
`beat_default`, `time_presets`).
Colori, in `fx_look.py` (valgono per pannello e schermata di avvio): `THEME = "djm"` (nero e grigi con accento blu come i mixer DJM; rosso per ON/OFF acceso,
verde per spie di stato e meter) oppure `"arancio"` (il tema precedente).

Audio e controller, in cima a `fx_engine.py`:

| Parametro | Default | Effetto |
|---|---|---|
| `OUTPUTS` | flx6, pc | uscite selezionabili (dispositivo, host API, canali, esclusivo, frequenza) |
| `BLOCK` | 128 | campioni per blocco (~2,9 ms) |
| `LEVEL_TURNS` | 0.5 | giri di rotella per 0 → 100% (TIME FX; FILTER: dal centro a un estremo); SHIFT: 1 giro = tutto il TIME |
| `HOLD_S` | 0.3 | DUB ECHO: tasto ON tenuto più di così = manda solo finché è premuto |
| `CENTER_DETENT` | 0.03 | FILTER: zona morta al centro della rotella (3% di corsa ≈ 5°) |
| `KNOB_TICKS_PER_TURN` | 2400 | scatti per giro della rotella (misurati) |
| `RETRY_S` / `STALL_S` | 5 / 1,5 | nuovo tentativo dopo un errore audio / audio fermo dopo tot secondi senza dati dal cavo |

rekordbox, in cima a `fx_rekordbox.py`:

| Parametro | Default | Effetto |
|---|---|---|
| `READY_DELAY_S` | 5 | dopo che compare la finestra di rekordbox, attesa prima di aprire l'audio |
| `LAUNCH_TIMEOUT_S` | 90 | se la finestra non si vede, l'audio parte comunque dopo tot secondi |

X-PAD, in cima a `fx_xpad.py` (suddivisioni in `DIVS`) e `XPAD_TICKS_PER_STEP` in `fx_engine.py`:

| Parametro | Default | Effetto |
|---|---|---|
| `BPM_HINT` | 128 | tempo di partenza: la ricerca sta tra hint/√2 e hint·√2 (× 2 / ÷ 2 lo spostano, e viene ricordato) |
| `BEAT_DELAY_MS` | 13 | compensazione del ritardo con cui si "vede" l'attacco della cassa |
| `MIN_CONFIDENCE` | 0.12 | sotto questa regolarità il tempo resta quello di prima |
| `ROLL_FADE_MS` | 1.5 | sfumatura ai bordi di ogni ripetizione del ROLL |
| `ROLL_MAX_S` | 4.0 | ripetizione più lunga del ROLL (come il TIME dei DJM) |
| `MAX_VOICES` | 8 | colpi che suonano insieme |
| `XPAD_TICKS_PER_STEP` | 120 | scatti di rotella per passare alla suddivisione successiva |

## Aggiungere un effetto

1. In `fx_effects.py` una classe derivata da `Effect`: nome e famiglia sul DJM (`category`), etichette e intervalli
   dei due parametri (`level_label` / `level_knob`, `level_range` — bipolare come FILTER — `time_label` / `time_knob`,
   `time_unit` ms o %, `time_range`, `beats` o `time_presets`), comportamento del tasto ON (`on_mode`: "toggle" o
   "send", `releases`), `bands` / `tone` se servono, e i metodi `process(x, level, time, send, bands, tone)` /
   `release(level, mode)` (process riceve il TIME già in ms e level 0 quando è spento); i cicli per campione in un
   kernel `@njit`.
2. Aggiungerla a `EFFECTS`. La GUI crea da sola tasto, etichette, BEAT o preset, FX FREQUENCY / TONE e tasti RELEASE FX;
   `warm_up()` la compila prima di aprire l'audio.

## Leggerezza

Pensato per girare accanto a rekordbox:

- GUI in **tkinter** (inclusa in Python, ~4 MB): tutto disegnato su un Canvas, aggiornato 30 volte al secondo
  solo dove qualcosa cambia; a finestra ridotta a icona non lavora. ~1% di un core.
- **Niente scipy**: filtro passa-alto, mix e limiter sono nei kernel numba.
- Effetto spento = **nessun calcolo audio**. Mentre lavorano: ECHO / DELAY ~0,6% di un core (~1% con le bande
  FX FREQUENCY divise), FILTER 0,65%, DUB ECHO ~0,45% (prima, con la versione classica dell'echo, ~13%).
  Memoria per i time fino a 4 s: ~2 MB per effetto scelto, ~1,4 MB per il ROLL.
- X-PAD: ricerca del tempo ~0,2% sempre; mentre suona 0,15% (ROLL) – 0,9% (snare a 1/32, 8 colpi sovrapposti).
- RAM ~180 MB (prima ~205 MB): ~125 MB sono numba/LLVM, il prezzo per elaborare l'audio campione per campione
  con pochissima CPU.

(Misure su un server Linux ARM con audio simulato; su Windows i numeri cambiano un po'.)

## Altri strumenti (in pausa)

### RMX Lite — `rmx_lite.py`, `config.toml`
Rotella Merge FX come una RMX-1000 "lite": scene in cui una rotella muove più slot FX di rekordbox con curve diverse
(es. echo subito, filtro dalla metà, reverb nel finale), accensione automatica degli slot (ON momentary) e RELEASE con dissolvenza.
Manda CC/note a rekordbox tramite una porta **loopMIDI** "RMX-Lite" (mappatura `mapping/RMX-Lite.midi.csv`).
Profilo mappature: `mapping\apply.ps1` (senza `-Profile`). Non usarlo insieme a Time FX: leggerebbero la stessa rotella.

### Time Knob — `time_knob.py`
Rotella Merge FX destra come knob TIME **dentro rekordbox** (`FX1AdjustTime`/`FX2AdjustTime` via loopMIDI),
segue l'ultima sezione Beat FX toccata, tasto selezione = snap al minimo. Limite: rekordbox si ferma a **10 ms**,
da qui la nascita di Time FX. Profilo: `mapping\apply.ps1 -Profile time-knob`.

### Utility
- `sniff.py` / **`Sniff.bat`** (doppio clic) — mostra e registra in `sniff.log` i messaggi MIDI della FLX6, anche con
  rekordbox aperto. Per il knob LEVEL/DEPTH della sezione Beat FX: su FX 1 e poi su FX 2 gira LEVEL/DEPTH da zero al
  massimo, premi BEAT FX ON/OFF e poi SHIFT + ON/OFF; chiudi con Ctrl+C e manda `sniff.log`.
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
| SHIFT + tasto selezione | nota 48 (`9430` / `9530`, `MFXnSelectDown` nella mappatura di rekordbox) |
| Sezione Beat FX 1 / 2 | canale 5 / 6 |
| Mappature rekordbox | base in `C:\Program Files\rekordbox\<ver>\MidiMappings\`, utente in `%APPDATA%\Pioneer\rekordbox6\MidiMappings\` |
| Merge FX nella mappatura | tipo `RotaryAsKnob`, opzione `RO` → non riassegnabile |
| Tasti | riassegnabili, una funzione per comando |
| Echo rekordbox | time minimo 10 ms |
| Audio FLX6 su Windows | dispositivo "Linea (DDJ-FLX6)", 4 canali (1/2 master, 3/4 cuffie); solo WASAPI condiviso 44,1 kHz funziona (WDM-KS/esclusivo no) |

## Problemi noti / risoluzione

- **Spia MIDI rossa con `PortMidi: Host error`** → Windows senza MIDI multi-client (serve 24H2+).
- **Nessun audio** → rekordbox non esce su "CABLE In 16ch", oppure l'audio va riavviato (clic sulla spia AUDIO).
  Meter IN fermo = non arriva audio dal cavo. Time FX riavvia l'audio da solo se il cavo smette di mandare dati
  o se rekordbox viene riaperto.
- **rekordbox non si apre** → spia REKORDBOX rossa "NON TROVATO": non è in `Program Files\rekordbox\<versione>`;
  aprilo a mano (Time FX lo segue lo stesso).
- **Distorsione / scatti con le casse PC** → usare 48 kHz (già impostato nel profilo `pc`).
- **Piccoli click rari** → i clock di VB-CABLE e della scheda di uscita derivano; il buffer scarta un blocco ogni tanto
  (contatore SCARTI in basso a destra).
- **Al primo avvio "AVVIO..." per qualche secondo** → numba compila gli effetti (poi li prende dalla cache);
  succede prima di aprire l'audio, così lo stream non si blocca.
- **Il tasto ON accende il Merge FX vero** → mappatura `time-fx` non installata (va installata a rekordbox chiuso).
- **X-PAD fuori tempo** → guarda le spie: se lampeggiano in levare premi ½, se vanno al doppio/metà × 2 / ÷ 2,
  altrimenti TAP. Con pezzi senza cassa regolare (intro, ambient) il tempo resta quello di prima.
- **WAV dell'X-PAD non caricati** → solo PCM (non float): la riga in basso dice quale file e perché.
- **Errori senza console** → vedi `time_fx.log`, oppure avvia con `python time_fx.py`.

## Struttura del repository

```
time_fx.py            Time FX: avvio, impostazioni, finestra (attivo)
fx_ui.py              GUI stile DJM (tkinter), facce TIME FX e X-PAD
fx_look.py            aspetto comune: dimensioni, caratteri, colori (THEME)
fx_splash.py          schermata di avvio (solo tkinter: compare prima di numpy, numba e audio)
fx_engine.py          sezioni FX, audio (cavo -> effetti -> uscita), MIDI FLX6
fx_effects.py         effetti TIME FX come i DJM (ECHO, DELAY, DUB ECHO, FILTER, FX FREQUENCY, riverbero di release), kernel numba
fx_xpad.py            X-PAD: rilevamento del tempo, ROLL, batteria (sintetizzata o da samples/)
fx_rekordbox.py       apre rekordbox insieme a Time FX e si accorge di quando è pronto o viene riavviato
Time FX.bat           avvio rapido senza console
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
- [x] Scegliere la versione definitiva dell'effetto → la nuova (ex Merge FX destro)
- [x] Finestra al posto della console, predisposta per più effetti
- [x] X-PAD stile RMX-1000 (roll, kick, snare, clap, hi-hat) con tempo rilevato dal master
- [x] ECHO tarato sul DJM (misurato sul DJ mix di Garrix: echo 1/16 → 1 ms)
- [ ] Tarare gli altri effetti rispetto ai DJM (a orecchio, su un DJM vero)
- [x] DELAY, FILTER sul master, DUB ECHO
- [x] Effetti allineati ai DJM-A9 / DJM-V10: range, BEAT, ON/OFF, FX FREQUENCY, TONE, nomi
- [ ] Knob LEVEL/DEPTH della sezione Beat FX della FLX6 per Time FX (servono i messaggi MIDI: `sniff.py`)
- [ ] Altri effetti dei DJM (SHIMMER, TRIPLET FILTER, TRIPLET ROLL, isolatore sul master) e altri release FX
- [ ] Scelta dell'effetto dalla FLX6 (es. SHIFT + tasto ON: nota 49, `MFXnAbort` nella mappatura di rekordbox)
- [ ] Ricampionamento adattivo per eliminare i click da deriva dei clock
- [ ] Uscita cuffie (canali 3/4) separata dal master
