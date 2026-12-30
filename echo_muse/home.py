"""Smart home devices through the owner's Alexa account: the same calls the Alexa app makes when you tap a switch,
so every device that works with Alexa works here, with no Echo online. Muse drives it with the `casa` command."""
import asyncio
import json
import logging
import time
import unicodedata
from pathlib import Path

log = logging.getLogger(__name__)

CATEGORIES = {"LIGHT": "luz", "SMARTPLUG": "enchufe", "SWITCH": "interruptor", "THERMOSTAT": "termostato",
              "FAN": "ventilador", "AIR_CONDITIONER": "aire", "TV": "tele", "SPEAKER": "altavoz"}
# Echos, phones with the Alexa app and the like: in the account, but not something to switch.
NOT_DEVICES = {"ALEXA_VOICE_ENABLED", "MOBILE_PHONE", "COMPUTER", "TABLET", "OTHER_ALEXA"}
# Features that are bookkeeping, not something to ask for (a Matter device's pairing details).
HIDDEN_FEATURES = {"commissionable"}
# What the commands of this module do with a feature, in the words `casa lista` shows; any other operation a device
# announces is shown and sent by its own name (`altavoz casa hacer`), so a kind of device never seen still works.
ABILITIES = {"power": ["encender", "apagar"], "brightness": ["brillo"], "color": ["color"],
             "colorTemperature": ["blanco"], "thermostat": ["temperatura", "modo"]}
DEVICES_CACHE_SECONDS = 600
# The Alexa app's own device query, plus which features each device has.
LIST_DEVICES = """query listDevices { listEndpoints(listEndpointsInput: {includeHouseholdDevices: true}) { endpoints {
  endpointId: id friendlyNameObject { value { text } } displayCategories { primary { value } }
  features { name operations { name } }
  legacyIdentifiers { chrsIdentifier { entityId } } } } }"""
# Well within the speaker's wait for a switch (HOME_SECONDS): a slow answer must not turn a light that went on into
# "No he podido".
REACHABILITY_SECONDS = 2.0
REACHABILITY = """query getEndpointState($endpointIds: [String]!) {
  listEndpoints(listEndpointsInput: {latencyTolerance: LOW, endpointIds: $endpointIds}) { endpoints {
  endpointId: id features { properties { ... on Reachability { reachabilityStatusValue } } } } } }"""
# A routine's smart home step, as the Alexa app saves it, in this module's terms: (feature, operation, payload keys).
ROUTINE_OPERATIONS = {"turnOn": ("power", "turnOn", ()), "turnOff": ("power", "turnOff", ()),
                      "setBrightness": ("brightness", "setBrightness", ("brightness",))}
SMART_HOME_STEP = "Alexa.SmartHome.Batch"
MODES = {"frio": "COOL", "calor": "HEAT", "auto": "AUTO", "automatico": "AUTO", "eco": "ECO"}
MIN_CELSIUS, MAX_CELSIUS = 16, 30
HUES = {"rojo": 0, "naranja": 30, "amarillo": 60, "verde": 120, "cian": 180, "azul": 240, "morado": 280,
        "violeta": 280, "rosa": 330}
WHITES = {"blanco": 4000, "blanco calido": 2700, "blanco frio": 6500}
SET_FEATURES = """mutation setEndpointFeatures($featureControlRequests: [FeatureControlRequest!]!) {
  setEndpointFeatures(setEndpointFeaturesInput: {featureControlRequests: $featureControlRequests}) {
    featureControlResponses { endpointId featureOperationName }
    errors { endpointId code }
  }
}"""


class HomeError(Exception):
    """Something to tell the user (or Muse) in plain words."""


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.strip().lower())
    return "".join(char for char in text if not unicodedata.combining(char))


