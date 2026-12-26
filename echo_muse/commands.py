"""Recognises the speaker's own commands with a closed vocabulary (Vosk): fast and sure on single words."""
import json
import logging
from pathlib import Path

from .config import PROJECT_ROOT
from .intents import CONVERSATION_PHRASES, GOODBYE_PHRASES, LOUDER_PHRASES, QUIETER_PHRASES, STOP_PHRASES

log = logging.getLogger(__name__)

MODEL_DIR = PROJECT_ROOT / "models" / "vosk-model-small-es-0.42"
# Below this a word is more likely something else that sounds alike ("me paro" heard as "para").
MIN_WORD_CONFIDENCE = 0.8
# Accented spellings as the model's lexicon has them; the intents compare without accents.
ACCENTED = {"parate": "párate", "callate": "cállate", "dejalo": "déjalo", "adios": "adiós", "mas": "más",
            "esta": "está", "conversacion": "conversación"}
PADDING = b"\0" * 6400  # 0.2 s of silence each side helps on clipped words


def vocabulary() -> list[str]:
    phrases = (*STOP_PHRASES, *GOODBYE_PHRASES, *CONVERSATION_PHRASES, *LOUDER_PHRASES, *QUIETER_PHRASES)
    words = {word for phrase in phrases for word in phrase.split()}
    return sorted(ACCENTED.get(word, word) for word in words) + ["[unk]"]


class CommandRecognizer:
    def __init__(self, model_dir: Path = MODEL_DIR) -> None:
        import vosk
        vosk.SetLogLevel(-1)
        self._vosk = vosk
        self._model = vosk.Model(str(model_dir))
        self._grammar = json.dumps(vocabulary(), ensure_ascii=False)

    def stream(self) -> "CommandStream":
        return CommandStream(self)

    def _recognizer(self):
        recognizer = self._vosk.KaldiRecognizer(self._model, 16000, self._grammar)
        recognizer.SetWords(True)
        return recognizer

    def recognise(self, pcm16k: bytes) -> str:
        """The sure words heard, in order; "" when nothing was sure."""
        recognizer = self._recognizer()
        recognizer.AcceptWaveform(PADDING + pcm16k + PADDING)
        return sure_words(json.loads(recognizer.FinalResult()))


def sure_words(result: dict) -> str:
    words = result.get("result", [])
    if any(word["conf"] < MIN_WORD_CONFIDENCE for word in words):
        return ""
    return " ".join(word["word"] for word in words if word["word"] != "[unk]")


class CommandStream:
    """Continuous recognition over a turn: Vosk finds where each phrase ends itself, which holds up in a noisy
    room and over the speaker's own voice better than an energy threshold."""

    def __init__(self, recognizer: CommandRecognizer) -> None:
        self._recognizer = recognizer._recognizer()

    def feed(self, pcm16k: bytes) -> str | None:
        """The sure words of a phrase that just ended, "" if nothing sure, None while one goes on."""
        if not self._recognizer.AcceptWaveform(pcm16k):
            return None
        return sure_words(json.loads(self._recognizer.Result()))
