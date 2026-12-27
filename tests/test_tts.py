import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from echo_muse import tts
from echo_muse.tts import PhraseCache


class FakeVoice:
    """Muse's own voice: says a phrase back as 24 kHz PCM, or fails."""

    def __init__(self, fail: Exception | None = None, delay: float = 0.0):
        self.fail, self.delay, self.asked = fail, delay, []

    async def say(self, text: str, timeout: float) -> bytes:
        self.asked.append(text)
        await asyncio.wait_for(asyncio.sleep(self.delay), timeout)
        if self.fail:
            raise self.fail
        return b"muse:" + text.encode()


async def piper(text):
    return b"piper:" + text.encode(), 22050


class PhraseCacheTest(unittest.IsolatedAsyncioTestCase):
    """The speaker's own phrases ("Vale.", reminders) in Muse's voice, so it sounds like one assistant."""

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp())
        patcher = mock.patch.object(tts, "synthesize", piper)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_said_in_muses_voice_and_kept_on_disk(self):
        voice = FakeVoice()
        self.assertEqual(await PhraseCache(voice, self.directory).get("Vale."), (b"muse:Vale.", 24000))
        again = await PhraseCache(FakeVoice(fail=ConnectionError()), self.directory).get("Vale.")  # after a restart
        self.assertEqual(again, (b"muse:Vale.", 24000))
        self.assertEqual(voice.asked, ["Vale."])

    async def test_without_muse_the_local_voice_says_it(self):
        cache = PhraseCache(FakeVoice(fail=ConnectionError("no network")), self.directory)
        self.assertEqual(await cache.get("Recordatorio: regar."), (b"piper:Recordatorio: regar.", 22050))
        self.assertEqual(list(self.directory.iterdir()), [])  # Muse's voice is tried again next time

    async def test_a_slow_muse_does_not_hold_the_phrase_up(self):
        cache = PhraseCache(FakeVoice(delay=5), self.directory)
        with mock.patch.object(tts, "MUSE_VOICE_TIMEOUT_SECONDS", 0.05):
            self.assertEqual((await cache.get("Vale."))[1], 22050)

    async def test_on_time_it_waits_for_muse_only_so_long_then_says_it_locally(self):
        voice = FakeVoice(delay=0.3)
        cache = PhraseCache(voice, self.directory)
        self.assertEqual((await cache.get("Recordatorio: regar.", muse_wait=0.05))[1], 22050)
        await asyncio.sleep(0.4)  # Muse's take still arrives, for the next time
        self.assertEqual((await cache.get("Recordatorio: regar."))[1], 24000)

    async def test_with_no_voice_configured_it_is_local(self):
        self.assertEqual(await PhraseCache().get("Vale."), (b"piper:Vale.", 22050))

    async def test_muse_saying_something_else_affects_only_that_phrase(self):
        voice = FakeVoice(fail=ValueError("Muse said something else"))
        cache = PhraseCache(voice, self.directory)
        await cache.get("Recordatorio: tomar 2 pastillas.")
        voice.fail = None
        self.assertEqual((await cache.get("Vale."))[1], 24000)

    async def test_the_same_phrase_asked_twice_at_once_is_fetched_once(self):
        voice = FakeVoice(delay=0.05)
        cache = PhraseCache(voice, self.directory)
        await asyncio.gather(cache.get("Recordatorio: regar."), cache.get("Recordatorio: regar."))
        self.assertEqual(voice.asked, ["Recordatorio: regar."])

    async def test_kept_phrases_are_bounded(self):
        cache = PhraseCache(FakeVoice(), self.directory)
        with mock.patch.object(tts, "MAX_KEPT_PHRASES", 3):
            for number in range(5):
                await cache.get(f"Recordatorio {number}.")
        self.assertEqual(len(list(self.directory.iterdir())), 3)


if __name__ == "__main__":
    unittest.main()
