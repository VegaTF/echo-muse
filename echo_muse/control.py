"""A local socket for the `altavoz` command: Muse (running commands on this host) or the user asks the speaker
to say something, set timers and alarms, or change its volume."""
import asyncio
import json
import logging
import os
import time
from datetime import datetime

from .home import HomeError
from .music import MusicError
from .schedule import next_on_days, parse_clock, parse_days, parse_duration

DAY_LETTERS = "LMXJVSD"

log = logging.getLogger(__name__)

MAX_TEXT = 600


def describe(seconds: float) -> str:
    seconds = int(round(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    parts = [f"{hours} h"] * bool(hours) + [f"{minutes} min"] * bool(minutes) + [f"{secs} s"] * bool(secs)
    return " ".join(parts) or "0 s"


def repeats(days: str) -> str:
    return f", repeats {''.join(DAY_LETTERS[int(day)] for day in days)}" if days else ""


async def run_home(home, request: dict):
    """One smart home request; also what a scheduled action runs when its time comes."""
    action, name = str(request.get("action", "")), str(request.get("name", "")).strip()
    try:
        if action == "list":
            return await home.names()
        if action == "operate" and name:
            return await home.operate(name, str(request.get("value", "")))
        if action == "routines":
            return await home.routine_names()
        if action == "routine" and name:
            return await home.routine(name)
        if action in ("on", "off") and name:
            return await home.power(name, action == "on")
        if action == "brightness" and name:
            return await home.brightness(name, int(request.get("value", -1)))
        if action == "temperature" and name:
            return await home.temperature(name, int(request.get("value", -1)))
        if action == "mode" and name:
            return await home.mode(name, str(request.get("value", "")))
        if action == "color" and name:
            return await home.color(name, str(request.get("value", "")))
    except HomeError as error:
        raise ValueError(str(error)) from None
    raise ValueError("casa: lista | enciende|apaga <nombre> | brillo <nombre> <0-100> | "
                     "temperatura <nombre> <grados> | modo <nombre> <modo> | color <nombre> <color> | "
                     "rutinas | rutina <nombre> | hacer <nombre> <operación>")


SCHEDULABLE = {"on", "off", "brightness", "temperature", "mode", "color", "routine", "operate"}
ACTION_WORDS = {"on": "encender", "off": "apagar", "brightness": "poner el brillo de", "temperature":
                "poner la temperatura de", "mode": "poner el modo de", "color": "poner el color de",
                "routine": "lanzar la rutina", "operate": "hacer"}


def describe_action(action: dict) -> str:
    """How a scheduled action is named in a list and in a spoken notice: "apagar aire", "poner el brillo de luz a 30"."""
    words = f"{ACTION_WORDS.get(action.get('action'), action.get('action'))} {action.get('name', '')}".strip()
    value = action.get("value")
    if value in (None, ""):
        return words
    return f"{words} {value}" if action.get("action") == "operate" else f"{words} a {value}"


def when(text: str, repeat: str = "") -> tuple[float, str, str]:
    """A clock time (07:30, with an optional repetition) or a delay (10m, 1h30m): (due epoch, clock, days)."""
    text, repeat = text.strip(), repeat.strip()
    if ":" not in text:
        if repeat:
            raise ValueError("solo se repite a una hora fija (--a 07:30 --repetir laborables)")
        return time.time() + parse_duration(text), "", ""
    days = parse_days(repeat) if repeat else ""
    moment = next_on_days(text, days, datetime.now()) if days else parse_clock(text, datetime.now())
    return moment.timestamp(), (f"{moment:%H:%M}" if days else ""), days


# Done at once and plain to see (or hear): like Alexa, the speaker answers them with its closing sound, not words
SILENT_COMMANDS = {"volume", "cancel", "skip", "music"}
MUSIC_BUTTONS = {"pause", "resume", "next", "previous", "stop"}


def same_action(request: dict) -> tuple | None:
    """What a request does, to tell it from the speaker's own command: the volume's direction, the music's button."""
    command = request.get("command")
    if command == "volume":
        steps = int(request.get("steps", 0))
        return ("volume", 1 if steps > 0 else -1) if steps else None
    if command == "home" and request.get("action") in ("on", "off") and not request.get("when"):
        return ("home",)  # by any name: Muse may have misheard it («villano»), and one switch was asked for
    if command == "music" and request.get("action") in MUSIC_BUTTONS:
        action = request["action"]
        return ("music", "pause" if action == "stop" else action)
    return None


def has_an_answer(request: dict) -> bool:
    """Done, and Muse says how in a few words: "Diez minutos.", "A las siete."."""
    command = request.get("command")
    return command in ("timer", "alarm", "reminder", "snooze") or (command == "home" and bool(request.get("when")))


def needs_no_answer(request: dict) -> bool:
    command = request.get("command")
    if command == "home":
        return request.get("action") in SCHEDULABLE and not request.get("when")
    return command in SILENT_COMMANDS


class Control:
    def __init__(self, bridge) -> None:
        self.bridge = bridge

    async def handle(self, request: dict) -> dict:
        # Either way what Muse said before acting ("voy a intentar...") is over: the speaker's "Vale" replaces its
        # answer, or Muse's next words (the timer's length, what went wrong) are the answer.
        try:
            action = same_action(request)
            if action is not None and self.bridge.done_by_speaker(action):
                return {"result": "already done: the speaker carried it out itself"}
            response = await self._handle(request)
        except Exception as error:
            self.bridge.action_failed(error)
            raise
        if action is not None:
            self.bridge.muse_did(action)
        if needs_no_answer(request):
            self.bridge.acted_silently()
        elif has_an_answer(request):
            self.bridge.let_muse_answer()
        return response  # a lookup ("lista") is not the answer yet: what Muse says next may still only announce

    async def _handle(self, request: dict) -> dict:
        command = request.get("command")
        announcer = self.bridge.announcer
        if command == "say":
            text = str(request.get("text", "")).strip()[:MAX_TEXT]
            if not text:
                raise ValueError("no hay nada que decir")
            return {"result": await announcer.say(text, bool(request.get("urgent")))}
        if command == "notice":
            text = str(request.get("text", "")).strip()[:MAX_TEXT]
            if not text:
                raise ValueError("no hay nada que guardar")
            self.bridge.add_notice(text)
            return {"result": "kept: the ring shows it and it is said at the next call"}
        if command == "ring":
            answer = await self.bridge.ring.web.login()
            self.bridge.ring.forget()
            self.bridge._update_ring()
            return {"result": {"approved": "the ring is ready",
                               "waiting": "press the Echo's action button (the dot) now, then run this again"}
                    .get(answer, f"the Echo said {answer}")}
        if command == "timer":
            seconds = parse_duration(str(request.get("duration", "")))
            alarm = announcer.alarms.add(time.time() + seconds, str(request.get("label", "")), "timer")
            announcer.prepare(alarm)
            return {"result": f"timer {alarm.id} in {describe(seconds)}"}
        if command == "alarm":
            clock = str(request.get("time", "")).strip()
            clock = f"{clock}:00" if clock.isdigit() else clock  # "alarma 7" is seven o'clock
            due, every, days = when(clock, str(request.get("repeat", "")))
            alarm = announcer.alarms.add(due, str(request.get("label", "")), "alarm", every, days)
            announcer.prepare(alarm)
            return {"result": f"alarm {alarm.id} at {datetime.fromtimestamp(due):%H:%M on %d/%m}" + repeats(days)}
        if command == "reminder":
            text = str(request.get("text", "")).strip()[:MAX_TEXT]
            if not text:
                raise ValueError("el recordatorio necesita su texto")
            due, clock, days = when(str(request.get("when", "")), str(request.get("repeat", "")))
            alarm = announcer.alarms.add(due, text, "reminder", clock, days)
            announcer.prepare(alarm)
            return {"result": f"reminder {alarm.id} at {datetime.fromtimestamp(due):%H:%M on %d/%m}" + repeats(days)}
        if command == "skip":
            skipped = announcer.alarms.skip(str(request.get("which", "")))
            if not skipped:  # nothing done: Muse says so, rather than the speaker's "Vale"
                raise ValueError("no hay nada con ese nombre que saltar")
            return {"result": f"{skipped} skipped once"}
        if command == "snooze":
            minutes = int(request.get("minutes", 9))
            if not 1 <= minutes <= 120:
                raise ValueError("se pospone entre 1 y 120 minutos")
            again = announcer.snooze(minutes)
            return {"result": f"snoozed {minutes} min as {again.id}" if again else "nothing rang lately"}
        if command == "cancel":
            removed = announcer.alarms.cancel(str(request.get("which", "")))
            stopped = announcer.stop_ringing() if request.get("which") == "all" else False
            if not removed and not stopped:
                raise ValueError("no hay nada con ese nombre que cancelar")
            return {"result": f"{removed} cancelled" + (", ringing stopped" if stopped else "")}
        if command == "list":
            now = time.time()
            return {"result": [f"{a.kind} {a.id} '{a.label}' in {describe(a.due - now)}"
                               f" ({datetime.fromtimestamp(a.due):%a %d/%m %H:%M}){repeats(a.days)}"
                               for a in announcer.alarms.pending()]}
        if command == "volume":
            steps = int(request.get("steps", 0))
            await self.bridge.change_volume(steps)
            return {"result": f"volume {steps:+d} steps"}
        if command == "home" and request.get("when"):
            action = {key: request[key] for key in ("action", "name", "value") if key in request}
            if action.get("action") not in SCHEDULABLE or not action.get("name"):
                raise ValueError("se programan: enciende, apaga, brillo, temperatura, modo, color, rutina o hacer")
            due, clock, days = when(str(request["when"]), str(request.get("repeat", "")))
            try:
                await self.bridge.home.check(action["name"], routine=action["action"] == "routine")
            except HomeError as error:
                raise ValueError(str(error)) from None
            alarm = announcer.alarms.add(due, describe_action(action), "action", clock, days, action)
            return {"result": f"{alarm.label}: {alarm.id} at {datetime.fromtimestamp(due):%H:%M on %d/%m}"
                              + repeats(days)}
        if command == "home":
            return {"result": await run_home(self.bridge.home, request)}
        if command == "music":
            return {"result": await self._music(request)}
        if command == "pair":
            return {"result": self.bridge.start_pairing()}
        if command == "status":
            return {"result": "busy" if self.bridge.busy() else "idle"}
        raise ValueError(f"unknown command {command!r}")


    async def _music(self, request: dict) -> str:
        """Music from Music Assistant (Spotify, Apple Music...) on this Echo: what to play, or one of its buttons."""
        player = self.bridge.echo_player
        try:
            action = str(request.get("action", ""))
            if action in MUSIC_BUTTONS:
                await getattr(player, action)()
                return action
            query = str(request.get("query", "")).strip()[:MAX_TEXT]
            if not query:
                raise ValueError("música: qué poner, o pause | resume | next | previous | stop")
            return f"playing {await player.play(query, str(request.get('kind', '')))}"
        except MusicError as error:
            raise ValueError(str(error)) from None

    async def serve(self) -> None:
        socket_path = self.bridge.settings.control_socket
        socket_path.parent.mkdir(parents=True, exist_ok=True)
        socket_path.unlink(missing_ok=True)
        server = await asyncio.start_unix_server(self._client, path=str(socket_path))
        group = os.environ.get("CONTROL_GROUP", "muse")
        try:
            import grp
            os.chown(socket_path, -1, grp.getgrnam(group).gr_gid)
        except (KeyError, PermissionError):
            log.warning("control socket left to its owner: group %s unavailable", group)
        os.chmod(socket_path, 0o660)
        async with server:
            await server.serve_forever()

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request = json.loads(await asyncio.wait_for(reader.readline(), 5))
            response = await self.handle(request)
        except (ValueError, TypeError, OSError, asyncio.TimeoutError) as error:
            response = {"error": str(error) or type(error).__name__}
        writer.write((json.dumps(response, ensure_ascii=False) + "\n").encode())
        await writer.drain()
        writer.close()