class Home:
    def __init__(self, alexa) -> None:
        self.alexa = alexa

    async def names(self) -> list[str]:
        """Each device with what it can do, as Alexa describes it now: a new device needs nothing here."""
        listed = []
        for device in await self.alexa.devices():
            kind = CATEGORIES.get(device["category"], device["category"].lower().replace("_", " "))
            abilities = []
            for feature, operations in device["features"].items():
                abilities += ABILITIES.get(feature, sorted(operations))
            listed.append(f"{device['name']} ({kind}): {', '.join(abilities) or 'solo lectura'}")
        return listed

    async def cards(self) -> list[dict]:
        """What the panel draws: one card per name (lights that share one move together), with the controls it
        has; a kind of device never seen gets a card with no controls, and is still handled by voice."""
        cards: dict[str, dict] = {}
        for device in await self.alexa.devices():
            card = cards.setdefault(plain(device["name"]), {
                "name": device["name"], "category": device["category"],
                "kind": CATEGORIES.get(device["category"], device["category"].lower().replace("_", " ")),
                "count": 0, "abilities": []})
            card["count"] += 1
            features = device["features"]
            offered = [*(["power"] if "power" in features else []),
                       *(["brightness"] if "brightness" in features else []),
                       *(["color"] if "color" in features else []),
                       *(["white"] if "colorTemperature" in features else []),
                       *(["temperature"] if "setTargetSetpoint" in features.get("thermostat", ()) else []),
                       *(["mode"] if "setThermostatMode" in features.get("thermostat", ()) else [])]
            card["abilities"] += [ability for ability in offered if ability not in card["abilities"]]
        return list(cards.values())

    async def operate(self, name: str, operation: str) -> str:
        """Any operation without a value the device announces (lock, unlock, a toggle...), sent by its own name."""
        devices = await self._find(name)
        requests = [{"endpointId": d["id"], "featureName": feature, "featureOperationName": operation}
                    for d in devices for feature, operations in d["features"].items() if operation in operations]
        if not requests:
            offered = sorted({op for d in devices for operations in d["features"].values() for op in operations})
            raise HomeError(f"{devices[0]['name']} no admite {operation!r}; admite: {', '.join(offered)}")
        await self._set(requests)
        return f"{devices[0]['name']}: {operation} hecho"

    async def power(self, name: str, on: bool) -> str:
        found = await self._find(name)
        await self._set([{"endpointId": d["id"], "featureName": "power",
                          "featureOperationName": "turnOn" if on else "turnOff"} for d in found])
        return f"{found[0]['name']} {'encendida' if on else 'apagada'}"

    async def brightness(self, name: str, percent: int) -> str:
        if not 0 <= percent <= 100:
            raise HomeError("el brillo va de 0 a 100")
        found = await self._find(name)
        await self._set([{"endpointId": d["id"], "featureName": "brightness", "featureOperationName": "setBrightness",
                          "payload": {"brightness": percent}} for d in found])
        return f"{found[0]['name']} al {percent} %"

    async def temperature(self, name: str, celsius: int) -> str:
        if not MIN_CELSIUS <= celsius <= MAX_CELSIUS:
            raise HomeError(f"la temperatura va de {MIN_CELSIUS} a {MAX_CELSIUS} grados")
        found = await self._find(name, "thermostat", "temperatura")
        await self._set([{"endpointId": d["id"], "featureName": "thermostat", "featureOperationName": "setTargetSetpoint",
                          "payload": {"targetSetpoint": {"value": celsius, "scale": "CELSIUS"}}} for d in found])
        return f"{found[0]['name']} a {celsius} grados"

    async def mode(self, name: str, mode: str) -> str:
        value = MODES.get(plain(mode))
        if value is None:
            raise HomeError("los modos son: frío, calor, automático y eco")
        found = await self._find(name, "thermostat", "modo")
        await self._set([{"endpointId": d["id"], "featureName": "thermostat", "featureOperationName": "setThermostatMode",
                          "payload": {"thermostatMode": {"value": value}}} for d in found])
        return f"{found[0]['name']} en modo {plain(mode)}"

    async def color(self, name: str, color: str) -> str:
        key = plain(color)
        if key not in HUES and key not in WHITES:
            raise HomeError("los colores son: " + ", ".join([*HUES, *WHITES]))
        found = await self._find(name, "color", "color")
        requests = []
        for device in found:
            if key in WHITES and "colorTemperature" in device["features"]:
                requests.append({"endpointId": device["id"], "featureName": "colorTemperature",
                                 "featureOperationName": "setColorTemperature",
                                 "payload": {"colorTemperatureInKelvin": WHITES[key]}})
            else:  # a white with no colour temperature is a colour with no saturation
                requests.append({"endpointId": device["id"], "featureName": "color", "featureOperationName": "setColor",
                                 "payload": {"color": {"hue": HUES.get(key, 0), "saturation": 0 if key in WHITES else 1,
                                                       "brightness": 1}}})
        await self._set(requests)
        return f"{found[0]['name']} en {color.strip().lower()}"

    async def check(self, name: str, routine: bool = False) -> None:
        """That a device (or routine) by that name exists now: a scheduled action finds out when it is set."""
        if routine:
            routines = await self.alexa.routines()
            if not any(plain(title) == plain(name) for title in routines):
                raise HomeError(f"no hay ninguna rutina llamada {name!r}; hay: {', '.join(routines) or 'ninguna'}")
        else:
            await self._find(name)

    async def routine_names(self) -> list[str]:
        return list(await self.alexa.routines())

    async def routine(self, name: str) -> str:
        """Runs the smart home steps of an Alexa app routine here: Alexa itself would need an Echo of its own."""
        routines = await self.alexa.routines()
        steps = next((steps for title, steps in routines.items() if plain(title) == plain(name)), None)
        if steps is None:
            raise HomeError(f"no hay ninguna rutina llamada {name!r}; hay: {', '.join(routines) or 'ninguna'}")
        title = next(title for title in routines if plain(title) == plain(name))
        by_entity = {device.get("entity"): device for device in await self.alexa.devices()}
        requests, missing, unsupported, other = [], 0, 0, 0
        for kind, payload in steps:
            if kind != SMART_HOME_STEP:
                other += 1
                continue
            device = by_entity.get(payload.get("target"))
            for operation in payload.get("operations") or []:
                known = ROUTINE_OPERATIONS.get(operation.get("type"))
                if device is not None and known is None:  # one the device announces: sent as the routine has it
                    feature = next((f for f, ops in device["features"].items() if operation.get("type") in ops), None)
                    if feature is not None:
                        extra = {key: value for key, value in operation.items() if key != "type"}
                        known = (feature, operation["type"], tuple(extra))
                if device is None:
                    missing += 1
                elif known is None:
                    unsupported += 1
                else:
                    feature, name_of_operation, keys = known
                    request = {"endpointId": device["id"], "featureName": feature,
                               "featureOperationName": name_of_operation}
                    if keys:
                        request["payload"] = {key: operation.get(key) for key in keys}
                    requests.append(request)
        if requests:
            await self._set(requests)
        skipped = [f"{count} paso{'s' if count > 1 else ''} {why}" for count, why in (
            (missing, "con un aparato que ya no está en Alexa"), (unsupported, "con una orden que aún no sé dar"),
            (other, "que no es de domótica")) if count]
        if not skipped:
            return f"Rutina {title} hecha"
        done = "hecha en parte" if requests else "sin hacer"
        advice = " (edítala en la app de Alexa)" if missing else ""
        return f"Rutina {title} {done}. Me salté {'; '.join(skipped)}{advice}"

    async def _find(self, name: str, feature: str = "", what: str = "") -> list[dict]:
        devices = await self.alexa.devices()
        found = [d for d in devices if plain(d["name"]) == plain(name)]
        if not found:
            names = ", ".join(sorted({d["name"] for d in devices}))
            raise HomeError(f"no hay ningún aparato llamado {name!r}; hay: {names}")
        if feature:
            found = [d for d in found if feature in d.get("features", ())]
            if not found:
                raise HomeError(f"{name} no admite {what} en Alexa")
        return found

    async def _set(self, requests: list[dict]) -> None:
        # The account may hold stale copies under the same name: one that answers is enough. Alexa takes an order for
        # an unplugged bulb now and then without a word, so what it reports unreachable is not done either.
        ids = {request["endpointId"] for request in requests}
        failed, unreachable = await asyncio.gather(self.alexa.set_features(requests), self._unreachable(ids))
        if not ids - set(failed) - unreachable:
            raise HomeError("Alexa no llega a ese aparato: ¿está desenchufado, apagado del interruptor o sin wifi?")

    async def _unreachable(self, ids: set[str]) -> set[str]:
        try:
            unreachable = await asyncio.wait_for(self.alexa.unreachable(ids), REACHABILITY_SECONDS)
        except Exception as error:  # unknown: Alexa's own answer to the order decides
            log.info("Alexa's reachability unknown: %s", type(error).__name__)
            return set()
        for endpoint in unreachable:
            log.info("Alexa finds %s unreachable", endpoint)
        return unreachable


