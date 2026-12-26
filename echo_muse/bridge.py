"""Listens to the Echo's microphone stream, wakes on the wake word and hands each turn to a Muse voice call."""
import asyncio
import logging
import os
import time
import wave
from pathlib import Path

from musegadget.voice_call import FRAME_BYTES, ResponseDone, ResponseStarted, TranscriptDone, Working

from .audio import Upsampler16To24, VoiceActivity, split_frames
from .chime import closing_chime
from .config import Settings
from .echo_output import EchoOutput
from .intents import Intent, classify
from .muse import MuseLink
from .commands import CommandRecognizer
from .stt import UtteranceSegmenter
from .turn import Next, TurnState
from .wyoming import encode_event, read_event

log = logging.getLogger(__name__)

# The Echo streams all the time while unmuted; quiet longer than this means a dead link (or the mute).
LINK_QUIET_SECONDS = 8
PING_TIMEOUT_SECONDS = 5
# Muse's own inactivity limit only as a backstop: the follow-up window ends calls sooner.
CALL_IDLE_BACKSTOP_SECONDS = 30
# While this file exists, idle speech is saved as WAV clips: real recordings to train the wake word with.
RECORDING_FLAG = Path("/run/echo-muse/record")
# Creating this file acts as a wake word: lets a turn be checked on the real Echo without speaking.
WAKE_FLAG = Path("/run/echo-muse/wake")
# 16 kHz PCM here replaces the microphone right after that wake: a scripted request on the real Echo.
INJECT_FILE = Path("/run/echo-muse/inject.pcm")
RECORDINGS_DIR = Path(__file__).resolve().parents[1] / "recordings"
CHIME_SECONDS = 0.6
# The longest the speaker listens without Muse starting to work on a request.
LISTEN_MAX_SECONDS = 15  # the sound plus the Echo's playback latency
# 10 s of microphone audio at most while Muse admits the call.
MIC_QUEUE_CHUNKS = 400


class Turn:
    """One activation: the Muse call, its playback and what the user has said to the speaker itself."""

    def __init__(self, writer: asyncio.StreamWriter) -> None:
        self.writer = writer
        self.state = TurnState()
        self.output = EchoOutput(writer, on_start=self._playback_started, on_stop=self._playback_stopped)
        self.mic: asyncio.Queue = asyncio.Queue(maxsize=MIC_QUEUE_CHUNKS)
        self.upsampler = Upsampler16To24()
        self.segmenter = UtteranceSegmenter()
        self.call = None
        self.task: asyncio.Task | None = None
        self.deadline: float | None = None  # when to close if nobody speaks
        self.window = 0.0                   # seconds of silence the current listening allows
        self.listening_since: float | None = None
        self.ring = "listening"             # what the Echo's light shows: listening, thinking or speaking

    @property
    def active(self) -> bool:
        return self.task is not None and not self.task.done()

    def send(self, event_type: str, data: dict | None = None) -> None:
        if not self.writer.is_closing():
            self.writer.write(encode_event(event_type, data))

    def _playback_started(self) -> None:
        self.ring = "speaking"

    def _playback_stopped(self) -> None:
        # A ring set during the reply (duplex) survives its end; otherwise the Echo goes dark.
        if self.ring == "speaking":
            self.ring = "idle"

    def listen(self, window: float) -> None:
        """Wait for the user: close after this much silence, and after LISTEN_MAX_SECONDS whatever happens."""
        now = time.monotonic()
        self.window, self.deadline = window, now + window
        if self.listening_since is None:
            self.listening_since = now

    def hold(self) -> None:
        """Muse has the turn (working or speaking): no silence limit."""
        self.deadline = self.listening_since = None

    def heard_voice(self) -> None:
        # Noise looks like voice too, so voice only postpones the close; Muse working is what holds the turn.
        if self.deadline is not None and not self.state.closing:
            self.deadline = max(self.deadline, time.monotonic() + self.window)

    def show_listening(self) -> None:
        # Sent while a reply still plays (duplex) this lights the ring with no wake sound.
        if self.ring != "listening":
            log.info("ring: %s -> listening", self.ring)
            self.send("detection", {"name": "wake_word"})
            self.ring = "listening"

    def show_thinking(self) -> None:
        if self.ring == "thinking":
            return
        self.show_listening()
        log.info("ring: listening -> thinking")
        self.send("voice-stopped")
        self.ring = "thinking"

    def queue_audio(self, pcm16k: bytes) -> None:
        if self.mic.full():
            self.mic.get_nowait()  # keep the newest audio if Muse is slow to admit the call
        self.mic.put_nowait(self.upsampler.feed(pcm16k))

    async def frames(self):
        while True:
            for frame in split_frames(await self.mic.get(), FRAME_BYTES):
                yield frame


