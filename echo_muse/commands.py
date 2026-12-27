"""Recognises the speaker's own commands with a closed vocabulary (Vosk): fast and sure on single words."""
import json
import logging
from pathlib import Path

from .config import PROJECT_ROOT
from .intents import (MEDIA_PHRASES, CONVERSATION_PHRASES, GOODBYE_PHRASES, LOUDER_PHRASES, PAIRING_PHRASES, QUIETER_PHRASES,
                      SNOOZE_PHRASES, STOP_PHRASES)

log = logging.getLogger(__name__)

MODEL_DIR = PROJECT_ROOT / "models" / "vosk-model-small-es-0.42"
# Below this a word is more likely something else that sounds alike ("me paro" heard as "para").
MIN_WORD_CONFIDENCE = 0.8
# While an alarm rings a wrong word costs little (a snooze instead of a stop), and the alarm drowns words out.
LENIENT_MIN_CONFIDENCE = 0.6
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


def sure_words(result: dict, lenient: bool = False, alone: bool = False) -> str:
    """Strict: nothing unless every word is sure, as a wrong "para" would cut Muse off. Lenient: the sure words
    alone, for a ringing alarm, where "pospón" comes out as an unsure word and a sure "pon". Alone: a command is a
    phrase of its own between pauses, so any other word in it ("es para hoy") makes it ordinary speech."""
    if alone and any(word["word"] == "[unk]" for word in result.get("result", [])):
        return ""
    words = [word for word in result.get("result", []) if word["word"] != "[unk]"]
    threshold = LENIENT_MIN_CONFIDENCE if lenient else MIN_WORD_CONFIDENCE
    unsure = [word for word in words if word["conf"] < threshold]
    if unsure and not lenient:
        return ""
    return " ".join(word["word"] for word in words if word not in unsure)


class CommandStream:
    """Continuous recognition over a turn: Vosk finds where each phrase ends itself, which holds up in a noisy
    room and over the speaker's own voice better than an energy threshold."""

    def __init__(self, recognizer, lenient: bool) -> None:
        self._recognizer = recognizer
        self._lenient = lenient

    def feed(self, pcm16k: bytes, alone: bool = False) -> str | None:
        """The sure words of a phrase that just ended, "" if nothing sure, None while one goes on. alone: no other
        words may share the phrase; off while Muse talks, whose voice leaking into the microphone adds some."""
        if not self._recognizer.AcceptWaveform(pcm16k):
            return None
        return sure_words(json.loads(self._recognizer.Result()), self._lenient, alone)
