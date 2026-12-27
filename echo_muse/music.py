"""Music Assistant next to the bridge: its account, the music services connected to it and their setup flows,
over its HTTP API (POST /api). The panel drives it; the user's password goes to Music Assistant once and only a
long-lived token stays here."""
import asyncio
import json
import logging
import os
import re
from pathlib import Path

log = logging.getLogger(__name__)

INFO_TIMEOUT_SECONDS = 5
QUICK_TIMEOUT_SECONDS = 5
STATE_TIMEOUT_SECONDS = 1.0  # a question asked mid-call ("¿suena algo?"): better no answer than a long wait
# Music Assistant waits up to 120 s for a setup step (sign-in windows, pairing): wait longer than that
CALL_TIMEOUT_SECONDS = 150
TOKEN_NAME = "echo-muse"
# Music providers that are Music Assistant's own plumbing, not a service to sign in to
NOT_SERVICES = {"builtin", "filesystem_local", "filesystem_smb", "url"}
DOMAIN = re.compile(r"[a-z0-9_]{2,40}")
# What Muse may ask for, as Music Assistant's search names it
KINDS = {"artista": "artists", "cancion": "tracks", "canción": "tracks", "disco": "albums", "album": "albums",
         "álbum": "albums", "lista": "playlists", "radio": "radio"}
MEDIA_TYPE = {"artists": "artist", "tracks": "track", "albums": "album", "playlists": "playlist", "radio": "radio"}
STATES = {"playing": "playing", "paused": "paused"}  # anything else: nothing to pause or resume


class MusicError(Exception):
    """Something to tell the user in plain words."""


