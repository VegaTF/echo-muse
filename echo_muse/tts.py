"""Local speech for the speaker's own words (Piper on this host, Wyoming protocol): failures, timers, announcements."""
import asyncio
import json

from .wyoming import encode_event, read_event

PIPER = ("127.0.0.1", 10200)


async def synthesize(text: str, host: str = PIPER[0], port: int = PIPER[1]) -> tuple[bytes, int]:
    """16-bit mono PCM and its rate."""
    reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 3)
    try:
        writer.write(encode_event("synthesize", {"text": text}))
        await writer.drain()
        pcm, rate = bytearray(), 22050
        while True:
            event = await asyncio.wait_for(read_event(reader), 20)
            if event.type == "audio-start":
                rate = event.data.get("rate", rate)
            elif event.type == "audio-chunk":
                pcm += event.payload
            elif event.type == "audio-stop":
                return bytes(pcm), rate
    finally:
        writer.close()


class PhraseCache:
    """Fixed phrases are synthesized once: they must play even when the network is what failed."""

    def __init__(self) -> None:
        self._cache: dict[str, tuple[bytes, int]] = {}

    async def get(self, text: str) -> tuple[bytes, int] | None:
        if text not in self._cache:
            try:
                self._cache[text] = await synthesize(text)
            except (OSError, asyncio.TimeoutError, json.JSONDecodeError):
                return None
        return self._cache[text]
