"""Recognises the speaker's own commands with a closed vocabulary (Vosk): fast and sure on single words."""
import json
import logging
import re
from collections import deque
from pathlib import Path

from .audio import rms
from .config import PROJECT_ROOT
from .intents import (MEDIA_PHRASES, CONVERSATION_PHRASES, GOODBYE_PHRASES, LOUDER_PHRASES, PAIRING_PHRASES,
                      POWER_VERBS, QUIETER_PHRASES, SNOOZE_PHRASES, STOP_PHRASES, speaker_says)

log = logging.getLogger(__name__)

MODEL_DIR = PROJECT_ROOT / "models" / "vosk-model-small-es-0.42"
# Below this a word is more likely something else that sounds alike ("me paro" heard as "para").
MIN_WORD_CONFIDENCE = 0.8
# While an alarm rings a wrong word costs little (a snooze instead of a stop), and the alarm drowns words out.
LENIENT_MIN_CONFIDENCE = 0.6
# «apaga» often comes out unsure (0.73) where the device's name, rarer, is sure: a wrong one switches a light.
SWITCH_MIN_CONFIDENCE = 0.6
# Short words that join a command's own ("sube el volumen"): unsure, they change nothing about which command it is.
JOINING_WORDS = {"el", "la", "un", "una", "a", "de"}
# A closed vocabulary forces any phrase into its words: "...tres minutos para el té" came out as "párate". A command
# said on its own starts after a pause; this much voice about as loud as it in the second before it means it ended
# a longer request. A TV or people talking further away are quieter, and leave commands alone.
LEAD_IN_SECONDS = 1.0
LEAD_IN_GAP_SECONDS = 0.2  # the command's own first sound, which its word times leave out
LEAD_IN_LIMIT_SECONDS = 0.4
# A verb heard alone that usually has more after it ("baja la luz", "sube la persiana" came out as "baja", "sube"):
# any voice after it in the same phrase, even quieter, means it was the start of a request. Only for these: a loud
# TV behind "gracias" would look the same.
OPENING_VERBS = {"sube", "baja", "sigue", "salta", "cancela"}
AFTER_VERB_DB = 20.0
AFTER_VERB_GAP_SECONDS = 0.1
AFTER_VERB_LIMIT_SECONDS = 0.1
ABOVE_WHAT_CAME_BEFORE = 2.0  # and louder than the second before the verb: a TV behind it is there before as well
WHAT_CAME_BEFORE_PERCENTILE = 0.8
AS_LOUD_DB = 10.0
# ...and above the room's steady sound (music, a fan), which is no request: its level is the quieter part of the
# seconds before, as a request has pauses between its words.
BACKGROUND_SECONDS = 5.0
BACKGROUND_PERCENTILE = 0.2
ABOVE_BACKGROUND = 2.0  # 6 dB
LEVELS_KEPT_SECONDS = 30.0  # longer than any phrase, within which Vosk times its words
# Accented spellings as the model's lexicon has them; the intents compare without accents.
ACCENTED = {"parate": "párate", "callate": "cállate", "dejalo": "déjalo", "adios": "adiós", "mas": "más",
            "esta": "está", "conversacion": "conversación", "dieciseis": "dieciséis", "veintidos": "veintidós",
            "veintitres": "veintitrés", "veintiseis": "veintiséis", "movil": "móvil", "musica": "música", "cancion": "canción",
            "continua": "continúa"}


def vocabulary(*phrase_sets) -> list[str]:
    words = {word for phrases in phrase_sets for phrase in phrases for word in phrase.split()}
    return sorted(ACCENTED.get(word, word) for word in words) + ["[unk]"]


# In a turn: what the speaker itself handles. While a timer rings: stopping and snoozing it.
TURN_VOCABULARY = vocabulary(STOP_PHRASES, GOODBYE_PHRASES, CONVERSATION_PHRASES, LOUDER_PHRASES, QUIETER_PHRASES,
                             PAIRING_PHRASES, *MEDIA_PHRASES.values())
RING_VOCABULARY = vocabulary(STOP_PHRASES, GOODBYE_PHRASES, SNOOZE_PHRASES)


def turn_vocabulary(device_names: list[str]) -> list[str]:
    """The turn's words, and with devices in Alexa, «enciende/apaga» and their names (spelled as given: the model's
    lexicon has «salón», not «salon»)."""
    said = speaker_says(device_names)
    if not said:
        return TURN_VOCABULARY
    names = {word for name in said for word in re.findall(r"[a-záéíóúüñ]+", name.lower())}
    words = set(TURN_VOCABULARY[:-1]) | set(POWER_VERBS) | names
    return sorted(words) + ["[unk]"]


class CommandRecognizer:
    def __init__(self, model_dir: Path = MODEL_DIR) -> None:
        import vosk
        vosk.SetLogLevel(-1)
        self._vosk = vosk
        self._model = vosk.Model(str(model_dir))

    def stream(self, words: list[str] = TURN_VOCABULARY, lenient: bool = False) -> "CommandStream":
        recognizer = self._vosk.KaldiRecognizer(self._model, 16000, json.dumps(words, ensure_ascii=False))
        recognizer.SetWords(True)
        return CommandStream(recognizer, lenient)


