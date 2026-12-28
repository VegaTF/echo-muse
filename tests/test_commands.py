import unittest

import array
import json

from echo_muse.commands import RING_VOCABULARY, TURN_VOCABULARY, CommandStream, sure_words, turn_vocabulary


def result(*words):
    return {"result": [{"word": word, "conf": conf} for word, conf in words]}


class SureWordsTest(unittest.TestCase):
    def test_strict_drops_the_whole_phrase_on_one_unsure_word(self):
        self.assertEqual(sure_words(result(("me", 0.5), ("para", 0.95))), "")

    def test_an_unsure_article_does_not_drop_the_whole_phrase(self):
        # "sube el volumen" on the Echo: "el" comes out at 0.72-0.76 half the time
        self.assertEqual(sure_words(result(("sube", 1.0), ("el", 0.72), ("volumen", 1.0))), "sube el volumen")
        self.assertEqual(sure_words(result(("el", 0.5), ("para", 0.6))), "")

    def test_a_switch_verb_may_be_less_sure(self):
        # «apaga el estante» on the Echo: apaga 0.73. A wrong one switches a light; the name must still be sure
        self.assertEqual(sure_words(result(("apaga", 0.73), ("el", 1.0), ("estante", 1.0))), "apaga el estante")
        self.assertEqual(sure_words(result(("apaga", 0.5), ("el", 1.0), ("estante", 1.0))), "")
        self.assertEqual(sure_words(result(("apaga", 0.9), ("estante", 0.7))), "")

    def test_lenient_keeps_the_sure_words(self):
        self.assertEqual(sure_words(result(("es", 0.47), ("pon", 0.7)), lenient=True), "pon")

    def test_over_muses_voice_unknown_words_are_left_out(self):
        self.assertEqual(sure_words(result(("[unk]", 1.0), ("para", 1.0))), "para")

    def test_said_alone_a_command_has_no_other_words_around_it(self):
        self.assertEqual(sure_words(result(("[unk]", 1.0), ("para", 1.0), ("[unk]", 1.0)), alone=True), "")
        self.assertEqual(sure_words(result(("para", 0.97)), alone=True), "para")


class FakeRecognizer:
    """Ends one phrase, with the words and times it is told, once fed up to its end."""

    def __init__(self, words: list[tuple[str, float, float]], ends_at: float):
        self.words, self.ends_at, self.fed = words, ends_at, 0.0

    def AcceptWaveform(self, pcm):
        self.fed += len(pcm) / 32000
        return abs(self.fed - self.ends_at) < 0.01

    def Result(self):
        return json.dumps({"result": [{"word": word, "conf": 1.0, "start": start, "end": end}
                                      for word, start, end in self.words]})


def tone(level: int, seconds: float) -> bytes:
    return array.array("h", [level, -level] * int(seconds * 8000)).tobytes()