class Bridge:
    def __init__(self, settings: Settings, muse: MuseLink) -> None:
        self.settings = settings
        self.muse = muse
        os.environ.setdefault("MUSE_WAKEWORD_LIBRARY", str(settings.wake_library))
        from musegadget.wakeword import WakeWordDetector
        self.detector = WakeWordDetector(sensitivity=settings.wake_sensitivity)
        self.activity = VoiceActivity()
        self.turn: Turn | None = None
        self.idle_segmenter = UtteranceSegmenter()
        self.injected = bytearray()
        self.commands = CommandRecognizer()

    # --- the Echo link -------------------------------------------------------------------------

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
                event = await self._next_event(reader, writer)
                if event.type == "audio-chunk":
                    self._on_microphone(event.payload, writer)
                elif event.type == "ping":
                    writer.write(encode_event("pong"))
                else:
                    log.debug("Echo event %s %s", event.type, event.data)
                await writer.drain()
        finally:
            if self.turn is not None and self.turn.active:
                self.turn.task.cancel()
            writer.close()

    async def _next_event(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        """Reads the next event; a silent link (the Echo restarted, Wi-Fi dropped) is detected with a ping."""
        try:
            return await asyncio.wait_for(read_event(reader), LINK_QUIET_SECONDS)
        except asyncio.TimeoutError:
            writer.write(encode_event("ping"))
            await writer.drain()
        try:
            return await asyncio.wait_for(read_event(reader), PING_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            raise ConnectionError("the Echo stopped answering") from None

    async def _prewarm(self) -> None:
        try:
            await self.muse.ensure()
        except Exception as error:
            log.warning("Muse not ready yet (%s)", type(error).__name__)

    # --- the microphone ------------------------------------------------------------------------

    def _on_microphone(self, pcm16k: bytes, writer: asyncio.StreamWriter) -> None:
        if self.injected:
            pcm16k, self.injected[:len(pcm16k)] = bytes(self.injected[:len(pcm16k)]).ljust(len(pcm16k), b"\0"), b""
        turn = self.turn if self.turn is not None and self.turn.active else None
        if turn is None:
            self.activity.learn_background(pcm16k)
            self._maybe_record(pcm16k)
            if self._heard_wake_word(pcm16k):
                self._start_turn(writer)
            return
        speech = self.activity.is_speech(pcm16k)
        if turn.state.speaking and self._heard_wake_word(pcm16k):
            asyncio.create_task(self._interrupt(turn, keep_listening=True))
            return
        if speech:
            turn.heard_voice()
        utterance = turn.segmenter.feed(pcm16k, speech)
        if utterance is not None:
            asyncio.create_task(self._handle_utterance(turn, utterance))
        turn.queue_audio(pcm16k)

    def _maybe_record(self, pcm16k: bytes) -> None:
        if not RECORDING_FLAG.exists():
            return
        utterance = self.idle_segmenter.feed(pcm16k, self.activity.is_speech(pcm16k))
        if utterance is None:
            return
        RECORDINGS_DIR.mkdir(exist_ok=True)
        path = RECORDINGS_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{len(utterance)}.wav"
        with wave.open(str(path), "wb") as clip:
            clip.setnchannels(1)
            clip.setsampwidth(2)
            clip.setframerate(16000)
            clip.writeframes(utterance)
        log.info("recorded %s", path.name)

    def _heard_wake_word(self, pcm16k: bytes) -> bool:
        if WAKE_FLAG.exists():
            WAKE_FLAG.unlink(missing_ok=True)
            log.info("wake from %s", WAKE_FLAG)
            if INJECT_FILE.exists():
                self.injected += INJECT_FILE.read_bytes()
                INJECT_FILE.unlink()
            return True
        if not self.detector.feed(pcm16k):
            return False
        self.detector.reset()
        log.info("wake word heard")
        return True

    async def _handle_utterance(self, turn: Turn, utterance: bytes) -> None:
        """Short phrases meant for the speaker itself: stop, goodbye, conversation mode."""
        text = await asyncio.to_thread(self.commands.recognise, utterance)
        intent = classify(text)
        log.info("heard %.1f s: %r -> %s", len(utterance) / 32000, text, intent.value)
        if intent is Intent.NONE or not turn.active:
            return
        log.info("speaker command: %s", intent.value)
        if intent is Intent.STOP:
            await self._interrupt(turn, keep_listening=False)
        elif intent is Intent.GOODBYE:
            turn.state.close()
            self._advance(turn)
        elif intent is Intent.CONVERSATION:
            turn.state.start_conversation()
            if turn.deadline is not None:  # heard late, after the follow-up window had started
                turn.listen(self.settings.conversation_seconds)

    async def _interrupt(self, turn: Turn, *, keep_listening: bool) -> None:
        """Cut Muse off: the wake word mid-reply asks something new, a stop word ends the turn."""
        if keep_listening:
            turn.show_listening()  # before the audio-stop: no wake sound over the cut
        turn.output.flush()
        if keep_listening:
            turn.state.interrupted()
        else:
            turn.state.reply_played()
        if turn.call is not None:
            try:
                await turn.call.barge_in()
            except Exception as error:
                log.warning("barge-in failed (%s)", type(error).__name__)
        if keep_listening:
            turn.listen(self.settings.follow_up_seconds)
        else:
            turn.state.close()
            turn.deadline = time.monotonic()

    # --- one turn ------------------------------------------------------------------------------

    def _start_turn(self, writer: asyncio.StreamWriter) -> None:
        turn = Turn(writer)
        turn.send("detection", {"name": "wake_word"})
        turn.listen(self.settings.follow_up_seconds)
        self.turn = turn
        turn.task = asyncio.create_task(self._run_turn(turn))

    def _advance(self, turn: Turn) -> None:
        """Re-evaluated whenever Muse stops working, a reply finishes playing or the user says goodbye."""
        if not turn.active:
            return
        decision = turn.state.next()
        if decision is Next.WAIT:
            turn.hold()
            if turn.state.working and not turn.state.speaking:
                turn.show_thinking()  # keep the ring lit while Muse looks something up
        elif decision is Next.END:
            turn.deadline = time.monotonic()
        elif turn.deadline is None:
            window = (self.settings.conversation_seconds if turn.state.conversation
                      else self.settings.follow_up_seconds)
            turn.listen(window)
            turn.show_listening()

    def _on_muse_event(self, turn: Turn, event) -> None:
        if isinstance(event, ResponseStarted):
            turn.state.reply_started()
            turn.hold()
            if turn.ring != "speaking":  # back to back with the last reply: it is still on the ring
                turn.show_thinking()  # then speaking once the audio starts
        elif isinstance(event, TranscriptDone):
            turn.state.reply_text(event.text)
        elif isinstance(event, Working):
            log.info("Muse %s", "working" if event.working else "done working")
            turn.state.working_changed(event.working)
            if event.working:
                turn.hold()
                if not turn.state.speaking:
                    turn.show_thinking()
            else:
                self._advance(turn)
        elif isinstance(event, ResponseDone):
            asyncio.get_running_loop().create_task(turn.output.end_when_drained(on_drained=lambda: self._played(turn)))

    def _played(self, turn: Turn) -> None:
        turn.state.reply_played()
        self._advance(turn)

    async def _run_turn(self, turn: Turn) -> None:
        reason = "error"
        try:
            session = await self.muse.ensure()
            turn.call = self.muse.new_call(session, on_event=lambda event: self._on_muse_event(turn, event),
                                           follow_up_seconds=CALL_IDLE_BACKSTOP_SECONDS,
                                           max_call_seconds=self.settings.max_call_seconds)
            running = asyncio.create_task(turn.call.run(turn.frames(), turn.output, realtime_input=True))
            try:
                reason = await self._until_closed(turn, running)
            finally:
                if not running.done():  # the Echo link went: end the call with it
                    running.cancel()
                    await asyncio.gather(running, return_exceptions=True)
        except Exception as error:
            log.exception("voice call failed: %s", type(error).__name__)
            await self.muse.close()
        finally:
            turn.output.end()
            # Under duplex the Echo treats any audio-stop as "the request goes on": only this error ends its turn,
            # so it always comes last, once the closing sound has played.
            turn.output.play(closing_chime())
            await asyncio.sleep(CHIME_SECONDS)
            turn.send("error", {"code": "stt-no-text-recognized", "text": reason})
            log.info("turn ended: %s", reason)

    async def _until_closed(self, turn: Turn, running: asyncio.Task) -> str:
        while not running.done():
            now = time.monotonic()
            if turn.listening_since is not None and now - turn.listening_since >= LISTEN_MAX_SECONDS:
                turn.deadline = now  # voice-like noise for this long without Muse taking it up: give up
            if turn.deadline is not None and now >= turn.deadline:
                running.cancel()  # VoiceCall still sends its end-call while cancelled
                await asyncio.gather(running, return_exceptions=True)
                return "closed" if turn.state.closing else "turn_done"
            await asyncio.wait({running}, timeout=0.1)
        return running.result()
