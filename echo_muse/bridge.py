"""Listens to the Echo's microphone stream, wakes on "Hey Muse" and hands the turn to a Muse voice call."""
import asyncio
import logging
import os
import time

from musegadget.voice_call import FRAME_BYTES, ResponseDone, ResponseStarted

from .audio import PlaybackClock, Upsampler16To24, split_frames, MUSE_RATE
from .config import Settings
from .muse import MuseLink
from .wyoming import encode_event, read_event

log = logging.getLogger(__name__)

# Echo playback runs on its own buffer: keep only a little queued there so a barge-in stops quickly.
ECHO_QUEUE_BYTES = 12 * FRAME_BYTES
ECHO_OUTPUT_LATENCY = 0.15
# 10 s of microphone audio at most while Muse admits the call.
MIC_QUEUE_CHUNKS = 400


class EchoOutput:
    """The playback side VoiceCall writes to: Wyoming audio events towards the Echo."""

    queue_bytes = ECHO_QUEUE_BYTES
    output_latency = ECHO_OUTPUT_LATENCY
    input_latency = 0.05

    def __init__(self, writer: asyncio.StreamWriter) -> None:
        self._writer = writer
        self._clock = PlaybackClock()
        self._streaming = False
        self._last_write = 0.0

    @property
    def queued_bytes(self) -> int:
        return self._clock.pending_bytes()

    def write(self, pcm: bytes) -> int:
        if not self._streaming:
            self._send("audio-start", {"rate": MUSE_RATE, "width": 2, "channels": 1})
            self._streaming = True
        self._send("audio-chunk", {"rate": MUSE_RATE, "width": 2, "channels": 1}, pcm)
        self._clock.add(len(pcm))
        self._last_write = time.monotonic()
        return self.queued_bytes

    async def end_when_drained(self, quiet_seconds: float = 0.3) -> None:
        """Close the Echo's playback once VoiceCall has written the whole reply and it has played."""
        while self._streaming:
            if self._clock.pending_bytes() == 0 and time.monotonic() - self._last_write >= quiet_seconds:
                self.end()
                return
            await asyncio.sleep(0.05)

    def flush(self) -> int:
        dropped = self._clock.pending_bytes()
        self.end()
        return dropped

    def end(self) -> None:
        if self._streaming:
            self._send("audio-stop")
            self._streaming = False
        self._clock.reset()

    def _send(self, event_type: str, data: dict | None = None, payload: bytes = b"") -> None:
        self._writer.write(encode_event(event_type, data, payload))


class Bridge:
    def __init__(self, settings: Settings, muse: MuseLink) -> None:
        self.settings = settings
        self.muse = muse
        os.environ.setdefault("MUSE_WAKEWORD_LIBRARY", str(settings.wake_library))
        from musegadget.wakeword import WakeWordDetector
        self.detector = WakeWordDetector(sensitivity=settings.wake_sensitivity)
        self._mic: asyncio.Queue | None = None
        self._call: asyncio.Task | None = None

    @property
    def in_call(self) -> bool:
        return self._call is not None and not self._call.done()

    async def serve_forever(self) -> None:
        while True:
            try:
                await self._serve_echo()
            except (OSError, ConnectionError, asyncio.IncompleteReadError) as error:
                log.warning("Echo link lost (%s); retrying in 3 s", error)
            await asyncio.sleep(3)

    async def _serve_echo(self) -> None:
        reader, writer = await asyncio.open_connection(self.settings.echo_host, self.settings.echo_port)
        log.info("connected to the Echo at %s", self.settings.echo_host)
        writer.write(encode_event("run-satellite"))
        await writer.drain()
        asyncio.create_task(self._prewarm())
        try:
            while True:
                event = await read_event(reader)
                if event.type == "audio-chunk":
                    self._on_microphone(event.payload, writer)
                elif event.type == "ping":
                    writer.write(encode_event("pong"))
                else:
                    log.debug("Echo event %s %s", event.type, event.data)
                await writer.drain()
        finally:
            if self.in_call:
                self._call.cancel()
            writer.close()

    async def _prewarm(self) -> None:
        try:
            await self.muse.ensure()
        except Exception as error:
            log.warning("Muse not ready yet (%s)", type(error).__name__)

    def _on_microphone(self, pcm16k: bytes, writer: asyncio.StreamWriter) -> None:
        if self.in_call:
            self._queue_for_muse(pcm16k)
            return
        if self.detector.feed(pcm16k):
            self.detector.reset()
            log.info("Hey Muse heard")
            writer.write(encode_event("detection", {"name": "hey_muse"}))
            self._mic = asyncio.Queue(maxsize=MIC_QUEUE_CHUNKS)
            self._upsampler = Upsampler16To24()
            self._call = asyncio.create_task(self._run_call(writer))

    def _queue_for_muse(self, pcm16k: bytes) -> None:
        if self._mic.full():
            self._mic.get_nowait()  # keep the newest audio if Muse is slow to admit the call
        self._mic.put_nowait(self._upsampler.feed(pcm16k))

    async def _microphone_frames(self):
        while True:
            for frame in split_frames(await self._mic.get(), FRAME_BYTES):
                yield frame

    async def _run_call(self, writer: asyncio.StreamWriter) -> None:
        output = EchoOutput(writer)

        def on_event(event) -> None:
            if isinstance(event, ResponseStarted):
                writer.write(encode_event("voice-stopped"))  # ring: thinking
            elif isinstance(event, ResponseDone):
                asyncio.get_running_loop().create_task(output.end_when_drained())

        reason = "error"
        try:
            session = await self.muse.ensure()
            call = self.muse.new_call(session, on_event=on_event,
                                      follow_up_seconds=self.settings.follow_up_seconds,
                                      max_call_seconds=self.settings.max_call_seconds)
            reason = await call.run(self._microphone_frames(), output, realtime_input=True)
        except Exception as error:
            log.exception("voice call failed: %s", type(error).__name__)
            await self.muse.close()
        finally:
            output.end()
            if reason in ("no_speech", "error"):
                writer.write(encode_event("error", {"code": "stt-no-text-recognized", "text": reason}))
            log.info("call ended: %s", reason)
