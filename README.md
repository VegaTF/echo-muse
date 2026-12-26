# echo-muse

Turns an Amazon Echo Dot into a voice speaker for **Muse**, Meta's AI assistant: say "Oye Muse", ask, and it answers
and hangs up, like Alexa, but it is your own Muse, with its memory, calendar and tools. It also does what people use
a smart speaker for every day: timers and alarms, volume, music from a phone over Bluetooth.

The Echo runs [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist) instead of Alexa and streams its
microphone to this bridge on a home server, which detects the wake word and holds a realtime voice call with Muse
through the [Muse Gadget SDK](https://github.com/meta/muse-gadget-sdk). No cloud service of its own, no API costs.

> The speaker's own commands, its spoken messages and the docs for Muse are in **Spanish** for now. Other languages
> need a Vosk model and the phrase lists in `echo_muse/intents.py`; contributions welcome.

## What it does

| Say | What happens |
|---|---|
| "Oye Muse, ¿qué tengo mañana?" | Muse answers and the call closes. If Muse asks something back, the speaker keeps listening. |
| "Oye Muse" and nothing | Closes after 5 s. A wake word said mid-sentence is ignored; said twice, it is taken. |
| "Para", "cállate" | Cuts Muse off at once. "Oye Muse" mid-reply cuts it off and listens. |
| "Gracias", "ya está", "adiós" | Muse finishes its sentence and the call closes. |
| "Vamos a hablar un rato" | Conversation mode: listens between replies until you say goodbye. |
| "Sube el volumen", "más bajo" | The Echo's own volume, with its own sound, no words. |
| "Pon un temporizador de diez minutos" | Muse sets it; it rings like an alarm clock. |
| "Despiértame los laborables a las siete" | A repeating alarm. "Mañana no me despiertes" skips one. |
| "Para" / "Pospón quince minutos" while it rings | Stops it / rings again in exactly 15 minutes (9 by default). |
| "Activa el Bluetooth" | Two minutes for a phone to pair; then back to Muse. |

Muse can also speak on its own (`altavoz decir`), never in the quiet hours unless urgent, and only when someone is
home if you list your phones. You get a message if the speaker stops working.

## Requirements

- An Echo Dot 4 with echo-dot-assist installed (other Echos it supports should mostly work).
- A Linux host on the same network, always on (a home server or a Raspberry Pi 4/5), with `adb`.
- A Muse account with the Gadget SDK installed and paired on that host (`/opt/musegadget`).
- The SDK's wake word library, built with its `linux/wakeword/build.sh --out build/wakeword`.

## Install

1. Set up the Echo: [docs/echo-setup.md](docs/echo-setup.md).
2. On the host:
   ```sh
   git clone https://github.com/VegaTF/echo-muse && cd echo-muse
   sudo ./install.sh
   ```
   It installs the Python packages into the SDK's environment, downloads the Vosk model, installs the `altavoz`
   command and the services (the bridge and a daily backup), and creates `/etc/echo-muse/echo-muse.conf`.
3. Fill in `ECHO_HOST` and `MUSE_VM_ID` in that file (every setting is explained in [.env.example](.env.example)),
   add Muse's account to the `muse` group, and `sudo systemctl restart echo-muse`.
4. Teach Muse how to behave on the speaker: [docs/muse-instructions.md](docs/muse-instructions.md).

Logs: `journalctl -u echo-muse -f`. Run `sudo ./install.sh` again after pulling an update.

## The `altavoz` command

What Muse runs to drive the speaker; you can too (members of the `muse` group):

```sh
altavoz temporizador 10m pasta          altavoz lista
altavoz alarma 07:00 --repetir laborables altavoz cancelar <id|nombre|todo>
altavoz saltar <id|nombre>              altavoz posponer [minutos]
altavoz decir "La lavadora ha terminado" [--urgente]
altavoz volumen +2                      altavoz bluetooth
```

## How it works

See [docs/architecture.md](docs/architecture.md). In short: one realtime Muse call per wake word; a small
closed-vocabulary recognizer (Vosk) for the speaker's own commands; a state machine that decides when a call is
over; and the Echo's ring and sounds kept in step with what is really playing.

## Development

```sh
python3 -m unittest discover tests                    # unit tests
/opt/musegadget/venv/bin/python -m scenarios.run      # whole turns against a simulated Echo and Muse
```

The scenarios need a [Piper](https://github.com/rhasspy/wyoming-piper) voice on `127.0.0.1:10200` for the speech.
On a running bridge, creating `/run/echo-muse/wake` acts as a wake word and `/run/echo-muse/inject.pcm` (16 kHz PCM)
replaces the microphone after it: a scripted request on the real Echo.

## Not yet

- The wake word is the SDK's "Hey Muse"; a model trained for "Oye Muse" in Spanish is in progress (`training/`).
- Smart home devices: Muse controls what it can reach itself; nothing here talks to lights or plugs directly.
- Calls on the Echo are not used.
