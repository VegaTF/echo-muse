# echo-muse

Bridge between an Echo Dot running echo-dot-assist (hassmic, Wyoming) and a Muse realtime voice call. Python 3.14
in the Muse Gadget SDK's venv (`/opt/musegadget/venv`); asyncio throughout; no web framework.

Installing it for someone rather than developing it: follow `docs/instalar-con-asistente.md` instead of this file.

## Map

- `echo_muse/bridge.py`: the core. Echo link, microphone routing, one turn per wake word, ring tracking.
- `echo_muse/turn.py`: what follows each reply (`TurnState.next`). Pure, unit-tested.
- Speaker's own commands: `intents.py` (phrases, Spanish) + `commands.py` (Vosk closed vocabulary).
- Speaking on its own: `announcer.py`, `schedule.py`, `policy.py`; `control.py` + `bin/altavoz` expose them.
- The Echo itself: `echo_shell.py` (adb), `volume.py`, `media.py` (phone music), `bluetooth.py` (pairing via ESPHome).
- Smart home: `home.py` (the Alexa app's internal API, no Echo online needed) + `alexa_login.py`. Own wake word
  models: `wake_word.py` (openWakeWord), trained with `training/`.
- How it all fits and why: `docs/arquitectura.md`. Echo-side setup: `docs/echo.md`. Muse side: `docs/muse.md`.

## Working on it

- Every behaviour a user would notice gets a **scenario** in `scenarios/run.py` (simulated Echo and Muse that follow
  hassmic and the SDK); pure logic gets a unit test in `tests/`. Write the test first, watch it fail.
- Run: `python3 -I -c "import sys; sys.path.insert(0,'.'); import unittest; unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('tests'))"`
  and `/opt/musegadget/venv/bin/python -m scenarios.run -q [names]` (full suite: about 9 minutes, run it in the
  background).
- Deploy on the live host with `sudo deploy/restart-when-idle.sh`: a plain restart cuts the owner's call.
- Check on the real Echo with the wake flag and injected audio (`docs/desarrollo.md`); read both logs:
  `journalctl -u echo-muse` and `adb shell cat /data/local/hassmic/boot.log`. The ring is judged only by the owner.
- Under hassmic duplex (`-D`) only the `error` event ends a request: it must stay the last thing a turn sends.

## Conventions

- Code and comments in English; README, docs, spoken phrases and the speaker's vocabulary in Spanish.
- Commits in Spanish, Conventional Commits, imperative, one unit each.
- Settings come from environment variables (`config.py`, documented in `.env.example`); new ones go in both.
- Maintainer's notes (decisions, pending work, this deployment): `contexto/`, local only, in Spanish.
