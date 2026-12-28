# Cómo funciona

```
 Echo Dot (hassmic, Wyoming)               puente (este repo, en un servidor de casa)                 Muse
 ─────────────────────────── micro 16 kHz ─▶ palabra ─▶ turno ─▶ llamada de voz en tiempo real ─────▶ (Gadget SDK)
  anillo, sonidos, altavoz ◀── audio 24 kHz y eventos del anillo ──────◀ audio y eventos de Muse ◀────
                                            │
                  Vosk (vocabulario cerrado): para, gracias, volumen, música, luces, Bluetooth, pospón
                  socket de control ◀── altavoz (lo usa Muse: temporizadores, alarmas, avisos)
```

## Un turno

`bridge.py` abre un **turno** por cada palabra de activación; `turn.py` guarda su estado y decide qué viene tras
cada respuesta.

1. **Activación.** El modelo de palabra del SDK escucha el micrófono en reposo. `wake_gate.py` descarta la palabra
   dicha a mitad de una charla (casi todo voz en el segundo anterior); repetida en menos de 8 s sí vale, para que
   funcione con la tele puesta.
2. **Escucha.** 5 s para empezar a hablar (`FOLLOW_UP_SECONDS`). Cada tramo de voz aplaza el final, así que una
   explicación larga nunca se corta; tras la última voz Muse tiene 8 s para responder.
3. **Muse trabaja y responde.** Mientras Muse consulta algo, el turno espera y el anillo muestra *pensando*. Cada
   respuesta se retiene hasta que llegan sus primeras palabras, que vienen antes que la voz: si solo anuncia lo que
   va a hacer («Miro el tiempo», «Haré el intento», `intents.announces`) se descarta al llegar la respuesta o la
   acción, como en Alexa; si no, suena al momento. Tras una acción visible (`altavoz` casa, música, volumen) el
   altavoz dice «Vale» y no reproduce a Muse. El micrófono no le llega a Muse mientras suena o espera su voz: el SDK
   va en semidúplex pero no sabe de la voz retenida. Una orden que repite palabras que Muse acaba de decir («…para
   ti») es su voz devuelta por el micrófono y se ignora; la palabra de activación corta siempre.
4. **Qué sigue** (`TurnState.next`): si la respuesta acaba en pregunta, o en modo charla, vuelve a escuchar; si no,
   el turno termina. Suena el cierre y después el evento `error`, que le dice a hassmic que la petición ha acabado:
   en modo dúplex es el único evento que la cierra.

En paralelo, un reconocedor Vosk con vocabulario cerrado (`commands.py`, `intents.py`) oye las órdenes del propio
altavoz: "para" corta a Muse, "gracias" cierra tras su última frase, "sube el volumen" pulsa el botón del Echo,
"vamos a hablar" sigue escuchando entre respuestas, "activa el Bluetooth" abre el emparejamiento, "enciende la
bombilla" la enciende por Alexa. Los nombres de los aparatos se añaden al vocabulario porque el reconocimiento de
Muse a veces los confunde, dichos tan cortos; solo ellos y los verbos, que cada palabra de más hace a Vosk dudar de
las demás ("ya está" dejaba de entenderse). Un vocabulario
cerrado hace que las palabras sueltas sean rápidas (unos 60 ms) y fiables; primero se probó Whisper y era lento y se
equivocaba con órdenes de una palabra.

## El anillo

hassmic muestra *escuchando* con un evento de detección, *pensando* con voice-stopped, *hablando* mientras suena
audio, y vuelve a reposo con un error o al acabar la respuesta. El puente sigue lo que muestra el anillo a partir del
audio que envía de verdad (`Turn.ring`), para que las respuestas seguidas no lo hagan parpadear ni repitan el sonido
de activación.

## Lo que el altavoz hace por su cuenta

`announcer.py` hace sonar temporizadores, alarmas y avisos cuando no hay turno abierto, de uno en uno. Las alarmas
suenan como un despertador que sube de volumen durante 30 s, como mucho un minuto; la palabra de activación o "para"
las apagan, y "pospón [n minutos]" las aplaza. Temporizadores y alarmas se guardan en `STATE_DIR/alarms.json`
(`schedule.py`). `control.py` sirve la orden `altavoz` por un socket Unix para el grupo `muse`: Muse pone
temporizadores y habla a través de él. Los avisos respetan `QUIET_HOURS` y `PRESENCE_HOSTS` (`policy.py`).

Lo que dice el propio altavoz («Vale», recordatorios, nombres de temporizadores, avisos) suena con la voz de Muse
(`muse_voice.py`): se le pide que lo diga en un chat aparte, se descarga su voz y se guarda en `STATE_DIR/voice`.
Recordatorios y temporizadores se preparan al ponerlos, así suenan a su hora aunque falle la red; sin Muse o sin
`ffmpeg`, `tts.py` usa la voz local de Piper.

## Música del móvil

hassmic no informa por Wyoming de si suena música, así que `media.py` mira en reposo si la salida de audio del Echo
está en marcha y, para controlarla, pulsa el botón de acción como lo haría una persona: una vez pausa o reanuda, dos
salta adelante y tres vuelve atrás. Las palabras de música solo son del altavoz mientras suena (o la pausaste por
voz); si no, se las queda Muse.

## Que no se caiga

- El enlace con el Echo se comprueba con ping cuando está callado y se reconecta cada 3 s (`_keep_echo_link`).
- `health.py` ejecuta `NOTIFY_COMMAND` si el Echo lleva 5 minutos fuera o tres llamadas seguidas no llegan a Muse, y
  otra vez cuando se recupera. Si Muse no responde, el altavoz lo dice en vez de quedarse callado.
- `deploy/restart-when-idle.sh` reinicia el servicio solo entre turnos.
- `deploy/backup.sh` (diario) guarda la configuración, las alarmas y los ajustes del propio Echo.
- Con `SAVE_FALSE_WAKES=1` se guarda el audio de las activaciones que nadie siguió, para entrenar mejor la palabra.

## Pruebas

- `tests/`: pruebas unitarias de las partes puras (`python3 -m unittest discover tests`), también en GitHub.
- `scenarios/`: turnos completos contra un Echo y un Muse simulados que imitan a hassmic y al SDK, con voz de Piper
  (`python -m scenarios.run [nombre...]`). Cada escenario es un comportamiento que notaría quien lo usa: no cortar
  mientras hablas, "para" corta una respuesta, posponer una alarma por voz, el Echo que se cae a mitad de respuesta.
