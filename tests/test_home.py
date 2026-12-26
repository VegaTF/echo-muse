import asyncio
import unittest

from echo_muse.home import Home, HomeError

DEVICES = [
    {"id": "e1", "name": "Bombilla", "category": "LIGHT"},
    {"id": "e2", "name": "Bombilla", "category": "LIGHT"},
    {"id": "e3", "name": "Techo", "category": "LIGHT"},
    {"id": "e4", "name": "Luz del salón", "category": "LIGHT"},
    {"id": "e5", "name": "aire", "category": "THERMOSTAT"},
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


if __name__ == "__main__":
    unittest.main()