class AlexaAccount:
    """The Alexa app's API with a saved login (aioamazondevices). Log in once with `echo-muse-alexa-login`."""

    def __init__(self, login_file: Path) -> None:
        self.login_file = login_file
        self._api = None
        self._session = None
        self._devices: list[dict] = []
        self._devices_at = 0.0
        self._connecting = asyncio.Lock()

    async def devices(self) -> list[dict]:
        if time.monotonic() - self._devices_at > DEVICES_CACHE_SECONDS:
            body = await self._graphql({"operationName": "listDevices", "query": LIST_DEVICES})
            self._devices = []
            for endpoint in body["data"]["listEndpoints"]["endpoints"]:
                category = ((endpoint.get("displayCategories") or {}).get("primary") or {}).get("value")
                features = {}
                for feature in endpoint.get("features") or []:
                    operations = {operation["name"] for operation in feature.get("operations") or []}
                    if operations and feature["name"] not in HIDDEN_FEATURES:
                        features.setdefault(feature["name"], set()).update(operations)
                if category and category not in NOT_DEVICES and features:
                    name = endpoint["friendlyNameObject"]["value"]["text"]
                    entity = ((endpoint.get("legacyIdentifiers") or {}).get("chrsIdentifier") or {}).get("entityId")
                    self._devices.append({"id": endpoint["endpointId"], "name": name, "category": category,
                                          "features": features, "entity": entity})
            self._devices_at = time.monotonic()
        return self._devices

    async def routines(self) -> dict[str, list[tuple[str, dict]]]:
        """The enabled routines of the Alexa app, each as its steps in order: (step type, its payload)."""
        api = await self._connect()
        await api.update_routines()
        return {name: list(_steps(sequence.get("startNode") or {}))
                for name, sequence in api._sequence_handler._routines.items()}

    async def set_features(self, requests: list[dict]) -> list[str]:
        body = await self._graphql({"operationName": "setEndpointFeatures", "query": SET_FEATURES,
                                    "variables": {"featureControlRequests": requests}})
        result = (body.get("data") or {}).get("setEndpointFeatures") or {}
        errors = result.get("errors") or []
        for error in errors:
            log.info("Alexa refused %s: %s", error.get("endpointId"), error.get("code"))
        if body.get("errors"):
            raise HomeError(f"Alexa rechazó la orden: {body['errors'][0].get('message', '')[:120]}")
        return [error["endpointId"] for error in errors]

    async def unreachable(self, ids: set[str]) -> set[str]:
        """The devices Alexa last found offline, of those given."""
        body = await self._graphql({"operationName": "getEndpointState", "query": REACHABILITY,
                                    "variables": {"endpointIds": sorted(ids)}})
        return {endpoint["endpointId"] for endpoint in (body.get("data") or {}).get("listEndpoints", {}).get("endpoints", [])
                if any(prop.get("reachabilityStatusValue") == "UNREACHABLE"
                       for feature in endpoint.get("features") or [] for prop in feature.get("properties") or [])}

    async def _graphql(self, payload: dict) -> dict:
        from aioamazondevices.const.http import URI_NEXUS_GRAPHQL
        from yarl import URL
        api = await self._connect()
        _, response = await api._http_wrapper.session_request(
            method="POST", url=URL.joinpath(api._session_state_data.alexa_website_url, URI_NEXUS_GRAPHQL),
            input_data=payload, json_data=True)
        if response.status != 200:
            self._api = None  # log in again next time
            if response.status in (401, 403):
                raise HomeError("la sesión de Amazon ha caducado: hay que entrar otra vez desde el panel del altavoz")
            raise HomeError(f"Alexa no responde ahora mismo (error {response.status})")
        return json.loads(await response.text())

    def forget(self) -> None:
        """After a new login: the next request uses it."""
        self._api, self._devices_at = None, 0.0

    async def _connect(self):
        async with self._connecting:  # the order and its reachability ask at once: one login, not two
            return await self._connect_once()

    async def _connect_once(self):
        if self._api is not None:
            return self._api
        if not self.login_file.exists():
            raise HomeError("falta iniciar sesión en Amazon desde el panel del altavoz")
        from aiohttp import ClientSession
        from aioamazondevices.api import AmazonEchoApi
        from aioamazondevices.structures import AmazonSaveDataConfig
        stored = json.loads(self.login_file.read_text())
        if self._session is None:
            self._session = ClientSession()
        work = self.login_file.parent / "alexa-cache"
        work.mkdir(mode=0o700, exist_ok=True)
        api = AmazonEchoApi(self._session, stored["email"], "", save_data=AmazonSaveDataConfig(work),
                            login_data=stored["login"])
        await api.login.login_mode_stored_data()
        self._api = api
        return api


def _steps(node: dict):
    """A routine's steps in order, through its serial and parallel groups."""
    for child in node.get("nodesToExecute") or []:
        yield from _steps(child)
    if node.get("type"):
        yield node["type"], node.get("operationPayload") or {}
