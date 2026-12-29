"""Recognises the few things the user says to the speaker itself rather than to Muse."""
import re
import unicodedata
from enum import Enum

from .home import plain


class Intent(Enum):
    NONE = "none"
    STOP = "stop"                  # cut Muse off and close
    GOODBYE = "goodbye"            # the user is done: close after Muse's last words
    CONVERSATION = "conversation"  # keep listening between turns until told otherwise
    LOUDER = "louder"
    QUIETER = "quieter"
    PAIRING = "pairing"            # open Bluetooth pairing for a phone
    MEDIA_PAUSE = "media_pause"    # music from a phone: only while some plays (see Bridge.music)
    MEDIA_RESUME = "media_resume"
    MEDIA_NEXT = "media_next"
    MEDIA_PREVIOUS = "media_previous"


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
# "activa el bluetooth", "modo emparejamiento", "empareja el móvil"
PAIRING_WORDS = {"bluetooth", "blutuz", "emparejamiento", "empareja", "emparejar"}
PAIRING_PHRASES = ("activa el bluetooth", "pon el bluetooth", "conecta el bluetooth",
                   "modo emparejamiento", "empareja el movil", "emparejar el movil")
# "pasa" is left out: the recognizer mixes it up with "pausa".
MEDIA_PHRASES = {
    Intent.MEDIA_PAUSE: {"pausa", "pon pausa", "para la musica", "pausa la musica", "pausa la cancion"},
    Intent.MEDIA_RESUME: {"continua", "reanuda", "quita la pausa", "sigue", "pon la musica", "play"},
    Intent.MEDIA_NEXT: {"siguiente", "siguiente cancion", "otra cancion", "salta", "salta la cancion"},
    Intent.MEDIA_PREVIOUS: {"anterior", "cancion anterior", "la anterior"},
}
# Every word the recognizer may need for these.
CONVERSATION_PHRASES = tuple(sorted(CONVERSATION_VERBS | CONVERSATION_CUES | {"a"}))
# Nothing else in the phrase: «borra todas las alarmas» came out of Vosk as «rato gracias hablar más», and a
# conversation started by mistake keeps the microphone open for Muse to answer the room.
CONVERSATION_WORDS = set(CONVERSATION_PHRASES) | {"oye", "vale"}


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z ]+", " ", text).split())


def classify(text: str) -> Intent:
    phrase = normalise(text)
    if not phrase:
        return Intent.NONE
    words = set(phrase.split())
    if (words & CONVERSATION_VERBS and words <= CONVERSATION_WORDS
            and (words & CONVERSATION_CUES or phrase in CONVERSATION_ALONE)):
        return Intent.CONVERSATION
    if len(phrase.split()) > MAX_COMMAND_WORDS:
        return Intent.NONE
    if words & PAIRING_WORDS and words <= {w for p in PAIRING_PHRASES for w in p.split()}:
        return Intent.PAIRING
    for intent, phrases in MEDIA_PHRASES.items():
        if phrase in phrases:
            return intent
    if phrase in LOUDER_PHRASES:
        return Intent.LOUDER
    if phrase in QUIETER_PHRASES:
        return Intent.QUIETER
    if phrase in STOP_PHRASES or words <= STOP_WORDS - {"vale", "oye", "ya"}:
        return Intent.STOP
    if phrase in GOODBYE_PHRASES:
        return Intent.GOODBYE
    # One word is a goodbye only if it is one by itself (above): "más", "está" or "todo" alone are what the speaker
    # caught of a longer sentence ("¿qué más tengo hoy?"), the rest being outside its vocabulary
    if len(words) > 1 and words <= GOODBYE_WORDS and words & GOODBYE_KEYWORDS:
        return Intent.GOODBYE
    return Intent.NONE


# --- the lights and plugs of the Alexa account ---------------------------------------------------

# «Enciende la bombilla»: said that short, Muse's own speech recognition sometimes misses the name («villano»); the
# speaker knows the names, so it does these itself. Anything more («la luz del techo», «en una hora», a colour) is
# Muse's: each word added to the speaker's vocabulary makes it less sure of the others («ya está», «nada más»).
POWER_VERBS = {"enciende": True, "prende": True, "apaga": False}
ARTICLES = {"el", "la"}
JOINING = {"de", "del", "la", "las", "el", "los", "y", "en", "a", "al", "con"}


def speaker_says(names: list[str]) -> list[str]:
    """The names the speaker handles itself: words alone. «Lámpara 2» would become «lampara», another device's
    name, and «Luz de la entrada» would bring «de» and «la» into its vocabulary."""
    return [name for name in names
            if re.fullmatch(r"[a-z ]+", plain(name)) and not set(plain(name).split()) & JOINING]


def home_power(text: str, names: list[str]) -> tuple[bool, str] | None:
    """(on, the device's own name) for «enciende/apaga [el|la] <aparato>», else None."""
    words = normalise(text).split()
    if len(words) < 2 or words[0] not in POWER_VERBS:
        return None
    rest = words[1:]
    if rest[0] in ARTICLES:
        rest = rest[1:]
    by_name = {normalise(name): name for name in speaker_says(names)}
    name = by_name.get(" ".join(rest))
    return (POWER_VERBS[words[0]], name) if name else None


# --- what Muse says before doing something ----------------------------------------------------------

