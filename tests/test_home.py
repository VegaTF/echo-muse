import asyncio
import unittest

from echo_muse.home import Home, HomeError

POWER = {"power": {"turnOn", "turnOff"}}
LIGHT = {**POWER, "brightness": {"setBrightness"}, "color": {"setColor"}}
WHITE = {"colorTemperature": {"setColorTemperature"}}
DEVICES = [
    {"id": "e1", "name": "Bombilla", "category": "LIGHT", "features": {**LIGHT, **WHITE}},
    {"id": "e2", "name": "Bombilla", "category": "LIGHT", "features": {**LIGHT, **WHITE}},
    {"id": "e3", "name": "Techo", "category": "LIGHT", "features": LIGHT},
    {"id": "e4", "name": "Luz del salón", "category": "LIGHT", "features": {**POWER, "brightness": {"setBrightness"}}},
    {"id": "e5", "name": "aire", "category": "THERMOSTAT",
     "features": {**POWER, "thermostat": {"setTargetSetpoint", "setThermostatMode"}}},
    {"id": "e6", "name": "Puerta", "category": "SMARTLOCK", "features": {"lock": {"lock", "unlock"}}},
]


for number, device in enumerate(DEVICES, 1):
    device["entity"] = f"ent{number}"

ROUTINES = {
    "Luz ambiente": [("Alexa.SmartHome.Batch", {"target": "ent3", "operations": [{"type": "turnOn"}]}),
                     ("Alexa.SmartHome.Batch", {"target": "ent4", "operations": [{"type": "setBrightness",
                                                                                   "brightness": 30}]})],
    "Cerrar": [("Alexa.SmartHome.Batch", {"target": "ent6", "operations": [{"type": "lock"}]})],
    "Vieja": [("Alexa.SmartHome.Batch", {"target": "gone", "operations": [{"type": "turnOff"}]}),
              ("Alexa.Weather.Play", {})],
}


class FakeAlexa:
    def __init__(self, failing=(), offline=(), reachability_fails=False, reachability_seconds=0.0):
        self.reachability_seconds = reachability_seconds
        self.sent = []
        self.failing = set(failing)
        self.offline = set(offline)  # accepted by Alexa all the same, as an unplugged bulb sometimes is
        self.reachability_fails = reachability_fails

    async def devices(self):
        return DEVICES

    async def routines(self):
        return ROUTINES

    async def set_features(self, requests):
        self.sent.extend(requests)
        return [r["endpointId"] for r in requests if r["endpointId"] in self.failing]

    async def unreachable(self, ids):
        await asyncio.sleep(self.reachability_seconds)
        if self.reachability_fails:
            raise OSError("no answer")
        return self.offline & set(ids)


def run(coroutine):
    return asyncio.run(coroutine)


class HomeTest(unittest.TestCase):
    def test_lists_devices_with_what_each_can_do(self):
        listed = run(Home(FakeAlexa()).names())
        self.assertEqual(listed[0], "Bombilla (luz): encender, apagar, brillo, color, blanco")
        self.assertIn("aire (termostato): encender, apagar, temperatura, modo", listed)

    def test_cards_for_the_panel_join_devices_of_the_same_name(self):
        cards = run(Home(FakeAlexa()).cards())
        self.assertEqual(cards[0], {"name": "Bombilla", "category": "LIGHT", "kind": "luz", "count": 2,
                                    "abilities": ["power", "brightness", "color", "white"]})
        self.assertIn({"name": "aire", "category": "THERMOSTAT", "kind": "termostato", "count": 1,
                       "abilities": ["power", "temperature", "mode"]}, cards)
        lock = next(card for card in cards if card["name"] == "Puerta")
        self.assertEqual((lock["kind"], lock["abilities"]), ("smartlock", []))

    def test_a_device_of_a_kind_never_seen_still_shows_its_operations(self):
        self.assertIn("Puerta (smartlock): lock, unlock", run(Home(FakeAlexa()).names()))

    def test_runs_any_operation_the_device_announces(self):
        alexa = FakeAlexa()
        self.assertEqual(run(Home(alexa).operate("puerta", "lock")), "Puerta: lock hecho")
        self.assertEqual(alexa.sent, [{"endpointId": "e6", "featureName": "lock", "featureOperationName": "lock"}])

    def test_an_operation_it_does_not_announce(self):
        with self.assertRaises(HomeError) as error:
            run(Home(FakeAlexa()).operate("puerta", "turnOn"))
        self.assertIn("lock, unlock", str(error.exception))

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

    def test_accepted_by_alexa_but_unreachable_is_an_error(self):
        with self.assertRaises(HomeError) as raised:
            run(Home(FakeAlexa(failing={"e1"}, offline={"e2"})).power("Bombilla", True))
        self.assertIn("no llega", str(raised.exception))

    def test_one_reachable_copy_is_enough(self):
        alexa = FakeAlexa(offline={"e2"})
        self.assertEqual(run(Home(alexa).power("Bombilla", True)), "Bombilla encendida")

    def test_reachability_unknown_trusts_alexa_answer(self):
        alexa = FakeAlexa(offline={"e3"}, reachability_fails=True)
        self.assertEqual(run(Home(alexa).power("techo", True)), "Techo encendida")

    def test_slow_reachability_trusts_alexa_answer(self):
        alexa = FakeAlexa(offline={"e3"}, reachability_seconds=10)
        self.assertEqual(run(asyncio.wait_for(Home(alexa).power("techo", True), 5)), "Techo encendida")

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


class RoutineTest(unittest.TestCase):
    def test_lists_routines(self):
        self.assertEqual(run(Home(FakeAlexa()).routine_names()), ["Luz ambiente", "Cerrar", "Vieja"])

    def test_a_step_with_an_operation_the_device_announces(self):
        alexa = FakeAlexa()
        self.assertEqual(run(Home(alexa).routine("cerrar")), "Rutina Cerrar hecha")
        self.assertEqual(alexa.sent[0]["featureOperationName"], "lock")

    def test_runs_its_smart_home_steps(self):
        alexa = FakeAlexa()
        self.assertEqual(run(Home(alexa).routine("luz ambiente")), "Rutina Luz ambiente hecha")
        self.assertEqual([(r["endpointId"], r["featureOperationName"]) for r in alexa.sent],
                         [("e3", "turnOn"), ("e4", "setBrightness")])
        self.assertEqual(alexa.sent[1]["payload"], {"brightness": 30})

    def test_says_what_it_could_not_do(self):
        result = run(Home(FakeAlexa()).routine("vieja"))
        self.assertIn("un aparato que ya no está en Alexa", result)
        self.assertIn("1 paso que no es de domótica", result)

    def test_unknown_routine(self):
        with self.assertRaises(HomeError) as error:
            run(Home(FakeAlexa()).routine("cena"))
        self.assertIn("Luz ambiente", str(error.exception))


if __name__ == "__main__":
    unittest.main()
