import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    from echo_muse import muse_voice
    from echo_muse.muse_voice import MuseVoice, same_words
except ImportError as error:  # the Muse Gadget SDK is not public: not there in CI
    raise unittest.SkipTest(f"needs the Muse Gadget SDK ({error})")


class SameWordsTest(unittest.TestCase):
    """Muse's reply must be the phrase asked for, numbers included, or the local voice says it."""

    def test_punctuation_and_case_do_not_matter(self):
        self.assertTrue(same_words("Recordatorio: cambiar el agua.", "recordatorio cambiar el agua"))

    def test_numbers_do(self):
        self.assertFalse(same_words("Recordatorio: tomar 2 pastillas.", "Recordatorio: tomar 3 pastillas."))

    def test_added_words_do(self):
        self.assertFalse(same_words("Vale.", "Vale, ya está."))


class FakeTurn:
    """Stands in for the SDK's MuseTurn: each raw event is already Muse's finished reply."""

    def __init__(self, chat, owns_chat):
        self.chat = chat

    def acknowledge(self, response):
        return []

    def feed(self, event):
        return [muse_voice.Reply(event["id"], event["text"], done=True)]


class FakeSession:
    def __init__(self, says=None, stream_fails=False):
        self.says, self.stream_fails, self.sent = says, stream_fails, []

    async def subscribe_chat(self, chat, opened):
        opened.set()
        if self.stream_fails:
            raise ConnectionError("stream gone")
        while not self.sent:
            await asyncio.sleep(0.01)
        yield {"id": "m1", "text": self.says or self.sent[-1][0].split(": ", 1)[1]}

    async def send_chat(self, message, chat, output_modality):
        self.sent.append((message, chat))
        return {"ok": True}

    async def stream_tts(self, message_id):
        yield b"mp3"


class MuseVoiceTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.chat_file = Path(tempfile.mkdtemp()) / "chat"
        for target, value in (("MuseTurn", FakeTurn), ("acknowledgement", lambda response: response),
                              ("decode", self.decode)):
            patcher = mock.patch.object(muse_voice, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(muse_voice.shutil, "which", lambda name: "/usr/bin/ffmpeg")
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    async def decode(mp3):
        return b"pcm:" + mp3

    def voice(self, session):
        return MuseVoice(SimpleLink(session), self.chat_file)

    async def test_a_phrase_in_its_own_side_chat(self):
        session = FakeSession()
        self.assertEqual(await self.voice(session).say("Vale.", 5), b"pcm:mp3")
        chat, asked = self.chat_file.read_text().split()
        self.assertEqual((session.sent[0][1], asked), (chat, "1"))

    async def test_a_fresh_side_chat_every_so_often(self):
        self.chat_file.write_text(f"old-chat {muse_voice.PHRASES_PER_CHAT}")
        session = FakeSession()
        await self.voice(session).say("Vale.", 5)
        self.assertNotEqual(session.sent[0][1], "old-chat")

    async def test_muse_saying_something_else_is_refused(self):
        with self.assertRaisesRegex(ValueError, "something else"):
            await self.voice(FakeSession(says="Vale, ya está.")).say("Vale.", 5)

    async def test_its_chat_stream_failing_ends_the_wait(self):
        self.chat_file.write_text("chat 3")
        with self.assertRaises(ConnectionError):
            await self.voice(FakeSession(stream_fails=True)).say("Vale.", 5)


class SimpleLink:
    def __init__(self, session):
        self.session = session

    async def ensure(self):
        return self.session
