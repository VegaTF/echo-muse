"""A local socket for the `altavoz` command: Muse (running commands on this host) or the user asks the speaker
to say something, set timers and alarms, or change its volume."""
import asyncio
import json
import logging
import os
import time
from datetime import datetime

from .schedule import parse_clock, parse_duration

log = logging.getLogger(__name__)

MAX_TEXT = 600


def describe(seconds: float) -> str:
    seconds = int(round(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    parts = [f"{hours} h"] * bool(hours) + [f"{minutes} min"] * bool(minutes) + [f"{secs} s"] * bool(secs)
    return " ".join(parts) or "0 s"


class Control:
    def __init__(self, bridge) -> None:
        self.bridge = bridge

    async def handle(self, request: dict) -> dict:
        command = request.get("command")
        announcer = self.bridge.announcer
        if command == "say":
            text = str(request.get("text", "")).strip()[:MAX_TEXT]
            if not text:
                raise ValueError("nothing to say")
            return {"result": await announcer.say(text, bool(request.get("urgent")))}
        if command == "timer":
            seconds = parse_duration(str(request.get("duration", "")))
            alarm = announcer.alarms.add(time.time() + seconds, str(request.get("label", "")), "timer")
            return {"result": f"timer {alarm.id} in {describe(seconds)}"}
        if command == "alarm":
            when = parse_clock(str(request.get("time", "")), datetime.now())
            alarm = announcer.alarms.add(when.timestamp(), str(request.get("label", "")), "alarm")
            return {"result": f"alarm {alarm.id} at {when:%H:%M} on {when:%d/%m}"}
        if command == "cancel":
            removed = announcer.alarms.cancel(str(request.get("which", "")))
            stopped = announcer.stop_ringing() if request.get("which") == "all" else False
            return {"result": f"{removed} cancelled" + (", ringing stopped" if stopped else "")}
        if command == "list":
            now = time.time()
            return {"result": [f"{a.kind} {a.id} '{a.label}' in {describe(a.due - now)}"
                               f" ({datetime.fromtimestamp(a.due):%H:%M})" for a in announcer.alarms.pending()]}
        if command == "volume":
            steps = int(request.get("steps", 0))
            await self.bridge.change_volume(steps)
            return {"result": f"volume {steps:+d} steps"}
        if command == "status":
            busy = self.bridge.turn_active() or announcer.ringing or not announcer.queue.empty()
            return {"result": "busy" if busy else "idle"}
        raise ValueError(f"unknown command {command!r}")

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
