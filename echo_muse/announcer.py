"""What the speaker says on its own: timers and alarms ringing, announcements, and its failure message."""
import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime

from .chime import alarm_tone, attention_chime, closing_chime
from .echo_output import EchoOutput
from .policy import in_quiet_hours, someone_home
from .schedule import Alarm, Alarms
from .tts import PhraseCache

log = logging.getLogger(__name__)

RING_SECONDS = 60       # a timer nobody stops goes quiet after this
SNOOZE_WINDOW_SECONDS = 600  # how long after it rang an alarm can still be snoozed
RAMP_SECONDS = 30
BEEPS_PER_STREAM = 5    # seconds of alarm per playback: one stream, no gaps or light flicker between beeps
PLAYBACK_MARGIN = 0.4   # the Echo's own buffering
PACE_SECONDS = 0.1
PACE_LEAD_SECONDS = 0.3  # how far ahead of the speaker the audio is sent
# Past this, ringing would only confuse: the speaker says which one it missed instead.
LATE_ALARM_SECONDS = 600
ALARM_VOICE_WAIT_SECONDS = 2.0  # what a due alarm or reminder waits for Muse's voice before the local one


def missed_alarm_text(alarm: Alarm) -> str:
    clock = datetime.fromtimestamp(alarm.due).strftime("%H:%M")
    if alarm.kind == "reminder":
        return f"Recordatorio de las {clock}: {alarm.label}"
    if alarm.kind == "action":
        return f"No pude {alarm.label} a las {clock}: el sistema no estaba funcionando."
    what = "la alarma" if alarm.kind == "alarm" else "el temporizador"
    label = f" {alarm.label}" if alarm.label else ""
    return f"No pude sonar {what}{label} de las {clock}: el altavoz no estaba funcionando."


def failed_action_text(alarm: Alarm, error: Exception) -> str:
    clock = datetime.fromtimestamp(alarm.due).strftime("%H:%M")
    return f"No pude {alarm.label} a las {clock}: {str(error).rstrip('.')}."


def reminder_text(alarm: Alarm) -> str:
    return f"Recordatorio: {alarm.label.rstrip('.')}."


def spoken_text(alarm: Alarm) -> str:
    """What the speaker says when it is due ("" for none: an unnamed timer only rings)."""
    if alarm.kind == "reminder":
        return reminder_text(alarm)
    return alarm.label.capitalize() + "." if alarm.label and alarm.kind != "action" else ""


@dataclass
class Announcement:
    text: str
    alarm: Alarm | None = None
    chime: bool = False  # only the short confirmation sound


