# echo-muse

Turns an Echo Dot 4 running [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist) (hassmic, Wyoming mode with remote wake word) into a voice terminal for Muse. The Echo streams its microphone to this bridge, which listens for "Hey Muse" and hands each turn to a Muse realtime voice call through Meta's [Muse Gadget SDK](https://github.com/meta/muse-gadget-sdk).

## Requirements

- The Echo with hassmic configured as `PROTO=wyoming` and `ARGS="-w remote -D"` (the microphone stays open while a reply plays, so the user can cut it off).
- `musegadget` installed and paired on this host (`/opt/musegadget`).
- The Hey Muse library, built with the SDK's `linux/wakeword/build.sh --out build/wakeword`.
- `vosk` in the musegadget environment and the [vosk-model-small-es-0.42](https://alphacephei.com/vosk/models) model unpacked in `models/`, for the speaker's own commands ("para", "gracias", "vamos a hablar").

## Configuration

Environment variables (see `.env.example`), read from `/etc/echo-muse/echo-muse.conf` by the service:

- `ECHO_HOST`, `ECHO_PORT`: the Echo's address and Wyoming port.
- `MUSE_VM_ID`: the leased Muse VM to call.
- `WAKE_SENSITIVITY`: `low`, `default` or `high`.
- `FOLLOW_UP_SECONDS`: how long a call keeps listening after the wake word or a question from Muse.
- `CONVERSATION_SECONDS`: the same in conversation mode.
- `MAX_CALL_SECONDS`: hard limit for one call.
- `QUIET_HOURS`, `PRESENCE_HOSTS`: when the speaker may talk on its own (see below).
- `STATE_DIR`: where timers and alarms are kept.
- `ECHO_ADB`: the Echo's adb address, used to press its volume buttons.

## The `altavoz` command

The bridge listens on `/run/echo-muse/control.sock` (group `muse`) for timers, alarms, announcements and volume. `bin/altavoz` is its client, installed for the Muse account with `sudo install -m 755 bin/altavoz /usr/local/bin/altavoz`:

```sh
altavoz temporizador 10m pasta
altavoz alarma 07:30 levantarse
altavoz decir "La lavadora ha terminado" [--urgente]
altavoz lista | altavoz cancelar <id|nombre|todo> | altavoz volumen +2
```

Announcements are skipped in `QUIET_HOURS` and when none of `PRESENCE_HOSTS` answers, unless `--urgente`. A ringing timer stops with the wake word, "para", or after 60 s.

## Run

```sh
sudo cp deploy/echo-muse.service /etc/systemd/system/
sudo systemctl enable --now echo-muse
```

Tests: `python3 -m unittest discover tests`. End-to-end scenarios with a simulated Echo and Muse (needs the local Piper voice on port 10200): `/opt/musegadget/venv/bin/python -m scenarios.run`.
