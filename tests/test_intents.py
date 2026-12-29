import unittest

from echo_muse.intents import Intent, classify, announces, home_power, speaker_says


class ClassifyTest(unittest.TestCase):
    def test_stop_words(self):
        for text in ("Para.", "¡Cállate!", "cancela", "Déjalo"):
            self.assertIs(classify(text), Intent.STOP, text)

    def test_goodbyes(self):
        for text in ("Gracias.", "Vale, ya está", "vale está", "Nada más", "Adiós", "gracias ya está", "Listo",
                     "Hasta luego", "Eso es todo"):
            self.assertIs(classify(text), Intent.GOODBYE, text)

    def test_conversation_mode(self):
        # what Vosk keeps of «oye, vamos a hablar un rato de mis planes» said over Muse
        self.assertIs(classify("oye vamos a hablar un rato"), Intent.CONVERSATION)
        for text in ("Modo conversación", "Vamos a charlar", "vamos charlar un rato", "Hablamos un rato",
                     "Quiero hablar contigo", "Hablemos", "Charlamos un poco"):
            self.assertIs(classify(text), Intent.CONVERSATION, text)
        self.assertIs(classify("hablar"), Intent.NONE)

    def test_a_request_forced_into_its_words_is_no_conversation(self):
        # on the Echo: «borra todas las alarmas», «pon una alarma a las ocho» as Vosk heard them
        for text in ("rato gracias hablar más", "pon un hablar", "pon otra hablar más", "charlar más"):
            self.assertIs(classify(text), Intent.NONE, text)

    def test_ordinary_requests_and_long_speech_are_left_to_muse(self):
        self.assertIs(classify("¿Qué tengo mañana en el calendario?"), Intent.NONE)
        self.assertIs(classify("Para mañana necesito que me recuerdes llamar al banco"), Intent.NONE)
        self.assertIs(classify(""), Intent.NONE)
        self.assertIs(classify("vale"), Intent.NONE)  # may answer a question of Muse's
        self.assertIs(classify("para nada"), Intent.NONE)
        # One word of a goodbye heard alone: the rest of the sentence was not in the speaker's vocabulary
        for text in ("está", "más", "todo", "luego"):  # "¿está puesto?", "¿qué más tengo hoy?"...
            self.assertIs(classify(text), Intent.NONE, text)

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


class AnnouncementTest(unittest.TestCase):
    """What Muse says before doing something ("Voy a mirarlo"), told from an answer by its first words. The
    examples are what Muse said on the speaker."""

    def test_what_muse_has_said_before_acting(self):
        for text in ("Activo el temporizador de cinco minutos.", "Ahora reviso el tiempo que hace hoy.",
                     "A ver si consigo encender la luz del estante.", "Compruebo el tiempo que hace hoy.",
                     "Consulto ahora el tiempo de hoy para ti.", "De acuerdo, voy a lanzar música de Pablo Alborán.",
                     "Déjame mirar el tiempo que hace hoy.", "Echo un vistazo al tiempo de hoy.",
                     "Haré el intento de encender la luz del estante.", "Intento encender la luz del techo.",
                     "Miro cuál es el tiempo de hoy.", "Perfecto, voy a intentar poner ese temporizador.",
                     "Pongo en marcha ese temporizador de cinco minutos.", "Pruebo de nuevo con la luz del estante.",
                     "Reviso ahora mismo el tiempo que hace hoy.", "Te busco el tiempo que hace hoy.",
                     "Vale, intento activar el temporizador de diez minutos.", "Lo miro.", "Un momento,",
                     "Miraré tu agenda", "Estoy buscando el correo", "Probemos otra vez con la luz del estante.",
                     "Miremos el tiempo", "Consulto tu calendario para ver lo de mañana."):
            self.assertIs(announces(text), True, text)

    def test_answers(self):
        for text in ("A las dos y doce.", "Cinco minutos.", "Diez minutos.", "El estante no responde,",
                     "La luz del techo no responde.", "Mañana no tienes nada en el calendario.",
                     "Sí, eso es lo que marca ahora mismo.", "Siete por ocho son cincuenta y seis.",
                     "Trece grados y sol, máxima de catorce.", "Vale, mañana a las ocho.", "¿A qué hora?",
                     "Hecho.", "Llegó tu paquete esta mañana.", "Encontré tres correos nuevos.", "Claro que sí.",
                     "Todo listo.", "Lo siento, no he podido.", "Creo que sí.", "Apagado.", "Encendido.",
                     "Programado para las siete.", "Anotado, te aviso.", "Supongo que sí.", "Te recuerdo que hoy",
                     "Necesito saber a qué hora.", "Exacto.", "Sigo aquí.", "Acabo de encenderla.",
                     "Espero que te guste.", "Puedo ponerte otra."):
            self.assertIs(announces(text), False, text)

    def test_too_little_to_tell_yet(self):
        for text in ("", "Vale,", "De acuerdo", " Perfecto, ", "Te"):
            self.assertIsNone(announces(text), text)


class HomePowerTest(unittest.TestCase):
    """«Enciende la bombilla»: the speaker does it itself, with the names of the devices in Alexa."""
    NAMES = ["Bombilla", "Techo", "aire", "Lámpara grande"]

    def test_on_and_off_by_name(self):
        self.assertEqual(home_power("enciende bombilla", self.NAMES), (True, "Bombilla"))
        self.assertEqual(home_power("Apaga la bombilla.", self.NAMES), (False, "Bombilla"))
        self.assertEqual(home_power("enciende el aire", self.NAMES), (True, "aire"))

    def test_a_name_of_several_words(self):
        self.assertEqual(home_power("enciende la lámpara grande", self.NAMES), (True, "Lámpara grande"))
        self.assertEqual(home_power("enciende la lámpara", self.NAMES), None)

    def test_anything_else_is_for_muse(self):
        for text in ("enciende la tele", "enciende", "apaga todo", "enciende la bombilla y el techo",
                     "enciende la bombilla en una hora", "bombilla", "pon la bombilla en azul"):
            self.assertIsNone(home_power(text, self.NAMES), text)

    def test_names_with_numbers_or_symbols_are_left_to_muse(self):
        names = ["Lámpara 2", "Lámpara", "Luz-TV"]
        self.assertEqual(home_power("enciende la lámpara", names), (True, "Lámpara"))
        self.assertIsNone(home_power("enciende luz tv", names))

    def test_names_with_joining_words_are_left_to_muse(self):
        # «de», «la»… in the speaker's vocabulary make it miss «ya está» and «nada más»
        self.assertIsNone(home_power("enciende luz de la entrada", ["Luz de la entrada"]))
        self.assertEqual(speaker_says(["Bombilla", "Lámpara grande"]), ["Bombilla", "Lámpara grande"])
        self.assertEqual(speaker_says(["Luz de la entrada", "Luces del salón", "Tele y radio", "Lámpara 2"]), [])

    def test_without_devices_nothing(self):
        self.assertIsNone(home_power("enciende bombilla", []))

if __name__ == "__main__":
    unittest.main()
