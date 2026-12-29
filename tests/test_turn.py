import time
import unittest

from echo_muse.bridge import Turn
from echo_muse.turn import Next, TurnState


class TurnStateTest(unittest.TestCase):
    def played(self, text, working=False):
        turn = TurnState()
        turn.reply_started()
        turn.reply_text(text)
        turn.working_changed(working)
        turn.reply_played()
        return turn

    def test_a_plain_answer_ends_the_turn(self):
        self.assertIs(self.played("Son las tres y cuarto.").next(), Next.END)

    def test_a_question_back_waits_for_the_answer(self):
        self.assertIs(self.played("¿A qué hora te la pongo?").next(), Next.FOLLOW_UP)

    def test_a_filler_while_muse_works_keeps_the_call_open(self):
        turn = self.played("Voy a mirar tu calendario.", working=True)
        self.assertIs(turn.next(), Next.WAIT)
        turn.reply_started()
        turn.reply_text("Tu próximo turno es el lunes a las ocho.")
        turn.working_changed(False)
        turn.reply_played()
        self.assertIs(turn.next(), Next.END)

    def test_nothing_ends_while_a_reply_is_still_playing(self):
        turn = TurnState()
        turn.reply_started()
        turn.reply_text("Hola.")
        self.assertIs(turn.next(), Next.WAIT)

    def test_conversation_mode_keeps_listening_after_plain_answers(self):
        turn = self.played("Claro, te escucho.")
        turn.start_conversation()
        self.assertIs(turn.next(), Next.FOLLOW_UP)

    def test_a_goodbye_ends_even_a_conversation_once_muse_is_quiet(self):
        turn = self.played("¿Seguimos?")
        turn.start_conversation()
        turn.close()
        turn.reply_started()
        self.assertIs(turn.next(), Next.WAIT)
        turn.reply_played()
        self.assertIs(turn.next(), Next.END)

    def test_cutting_muse_off_waits_for_the_new_request(self):
        turn = self.played("Había una vez un dragón.")
        turn.interrupted()
        self.assertIs(turn.next(), Next.FOLLOW_UP)
        turn.reply_started()
        turn.reply_text("Son las cinco.")
        turn.reply_played()
        self.assertIs(turn.next(), Next.END)


class FakeWriter:
    def is_closing(self):
        return False

    def write(self, data):
        pass


class TurnClosingTest(unittest.TestCase):
    def test_voice_keeps_the_turn_open_while_it_listens(self):
        turn = Turn(FakeWriter())
        turn.listen(5)
        before = turn.deadline
        time.sleep(0.01)
        turn.heard_voice()
        self.assertGreater(turn.deadline, before)

    def test_voice_after_an_answer_does_not(self):
        # the TV or the room after Muse's answer: kept open by it, Muse took it for a new request and answered it
        turn = Turn(FakeWriter())
        turn.listen(5)
        turn.end_now()
        ended = turn.deadline
        time.sleep(0.01)
        turn.heard_voice()
        self.assertEqual(turn.deadline, ended)
        self.assertLessEqual(turn.deadline, time.monotonic())

    def test_listening_again_after_it_counts_voice_again(self):
        # Muse worked again and asked something back: what the user says keeps the turn open
        turn = Turn(FakeWriter())
        turn.end_now()
        turn.listen(5)
        before = turn.deadline
        time.sleep(0.01)
        turn.heard_voice()
        self.assertGreater(turn.deadline, before)


if __name__ == "__main__":
    unittest.main()