def part_of_a_longer_phrase(result: dict, levels) -> bool:
    """Voice about as loud as the command's own just before it, or any after a verb that opens a request: a request
    forced into a command."""
    words = [word for word in result.get("result", []) if word["word"] != "[unk]"]
    if not words:
        return False
    start, end = words[0]["start"], words[-1]["end"]
    own = [loudness for at, seconds, loudness in levels if at + seconds > start and at < end]
    if not own:
        return False
    before = sorted(loudness for at, seconds, loudness in levels if start - BACKGROUND_SECONDS <= at < start)
    background = before[int(len(before) * BACKGROUND_PERCENTILE)] if before else 0.0
    above_background = background * ABOVE_BACKGROUND
    voice = max(max(own) * 10 ** (-AS_LOUD_DB / 20), above_background)
    lead_in = sum(seconds for at, seconds, loudness in levels
                  if start - LEAD_IN_SECONDS <= at <= start - LEAD_IN_GAP_SECONDS and loudness >= voice)
    if lead_in > LEAD_IN_LIMIT_SECONDS:
        return True
    # «enciende la bombilla mañana»: Vosk drops the words it does not know, so the switch is judged by what follows too
    switch = words[0]["word"] in POWER_VERBS
    if not switch and (len(words) > 1 or words[0]["word"] not in OPENING_VERBS):
        return False
    lead = sorted(loudness for at, seconds, loudness in levels
                  if start - LEAD_IN_SECONDS <= at <= start - LEAD_IN_GAP_SECONDS)
    came_before = lead[min(len(lead) - 1, int(len(lead) * WHAT_CAME_BEFORE_PERCENTILE))] if lead else 0.0
    any_voice = max(max(own) * 10 ** (-AFTER_VERB_DB / 20), above_background,
                    came_before * ABOVE_WHAT_CAME_BEFORE)
    after = sum(seconds for at, seconds, loudness in levels
                if at >= end + AFTER_VERB_GAP_SECONDS and loudness >= any_voice)
    return after > AFTER_VERB_LIMIT_SECONDS


def sure_words(result: dict, lenient: bool = False, alone: bool = False) -> str:
    """Strict: nothing unless every word but the joining ones is sure, as a wrong "para" would cut Muse off.
    Lenient: the sure words alone, for a ringing alarm, where "pospón" comes out as an unsure word and a sure "pon".
    Alone: a command is a phrase of its own between pauses, so any other word in it ("es para hoy") makes it ordinary
    speech."""
    if alone and any(word["word"] == "[unk]" for word in result.get("result", [])):
        return ""
    words = [word for word in result.get("result", []) if word["word"] != "[unk]"]
    threshold = LENIENT_MIN_CONFIDENCE if lenient else MIN_WORD_CONFIDENCE
    unsure = [word for word in words if word["conf"] < threshold
              and not (word["word"] in POWER_VERBS and word["conf"] >= SWITCH_MIN_CONFIDENCE)]
    if lenient:
        return " ".join(word["word"] for word in words if word not in unsure)
    if any(word["word"] not in JOINING_WORDS for word in unsure):
        return ""
    return " ".join(word["word"] for word in words)


class CommandStream:
    """Continuous recognition over a turn: Vosk finds where each phrase ends itself, which holds up in a noisy
    room and over the speaker's own voice better than an energy threshold."""

    def __init__(self, recognizer, lenient: bool) -> None:
        self._recognizer = recognizer
        self._lenient = lenient
        self._heard = 0.0  # seconds of audio fed: the timeline of Vosk's word times
        self._levels: deque[tuple[float, float, float]] = deque()  # (start, seconds, loudness) of recent audio

    def feed(self, pcm16k: bytes, alone: bool = False) -> str | None:
        """The sure words of a phrase that just ended, "" if nothing sure, None while one goes on. alone: no other
        words may share the phrase; off while Muse talks, whose voice leaking into the microphone adds some."""
        seconds = len(pcm16k) / 32000
        self._levels.append((self._heard, seconds, rms(pcm16k)))
        self._heard += seconds
        while self._levels and self._levels[0][0] < self._heard - LEVELS_KEPT_SECONDS:
            self._levels.popleft()
        if not self._recognizer.AcceptWaveform(pcm16k):
            return None
        result = json.loads(self._recognizer.Result())
        if alone and part_of_a_longer_phrase(result, self._levels):
            log.debug("%r was part of a longer request: left to Muse", result.get("text", ""))
            return ""
        sure = sure_words(result, self._lenient, alone)
        if not sure and result.get("result"):
            log.debug("unsure: %s", " ".join(f"{word['word']}({word['conf']:.2f})" for word in result["result"]))
        return sure
