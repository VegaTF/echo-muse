import asyncio
import unittest

from echo_muse.home import Home, HomeError

LIGHT = {"power", "brightness", "color"}
DEVICES = [
    {"id": "e1", "name": "Bombilla", "category": "LIGHT", "features": LIGHT | {"colorTemperature"}},
    {"id": "e2", "name": "Bombilla", "category": "LIGHT", "features": LIGHT | {"colorTemperature"}},
    {"id": "e3", "name": "Techo", "category": "LIGHT", "features": LIGHT},
    {"id": "e4", "name": "Luz del salón", "category": "LIGHT", "features": {"power", "brightness"}},
    {"id": "e5", "name": "aire", "category": "THERMOSTAT", "features": {"power", "thermostat"}},
]


class FakeAlexa:
    def __init__(self, failing=()):
        self.sent = []
        self.failing = set(failing)

    async def devices(self):
        return DEVICES

    async def set_features(self, requests):
        self.sent.extend(requests)
        return [r["endpointId"] for r in requests if r["endpointId"] in self.failing]


def run(coroutine):
    return asyncio.run(coroutine)


class HomeTest(unittest.TestCase):
    def test_lists_devices(self):
        self.assertEqual(run(Home(FakeAlexa()).names())[0], "Bombilla (luz)")

    def test_names_match_without_case_or_accents(self):
        alexa = FakeAlexa()
        run(Home(alexa).power("luz del salon", True))
        self.assertEqual([r["endpointId"] for r in alexa.sent], ["e4"])
        self.assertEqual(alexa.sent[0]["featureOperationName"], "turnOn")

    def test_same_name_tries_them_all_and_one_working_is_enough(self):
        alexa = FakeAlexa(failing={"e2"})
        self.assertEqual(run(Home(alexa).power("Bombilla", False)), "Bombilla apagada")

    def test_all_failing_is_an_error(self):
        with self.assertRaises(HomeError):
            run(Home(FakeAlexa(failing={"e3"})).power("techo", False))

    def test_unknown_name_lists_what_exists(self):
        with self.assertRaises(HomeError) as raised:
            run(Home(FakeAlexa()).power("lámpara", True))
        self.assertIn("Techo", str(raised.exception))

    def test_brightness(self):
        alexa = FakeAlexa()
        run(Home(alexa).brightness("techo", 40))
        self.assertEqual(alexa.sent[0]["featureName"], "brightness")
        self.assertEqual(alexa.sent[0]["payload"]["brightness"], 40)

    def test_brightness_out_of_range(self):
        with self.assertRaises(HomeError):
            run(Home(FakeAlexa()).brightness("techo", 140))


class MoreFeaturesTest(unittest.TestCase):
    def test_air_temperature(self):
        alexa = FakeAlexa()
        self.assertEqual(run(Home(alexa).temperature("aire", 23)), "aire a 23 grados")
        self.assertEqual(alexa.sent[0]["featureOperationName"], "setTargetSetpoint")
        self.assertEqual(alexa.sent[0]["payload"], {"targetSetpoint": {"value": 23, "scale": "CELSIUS"}})

    def test_temperature_out_of_range(self):
        with self.assertRaises(HomeError):
            run(Home(FakeAlexa()).temperature("aire", 45))

    def test_air_mode_in_spanish(self):
        alexa = FakeAlexa()
        run(Home(alexa).mode("aire", "frío"))
        self.assertEqual(alexa.sent[0]["payload"], {"thermostatMode": {"value": "COOL"}})

    def test_unknown_mode(self):
        with self.assertRaises(HomeError) as error:
            run(Home(FakeAlexa()).mode("aire", "turbo"))
        self.assertIn("frío", str(error.exception))

    def test_colour_by_name(self):
        alexa = FakeAlexa()
        self.assertEqual(run(Home(alexa).color("techo", "azul")), "Techo en azul")
        self.assertEqual(alexa.sent[0]["payload"], {"color": {"hue": 240, "saturation": 1, "brightness": 1}})

    def test_white_uses_colour_temperature_where_there_is_one(self):
        alexa = FakeAlexa()
        run(Home(alexa).color("bombilla", "blanco cálido"))
        self.assertEqual(alexa.sent[0]["featureName"], "colorTemperature")
        self.assertEqual(alexa.sent[0]["payload"], {"colorTemperatureInKelvin": 2700})

    def test_white_without_colour_temperature(self):
        alexa = FakeAlexa()
        run(Home(alexa).color("techo", "blanco"))
        self.assertEqual(alexa.sent[0]["payload"]["color"]["saturation"], 0)

    def test_a_device_without_the_feature_says_so(self):
        with self.assertRaises(HomeError) as error:
            run(Home(FakeAlexa()).color("luz del salon", "rojo"))
        self.assertIn("color", str(error.exception))
        with self.assertRaises(HomeError):
            run(Home(FakeAlexa()).temperature("techo", 22))


if __name__ == "__main__":
    unittest.main()
