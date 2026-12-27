import unittest

from echo_muse.commands import RING_VOCABULARY, TURN_VOCABULARY, sure_words


def result(*words):
    return {"result": [{"word": word, "conf": conf} for word, conf in words]}


class SureWordsTest(unittest.TestCase):
    def test_strict_drops_the_whole_phrase_on_one_unsure_word(self):
        self.assertEqual(sure_words(result(("me", 0.5), ("para", 0.95))), "")

    def test_lenient_keeps_the_sure_words(self):
        self.assertEqual(sure_words(result(("es", 0.47), ("pon", 0.7)), lenient=True), "pon")

    def test_over_muses_voice_unknown_words_are_left_out(self):
        self.assertEqual(sure_words(result(("[unk]", 1.0), ("para", 1.0))), "para")

    def test_said_alone_a_command_has_no_other_words_around_it(self):
        self.assertEqual(sure_words(result(("[unk]", 1.0), ("para", 1.0), ("[unk]", 1.0)), alone=True), "")
        self.assertEqual(sure_words(result(("para", 0.97)), alone=True), "para")


class VocabularyTest(unittest.TestCase):
    def test_snoozing_is_only_heard_while_ringing(self):
        self.assertIn("quince", RING_VOCABULARY)
        self.assertNotIn("quince", TURN_VOCABULARY)
        self.assertIn("párate", TURN_VOCABULARY)


if __name__ == "__main__":
    unittest.main()
