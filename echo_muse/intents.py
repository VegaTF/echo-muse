"""Recognises the few things the user says to the speaker itself rather than to Muse."""
import re
import unicodedata
from enum import Enum


class Intent(Enum):
    NONE = "none"
    STOP = "stop"                  # cut Muse off and close
    GOODBYE = "goodbye"            # the user is done: close after Muse's last words
    CONVERSATION = "conversation"  # keep listening between turns until told otherwise
    LOUDER = "louder"
    QUIETER = "quieter"


# Only short utterances count: Muse's own speech leaking into the microphone is long.
MAX_COMMAND_WORDS = 4

STOP_PHRASES = {"para", "parate", "callate", "cancela", "cancelar", "dejalo", "basta", "silencio", "stop",
                "vale para", "para ya", "oye para"}
GOODBYE_PHRASES = {"gracias", "muchas gracias", "vale gracias", "ya esta", "nada mas", "eso es todo", "adios",
                   "hasta luego", "nada", "ya", "listo", "perfecto gracias", "vale ya esta"}
LOUDER_PHRASES = {"sube el volumen", "sube volumen", "mas alto", "sube", "sube un poco"}
QUIETER_PHRASES = {"baja el volumen", "baja volumen", "mas bajo", "baja", "baja un poco"}
STOP_WORDS = {word for phrase in STOP_PHRASES for word in phrase.split()}
GOODBYE_WORDS = {word for phrase in GOODBYE_PHRASES for word in phrase.split()}
# A goodbye needs one of these: "vale" or "ya" alone may be an answer to Muse.
GOODBYE_KEYWORDS = {"gracias", "adios", "luego", "esta", "listo", "todo", "mas"}
# "vamos a charlar", "hablamos un rato", "modo conversación", "quiero hablar contigo"...
CONVERSATION_VERBS = {"hablar", "charlar", "hablamos", "charlamos", "hablemos", "charlemos", "conversacion", "conversar"}
CONVERSATION_CUES = {"vamos", "rato", "quiero", "modo", "contigo", "un", "poco"}
CONVERSATION_ALONE = {"hablemos", "charlemos"}
# Every word the recognizer may need for these.
CONVERSATION_PHRASES = tuple(sorted(CONVERSATION_VERBS | CONVERSATION_CUES | {"a"}))


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z ]+", " ", text).split())


def classify(text: str) -> Intent:
    phrase = normalise(text)
    if not phrase:
        return Intent.NONE
    words = set(phrase.split())
    if words & CONVERSATION_VERBS and (words & CONVERSATION_CUES or phrase in CONVERSATION_ALONE):
        return Intent.CONVERSATION
    if len(phrase.split()) > MAX_COMMAND_WORDS:
        return Intent.NONE
    if phrase in LOUDER_PHRASES:
        return Intent.LOUDER
    if phrase in QUIETER_PHRASES:
        return Intent.QUIETER
    if phrase in STOP_PHRASES or words <= STOP_WORDS - {"vale", "oye", "ya"}:
        return Intent.STOP
    if phrase in GOODBYE_PHRASES or (words <= GOODBYE_WORDS and words & GOODBYE_KEYWORDS):
        return Intent.GOODBYE
    return Intent.NONE
