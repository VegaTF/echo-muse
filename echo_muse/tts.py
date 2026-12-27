"""The speaker's own words: in Muse's voice when it can (muse_voice.py), else local speech (Piper, Wyoming)."""
import asyncio
import hashlib
import json
import logging
import os
import time
from pathlib import Path

from .wyoming import encode_event, read_event

log = logging.getLogger(__name__)

PIPER = ("127.0.0.1", 10200)
MUSE_RATE = 24000
# Fetching a phrase in Muse's voice takes a few seconds; past this the local voice says it.
MUSE_VOICE_TIMEOUT_SECONDS = 20.0
VOICE_RETRY_SECONDS = 300.0
# Phrases wait their turn for Muse's voice one by one: past this, the local voice says it.
MUSE_QUEUE_WAIT_SECONDS = 30.0
MAX_KEPT_PHRASES = 300  # reminders and timers' names add up: the least recently used go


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
    """The speaker's own phrases ("Vale.", reminders, timers' names), said in Muse's voice so it all sounds like one
    assistant. Muse's take on a phrase is kept on disk, so it plays even when the network is what failed; until it
    has one, or without Muse, the local voice says it."""

    def __init__(self, voice=None, directory: Path | None = None) -> None:
        self.voice, self.directory = voice, directory
        self._local: dict[str, tuple[bytes, int]] = {}
        self._fetching: dict[str, asyncio.Task] = {}  # one request to Muse per phrase, however many ask for it
        self._voice_failed_at = -VOICE_RETRY_SECONDS

    async def get(self, text: str, muse_wait: float = MUSE_QUEUE_WAIT_SECONDS) -> tuple[bytes, int] | None:
        """muse_wait: how long it may wait for Muse's voice (an alarm, on time, little); past it the local voice says
        it now and Muse's take is kept for the next time."""
        kept = self._kept(text)
        if kept is not None:
            return kept, MUSE_RATE
        if text not in self._fetching:
            self._fetching[text] = asyncio.create_task(self._from_muse(text))
            self._fetching[text].add_done_callback(lambda _: self._fetching.pop(text, None))
        try:
            pcm = await asyncio.wait_for(asyncio.shield(self._fetching[text]), muse_wait)
        except asyncio.TimeoutError:
            pcm = None
        if pcm is not None:
            return pcm, MUSE_RATE
        if text not in self._local:
            try:
                self._local[text] = await synthesize(text)
            except (OSError, asyncio.TimeoutError, json.JSONDecodeError):
                return None
        return self._local[text]

    def _path(self, text: str) -> Path | None:
        if self.directory is None:
            return None
        return self.directory / f"{hashlib.sha256(text.encode()).hexdigest()[:24]}.pcm"

    def _kept(self, text: str) -> bytes | None:
        path = self._path(text)
        if path is None or not path.exists():
            return None
        os.utime(path)  # recently used: kept longest
        return path.read_bytes()

    async def _from_muse(self, text: str) -> bytes | None:
        # Offline, every phrase would wait for Muse in vain: after a link failure the local voice is used for a while.
        if self.voice is None or time.monotonic() - self._voice_failed_at < VOICE_RETRY_SECONDS:
            return None
        try:
            pcm = await self.voice.say(text, MUSE_VOICE_TIMEOUT_SECONDS)
        except (ConnectionError, OSError, asyncio.TimeoutError) as error:
            log.info("Muse's voice unavailable (%s): local voice for a while", type(error).__name__)
            self._voice_failed_at = time.monotonic()
            return None
        except Exception as error:  # this phrase only (Muse said something else, ffmpeg missing...)
            log.info("not in Muse's voice: %s", str(error)[:120] or type(error).__name__)
            return None
        path = self._path(text)
        if path is not None:
            self.directory.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".part")
            partial.write_bytes(pcm)
            partial.replace(path)  # never a phrase cut short in the cache
            self._prune()
        return pcm

    def _prune(self) -> None:
        kept = sorted(self.directory.glob("*.pcm"), key=lambda path: path.stat().st_mtime)
        for path in kept[:max(0, len(kept) - MAX_KEPT_PHRASES)]:
            path.unlink(missing_ok=True)