class Announcer:
    def __init__(self, bridge, alarms: Alarms, phrases: PhraseCache, quiet_hours, presence_hosts: list[str]) -> None:
        self.bridge = bridge
        self.alarms = alarms
        self.phrases = phrases
        self.quiet_hours = quiet_hours
        self.presence_hosts = presence_hosts
        self.queue: asyncio.Queue[Announcement] = asyncio.Queue()
        self.ringing = False
        self._stop_ring = asyncio.Event()
        self.last_rung: Alarm | None = None
        self._last_rung_at = float("-inf")
        self._acting: set[asyncio.Task] = set()

    # --- requests --------------------------------------------------------------------------------

    async def say(self, text: str, urgent: bool = False) -> str:
        if not urgent and in_quiet_hours(self.quiet_hours, datetime.now().time()):
            return "not said: quiet hours (urgent overrides)"
        if not urgent and not await someone_home(self.presence_hosts):
            return "not said: nobody is home"
        self.prepare_text(text)
        await self.queue.put(Announcement(text))
        return "queued"

    def stop_ringing(self) -> bool:
        if self.ringing:
            self._stop_ring.set()
            log.info("ringing stopped")
            return True
        return False

    def snooze(self, minutes: int) -> Alarm | None:
        """Rings the alarm that rang last again in exactly `minutes`, with a short sound as the only answer."""
        if self.last_rung is None or time.monotonic() - self._last_rung_at > SNOOZE_WINDOW_SECONDS + RING_SECONDS:
            return None
        self.stop_ringing()
        rung = self.last_rung
        again = self.alarms.add(time.time() + minutes * 60, rung.label, rung.kind)
        self.last_rung = None
        log.info("%s %s snoozed %d min as %s", rung.kind, rung.id, minutes, again.id)
        self.queue.put_nowait(Announcement("", chime=True))
        return again

    def prepare(self, alarm: Alarm) -> None:
        """Fetches what it will say now, in Muse's voice, so it plays on time even if Muse is slow or away then."""
        self.prepare_text(spoken_text(alarm))

    def prepare_text(self, text: str) -> None:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return  # at start-up: fetched when it is due
        if text and self.phrases is not None:
            task = asyncio.create_task(self.phrases.get(text))
            self._acting.add(task)
            task.add_done_callback(self._acting.discard)

    # --- background ------------------------------------------------------------------------------

    async def watch_alarms(self) -> None:
        while True:
            for alarm in self.alarms.due(time.time()):
                log.info("%s %s due", alarm.kind, alarm.id)
                if alarm.kind == "action":  # through Alexa's cloud: it needs no speaker, so it never waits for one
                    task = asyncio.create_task(self._act(alarm))
                    self._acting.add(task)  # held, or the loop may drop it half done
                    task.add_done_callback(self._acting.discard)
                    continue
                await self.queue.put(Announcement(spoken_text(alarm), alarm))
            await asyncio.sleep(1)

    async def _act(self, alarm: Alarm) -> None:
        if time.time() - alarm.due > LATE_ALARM_SECONDS:  # done hours late it could do harm: say it was not done
            self.bridge.add_notice(missed_alarm_text(alarm))
            return
        from .control import run_home
        try:
            result = await run_home(self.bridge.home, alarm.action or {})
            log.info("scheduled %s done: %s", alarm.label, result)
        except Exception as error:
            log.warning("scheduled %s failed: %s", alarm.label, error)
            self.bridge.add_notice(failed_action_text(alarm, error))

    async def run(self) -> None:
        while True:
            item = await self.queue.get()
            # Its voice first, then the wait: fetched once the speaker is free, a call could start meanwhile.
            text = "" if item.chime or self._missed(item) else (
                spoken_text(item.alarm) if item.alarm is not None else item.text)
            spoken = await self._voice(text, on_time=item.alarm is not None) if text else None
            writer = await self._wait_until_free()
            try:
                if item.chime:
                    await self._play(writer, closing_chime(), 24000)
                elif self._missed(item):
                    log.info("%s %s missed", item.alarm.kind, item.alarm.id)
                    self.bridge.add_notice(missed_alarm_text(item.alarm))  # told on the next call, not out of the blue
                elif item.alarm is not None and item.alarm.kind == "reminder":
                    await self._remind(writer, item.alarm, spoken)
                elif item.alarm is not None:
                    await self._ring(writer, item, spoken)
                else:
                    await self._announce(writer, item.text, spoken)
            except Exception as error:  # one bad announcement must not stop the rest
                log.warning("announcement failed: %s", error)

    async def _voice(self, text: str, on_time: bool) -> tuple[bytes, int] | None:
        # Due now: Muse's voice if ready (prepared when it was set), else the local one, never late.
        return await self.phrases.get(text, ALARM_VOICE_WAIT_SECONDS) if on_time else await self.phrases.get(text)

    @staticmethod
    def _missed(item: Announcement) -> bool:
        return item.alarm is not None and time.time() - item.alarm.due > LATE_ALARM_SECONDS

    async def _wait_until_free(self):
        while True:
            writer = self.bridge.writer
            if writer is not None and not writer.is_closing() and not self.bridge.turn_active():
                return writer
            await asyncio.sleep(0.3)

    async def _play(self, writer, pcm: bytes, rate: int, stop: asyncio.Event | None = None) -> None:
        """Paced in real time so a stop cuts it within a fraction of a second."""
        output = EchoOutput(writer)
        step = int(rate * PACE_SECONDS) * 2
        started = time.monotonic()
        for index, start in enumerate(range(0, len(pcm), step)):
            if stop is not None and stop.is_set():
                break
            output.write(pcm[start:start + step], rate)
            ahead = started + index * PACE_SECONDS - PACE_LEAD_SECONDS - time.monotonic()
            if ahead > 0:
                await asyncio.sleep(ahead)
        output.end()
        if stop is None or not stop.is_set():
            await asyncio.sleep(PACE_LEAD_SECONDS + PLAYBACK_MARGIN)

    async def _announce(self, writer, text: str, spoken: tuple[bytes, int] | None) -> None:
        if spoken is None:
            raise ConnectionError("no voice to say it with")
        log.info("announcing %d characters", len(text))
        await self._play(writer, attention_chime(), 24000)
        await self._play(writer, *spoken)

    async def _remind(self, writer, alarm: Alarm, spoken: tuple[bytes, int] | None) -> None:
        """A chime and the reminder said once: nothing to stop, nothing ringing."""
        if spoken is None:
            self.bridge.add_notice(missed_alarm_text(alarm))  # no voice right now: at the next call, not lost
            return
        log.info("reminder %s said", alarm.id)
        await self._play(writer, attention_chime(), 24000)
        await self._play(writer, *spoken)

    async def _ring(self, writer, item: Announcement, spoken: tuple[bytes, int] | None) -> None:
        self.ringing = True
        self._stop_ring.clear()
        self.last_rung, self._last_rung_at = item.alarm, time.monotonic()
        started = time.monotonic()
        give_up = asyncio.get_running_loop().call_later(RING_SECONDS, self._stop_ring.set)
        try:
            if spoken is not None:  # its name once, then only the alarm sound
                await self._play(writer, *spoken, self._stop_ring)
            while not self._stop_ring.is_set():
                # Starts soft and grows over the first half minute, as a bedside clock does.
                loudness = 0.35 + 0.65 * min(1.0, (time.monotonic() - started) / RAMP_SECONDS)
                await self._play(writer, alarm_tone(24000, loudness) * BEEPS_PER_STREAM, 24000, self._stop_ring)
        finally:
            give_up.cancel()
            self.ringing = False
