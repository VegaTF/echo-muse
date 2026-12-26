import unittest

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


if __name__ == "__main__":
    unittest.main()