class MusicAssistant:
    def __init__(self, url: str, token_file: Path, http=None) -> None:
        self.url = url.rstrip("/")
        self.token_file = token_file
        self._http = http or self._aiohttp

    # --- account -----------------------------------------------------------------------------

    @property
    def linked(self) -> bool:
        return self.token_file.exists()

    async def create_account(self, username: str, password: str, base_url: str) -> None:
        """First start: makes the admin account. One that already exists (made in Music Assistant's own page, or a
        first try cut off) is signed in instead."""
        status, answer = await self._http("POST", "/setup", {"username": username.strip(), "password": password,
                                                             "device_name": TOKEN_NAME})
        if status == 409:
            return await self.sign_in(username, password, base_url)
        if status != 200 or not isinstance(answer, dict) or not answer.get("token"):
            error = answer.get("error") if isinstance(answer, dict) else None
            raise MusicError(_setup_error(error or f"respuesta {status}"))
        await self._link(answer["token"], base_url)

    async def sign_in(self, username: str, password: str, base_url: str) -> None:
        status, answer = await self._http("POST", "/auth/login", {
            "provider_id": "builtin", "credentials": {"username": username.strip(), "password": password},
            "device_name": TOKEN_NAME})
        if status != 200 or not isinstance(answer, dict) or not answer.get("token"):
            raise MusicError("Usuario o contraseña de Music Assistant incorrectos.")
        await self._link(answer["token"], base_url)

    async def point_at(self, base_url: str) -> None:
        """Music Assistant at the address the user reaches the panel by: a sign-in window it opens (Apple Music)
        has to come back to it from that same browser."""
        await self.call("config/core/save", domain="webserver", values={"base_url": base_url})

    async def _link(self, session: str, base_url: str) -> None:
        """Finishes the first-run setup if it is still open, then keeps a long-lived token in place of the session."""
        _, info = await self._http("GET", "/info")
        if isinstance(info, dict) and not info.get("onboard_done"):
            await self._call("config/onboard_complete", session, None)
        await self._call("config/core/save", session, None, domain="webserver", values={"base_url": base_url})
        self._keep(await self._call("auth/token/create", session, None, name=TOKEN_NAME))

    # --- what is connected ---------------------------------------------------------------------

    async def status(self) -> dict:
        try:
            status, info = await self._http("GET", "/info")
        except OSError:
            return {"installed": False}
        if status != 200 or not isinstance(info, dict):
            return {"installed": False}
        result = {"installed": True, "onboarded": bool(info.get("onboard_done")), "linked": self.linked,
                  "version": info.get("server_version", "")}
        if not (result["onboarded"] and self.linked):
            return result
        try:
            configs = await self.call("config/providers")
            manifests = await self.call("providers/manifests")
        except MusicError as error:
            return {**result, "linked": self.linked, "error": str(error)}
        services = [{"domain": c["domain"], "name": c.get("name") or c["domain"], "error": c.get("last_error")}
                    for c in configs if c.get("type") == "music" and c["domain"] not in NOT_SERVICES]
        connected = {service["domain"] for service in services}
        result["services"] = services
        result["available"] = sorted(
            ({"domain": m["domain"], "name": m["name"]} for m in manifests
             if m.get("type") == "music" and m["domain"] not in NOT_SERVICES | connected
             and not m["domain"].startswith("_")),
            key=lambda manifest: manifest["name"].lower())
        return result

    # --- a service's setup, step by step ------------------------------------------------------

    async def start(self, domain: str) -> dict:
        if not DOMAIN.fullmatch(domain):
            raise MusicError("servicio no válido")
        return await self.call("config/providers/setup", provider_domain=domain)

    async def submit(self, flow_id: str, values: dict) -> dict:
        return await self.call("config/flows/submit", flow_id=flow_id, values=values)

    async def step(self, flow_id: str) -> dict:
        return await self.call("config/flows/get", flow_id=flow_id)

    async def abort(self, flow_id: str) -> None:
        await self.call("config/flows/abort", flow_id=flow_id)

    # --- the wire ------------------------------------------------------------------------------

    async def call(self, command: str, timeout: float | None = None, **args):
        if not self.linked:
            raise MusicError("Enlaza antes Music Assistant con el panel.")
        return await self._call(command, self.token_file.read_text().strip(), timeout, **args)

    async def _call(self, command: str, token: str, timeout: float | None = None, **args):
        try:
            status, answer = await self._http("POST", "/api", {"command": command, "args": args,
                                                               "message_id": TOKEN_NAME}, token, timeout)
        except OSError as error:
            log.warning("Music Assistant %s: %r", command, error)
            raise MusicError("Music Assistant no responde: prueba otra vez en un momento.") from error
        if status == 401:
            self.token_file.unlink(missing_ok=True)
            raise MusicError("Music Assistant ya no acepta el enlace: vuelve a entrar con tu cuenta.")
        if status != 200:
            details = answer.get("details") if isinstance(answer, dict) else answer
            raise MusicError(f"Music Assistant: {details or status}")
        return answer

    def _keep(self, token) -> None:
        if not isinstance(token, str) or not token:
            raise MusicError("Music Assistant no dio un token")
        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self.token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as file:
            os.fchmod(file.fileno(), 0o600)  # O_CREAT's mode does not apply to a file that was already there
            file.write(token)
        log.info("Music Assistant linked")

    async def _aiohttp(self, method: str, path: str, body=None, token: str | None = None,
                       timeout: float | None = None):
        import aiohttp
        headers = {"Accept-Language": "es"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        seconds = timeout or (INFO_TIMEOUT_SECONDS if path == "/info" else CALL_TIMEOUT_SECONDS)
        client_timeout = aiohttp.ClientTimeout(total=seconds)
        try:
            async with aiohttp.ClientSession(timeout=client_timeout) as session:
                async with session.request(method, self.url + path, json=body, headers=headers) as response:
                    text = await response.text()
                    try:
                        return response.status, json.loads(text) if text else None
                    except ValueError:
                        return response.status, {"details": text[:200]}
        except (aiohttp.ClientError, TimeoutError) as error:  # unreachable or too slow alike
            raise OSError(str(error) or type(error).__name__) from error


def pick(found: dict, query: str, kind: str = "") -> dict:
    """What "pon X" plays: the kind asked for; else the artist when X is just their name, else the best song."""
    if kind:
        order = [KINDS.get(kind.lower(), kind)]
    else:
        artists = found.get("artists") or []
        if artists and _plain(artists[0]["name"]) == _plain(query):
            return artists[0]
        order = ["tracks", "albums", "artists", "playlists", "radio"]
    for key in order:
        if found.get(key):
            return found[key][0]
    raise MusicError(f"No encuentro «{query}» en tus servicios de música.")


def _plain(text: str) -> str:
    return " ".join(text.lower().split())


class EchoPlayer:
    """This Echo as a Music Assistant player: what Spotify, Apple Music... play on it, and its buttons."""

    def __init__(self, music: MusicAssistant, name: str = "") -> None:
        self.music, self.name = music, name.strip()
        self._id = ""

    async def find(self) -> str:
        if self._id:
            return self._id
        players = [p for p in await self.music.call("players/all", QUICK_TIMEOUT_SECONDS)
                   if p.get("provider") == "sendspin" and "hassmic" in str((p.get("device_info") or {}).get("model"))]
        if self.name:
            players = [p for p in players if self.name.lower() in (p.get("name") or "").lower()
                       or p.get("player_id") == self.name]
        if not players:
            raise MusicError("Music Assistant no ve este Echo: activa en sus ajustes «Music Assistant without pairing».")
        if len(players) > 1:
            raise MusicError("Music Assistant ve varios Echos: pon en MUSIC_PLAYER el nombre de este.")
        self._id = players[0]["player_id"]
        return self._id

    async def play(self, query: str, kind: str = "") -> str:
        player = await self.find()
        wanted = [KINDS[kind.lower()]] if kind.lower() in KINDS else list(MEDIA_TYPE)
        found = await self.music.call("music/search", search_query=query, limit=5,
                                      media_types=[MEDIA_TYPE[key] for key in wanted])
        chosen = pick(found, query, kind)
        await self.music.call("player_queues/play_media", queue_id=player, media=chosen["uri"])
        artists = ", ".join(artist["name"] for artist in chosen.get("artists") or [])
        return f"{chosen['name']}, de {artists}" if artists else chosen["name"]

    async def state(self) -> str:
        """"playing", "paused" or "none", as the phone's music; "none" too when Music Assistant is not there."""
        if not self.music.linked:
            return "none"
        try:  # asked before every "para" in a call: a stuck Music Assistant must not hold it up
            player = await asyncio.wait_for(self.music.call("players/get", player_id=await self.find()),
                                            STATE_TIMEOUT_SECONDS)
        except Exception as error:  # whatever Music Assistant answers or fails with, a "para" in a call is not lost
            log.debug("Music Assistant's player state unknown: %r", error)
            return "none"
        return STATES.get(player.get("playback_state"), "none") if isinstance(player, dict) else "none"

    async def pause(self) -> None:
        await self._queue("pause")

    async def resume(self) -> None:
        await self._queue("play")

    async def next(self) -> None:
        await self._queue("next")

    async def previous(self) -> None:
        await self._queue("previous")

    async def stop(self) -> None:
        await self._queue("stop")

    async def _queue(self, command: str) -> None:
        await self.music.call(f"player_queues/{command}", QUICK_TIMEOUT_SECONDS, queue_id=await self.find())


def _setup_error(error: str) -> str:
    if "not completed within" in error or "timed out" in error.lower():
        return ("Music Assistant solo deja crear la cuenta 15 minutos después de arrancar: reinícialo "
                "(sudo docker restart music-assistant) y vuelve a intentarlo.")
    if "at least 8" in error:
        return "La contraseña de Music Assistant necesita al menos 8 caracteres."
    return f"Music Assistant no creó la cuenta: {error}"
