"""What the speaker says on its own: timers and alarms ringing, announcements, and its failure message."""
import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime

from .chime import alarm_tone, attention_chime
from .echo_output import EchoOutput
from .policy import in_quiet_hours, someone_home
from .schedule import Alarm, Alarms
from .tts import PhraseCache, synthesize

log = logging.getLogger(__name__)

RING_SECONDS = 60       # a timer nobody stops goes quiet after this
RAMP_SECONDS = 30
BEEPS_PER_STREAM = 5    # seconds of alarm per playback: one stream, no gaps or light flicker between beeps
PLAYBACK_MARGIN = 0.4   # the Echo's own buffering
PACE_SECONDS = 0.1
PACE_LEAD_SECONDS = 0.3  # how far ahead of the speaker the audio is sent


@dataclass
class Announcement:
    text: str
    alarm: Alarm | None = None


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

    # --- requests --------------------------------------------------------------------------------

    async def say(self, text: str, urgent: bool = False) -> str:
        if not urgent and in_quiet_hours(self.quiet_hours, datetime.now().time()):
            return "not said: quiet hours (urgent overrides)"
        if not urgent and not await someone_home(self.presence_hosts):
            return "not said: nobody is home"
        await self.queue.put(Announcement(text))
        return "queued"

    def stop_ringing(self) -> bool:
        if self.ringing:
            self._stop_ring.set()
            log.info("ringing stopped")
            return True
        return False

    # --- background ------------------------------------------------------------------------------

    async def watch_alarms(self) -> None:
        while True:
            for alarm in self.alarms.due(time.time()):
                text = alarm.label.capitalize() + "." if alarm.label else ""
                log.info("%s %s due", alarm.kind, alarm.id)
                await self.queue.put(Announcement(text, alarm))
            await asyncio.sleep(1)

    async def run(self) -> None:
        while True:
            item = await self.queue.get()
            writer = await self._wait_until_free()
            try:
                if item.alarm is not None:
                    await self._ring(writer, item)
                else:
                    await self._announce(writer, item.text)
            except Exception as error:  # one bad announcement must not stop the rest
                log.warning("announcement failed: %s", error)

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

    async def _announce(self, writer, text: str) -> None:
        pcm, rate = await synthesize(text)
        log.info("announcing %d characters", len(text))
        await self._play(writer, attention_chime(), 24000)
        await self._play(writer, pcm, rate)

    async def _ring(self, writer, item: Announcement) -> None:
        spoken = await self.phrases.get(item.text) if item.text else None
        self.ringing = True
        self._stop_ring.clear()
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
