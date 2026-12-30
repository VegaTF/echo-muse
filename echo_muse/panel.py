"""The settings and status panel: a small web page served by the bridge on the home network (PANEL_PORT).

One password (PANEL_PASSWORD, else generated once in STATE_DIR/panel-password), a signed session cookie, and every
change asked with a header a page from another site cannot send. It does what `altavoz` and the configuration file
do, so it never needs the terminal."""
import asyncio
import collections
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

from . import conf_file
from .control import run_home
from .music import MusicAssistant, MusicError

log = logging.getLogger(__name__)

STATIC = Path(__file__).with_name("panel")
ROOT = Path(__file__).resolve().parents[1]
SESSION_COOKIE = "echo_muse_session"
SESSION_DAYS = 30
LOGIN_TRIES = 5            # wrong passwords from one address...
LOGIN_WINDOW_SECONDS = 300  # ...within this, then it waits
CHANGE_HEADER = "X-Echo-Muse"  # a custom header: another site's page cannot add it without the panel's leave (CORS)
WARNINGS_KEPT = 40

HOSTS = re.compile(r"^[A-Za-z0-9.:-]+(,[A-Za-z0-9.:-]+)*$")
HOURS = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")


def _seconds(low: int, high: int):
    def check(value: str) -> str:
        if not value.isdigit() or not low <= int(value) <= high:
            raise ValueError(f"entre {low} y {high} segundos")
        return value
    return check


def _pattern(pattern: re.Pattern, what: str, empty: bool = False):
    def check(value: str) -> str:
        if (value or not empty) and not pattern.fullmatch(value):
            raise ValueError(what)
        return value
    return check


def _choice(*options: str):
    def check(value: str) -> str:
        if value not in options:
            raise ValueError(" / ".join(options))
        return value
    return check


# What the panel may change, and how each value is checked: the rest of the file is the owner's, by hand.
EDITABLE = {
    "WAKE_SENSITIVITY": _choice("low", "default", "high"),
    "QUIET_HOURS": _pattern(HOURS, "como 23:00-08:00", empty=True),
    "FOLLOW_UP_SECONDS": _seconds(2, 30),
    "CONVERSATION_SECONDS": _seconds(5, 120),
    "PRESENCE_HOSTS": _pattern(HOSTS, "nombres o IP separados por comas", empty=True),
    "SAVE_FALSE_WAKES": _choice("0", "1"),
    "HEY_MUSE": _choice("0", "1"),
}
# Paths switched on and off: off comments the line out, so on brings the same file back.
SWITCHES = ("SECOND_WAKE_MODEL", "WAKE_VERIFIER")


class RecentWarnings(logging.Handler):
    """The last warnings, for the panel: what went wrong lately without reading the journal."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.records: collections.deque = collections.deque(maxlen=WARNINGS_KEPT)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.records.append({"time": datetime.fromtimestamp(record.created).strftime("%d/%m %H:%M"),
                                 "text": record.getMessage()[:300]})
        except Exception:
            pass


FLOW_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
HOST_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
HOST = re.compile(rf"{HOST_LABEL}(?:\.{HOST_LABEL})*|\[[0-9A-Fa-f:.]{{2,45}}\]")


def music_base_url(panel_host: str, music_url: str) -> str:
    """Music Assistant at the address the panel is reached by, on Music Assistant's own port: a sign-in window it
    opens (Apple Music) has to come back to it from the user's own browser, over the LAN or a VPN alike."""
    host = panel_host if panel_host.endswith("]") else panel_host.rsplit(":", 1)[0] if ":" in panel_host else panel_host
    if not HOST.fullmatch(host):
        raise ValueError("dirección no válida")
    address = urlsplit(music_url)
    port = address.port or (443 if address.scheme == "https" else 80)
    return f"{address.scheme or 'http'}://{host}:{port}"


