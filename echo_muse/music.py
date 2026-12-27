"""Music Assistant next to the bridge: its account, the music services connected to it and their setup flows,
over its HTTP API (POST /api). The panel drives it; the user's password goes to Music Assistant once and only a
long-lived token stays here."""
import json
import logging
import os
import re
from pathlib import Path

log = logging.getLogger(__name__)

INFO_TIMEOUT_SECONDS = 5
# Music Assistant waits up to 120 s for a setup step (sign-in windows, pairing): wait longer than that
CALL_TIMEOUT_SECONDS = 150
TOKEN_NAME = "echo-muse"
# Music providers that are Music Assistant's own plumbing, not a service to sign in to
NOT_SERVICES = {"builtin", "filesystem_local", "filesystem_smb", "url"}
DOMAIN = re.compile(r"[a-z0-9_]{2,40}")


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
            await self._call("config/onboard_complete", session)
        await self._call("config/core/save", session, domain="webserver", values={"base_url": base_url})
        self._keep(await self._call("auth/token/create", session, name=TOKEN_NAME))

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

    async def call(self, command: str, **args):
        if not self.linked:
            raise MusicError("Enlaza antes Music Assistant con el panel.")
        return await self._call(command, self.token_file.read_text().strip(), **args)

    async def _call(self, command: str, token: str, **args):
        try:
            status, answer = await self._http("POST", "/api", {"command": command, "args": args,
                                                               "message_id": TOKEN_NAME}, token)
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

    async def _aiohttp(self, method: str, path: str, body=None, token: str | None = None):
        import aiohttp
        headers = {"Accept-Language": "es"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        timeout = aiohttp.ClientTimeout(total=INFO_TIMEOUT_SECONDS if path == "/info" else CALL_TIMEOUT_SECONDS)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.request(method, self.url + path, json=body, headers=headers) as response:
                    text = await response.text()
                    try:
                        return response.status, json.loads(text) if text else None
                    except ValueError:
                        return response.status, {"details": text[:200]}
        except (aiohttp.ClientError, TimeoutError) as error:  # unreachable or too slow alike
            raise OSError(str(error) or type(error).__name__) from error


def _setup_error(error: str) -> str:
    if "not completed within" in error or "timed out" in error.lower():
        return ("Music Assistant solo deja crear la cuenta 15 minutos después de arrancar: reinícialo "
                "(sudo docker restart music-assistant) y vuelve a intentarlo.")
    if "at least 8" in error:
        return "La contraseña de Music Assistant necesita al menos 8 caracteres."
    return f"Music Assistant no creó la cuenta: {error}"
