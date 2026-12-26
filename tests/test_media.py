import asyncio
import unittest

from echo_muse.media import Music


class FakeEcho:
    def __init__(self):
        self.running = False
        self.presses = []

    async def output_running(self):
        return self.running

    async def press_action(self, times):
        self.presses.append(times)


def run(coroutine):
    return asyncio.run(coroutine)


class MusicTest(unittest.TestCase):
    def setUp(self):
        self.echo = FakeEcho()
        self.music = Music(self.echo)

    def test_nothing_plays_at_first(self):
        self.assertEqual(self.music.state, "none")

    def test_two_running_looks_in_a_row_mean_music(self):
        self.echo.running = True
        run(self.music.look())
        self.assertEqual(self.music.state, "none")  # one could be the speaker's own sound
        run(self.music.look())
        self.assertEqual(self.music.state, "playing")

    def test_pause_then_resume(self):
        self.music.state = "playing"
        self.assertTrue(run(self.music.pause()))
        self.assertEqual((self.music.state, self.echo.presses), ("paused", [1]))
        self.echo.running = False
        run(self.music.look())
        self.assertEqual(self.music.state, "paused")  # paused by us: it stays resumable
        self.assertTrue(run(self.music.resume()))
        self.assertEqual((self.music.state, self.echo.presses), ("playing", [1, 1]))

    def test_skips_are_double_and_triple_presses(self):
        self.music.state = "playing"
        run(self.music.next())
        run(self.music.previous())
        self.assertEqual(self.echo.presses, [2, 3])

    def test_controls_do_nothing_without_music(self):
        for control in (self.music.pause, self.music.resume, self.music.next, self.music.previous):
            self.assertFalse(run(control()))
        self.assertEqual(self.echo.presses, [])

    def test_music_stopped_from_the_phone(self):
        self.music.state = "playing"
        self.echo.running = False
        run(self.music.look())
        self.assertEqual(self.music.state, "none")


if __name__ == "__main__":
    unittest.main()