# What a card in Casa can send (see Home.cards); anything else stays with Muse and the voice.
CARD_ACTIONS = {"on", "off", "brightness", "color", "temperature", "mode", "routine"}
WEEKDAYS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")


def when_text(due: float, now: float) -> str:
    """An alarm's time as the panel says it: today, tomorrow or the weekday, in Spanish whatever the locale."""
    moment, today = datetime.fromtimestamp(due), datetime.fromtimestamp(now).date()
    if moment.date() == today:
        day = "hoy"
    elif moment.date() == today + timedelta(days=1):
        day = "mañana"
    else:
        day = f"{WEEKDAYS[moment.weekday()]} {moment.day}/{moment.month}"
    return f"{day} {moment:%H:%M}"


def version(root: Path) -> str:
    try:
        return subprocess.run(["git", "-c", "safe.directory=*", "-C", str(root), "describe", "--tags", "--always"], capture_output=True,
                              text=True, timeout=5).stdout.strip() or "?"
    except (OSError, subprocess.SubprocessError):
        return "?"


class Sessions:
    """Cookies signed with a key made from the password: changing the password closes every session."""

    def __init__(self, password: str, secret: bytes) -> None:
        self.password = password
        self.key = hashlib.sha256(secret + password.encode()).digest()
        self.failures: dict[str, list[float]] = {}

    def issue(self, now: float) -> str:
        expiry = str(int(now + SESSION_DAYS * 86400))
        return f"{expiry}.{hmac.new(self.key, expiry.encode(), 'sha256').hexdigest()}"

    def valid(self, cookie: str | None, now: float) -> bool:
        expiry, _, signature = (cookie or "").partition(".")
        good = hmac.new(self.key, expiry.encode(), "sha256").hexdigest()
        return expiry.isdigit() and int(expiry) > now and hmac.compare_digest(signature, good)

    def blocked(self, address: str, now: float) -> bool:
        recent = [moment for moment in self.failures.get(address, []) if now - moment < LOGIN_WINDOW_SECONDS]
        self.failures[address] = recent
        return len(recent) >= LOGIN_TRIES

    def check_password(self, address: str, password: str, now: float) -> bool:
        if hmac.compare_digest(password.encode(), self.password.encode()):
            self.failures.pop(address, None)
            return True
        self.failures.setdefault(address, []).append(now)
        return False


def panel_password(state_dir: Path) -> str:
    if os.environ.get("PANEL_PASSWORD"):
        return os.environ["PANEL_PASSWORD"]
    path = state_dir / "panel-password"
    try:
        return path.read_text().strip()
    except OSError:
        password = secrets.token_urlsafe(12)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(password + "\n")
        os.chmod(path, 0o600)
        log.info("panel password made: sudo cat %s", path)
        return password


def panel_secret(state_dir: Path) -> bytes:
    path = state_dir / "panel-secret"
    try:
        return bytes.fromhex(path.read_text().strip())
    except (OSError, ValueError):
        secret = secrets.token_bytes(32)
        path.write_text(secret.hex())
        os.chmod(path, 0o600)
        return secret


@web.middleware
async def security_headers(request, handler):
    try:
        response = await handler(request)
    except web.HTTPException as error:
        response = error
    except ValueError:  # a body that is not JSON
        response = web.json_response({"error": "petición no válida"}, status=400)
    response.headers.update({
        "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
        # The font never changes and carries nothing private; everything else is live or behind the session
        "Cache-Control": "max-age=604800" if request.path.endswith((".woff2", ".svg")) else "no-store"})
    return response


