import array
import unittest

from echo_muse.audio import Upsampler16To24, split_frames
from echo_muse.wyoming import encode_event


class UpsamplerTest(unittest.TestCase):
    def test_turns_two_samples_into_three_across_chunks(self):
        upsampler = Upsampler16To24()
        pcm = array.array("h", range(0, 3200, 10)).tobytes()  # 320 samples
        out = upsampler.feed(pcm[:300]) + upsampler.feed(pcm[300:])
        self.assertAlmostEqual(len(out) // 2, 480, delta=1)

    def test_keeps_a_constant_signal_constant(self):
        upsampler = Upsampler16To24()
        out = array.array("h", upsampler.feed(array.array("h", [1000] * 160).tobytes()))
        self.assertTrue(all(sample == 1000 for sample in out))


class FramesTest(unittest.TestCase):
    def test_splits_into_frames_no_larger_than_requested(self):
        frames = list(split_frames(b"x" * 5000, 1920))
        self.assertEqual([len(f) for f in frames], [1920, 1920, 1160])


class WyomingTest(unittest.TestCase):
    def test_encodes_header_data_and_payload(self):
        raw = encode_event("audio-chunk", {"rate": 24000}, b"\x01\x02")
        header, rest = raw.split(b"\n", 1)
        self.assertIn(b'"payload_length": 2', header)
        self.assertTrue(rest.endswith(b"\x01\x02"))


if __name__ == "__main__":
    unittest.main()
