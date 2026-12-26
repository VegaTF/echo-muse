# How it works

```
 Echo Dot (hassmic, Wyoming)              bridge (this repo, on a home server)                 Muse
 ─────────────────────────── 16 kHz mic ─▶ wake word ─▶ turn ─▶ realtime voice call ────────▶ (Gadget SDK)
  ring, sounds, speaker   ◀── 24 kHz audio, ring events ──────────◀ reply audio + events ◀───
                                           │
                       Vosk (closed vocabulary): para, gracias, volumen, Bluetooth, pospón
                       control socket ◀── altavoz (Muse runs it: timers, alarms, announcements)
```

## A turn

`bridge.py` owns one **turn** per wake word; `turn.py` holds its state and decides what follows each reply.

1. **Wake.** The SDK's wake word model runs on the idle microphone. `wake_gate.py` drops a wake word said in the
   middle of talking (mostly voice in the second before it); said again within 8 s it is taken, so it works over a TV.
2. **Listening.** 5 s to start talking (`FOLLOW_UP_SECONDS`). Every stretch of voice pushes the end out, so a
   long explanation is never cut; after the last voice Muse gets 8 s to answer.
3. **Muse works and replies.** While Muse looks something up the turn holds and the ring shows *thinking*.
4. **What next** (`TurnState.next`): a reply ending in a question, or conversation mode, listens again; anything
   else ends the turn. A closing sound plays, then the `error` event that tells hassmic the request is over: under
   duplex it is the only event that ends one.

Alongside, a Vosk recognizer with a closed vocabulary (`commands.py`, `intents.py`) hears the speaker's own commands:
"para" cuts Muse off, "gracias" ends after its last words, "sube el volumen" presses the Echo's button, "vamos a
hablar" keeps listening between replies, "activa el Bluetooth" opens pairing. A closed vocabulary makes single
words fast (about 60 ms) and sure; Whisper was tried first and was both slow and wrong on one-word commands.

## The ring

hassmic shows *listening* on a detection event, *thinking* on voice-stopped, *speaking* while audio plays, and goes
idle on an error or after the reply. The bridge tracks what the ring shows from the audio it actually sends
(`Turn.ring`), so back-to-back replies do not make it flicker or replay the wake sound.

## Things the speaker does on its own

`announcer.py` plays timers, alarms and announcements when no turn is open, one at a time. Alarms ring like a
bedside clock, growing louder over 30 s, for at most a minute; the wake word or "para" stops them, "pospón
[n minutos]" snoozes them. Timers and alarms persist in `STATE_DIR/alarms.json` (`schedule.py`).
`control.py` serves the `altavoz` command on a Unix socket for the `muse` group: Muse sets timers and speaks
through it. Announcements respect `QUIET_HOURS` and `PRESENCE_HOSTS` (`policy.py`).

## Keeping it running

- The Echo link is pinged when quiet and reconnected every 3 s (`_keep_echo_link`).
- `health.py` runs `NOTIFY_COMMAND` when the Echo has been away 5 minutes or three calls in a row failed to reach
  Muse, and again when it recovers. When Muse cannot be reached the speaker says so instead of staying silent.
- `deploy/restart-when-idle.sh` restarts the service only between turns.
- `deploy/backup.sh` (daily timer) keeps the configuration, alarms and the Echo's own settings.
- With `SAVE_FALSE_WAKES=1`, wake words nobody followed up are kept as audio, to train a better wake word model.

## Tests

- `tests/`: unit tests of the pure parts (`python3 -m unittest discover tests`).
- `scenarios/`: whole turns against a simulated Echo and Muse that follow hassmic's and the SDK's behaviour, with
  speech from a local Piper voice (`python -m scenarios.run [name...]`). Each scenario is one behaviour a user
  would notice: never cut while talking, "para" stops a reply, an alarm snoozed by voice, the Echo dropping mid-reply.