# "Voy a mirarlo", "Reviso tu agenda", "Haré el intento": said before acting, not an answer. Alexa shows it with its
# ring alone, so the speaker leaves it out. Muse words it differently each time, but it starts, after an optional
# "Vale," or "Perfecto,", with a verb in the first person ("miro", "echo un vistazo", "haré", "te busco"), which an
# answer seldom does ("Trece grados", "Mañana no tienes nada"). A reply wrongly taken for one waits until Muse is
# done, and is left out only if Muse says something else after it while still working.
ANNOUNCEMENT_LEADS = ("vale", "de acuerdo", "perfecto", "claro", "bien", "muy bien", "entendido", "ok", "venga",
                      "ahora", "ahora mismo", "pues")
ANNOUNCEMENT_STARTS = ("voy a", "vamos a", "dejame", "deja que", "a ver si", "un momento", "un segundo", "dame un",
                       "espera")
CLITICS = {"te", "lo", "la", "los", "las", "le", "les", "me", "se"}
IRREGULAR_FUTURES = {"hare", "pondre", "dire", "sabre", "tendre", "saldre", "podre", "querre", "vendre", "habre"}
# Words ending in -o that open answers, not first-person verbs.
NOT_VERBS = {"cero", "cuatro", "cinco", "ocho", "cuarto", "quinto", "sexto", "septimo", "octavo", "noveno",
             "decimo", "primero", "tercero", "ciento", "claro", "bueno", "todo", "nuevo", "mucho", "poco", "medio",
             "como", "pero", "solo", "tampoco", "cuanto", "cuando", "mismo", "algo", "luego", "pronto", "tanto",
             "cierto", "correcto", "perfecto", "listo", "hecho", "dicho", "bajo", "alto", "largo", "otro",
             "domingo", "enero", "febrero", "marzo", "mayo", "junio", "julio", "agosto", "tiempo", "viento",
             "nublado", "soleado", "fresco", "frio", "seco", "dentro", "puesto", "precio", "dinero", "euro",
             "correo", "minuto", "uno", "ninguno", "alguno", "cada", "eso", "esto", "aquello", "estado",
             # first-person verbs that open answers, not what Muse is about to do
             "siento", "lamento", "creo", "pienso", "supongo", "imagino", "opino", "entiendo", "recuerdo",
             "necesito", "sigo", "exacto", "acabo", "espero", "puedo", "tengo", "quiero", "prefiero", "temo"}


def announces(text: str) -> bool | None:
    """Whether Muse's reply starting with text only says what it is about to do; None while too little is known."""
    accented = re.findall(r"[a-záéíóúüñ]+", text.lower())
    words = [normalise(word) for word in accented]
    while True:
        lead = next((lead.split() for lead in sorted(ANNOUNCEMENT_LEADS, key=len, reverse=True)
                     if words[:len(lead.split())] == lead.split()), None)
        if lead is None:
            break
        if len(words) == len(lead):
            return None  # "Vale," and nothing else yet
        words, accented = words[len(lead):], accented[len(lead):]
    if not words:
        return None
    for start in ANNOUNCEMENT_STARTS:
        start_words = start.split()
        if words[:len(start_words)] == start_words:
            return True
        if len(words) < len(start_words) and start_words[:len(words)] == words:
            return None  # "A" may become "A ver si..."
    if words[0] in CLITICS:
        if len(words) == 1:
            return None
        words, accented = words[1:], accented[1:]
    if words[0] == "estoy" and len(words) > 1:
        return words[1].endswith(("ando", "iendo"))
    return _first_person(accented[0], words[0])


def _first_person(accented: str, plain: str) -> bool:
    if len(plain) < 4 or plain in NOT_VERBS or plain.endswith(("ado", "ido")):  # "Apagado.", "Encendido."
        return False
    if accented.endswith("o") or plain.endswith(("amos", "emos", "imos")):  # "miro", "probemos"; "llegó" is not
        return True
    return accented.endswith("é") and (plain.endswith(("are", "ere", "ire")) or plain in IRREGULAR_FUTURES)


# --- snoozing a ringing timer or alarm ------------------------------------------------------------

DEFAULT_SNOOZE_MINUTES = 9
MAX_SNOOZE_MINUTES = 120
# "pospón" is not in the recognizer's lexicon: it comes out as "pos pon" (or "pon" alone).
SNOOZE_VERBS = {"posponer", "pospon", "pos", "pon"}
NUMBERS = {
    "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
    "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16,
    "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veintiuno": 21, "veintidos": 22,
    "veintitres": 23, "veinticuatro": 24, "veinticinco": 25, "veintiseis": 26, "veintisiete": 27, "veintiocho": 28,
    "veintinueve": 29, "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "noventa": 90,
}
SNOOZE_PHRASES = (*(SNOOZE_VERBS - {"pospon"}), "minutos", "minuto", "mas", "media", "hora", "horas", "y", *NUMBERS)


def snooze_minutes(text: str) -> int | None:
    """Minutes to snooze for, if the phrase asks for it: "pospón", "pospón 15 minutos", "cinco minutos más"."""
    words = normalise(text).split()
    asked = set(words) & SNOOZE_VERBS or {"minutos", "mas"} <= set(words)
    if not asked:
        return None
    if "media" in words and "hora" in words:
        return 30
    amount = sum(NUMBERS[word] for word in words if word in NUMBERS)  # "treinta y cinco" adds up
    if set(words) & {"hora", "horas"}:
        amount = (amount or 1) * 60
    minutes = amount or DEFAULT_SNOOZE_MINUTES
    return max(1, min(MAX_SNOOZE_MINUTES, minutes))
