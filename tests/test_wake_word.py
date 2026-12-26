import unittest

from echo_muse.wake_word import ShadowWakeWord


class FakeDetector:
    def __init__(self, hits: list[bool]) -> None:
        self.hits = hits
        self.last_score = 0.8
        self.resets = 0

    def feed(self, pcm16k: bytes) -> bool:
        return self.hits.pop(0)

    def reset(self) -> None:
        self.resets += 1


class ShadowWakeWordTest(unittest.TestCase):
    def test_logs_where_it_would_have_woken(self):
        detector = FakeDetector([False, True, False])
        shadow = ShadowWakeWord(detector)
        with self.assertLogs("echo_muse.wake_word", "INFO") as logs:
            for _ in range(3):
                shadow.feed(b"\0" * 2560)
        self.assertEqual(logs.output, ["INFO:echo_muse.wake_word:shadow wake word heard (score 0.80)"])
        self.assertEqual(detector.resets, 1)

    def test_never_wakes_the_speaker(self):
        self.assertIsNone(ShadowWakeWord(FakeDetector([True])).feed(b"\0" * 2560))


if __name__ == "__main__":
    unittest.main()
