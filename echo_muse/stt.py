"""Local speech to text (the Whisper container on this host, Wyoming protocol) and utterance cutting."""
import asyncio

from .audio import ECHO_RATE
from .wyoming import encode_event, read_event

BYTES_PER_SECOND = ECHO_RATE * 2


class UtteranceSegmenter:
    """Cuts the microphone stream into utterances: speech followed by a short silence."""

    END_SILENCE_SECONDS = 0.6
    MAX_SECONDS = 8.0  # long enough for "oye, vamos a hablar de..."; longer speech is only for Muse
    MIN_SPEECH_SECONDS = 0.12  # a short "para" is only ~0.2 s above the voice threshold

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._speech_bytes = 0
        self._silence_bytes = 0

    def feed(self, pcm: bytes, speech: bool) -> bytes | None:
        """Returns a finished utterance, or None while it is still going (or nothing was said)."""
        if not self._buffer and not speech:
            return None
        self._buffer += pcm
        if speech:
            self._speech_bytes += len(pcm)
            self._silence_bytes = 0
        else:
            self._silence_bytes += len(pcm)
        too_long = len(self._buffer) >= self.MAX_SECONDS * BYTES_PER_SECOND
        ended = self._silence_bytes >= self.END_SILENCE_SECONDS * BYTES_PER_SECOND
        if not (too_long or ended):
            return None
        enough = self._speech_bytes >= self.MIN_SPEECH_SECONDS * BYTES_PER_SECOND
        utterance = bytes(self._buffer) if enough and not too_long else None
        self.reset()
        return utterance

    def reset(self) -> None:
        self._buffer.clear()
        self._speech_bytes = self._silence_bytes = 0


async def transcribe(pcm16k: bytes, host: str = "127.0.0.1", port: int = 10300, language: str = "es") -> str:
    reader, writer = await asyncio.open_connection(host, port)
    try:
        audio = {"rate": ECHO_RATE, "width": 2, "channels": 1}
        writer.write(encode_event("transcribe", {"language": language}))
        writer.write(encode_event("audio-start", audio))
        for start in range(0, len(pcm16k), 8192):
            writer.write(encode_event("audio-chunk", audio, pcm16k[start:start + 8192]))
        writer.write(encode_event("audio-stop"))
        await writer.drain()
        while True:
            event = await read_event(reader)
            if event.type == "transcript":
                return event.data.get("text", "").strip()
    finally:
        writer.close()
