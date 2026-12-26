import unittest
from array import array

from echo_muse.chime import closing_chime


class ChimeTest(unittest.TestCase):
    def test_is_short_soft_and_starts_and_ends_silent(self):
        samples = array("h", closing_chime(24000))
        self.assertAlmostEqual(len(samples) / 24000, 0.27, delta=0.01)
        self.assertLess(max(abs(s) for s in samples), 32767 * 0.2)
        self.assertEqual(samples[0], 0)
        self.assertLess(abs(samples[-1]), 400)


if __name__ == "__main__":
    unittest.main()
