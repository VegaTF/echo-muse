"""Smart home devices through the owner's Alexa account: the same calls the Alexa app makes when you tap a switch,
so every device that works with Alexa works here, with no Echo online. Muse drives it with the `casa` command."""
import json
import logging
import time
import unicodedata
from pathlib import Path

log = logging.getLogger(__name__)

CATEGORIES = {"LIGHT": "luz", "SMARTPLUG": "enchufe", "SWITCH": "interruptor", "THERMOSTAT": "termostato",
              "FAN": "ventilador", "AIR_CONDITIONER": "aire", "TV": "tele", "SPEAKER": "altavoz"}
DEVICES_CACHE_SECONDS = 600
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
        return [f"{d['name']} ({CATEGORIES[d['category']]})" for d in await self.alexa.devices()]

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

    async def _find(self, name: str) -> list[dict]:
        devices = await self.alexa.devices()
        found = [d for d in devices if plain(d["name"]) == plain(name)]
        if not found:
            names = ", ".join(sorted({d["name"] for d in devices}))
            raise HomeError(f"no hay ningún aparato llamado {name!r}; hay: {names}")
        return found

    async def _set(self, requests: list[dict]) -> None:
        # The account may hold stale copies under the same name: one that answers is enough.
        failed = await self.alexa.set_features(requests)
        if len(failed) == len(requests):
            raise HomeError("Alexa no ha podido con ese aparato (¿apagado del interruptor o sin conexión?)")


class AlexaAccount:
    """The Alexa app's API with a saved login (aioamazondevices). Log in once with `echo-muse-alexa-login`."""

    def __init__(self, login_file: Path) -> None:
        self.login_file = login_file
        self._api = None
        self._session = None
        self._devices: list[dict] = []
        self._devices_at = 0.0

    async def devices(self) -> list[dict]:
        if time.monotonic() - self._devices_at > DEVICES_CACHE_SECONDS:
            from aioamazondevices.const.queries import QUERY_DEVICE_DATA
            body = await self._graphql({"operationName": "getDevicesBaseData", "query": QUERY_DEVICE_DATA})
            self._devices = []
            for endpoint in body["data"]["listEndpoints"]["endpoints"]:
                category = ((endpoint.get("displayCategories") or {}).get("primary") or {}).get("value")
                if category in CATEGORIES:
                    name = endpoint["friendlyNameObject"]["value"]["text"]
                    self._devices.append({"id": endpoint["endpointId"], "name": name, "category": category})
            self._devices_at = time.monotonic()
        return self._devices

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

    async def _graphql(self, payload: dict) -> dict:
        from aioamazondevices.const.http import URI_NEXUS_GRAPHQL
        from yarl import URL
        api = await self._connect()
        _, response = await api._http_wrapper.session_request(
            method="POST", url=URL.joinpath(api._session_state_data.alexa_website_url, URI_NEXUS_GRAPHQL),
            input_data=payload, json_data=True)
        if response.status != 200:
            self._api = None  # log in again next time
            raise HomeError(f"Alexa respondió {response.status}")
        return json.loads(await response.text())

    async def _connect(self):
        if self._api is not None:
            return self._api
        if not self.login_file.exists():
            raise HomeError("falta iniciar sesión en Amazon: sudo echo-muse-alexa-login")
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
