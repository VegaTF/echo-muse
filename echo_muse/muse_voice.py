"""Muse's own voice for the speaker's fixed phrases: Muse is asked to say one on a side chat of the speaker's own,
and the voice of its answer is fetched (MP3, decoded with ffmpeg)."""
import asyncio
import re
import shutil
import unicodedata
import uuid
from pathlib import Path

from musegadget.link_client import acknowledgement
from musegadget.muse_turn import MuseTurn, Reply

ASK = "Di exactamente esto y nada más: {}"
SUBSCRIBE_TIMEOUT_SECONDS = 10.0
# A fresh side chat now and then: every phrase stays in it, and a long chat answers slower.
PHRASES_PER_CHAT = 50


def same_words(asked: str, said: str) -> bool:
    """Punctuation and case aside, numbers included."""
    def plain(text: str) -> list[str]:
        text = "".join(char for char in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(char))
        return re.findall(r"[a-z0-9]+", text)
    return plain(asked) == plain(said)


class MuseVoice:
    def __init__(self, link, chat_file: Path) -> None:
        self.link = link
        self.chat_file = chat_file  # "<side chat id> <phrases asked in it>"
        self._lock = asyncio.Lock()  # one at a time: each reads its own answer off the chat

    async def say(self, text: str, timeout: float) -> bytes:
        """24 kHz mono 16-bit PCM of Muse saying text. The timeout counts from its turn, not from the queue."""
        if shutil.which("ffmpeg") is None:
            raise RuntimeError("ffmpeg is not installed")  # not a link failure: only this phrase goes local
        async with self._lock:
            return await asyncio.wait_for(self._say(text), timeout)

    async def _say(self, text: str) -> bytes:
        session = await self.link.ensure()
        message_id = await self._answer(session, text)
        mp3 = b"".join([chunk async for chunk in session.stream_tts(message_id)])
        return await decode(mp3)

    def _chat(self) -> tuple[str, int]:
        try:
            chat, asked = self.chat_file.read_text().split()
            if int(asked) < PHRASES_PER_CHAT:
                return chat, int(asked)
        except (OSError, ValueError):
            pass
        return "", 0

    async def _answer(self, session, text: str) -> str:
        chat, asked = self._chat()
        fresh = not chat
        chat = chat or str(uuid.uuid4())
        turn, events, opened = MuseTurn(chat, owns_chat=True), asyncio.Queue(), asyncio.Event()

        async def follow():
            try:
                async for event in session.subscribe_chat(chat, opened=opened):
                    await events.put(event)
                raise ConnectionError("Muse's chat stream ended")
            except Exception as error:
                await events.put(error)

        # A new side chat exists only once its first message is in: then its answer comes as a replay.
        follower = None if fresh else asyncio.create_task(follow())
        try:
            if follower is not None:
                await asyncio.wait_for(opened.wait(), SUBSCRIBE_TIMEOUT_SECONDS)
            response = await session.send_chat(ASK.format(text), chat, output_modality="voice")
            pending = turn.acknowledge(acknowledgement(response))
            self.chat_file.parent.mkdir(parents=True, exist_ok=True)
            self.chat_file.write_text(f"{chat} {asked + 1}")
            if follower is None:
                follower = asyncio.create_task(follow())
            while True:
                for event in pending:
                    if isinstance(event, Reply) and event.done:
                        if not same_words(text, event.text):
                            raise ValueError(f"Muse said something else: {event.text[:80]!r}")
                        return event.message_id
                event = await events.get()
                if isinstance(event, Exception):
                    raise event
                pending = turn.feed(event)
        finally:
            if follower is not None:
                follower.cancel()


async def decode(mp3: bytes) -> bytes:
    process = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", "-i", "-", "-f", "s16le", "-ac", "1", "-ar", "24000", "-",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        pcm, error = await process.communicate(mp3)
    except asyncio.CancelledError:
        process.kill()  # cut short: no ffmpeg left behind
        raise
    if process.returncode != 0 or not pcm:
        raise ValueError(f"ffmpeg could not decode Muse's voice: {error.decode(errors='replace')[:120]}")
    return pcm
