import unittest

from echo_muse.echo_output import EchoOutput

try:
    import musegadget  # noqa: F401  what the bridge's Turn is built on
    HAS_SDK = True
except ImportError:  # not public: not there in CI
    HAS_SDK = False


class FakeWriter:
    def __init__(self):
        self.sent = []

    def is_closing(self):
        return False

    def write(self, data):
        self.sent.append(data)


class HoldTest(unittest.TestCase):
    """Muse's voice kept back while it may be only an announcement: dropped if so, played if not."""

    def setUp(self):
        self.writer = FakeWriter()
        self.output = EchoOutput(self.writer)

    def test_held_voice_is_not_played(self):
        self.output.hold()
        self.output.write(b"\x01\x00" * 480)
        self.assertEqual(self.writer.sent, [])

    def test_released_it_plays_all_of_it(self):
        self.output.hold()
        self.output.write(b"\x01\x00" * 480)
        self.output.write(b"\x02\x00" * 480)
        self.assertTrue(self.output.release())
        self.assertEqual(sum(b"audio-chunk" in sent for sent in self.writer.sent), 2)
        self.output.write(b"\x03\x00" * 480)  # live again afterwards
        self.assertEqual(sum(b"audio-chunk" in sent for sent in self.writer.sent), 3)

    def test_dropped_it_is_gone_and_later_words_play(self):
        self.output.hold()
        self.output.write(b"\x01\x00" * 480)
        self.output.drop_held()
        self.assertFalse(self.output.release())
        self.output.write(b"\x03\x00" * 480)
        self.assertEqual(sum(b"audio-chunk" in sent for sent in self.writer.sent), 1)

    def test_forgotten_it_is_gone_and_the_rest_stays_held(self):
        self.output.hold()
        self.output.write(b"\x01\x00" * 480)
        self.output.forget_held()
        self.output.write(b"\x02\x00" * 480)  # the rest of the same reply
        self.assertEqual(self.writer.sent, [])
        self.output.drop_held()
        self.output.write(b"\x03\x00" * 480)  # the next reply plays
        self.assertEqual(sum(b"audio-chunk" in sent for sent in self.writer.sent), 1)

    def test_the_speakers_own_sounds_are_never_held(self):
        self.output.hold()
        self.output.play(b"\x01\x00" * 480)
        self.assertTrue(any(b"audio-chunk" in sent for sent in self.writer.sent))


@unittest.skipUnless(HAS_SDK, "needs the Muse Gadget SDK")
class MicWhileMuseSpeaksTest(unittest.TestCase):
    """Muse is half duplex and its SDK keeps the microphone from it while its voice plays, but knows nothing of the
    voice the speaker lets go later: the speaker keeps the microphone from Muse itself while that plays."""

    def turn(self):
        from echo_muse.bridge import Turn
        return Turn(FakeWriter())

    def sent_to_muse(self, turn):
        return turn.mic.get_nowait()

    def test_the_user_is_heard_normally(self):
        turn = self.turn()
        turn.queue_audio(b"\x10\x00" * 320)
        self.assertNotEqual(set(self.sent_to_muse(turn)), {0})

    def test_while_voice_let_go_late_plays_muse_gets_silence(self):
        turn = self.turn()
        turn.output.hold()
        turn.output.write(b"\x01\x00" * 24000)  # one second
        turn.output.release()
        turn.queue_audio(b"\x10\x00" * 320)
        self.assertEqual(set(self.sent_to_muse(turn)), {0})

    def test_voice_held_back_and_not_playing_does_not_stop_the_user(self):
        turn = self.turn()
        turn.output.hold()
        turn.output.write(b"\x01\x00" * 24000)  # "Miro tu agenda", kept back while Muse works
        turn.queue_audio(b"\x10\x00" * 320)
        self.assertNotEqual(set(self.sent_to_muse(turn)), {0})

    def test_voice_played_as_it_came_is_left_to_the_sdk(self):
        turn = self.turn()
        turn.output.write(b"\x01\x00" * 24000)
        turn.queue_audio(b"\x10\x00" * 320)
        self.assertNotEqual(set(self.sent_to_muse(turn)), {0})


class FlushTest(unittest.TestCase):
    def test_cutting_muse_off_also_drops_what_was_held(self):
        writer = FakeWriter()
        output = EchoOutput(writer)
        output.hold()
        output.write(b"\x01\x00" * 480)
        self.assertEqual(output.flush(), 960)
        self.assertFalse(output.release())


@unittest.skipUnless(HAS_SDK, "needs the Muse Gadget SDK")
class EchoOfMuseTest(unittest.TestCase):
    """A command made of Muse's own words just spoken is its voice back through the microphone, not the user."""

    def turn(self):
        from echo_muse.bridge import Turn
        turn = Turn(FakeWriter())
        turn.playing = True
        return turn

    def test_a_word_muse_has_just_said(self):
        turn = self.turn()
        turn.muse_words("", new=True)
        turn.muse_words("Hoy hace sol, perfecto para salir.")
        self.assertTrue(turn.echoes_muse("para"))

    def test_the_users_para_well_after_muse_said_it(self):
        turn = self.turn()
        turn.muse_words("", new=True)
        turn.muse_words("Lleva paraguas para salir,")
        for entry in turn.muse_said:
            entry[0] -= 5  # said five seconds ago
        turn.muse_words(" y abrígate bien porque hará frío toda la tarde.")
        self.assertFalse(turn.echoes_muse("para"))

    def test_the_whole_reply_at_its_end_does_not_count_again(self):
        turn = self.turn()
        turn.muse_words("", new=True)
        turn.muse_words("Lleva paraguas para salir,")
        turn.muse_words(" y abrígate bien porque hará mucho frío toda la tarde.")
        for entry in turn.muse_said:
            entry[0] -= 5
        turn.muse_words("Lleva paraguas para salir, y abrígate bien porque hará mucho frío toda la tarde.",
                        whole=True)
        self.assertFalse(turn.echoes_muse("para"))

    def test_the_last_words_of_a_long_last_piece_still_count(self):
        turn = self.turn()
        turn.muse_words("", new=True)
        turn.muse_words(" Mañana no tienes nada en el calendario.")
        for entry in turn.muse_said:
            entry[0] -= 4  # arrived ahead of its voice, heard back only now
        self.assertTrue(turn.echoes_muse("nada"))
