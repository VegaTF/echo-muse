import tempfile
import unittest
import wave
from pathlib import Path

from echo_muse.false_wakes import FalseWakeLog, OwnWakeClips, PreRoll


class PreRollTest(unittest.TestCase):
    def test_keeps_only_the_last_seconds(self):
        roll = PreRoll(seconds=1)
        for value in range(5):
            roll.feed(bytes([value]) * 16000)  # half a second each
        kept = roll.snapshot()
        self.assertEqual(len(kept), 32000)
        self.assertEqual(kept[0], 3)
        self.assertEqual(kept[-1], 4)


class FalseWakeLogTest(unittest.TestCase):
    def test_saves_a_playable_clip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = FalseWakeLog(Path(folder)).save(b"\0\1" * 16000)
            with wave.open(str(path)) as clip:
                self.assertEqual((clip.getframerate(), clip.getnframes()), (16000, 16000))

    def test_keeps_at_most_the_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            log = FalseWakeLog(Path(folder), max_clips=3)
            for _ in range(5):
                log.save(b"\0\0" * 100)
            self.assertEqual(len(list(Path(folder).glob("*.wav"))), 3)

    def test_nothing_to_save(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(FalseWakeLog(Path(folder)).save(b""))


class OwnWakeClipsTest(unittest.TestCase):
    def test_a_call_with_a_request_is_a_positive_and_one_without_a_negative(self):
        with tempfile.TemporaryDirectory() as folder:
            clips = OwnWakeClips(Path(folder))
            clips.keep(b"\1\0" * 16000, spoke=True)
            clips.keep(b"\2\0" * 16000, spoke=False)
            self.assertEqual(len(list((Path(folder) / "positive").glob("*.wav"))), 1)
            self.assertEqual(len(list((Path(folder) / "negative").glob("*.wav"))), 1)


if __name__ == "__main__":
    unittest.main()