class LongerPhraseTest(unittest.TestCase):
    """A closed vocabulary forces any phrase into its words: "...tres minutos para el té" came out as "párate"."""

    def heard(self, audio: list[tuple[int, float]], words, alone: bool = True) -> str | None:
        stream = CommandStream(FakeRecognizer(words, sum(seconds for _, seconds in audio)), lenient=False)
        said = None
        for level, seconds in audio:
            for _ in range(round(seconds / 0.02)):
                result = stream.feed(tone(level, 0.02), alone=alone)
                said = said if result is None else result
        return said

    def test_the_end_of_a_longer_request_is_left_to_muse(self):
        # "tres minutos para el té": as loud right before "párate" as "párate" itself
        self.assertEqual(self.heard([(80, 1.0), (5000, 1.4), (5000, 0.6), (80, 0.6)], [("párate", 2.4, 3.0)]), "")

    def test_a_verb_that_opens_a_request_is_left_to_muse(self):
        # "baja la luz": Vosk keeps only "baja"; "la luz" comes after it, quieter
        self.assertEqual(self.heard([(80, 1.0), (5000, 0.3), (1200, 0.5), (80, 0.5)], [("baja", 1.0, 1.3)]), "")
        self.assertEqual(self.heard([(80, 1.0), (5000, 0.3), (80, 0.8)], [("baja", 1.0, 1.3)]), "baja")

    def test_a_switch_with_more_after_it_is_left_to_muse(self):
        # "enciende la bombilla mañana": the closed vocabulary drops "mañana", which is voice after the name
        words = [("enciende", 1.0, 1.4), ("la", 1.4, 1.5), ("bombilla", 1.5, 2.0)]
        self.assertEqual(self.heard([(80, 1.0), (5000, 1.0), (4000, 0.5), (80, 0.5)], words), "")
        self.assertEqual(self.heard([(80, 1.0), (5000, 1.0), (80, 0.8)], words), "enciende la bombilla")

    def test_a_verb_with_a_tv_behind_it_counts(self):
        # the TV is there before the verb as well as after it
        tv = [(1200, 0.2), (80, 0.1)] * 10
        self.assertEqual(self.heard(tv + [(5000, 0.3)] + tv[:4], [("baja", 3.0, 3.3)]), "baja")

    def test_quiet_sounds_after_a_verb_are_no_request(self):
        # above the room's background but far below the verb: a chair, a step
        self.assertEqual(self.heard([(80, 1.0), (5000, 0.3), (300, 0.5), (80, 0.3)], [("baja", 1.0, 1.3)]), "baja")

    def test_a_whole_command_with_voice_after_it_counts(self):
        # a loud TV behind "gracias": only verbs that open a request are judged by what follows
        self.assertEqual(self.heard([(80, 1.0), (5000, 0.4), (1200, 0.5), (80, 0.3)], [("gracias", 1.0, 1.4)]),
                         "gracias")

    def test_a_command_after_a_pause_counts(self):
        self.assertEqual(self.heard([(80, 1.0), (5000, 0.6), (80, 0.6)], [("párate", 1.0, 1.6)]), "párate")

    def test_a_quieter_voice_behind_it_does_not_stop_it(self):
        # a TV a room away, talking all along: words and the pauses between them
        tv = [(1500, 0.2), (80, 0.1)] * 10
        self.assertEqual(self.heard(tv + [(5000, 0.6), (80, 0.6)], [("para", 3.0, 3.6)]), "para")

    def test_steady_loud_music_under_it_does_not_stop_it(self):
        # the Echo's own music, as loud as the voice all along
        self.assertEqual(self.heard([(6000, 4.0), (7000, 0.6), (6000, 0.6)], [("para", 4.0, 4.6)]), "para")

    def test_its_own_first_sound_is_not_taken_for_a_lead_in(self):
        # a short sound (a cough) and the word's own onset, which Vosk times a little late, are no request
        audio = [(80, 0.6), (5000, 0.3), (80, 0.1), (5000, 0.15), (5000, 0.6), (80, 0.6)]
        self.assertEqual(self.heard(audio, [("párate", 1.15, 1.75)]), "párate")

    def test_over_muses_voice_it_is_not_judged_so(self):
        self.assertEqual(self.heard([(5000, 1.0), (5000, 0.6), (80, 0.6)], [("para", 1.0, 1.6)], alone=False),
                         "para")


class VocabularyTest(unittest.TestCase):
    def test_snoozing_is_only_heard_while_ringing(self):
        self.assertIn("quince", RING_VOCABULARY)
        self.assertNotIn("quince", TURN_VOCABULARY)
        self.assertIn("párate", TURN_VOCABULARY)


class TurnVocabularyTest(unittest.TestCase):
    def test_the_devices_names_join_the_speakers_words(self):
        words = turn_vocabulary(["Bombilla", "Lámpara grande", "aire"])
        for word in ("bombilla", "lámpara", "grande", "aire", "enciende", "apaga", "para"):
            self.assertIn(word, words)
        self.assertEqual(words[-1], "[unk]")
        self.assertEqual(len(words), len(set(words)))

    def test_only_the_words_a_switch_needs(self):
        # every word added makes Vosk less sure of the others: with "de" and "las", "ya está" fell below its threshold
        added = set(turn_vocabulary(["Bombilla"])) - set(TURN_VOCABULARY)
        self.assertEqual(added, {"enciende", "prende", "apaga", "bombilla"})
        self.assertEqual(set(turn_vocabulary(["Bombilla", "Luz de la entrada"])) - set(TURN_VOCABULARY), added)

    def test_without_devices_the_usual_words(self):
        self.assertEqual(turn_vocabulary([]), TURN_VOCABULARY)

if __name__ == "__main__":
    unittest.main()
