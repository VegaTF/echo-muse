"""Tells the owner, by a command of their choice, when the speaker stops working: they would otherwise only find
out by talking to it and getting no answer."""
import asyncio
import logging
from collections.abc import Awaitable, Callable

log = logging.getLogger(__name__)

ECHO_GRACE_SECONDS = 300  # an Echo restarting or a Wi-Fi blip is not worth a message
MUSE_FAILURES = 3         # calls in a row that could not reach Muse
NOTIFY_TIMEOUT_SECONDS = 30

ECHO_DOWN = "El Echo lleva {minutes} min sin conectar con el puente de Muse."
ECHO_BACK = "El Echo vuelve a estar conectado."
# Said by the speaker itself once it works again: with no NOTIFY_COMMAND, the only way the owner learns of it.
SPOKEN_BACK = "Aviso: el altavoz ha estado {minutes} minutos sin funcionar."
MUSE_DOWN = "El altavoz no consigue conectar con Muse ({failures} intentos seguidos)."
MUSE_BACK = "El altavoz vuelve a conectar con Muse."


class Health:
    def __init__(self, notify: Callable[[str], Awaitable[None]], echo_grace_seconds: float = ECHO_GRACE_SECONDS,
                 muse_failures: int = MUSE_FAILURES, speak: Callable[[str], Awaitable[bool]] | None = None) -> None:
        self._notify = notify
        self._speak = speak  # True once said; False keeps it for the next check (quiet hours)
        self._to_say: list[str] = []
        self._echo_grace = echo_grace_seconds
        self._muse_limit = muse_failures
        self._echo_down_since: float | None = None
        self._echo_reported = False
        self._muse_failures = 0
        self._muse_reported = False
        self._pending: list[str] = []

    def echo_up(self, now: float) -> None:
        down, self._echo_down_since = self._echo_down_since, None
        if self._echo_reported:
            self._echo_reported = False
            self._pending.append(ECHO_BACK)
            if down is not None:
                self._to_say.append(SPOKEN_BACK.format(minutes=max(1, round((now - down) / 60))))

    def was_off(self, seconds: float, now: float) -> None:
        """The bridge itself did not run (server off, restarted after a crash): counts as the Echo being down."""
        if seconds >= self._echo_grace:
            self._echo_down_since = now - seconds
            self._echo_reported = True

    def echo_down(self, now: float) -> None:
        if self._echo_down_since is None:
            self._echo_down_since = now

    def muse_ok(self) -> None:
        self._muse_failures = 0
        if self._muse_reported:
            self._muse_reported = False
            self._pending.append(MUSE_BACK)

    def muse_failed(self) -> None:
        self._muse_failures += 1

    def status(self, now: float) -> dict:
        """For the panel: whether the Echo and Muse answer now, and for how long the Echo has not."""
        down = self._echo_down_since
        return {"echo": down is None, "echo_down_minutes": 0 if down is None else int((now - down) // 60),
                "muse": self._muse_failures == 0, "muse_failures": self._muse_failures}

    async def check(self, now: float) -> None:
        down = self._echo_down_since
        if down is not None and not self._echo_reported and now - down >= self._echo_grace:
            self._echo_reported = True
            self._pending.append(ECHO_DOWN.format(minutes=round((now - down) / 60)))
        if self._muse_failures >= self._muse_limit and not self._muse_reported:
            self._muse_reported = True
            self._pending.append(MUSE_DOWN.format(failures=self._muse_failures))
        messages, self._pending = self._pending, []
        for message in messages:
            log.warning("health: %s", message)
            try:
                await self._notify(message)
            except Exception as error:  # the alert path must never take the bridge down
                log.warning("could not send the alert: %s", error)
        if self._speak is not None:
            waiting, self._to_say = self._to_say, []
            for message in waiting:
                try:
                    said = await self._speak(message)
                except Exception as error:
                    log.warning("could not say the alert: %s", error)
                    said = False
                if not said:
                    self._to_say.append(message)


def command_notifier(command: str) -> Callable[[str], Awaitable[None]]:
    """NOTIFY_COMMAND gets the message on stdin: `curl -d @- ntfy.sh/topic`, a Telegram script, mail..."""
    async def notify(text: str) -> None:
        if not command:
            return
        process = await asyncio.create_subprocess_shell(
            command, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        try:
            await asyncio.wait_for(process.communicate(text.encode()), NOTIFY_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            process.kill()
            raise
    return notify
