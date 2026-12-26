import unittest

from echo_muse.wake_gate import WakeGate

CHUNK = 0.02


class WakeGateTest(unittest.TestCase):
    def feed(self, gate, speech, seconds):
        for _ in range(int(round(seconds / CHUNK))):
            gate.feed(speech, CHUNK)

    def test_wake_word_after_a_pause_is_taken(self):
        gate = WakeGate()
        self.feed(gate, False, 3)
        self.feed(gate, True, 0.9)  # "oye mius"
        self.assertTrue(gate.allows())

    def test_wake_word_in_the_middle_of_talking_is_not(self):
        gate = WakeGate()
        self.feed(gate, True, 3)  # "...y entonces le dije oye mius"
        self.assertFalse(gate.allows())

    def test_short_breath_before_it_still_counts_as_talking(self):
        gate = WakeGate()
        self.feed(gate, True, 2)
        self.feed(gate, False, 0.15)
        self.feed(gate, True, 0.9)
        self.assertFalse(gate.allows())

    def test_noise_blips_before_do_not_block_it(self):
        gate = WakeGate()
        for _ in range(20):
            self.feed(gate, True, 0.04)
            self.feed(gate, False, 0.2)
        self.feed(gate, True, 0.9)
        self.assertTrue(gate.allows())

    def test_start_up_with_no_history_allows(self):
        gate = WakeGate()
        self.feed(gate, True, 0.9)
        self.assertTrue(gate.allows())


if __name__ == "__main__":
    unittest.main()
