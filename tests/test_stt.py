import unittest

from echo_muse.stt import UtteranceSegmenter

CHUNK = b"\0" * 640  # 20 ms at 16 kHz


class SegmenterTest(unittest.TestCase):
    def feed(self, segmenter, speech, seconds):
        result = None
        for _ in range(int(seconds / 0.02)):
            result = segmenter.feed(CHUNK, speech) or result
        return result

    def test_a_short_phrase_then_silence_is_an_utterance(self):
        segmenter = UtteranceSegmenter()
        self.assertIsNone(self.feed(segmenter, True, 0.8))
        utterance = self.feed(segmenter, False, 0.7)
        self.assertIsNotNone(utterance)
        self.assertAlmostEqual(len(utterance) / 32000, 1.4, delta=0.05)

    def test_silence_alone_yields_nothing(self):
        self.assertIsNone(self.feed(UtteranceSegmenter(), False, 3))

    def test_a_click_is_too_short(self):
        segmenter = UtteranceSegmenter()
        self.feed(segmenter, True, 0.1)
        self.assertIsNone(self.feed(segmenter, False, 0.7))

    def test_long_speech_is_left_to_muse(self):
        self.assertIsNone(self.feed(UtteranceSegmenter(), True, 9))


if __name__ == "__main__":
    unittest.main()
