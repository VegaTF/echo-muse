"""The playback side a VoiceCall writes to: Wyoming audio events towards the Echo."""
import asyncio
import time

from musegadget.voice_call import FRAME_BYTES

from .audio import MUSE_RATE, PlaybackClock
from .wyoming import encode_event

# Echo playback runs on its own buffer: keep only a little queued there so a barge-in stops quickly.
ECHO_QUEUE_BYTES = 12 * FRAME_BYTES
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

    @property
    def queued_bytes(self) -> int:
        return self._clock.pending_bytes()

    def write(self, pcm: bytes, rate: int = MUSE_RATE) -> int:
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
            self.write(pcm[start:start + 8192], rate)
        self.end()
        return len(pcm) / 2 / rate

    def flush(self) -> int:
        dropped = self._clock.pending_bytes()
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
