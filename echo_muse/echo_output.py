"""The playback side a VoiceCall writes to: Wyoming audio events towards the Echo."""
import asyncio
import logging
import time

from .audio import MUSE_RATE, PlaybackClock
from .wyoming import encode_event

# Echo playback runs on its own buffer: keep only a little queued there so a barge-in stops quickly.
log = logging.getLogger(__name__)

# What the Echo still plays, and its microphone still hears, after the bytes are counted as played.
RELEASED_TAIL_SECONDS = 0.6
ECHO_QUEUE_BYTES = int(MUSE_RATE * 2 * 0.48)  # 480 ms of 16-bit mono
ECHO_OUTPUT_LATENCY = 0.15


class EchoOutput:
    """The playback side VoiceCall writes to: Wyoming audio events towards the Echo."""

    queue_bytes = ECHO_QUEUE_BYTES
    output_latency = ECHO_OUTPUT_LATENCY
    input_latency = 0.05

    def __init__(self, writer: asyncio.StreamWriter, on_start=None, on_stop=None) -> None:
        self._writer = writer
        self._on_start = on_start  # the Echo's light follows its playback: the caller tracks it
        self._on_stop = on_stop
        self._clock = PlaybackClock()
        self._streaming = False
        self._rate = MUSE_RATE
        self._last_write = 0.0
        self.muted = False  # Muse's voice is dropped (after a silent action); the speaker's own sounds still play
        self._held: list[tuple[bytes, int]] | None = None  # Muse's voice kept back while it works
        self._held_seconds = 0.0
        self._released_until = 0.0
        self.voiced = False  # some of Muse's voice has gone out to the Echo

    @property
    def queued_bytes(self) -> int:
        return self._clock.pending_bytes()

    def write(self, pcm: bytes, rate: int = MUSE_RATE) -> int:
        if self.muted:
            return self.queued_bytes
        if self._held is not None:
            self._held.append((pcm, rate))
            self._held_seconds += len(pcm) / (2 * rate)
            return self.queued_bytes
        self.voiced = True
        return self._write(pcm, rate)

    @property
    def holding(self) -> bool:
        return self._held is not None

    @property
    def held_seconds(self) -> float:
        return self._held_seconds if self._held else 0.0

    @property
    def playing_released(self) -> bool:
        """Voice let go after it was held still plays: the SDK, which sent it long before, thinks it over."""
        return time.monotonic() < self._released_until

    def hold(self) -> None:
        if self._held is None:
            self._held, self._held_seconds = [], 0.0

    def release(self) -> bool:
        """Plays what was held back, if anything; Muse's voice goes straight out again from now on."""
        held, self._held = self._held or [], None
        for pcm, rate in held:
            self._write(pcm, rate)
        self.voiced = self.voiced or bool(held)
        if held:  # all it now has to play, not only what was held: a reply may have been queued before it
            self._released_until = (time.monotonic() + self._clock.pending_bytes() / (2 * self._rate)
                                    + RELEASED_TAIL_SECONDS)
        return bool(held)

    def forget_held(self) -> None:
        """Forgets what was held back and keeps holding: the rest of a reply already left out stays unheard."""
        if self._held is not None:
            self._held, self._held_seconds = [], 0.0

    def drop_held(self) -> None:
        """Forgets what was held back ("Intento encender..."); what Muse says next plays as it comes."""
        self._held = None

    def _write(self, pcm: bytes, rate: int) -> int:
        if not self._streaming:
            self._rate = rate
            self._send("audio-start", {"rate": rate, "width": 2, "channels": 1})
            self._streaming = True
            if self._on_start is not None:
                self._on_start()
        self._send("audio-chunk", {"rate": self._rate, "width": 2, "channels": 1}, pcm)
        self._clock.add(len(pcm))
        self._last_write = time.monotonic()
        return self.queued_bytes

    async def end_when_drained(self, on_drained=None, quiet_seconds: float = 0.3) -> None:
        """Close the Echo's playback once VoiceCall has written the whole reply and it has played."""
        while self._streaming and (self._clock.pending_bytes() > 0
                                   or time.monotonic() - self._last_write < quiet_seconds):
            await asyncio.sleep(0.05)
        if on_drained is not None:
            on_drained()  # before the audio-stop, so the Echo can be moved to its next light without a wake sound
        self.end()

    def play(self, pcm: bytes, rate: int = MUSE_RATE) -> float:
        """A whole sound of our own, outside any reply; returns how long it plays."""
        self.end()
        for start in range(0, len(pcm), 8192):
            self._write(pcm[start:start + 8192], rate)
        self.end()
        return len(pcm) / 2 / rate

    def flush(self) -> int:
        """Drops what waits to play, held back or queued; Muse's voice is still held back after it if it was."""
        held = sum(len(pcm) for pcm, _ in self._held or [])
        if self._held is not None:
            self._held, self._held_seconds = [], 0.0
        dropped = self._clock.pending_bytes() + held
        self._released_until = 0.0  # cut off: what the user says next is for Muse at once
        log.debug("playback flushed: %d bytes, %d of them held back", dropped, held)
        self.end()
        return dropped

    def end(self) -> None:
        if self._streaming:
            self._send("audio-stop")
            self._streaming = False
            if self._on_stop is not None:
                self._on_stop()
        self._clock.reset()

    def _send(self, event_type: str, data: dict | None = None, payload: bytes = b"") -> None:
        if not self._writer.is_closing():  # the Echo link can go mid-reply
            self._writer.write(encode_event(event_type, data, payload))
