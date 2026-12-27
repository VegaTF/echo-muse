import unittest

from echo_muse.intents import Intent, classify


class ClassifyTest(unittest.TestCase):
    def test_stop_words(self):
        for text in ("Para.", "¡Cállate!", "cancela", "Déjalo"):
            self.assertIs(classify(text), Intent.STOP, text)

    def test_goodbyes(self):
        for text in ("Gracias.", "Vale, ya está", "vale está", "Nada más", "Adiós", "gracias ya está"):
            self.assertIs(classify(text), Intent.GOODBYE, text)

    def test_conversation_mode(self):
        self.assertIs(classify("Oye, vamos a hablar un rato de mis planes"), Intent.CONVERSATION)
        for text in ("Modo conversación", "Vamos a charlar", "vamos charlar un rato", "Hablamos un rato",
                     "Quiero hablar contigo", "Hablemos", "Charlamos un poco"):
            self.assertIs(classify(text), Intent.CONVERSATION, text)
        self.assertIs(classify("hablar"), Intent.NONE)

    def test_ordinary_requests_and_long_speech_are_left_to_muse(self):
        self.assertIs(classify("¿Qué tengo mañana en el calendario?"), Intent.NONE)
        self.assertIs(classify("Para mañana necesito que me recuerdes llamar al banco"), Intent.NONE)
        self.assertIs(classify(""), Intent.NONE)
        self.assertIs(classify("vale"), Intent.NONE)  # may answer a question of Muse's
        self.assertIs(classify("para nada"), Intent.NONE)
        self.assertIs(classify("está"), Intent.NONE)  # "¿está puesto?" heard as its one known word

    def test_volume(self):
        for text in ("Sube el volumen", "más alto", "sube un poco"):
            self.assertIs(classify(text), Intent.LOUDER, text)
        for text in ("Baja el volumen", "más bajo", "baja"):
            self.assertIs(classify(text), Intent.QUIETER, text)



class SnoozeTest(unittest.TestCase):
    def test_bare_snooze_is_nine_minutes(self):
        from echo_muse.intents import snooze_minutes
        for said in ("pospón", "pos pon", "posponer", "pon"):
            self.assertEqual(snooze_minutes(said), 9, said)

    def test_exact_minutes(self):
        from echo_muse.intents import snooze_minutes
        self.assertEqual(snooze_minutes("pos pon quince minutos"), 15)
        self.assertEqual(snooze_minutes("posponer veinticinco minutos"), 25)
        self.assertEqual(snooze_minutes("cinco minutos más"), 5)
        self.assertEqual(snooze_minutes("pon treinta y cinco minutos más"), 35)
        self.assertEqual(snooze_minutes("pos pon media hora"), 30)
        self.assertEqual(snooze_minutes("pos pon una hora"), 60)

    def test_not_a_snooze(self):
        from echo_muse.intents import snooze_minutes
        for said in ("para", "gracias", "", "minutos"):
            self.assertIsNone(snooze_minutes(said), said)



class PairingIntentTest(unittest.TestCase):
    def test_pairing_phrases(self):
        for said in ("activa el bluetooth", "modo emparejamiento", "empareja el móvil", "bluetooth"):
            self.assertIs(classify(said), Intent.PAIRING, said)

    def test_other_bluetooth_talk_is_for_muse(self):
        self.assertIs(classify("para"), Intent.STOP)
        self.assertIs(classify("el bluetooth del coche no va"), Intent.NONE)



class MediaIntentTest(unittest.TestCase):
    def test_music_controls(self):
        cases = {
            Intent.MEDIA_PAUSE: ("pausa", "pon pausa", "para la música"),
            Intent.MEDIA_RESUME: ("continúa", "quita la pausa", "reanuda", "sigue"),
            Intent.MEDIA_NEXT: ("siguiente", "siguiente canción", "otra canción", "salta la canción"),
            Intent.MEDIA_PREVIOUS: ("anterior", "canción anterior"),
        }
        for intent, phrases in cases.items():
            for said in phrases:
                self.assertIs(classify(said), intent, said)

    def test_para_alone_is_still_stop(self):
        self.assertIs(classify("para"), Intent.STOP)


if __name__ == "__main__":
    unittest.main()