class Panel:
    def __init__(self, bridge, conf_path: Path, root: Path) -> None:
        self.bridge = bridge
        self.conf_path = conf_path
        self.version = version(root)
        self.warnings = RecentWarnings()
        logging.getLogger().addHandler(self.warnings)
        state = bridge.settings.state_dir
        self.sessions = Sessions(panel_password(state), panel_secret(state))
        self.busy = ""  # what a long job (training, Amazon login) is doing now
        settings = bridge.settings
        self.music = MusicAssistant(settings.music_assistant_url, state / "music-assistant.token")

    # --- serving ---------------------------------------------------------------------------------

    async def serve(self, host: str, port: int) -> None:
        app = web.Application(middlewares=[security_headers], client_max_size=64 * 1024)
        app.router.add_get("/", self._page)
        app.router.add_get("/panel.css", self._static)
        app.router.add_get("/panel.js", self._static)
        app.router.add_get("/archivo.woff2", self._static)
        app.router.add_get("/favicon.ico", lambda request: web.Response(status=204))
        app.router.add_get("/logo.svg", self._static)
        app.router.add_post("/api/login", self._login)
        app.router.add_post("/api/logout", self._logout)
        app.router.add_get("/api/status", self._status)
        app.router.add_get("/api/devices", self._devices)
        app.router.add_get("/api/music", self._music_status)
        app.router.add_post("/api/do", self._do)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, host, port).start()
        log.info("panel on http://%s:%d", host if host != "0.0.0.0" else "<this server>", port)
        await asyncio.Event().wait()


    async def _page(self, request):
        return web.FileResponse(STATIC / "index.html")

    async def _static(self, request):
        return web.FileResponse(STATIC / request.path.lstrip("/"))

    def _signed_in(self, request) -> bool:
        return self.sessions.valid(request.cookies.get(SESSION_COOKIE), time.time())

    async def _login(self, request):
        address, now = request.remote or "?", time.time()
        if request.headers.get(CHANGE_HEADER) != "1":
            return web.json_response({"error": "petición no válida"}, status=400)
        if self.sessions.blocked(address, now):
            return web.json_response({"error": "Demasiados intentos. Espera cinco minutos."}, status=429)
        body = await request.json()
        if not self.sessions.check_password(address, str(body.get("password", "")), now):
            log.warning("panel: wrong password from %s", address)
            return web.json_response({"error": "Contraseña incorrecta."}, status=401)
        response = web.json_response({"ok": True})
        response.set_cookie(SESSION_COOKIE, self.sessions.issue(now), max_age=SESSION_DAYS * 86400, httponly=True,
                            samesite="Strict", path="/")
        return response

    async def _logout(self, request):
        response = web.json_response({"ok": True})
        response.del_cookie(SESSION_COOKIE, path="/")
        return response

    # --- reading ---------------------------------------------------------------------------------

    async def _status(self, request):
        if not self._signed_in(request):
            return web.json_response({"signed_in": False}, status=401)
        return web.json_response(self.status())

    def status(self) -> dict:
        bridge, now = self.bridge, time.time()
        settings = bridge.settings
        writer = bridge.writer
        health = bridge.health.status(time.monotonic())
        values, off = conf_file.read(self.conf_path), conf_file.commented(self.conf_path)
        clips = settings.state_dir / "wake-clips"
        return {
            "signed_in": True,
            "version": self.version,
            "name": settings.control_socket.stem if settings.control_socket.name != "control.sock" else "",
            "echo": {"connected": writer is not None and not writer.is_closing(), "host": settings.echo_host,
                     "down_minutes": health["echo_down_minutes"]},
            "muse": {"ok": health["muse"], "failures": health["muse_failures"]},
            "amazon": (settings.alexa_login or settings.state_dir / "alexa-login.json").exists(),
            "ring": bridge.ring.web.approved,
            "busy": self.busy,
            "notices": list(bridge.notices),
            "alarms": [{"id": alarm.id, "kind": alarm.kind, "label": alarm.label, "days": alarm.days,
                        "due": when_text(alarm.due, now),
                        "in_minutes": max(0, int((alarm.due - now) // 60))}
                       for alarm in bridge.announcer.alarms.pending()],
            "wake": {"hey_muse": bridge.hey_muse, "second": settings.second_wake_model.stem if settings.second_wake_model else "",
                     "verifier": bool(settings.wake_verifier),
                     "positive": _count(clips / "positive"), "negative": _count(clips / "negative")},
            "settings": {key: values.get(key, in_use(settings, key)) for key in EDITABLE},
            "switches": {key: {"on": key in values, "available": key in values or key in off} for key in SWITCHES},
            "warnings": list(reversed(self.warnings.records)),
        }

    async def _home(self, request) -> str:
        """A control of a card in Casa: the same path as `altavoz casa`, limited to what the cards offer
        (no unlocking a door from a web page)."""
        if not isinstance(request, dict) or request.get("action") not in CARD_ACTIONS:
            raise ValueError("control no válido")
        return await run_home(self.bridge.home, {key: str(request.get(key, "")) for key in ("action", "name", "value")})

    async def _music(self, action: str, body: dict):
        music = self.music
        if action in ("music_create", "music_sign_in"):
            username, password = str(body.get("username", "")), str(body.get("password", ""))
            if not username.strip() or not password:
                raise ValueError("faltan el usuario o la contraseña")
            base_url = music_base_url(body["panel_host"], music.url)
            if action == "music_sign_in":
                await music.sign_in(username, password, base_url)
            else:
                await music.create_account(username, password, base_url)
            return "music linked"
        if action == "music_start":
            # the address may differ from last time (at home, or over the VPN): the sign-in has to come back here
            await music.point_at(music_base_url(body["panel_host"], music.url))
            return await music.start(str(body.get("domain", "")))
        flow_id = str(body.get("flow_id", ""))
        if not FLOW_ID.fullmatch(flow_id):
            raise ValueError("paso no válido")
        if action == "music_submit":
            values = body.get("values")
            if not isinstance(values, dict) or len(values) > 40:
                raise ValueError("valores no válidos")
            return await music.submit(flow_id, values)
        if action == "music_step":
            return await music.step(flow_id)
        if action == "music_abort":
            await music.abort(flow_id)
            return "aborted"
        raise ValueError(f"no sé hacer {action!r}")

    async def _music_status(self, request):
        if not self._signed_in(request):
            return web.json_response({"error": "inicia sesión"}, status=401)
        try:
            return web.json_response(await self.music.status())
        except MusicError as error:
            return web.json_response({"installed": True, "error": str(error)})

    async def _devices(self, request):
        if not self._signed_in(request):
            return web.json_response({"error": "inicia sesión"}, status=401)
        try:
            return web.json_response({"devices": await self.bridge.home.cards(),
                                      "routines": await self.bridge.home.routine_names()})
        except Exception as error:
            return web.json_response({"error": str(error) or "Alexa no responde"}, status=502)

    # --- changing --------------------------------------------------------------------------------

    async def _do(self, request):
        if not self._signed_in(request):
            return web.json_response({"error": "inicia sesión"}, status=401)
        if request.headers.get(CHANGE_HEADER) != "1":
            return web.json_response({"error": "petición no válida"}, status=400)
        body = await request.json()
        if not isinstance(body, dict):
            return web.json_response({"error": "petición no válida"}, status=400)
        body["panel_host"] = request.host  # where the user reaches us; never taken from the body
        try:
            result = await self.do(str(body.get("action", "")), body)
        except (ValueError, MusicError) as error:
            return web.json_response({"error": str(error)}, status=400)
        except Exception as error:
            log.warning("panel action failed: %s", error)
            return web.json_response({"error": str(error) or type(error).__name__}, status=500)
        return web.json_response({"ok": True, "result": result})

    async def do(self, action: str, body: dict):
        bridge = self.bridge
        if action == "pair":
            return bridge.start_pairing()
        if action == "ring":
            answer = await bridge.ring.web.login()
            bridge.ring.forget()
            bridge._update_ring()
            return answer
        if action == "clear_notices":
            bridge.notices.clear()
            bridge._save_notices()
            bridge._update_ring()
            return "cleared"
        if action == "cancel":
            return bridge.announcer.alarms.cancel(str(body.get("id", "")))
        if action == "settings":
            return self._save_settings(body.get("settings") or {}, body.get("switches") or {})
        if action == "amazon":
            return await self._amazon(body)
        if action == "train":
            return await self._train()
        if action == "home":
            return await self._home(body.get("request"))
        if action.startswith("music_"):
            return await self._music(action, body)
        if action == "restart":
            bridge.restart_when_idle()
            return "restarting"
        raise ValueError(f"no sé hacer {action!r}")

    def _save_settings(self, settings: dict, switches: dict) -> str:
        changes: dict[str, str | None] = {}
        on = conf_file.read(self.conf_path)
        for key, value in settings.items():
            if key not in EDITABLE:
                raise ValueError(f"{key} no se cambia desde aquí")
            try:
                checked = EDITABLE[key](str(value).strip())
            except ValueError as error:
                raise ValueError(f"{key}: {error}") from None
            if checked != on.get(key, in_use(self.bridge.settings, key)):
                changes[key] = checked
        off = conf_file.commented(self.conf_path)
        for key, wanted in switches.items():
            if key not in SWITCHES:
                raise ValueError(f"{key} no se cambia desde aquí")
            if wanted and key not in on:
                if key not in off:
                    raise ValueError(f"{key}: no hay ningún archivo que activar")
                changes[key] = off[key]
            elif not wanted and key in on:
                changes[key] = None
        if not changes:
            return "nothing changed"
        conf_file.update(self.conf_path, changes)
        log.info("panel changed %s", ", ".join(sorted(changes)))
        self.bridge.restart_when_idle()
        return "saved; restarting when idle"

    async def _amazon(self, body: dict) -> str:
        from .alexa_login import login
        email, password, code = (str(body.get(key, "")).strip() for key in ("email", "password", "code"))
        if not (email and password and code):
            raise ValueError("faltan el correo, la contraseña o el código")
        path = self.bridge.settings.alexa_login or self.bridge.settings.state_dir / "alexa-login.json"
        self.busy = "amazon"
        try:
            await login(path, email, password, code)
        except Exception as error:
            log.warning("Amazon login refused: %s", error)
            raise ValueError("Amazon no aceptó el inicio de sesión. Revisa el correo y la contraseña, y escribe un código "
                             "recién salido de tu app de autenticación.") from None
        finally:
            self.busy = ""
        self.bridge.home.alexa.forget()
        return "signed in"

    async def _train(self) -> str:
        settings = self.bridge.settings
        if not settings.second_wake_model:
            raise ValueError("primero activa «oye mius»")
        if self.busy:
            raise ValueError("ya hay algo en marcha")
        self.busy = "training"
        try:
            process = await asyncio.create_subprocess_exec(
                "nice", "-n", "15", sys.executable, "-m", "echo_muse.verifier", cwd=str(ROOT),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await process.communicate()
        finally:
            self.busy = ""
        if process.returncode != 0:
            last = (err.decode(errors="replace").strip().splitlines() or ["sin detalle"])[-1]
            raise ValueError(f"no se pudo entrenar: {last.split(': ', 1)[-1]}")
        result = json.loads(out.decode().strip().splitlines()[-1])
        conf_file.update(self.conf_path, {"WAKE_VERIFIER": result["path"]})
        self.bridge.restart_when_idle()
        return f"trained with {result['positive']} yours and {result['negative']} others; restarting when idle"


def in_use(settings, key: str) -> str:
    """The value the bridge runs with when the file leaves it out: its default, as the file would write it."""
    value = getattr(settings, key.lower(), "")
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, tuple):
        return ",".join(value)
    return str(value)


def _count(directory: Path) -> int:
    try:
        return sum(1 for _ in directory.glob("*.wav"))
    except OSError:
        return 0
