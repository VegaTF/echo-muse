"""Fakes for end-to-end scenarios: an Echo (Wyoming satellite) and a Muse voice call, driven in real time."""
import array
import asyncio
import json
import math
import random
import socket
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path

from musegadget.voice_call import FRAME_BYTES, ResponseDone, ResponseStarted, TranscriptDelta, TranscriptDone, Working

from echo_muse.audio import rms
from echo_muse.wyoming import encode_event, read_event

CLIPS = Path(__file__).parent / "clips"
CHUNK_SECONDS = 0.02
CHUNK_BYTES = int(16000 * CHUNK_SECONDS) * 2
PIPER = ("127.0.0.1", 10200)


def speech_clip(text: str) -> bytes:
    """16 kHz speech from the local Piper voice, cached."""
    CLIPS.mkdir(exist_ok=True)
    path = CLIPS / (text.replace(" ", "_").replace("?", "").replace("¿", "") + ".pcm")
    if path.exists():
        return path.read_bytes()
    with socket.create_connection(PIPER) as sock:
        sock.sendall((json.dumps({"type": "synthesize", "data": {"text": text}}) + "\n").encode())
        stream = sock.makefile("rb")
        pcm, rate = b"", 22050
        while True:
            header = json.loads(stream.readline())
            data = json.loads(stream.read(header["data_length"])) if header.get("data_length") else header.get("data", {})
            payload = stream.read(header["payload_length"]) if header.get("payload_length") else b""
            if header["type"] == "audio-start":
                rate = data["rate"]
            elif header["type"] == "audio-chunk":
                pcm += payload
            elif header["type"] == "audio-stop":
                break
    source = array.array("h", pcm)
    step = rate / 16000
    out = array.array("h", (source[int(i * step)] for i in range(int(len(source) / step))))
    path.write_bytes(out.tobytes())
    return out.tobytes()


def room_noise(byte_count: int, level: int = 60) -> bytes:
    return array.array("h", (random.randint(-level, level) for _ in range(byte_count // 2))).tobytes()


class FakeEcho:
    """A satellite on localhost. Its light follows hassmic's proto_wyoming.c and core_tts_* under -w remote -D."""

    def __init__(self) -> None:
        self.log: list[tuple[float, str, dict]] = []
        self.state = "idle"
        self.wake_cut = False         # a detection came during a reply: its audio-stop does not end the request
        self.wake_sounds = 0
        self._play_bytes = 0
        self._play_rate = 24000
        self.played: list[float] = []  # seconds of audio in each audio-start..audio-stop
        self._speech = bytearray()
        self._writer = None
        self.server = None
        self.port = 0
        self.t0 = time.monotonic()
        self.noise_level = 60  # a TV or music: loud enough to look like voice
        self.background = b""  # voice under everything, over and over (a TV in the room)
        self.background_gain = 0.0
        self._background_at = 0

    def now(self) -> float:
        return round(time.monotonic() - self.t0, 2)

    def say(self, text: str) -> float:
        clip = speech_clip(text)
        self._speech += clip
        return len(clip) / 32000

    def events(self, kind: str) -> list[float]:
        return [at for at, event_type, _ in self.log if event_type == kind]

    async def start(self) -> None:
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def drop(self) -> None:
        """The Echo restarting: the connection goes."""
        if self._writer is not None:
            self._writer.close()

    async def _serve(self, reader, writer) -> None:
        self._writer = writer
        event = await read_event(reader)
        assert event.type == "run-satellite", event.type
        streaming = asyncio.create_task(self._stream(writer))
        try:
            while True:
                event = await read_event(reader)
                self._handle(event)
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            streaming.cancel()

    def _handle(self, event) -> None:
        if event.type == "audio-chunk":
            self._play_bytes += len(event.payload)
            self._play_rate = event.data.get("rate", 24000)
            return
        self.log.append((self.now(), event.type, event.data))
        if event.type == "detection":
            if self.state == "speaking":
                self.wake_cut = True
            else:
                self.wake_sounds += 1
            self.state = "listening"
        elif event.type == "voice-stopped":
            if self.state == "listening":
                self.state = "thinking"
        elif event.type == "audio-start":
            self._play_bytes = 0
            self.state = "speaking"
        elif event.type == "audio-stop":
            self.played.append(round(self._play_bytes / (self._play_rate * 2), 2))
            if self.wake_cut:
                self.wake_cut = False  # the request goes on: the ring stays as the detection left it
                self.state = "listening"
            else:
                self.state = "idle"
        elif event.type == "error":
            self.state = "idle"
            self.wake_cut = False
        elif event.type == "ping":
            self._writer.write(encode_event("pong"))

    async def _stream(self, writer) -> None:
        start = time.monotonic()
        sent = 0
        while not writer.is_closing():
            if self._speech:
                chunk = bytes(self._speech[:CHUNK_BYTES]).ljust(CHUNK_BYTES, b"\0")
                del self._speech[:CHUNK_BYTES]
            else:
                chunk = room_noise(CHUNK_BYTES, self.noise_level)
            if self.background:
                chunk = self._under(chunk)
            writer.write(encode_event("audio-chunk", {"rate": 16000, "width": 2, "channels": 1}, chunk))
            await writer.drain()
            sent += 1
            await asyncio.sleep(max(0, start + sent * CHUNK_SECONDS - time.monotonic()))


    def _under(self, chunk: bytes) -> bytes:
        samples, under = array.array("h", chunk), array.array("h", self.background)
        for index in range(len(samples)):
            mixed = samples[index] + self.background_gain * under[(self._background_at + index) % len(under)]
            samples[index] = max(-32768, min(32767, int(mixed)))
        self._background_at = (self._background_at + len(samples)) % len(under)
        return samples.tobytes()


@dataclass
class Reply:
    text: str
    seconds: float = 2.0             # how long Muse talks
    work_before: float = 0.0         # Muse looks something up before the reply ("Working" with no speech)
    filler: str | None = None        # a short "lo miro" before the work, as Muse does
    action: dict | list | None = None  # `altavoz` requests Muse runs while working, before it talks
    then: float = 0.0  # Muse still at work this long after its actions, before it talks
    filler_seconds: float = 1.0
    starts_after: float = 0.8  # from working to its first words
    hears_after: float = 0.0  # from the end of the request to working, when Muse is slow to take it
    act_mid_filler: bool = False  # the action runs while the filler's voice still streams, as Muse's often does


@dataclass
class FakeMuse:
    """Stands in for MuseLink: each user turn gets the next scripted Reply."""

    replies: list[Reply] = field(default_factory=list)
    deaf: bool = False  # hears voice in the noise but never takes a request, as a server VAD can
    calls: list["FakeCall"] = field(default_factory=list)
    act: object = None  # runs a Reply's action, as Muse's tool would (set by the scenario)
    rejects_chat: bool = False  # Muse turns the speaker's own chat down (deleted in the app?)
    chat_failures: int = 0
    main_chat_only: bool = False

    async def ensure(self):
        return object()

    def chat(self) -> str | None:
        return None if self.main_chat_only else "speaker-chat"

    def chat_failed(self) -> None:
        self.chat_failures += 1
        self.main_chat_only = self.chat_failures >= 2

    def chat_worked(self) -> None:
        self.chat_failures = 0

    def new_call(self, session, *, on_event, follow_up_seconds, max_call_seconds):
        call = FakeCall(self.replies, on_event, idle_timeout=follow_up_seconds, deaf=self.deaf, act=self.act,
                        rejected=self.rejects_chat and self.chat() is not None, thread_id=self.chat())
        self.calls.append(call)
        return call

    async def close(self) -> None:
        pass


class FakeCall:
    SPEECH_RMS = 700
    END_SILENCE = 0.6
    SPEECH_TIMEOUT = 5.0

    def __init__(self, replies, on_event, idle_timeout, deaf=False, act=None, rejected=False,
                 thread_id=None) -> None:
        self.deaf, self.act = deaf, act
        self.rejected, self.thread_id = rejected, thread_id
        self.session_id: str | None = None  # set once Muse admits the call, as the SDK's
        self._acting = set()  # actions under way, kept until done
        self.replies = replies
        self.on_event = on_event
        self.idle_timeout = idle_timeout
        self.turns: list[str] = []
        self.answered = 0  # replies Muse got to the end of, in the call
        self.barged = 0
        self.ended = False
        self.cut_while_working = False
        self._speaking = False
        self._cut = asyncio.Event()

    async def barge_in(self) -> None:
        self.barged += 1
        self._cut.set()

    async def run(self, source, output, *, realtime_input=False) -> str:
        self._responding: asyncio.Task | None = None
        if self.rejected:
            raise ConnectionError("voice session failed")  # what the SDK raises when Muse refuses before admitting it
        self.session_id = "session"
        try:
            return await self._run(source, output)
        finally:
            self.ended = True
            if self._responding is not None:
                # Hung up before Muse was done: the real Muse would send its answer to the phone instead.
                self.cut_while_working = not self._responding.done()
                self._responding.cancel()

    async def _run(self, source, output) -> str:
        self.output = output
        heard_any = False
        speech = 0.0
        silence = 0.0
        last_activity = time.monotonic()
        responding: asyncio.Task | None = None
        frame_seconds = FRAME_BYTES / 2 / 24000
        async for frame in source:
            if self.deaf:
                continue
            busy = responding is not None and not responding.done()
            if not busy and not self._speaking:
                if rms(frame) > self.SPEECH_RMS:
                    speech += frame_seconds
                    silence = 0.0
                    last_activity = time.monotonic()
                elif speech > 0.2:
                    silence += frame_seconds
                    if silence >= self.END_SILENCE:
                        heard_any = True
                        speech = silence = 0.0
                        responding = self._responding = asyncio.create_task(self._respond())
                idle = time.monotonic() - last_activity
                if not heard_any and idle > self.SPEECH_TIMEOUT:
                    return "no_speech"
                if heard_any and idle > self.idle_timeout:
                    return "idle_timeout"
            else:
                last_activity = time.monotonic()
        return "remote_end"

    async def _respond(self) -> None:
        reply = self.replies.pop(0) if self.replies else Reply("Vale.")
        await asyncio.sleep(reply.hears_after)
        self.turns.append(reply.text)
        self.on_event(Working(True))
        await asyncio.sleep(reply.starts_after)
        actions = [reply.action] if isinstance(reply.action, dict) else reply.action or []
        if reply.filler and reply.act_mid_filler:
            speaking = asyncio.create_task(self._speak(reply.filler, reply.filler_seconds))
            await asyncio.sleep(0.3)
            await self._carry_out(actions)
            await speaking
            actions = []
        elif reply.filler:
            await self._speak(reply.filler, reply.filler_seconds)
        await asyncio.sleep(reply.work_before)
        if self.act and actions:
            # Muse's tools run on its side, not in the call: hanging up does not stop what it was asked.
            acting = asyncio.create_task(self._carry_out(actions))
            self._acting.add(acting)
            acting.add_done_callback(self._acting.discard)
            await asyncio.shield(acting)
        await asyncio.sleep(reply.then)
        await self._speak(reply.text, reply.seconds)
        self.on_event(Working(False))
        self.answered += 1

    async def _carry_out(self, actions: list) -> None:
        for action in actions:
            action = dict(action)
            await asyncio.sleep(action.pop("wait", 0))  # a slow tool: done well after the ones before it
            await self.act(**action)
            await asyncio.sleep(0.3)

    async def _speak(self, text: str, seconds: float) -> None:
        self._cut.clear()
        self._speaking = True
        self.on_event(ResponseStarted("r"))
        first, _, rest = text.partition(" ")  # the words come in pieces, ahead of its voice
        self.on_event(TranscriptDelta("r", first))
        if rest:
            self.on_event(TranscriptDelta("r", " " + rest))
        tone = array.array("h", (int(3000 * math.sin(2 * math.pi * 220 * i / 24000)) for i in range(960))).tobytes()
        end = time.monotonic() + seconds
        while time.monotonic() < end and not self._cut.is_set():
            self.output.write(tone)
            await asyncio.sleep(0.04)
        self._speaking = False
        if self._cut.is_set():
            self.on_event(ResponseDone("r", "cancelled"))
            return
        self.on_event(TranscriptDone("r", text))
        self.on_event(ResponseDone("r", "completed"))


class FakeAlexa:
    """Stands in for the Alexa account: its devices, and every switch asked of them."""

    def __init__(self, names=("Bombilla", "Techo"), reachable: bool = True, seconds: float = 0.3) -> None:
        self._devices = [{"id": f"id-{i}", "name": name, "category": "LIGHT", "entity": None,
                          "features": {"power": {"turnOn", "turnOff"}}} for i, name in enumerate(names)]
        self.reachable = reachable
        self.refuses = True  # an unreachable device's order is refused; False: taken without a word, as Alexa may
        self.seconds = seconds  # how long Alexa takes to answer
        self.sent: list[tuple[str, str]] = []  # (device name, operation)

    async def devices(self) -> list[dict]:
        return self._devices

    async def set_features(self, requests: list[dict]) -> list[str]:
        await asyncio.sleep(self.seconds)
        names = {d["id"]: d["name"] for d in self._devices}
        self.sent += [(names[r["endpointId"]], r["featureOperationName"]) for r in requests]
        return [] if self.reachable or not self.refuses else [r["endpointId"] for r in requests]

    async def unreachable(self, ids: set[str]) -> set[str]:
        return set() if self.reachable else set(ids)


class FakeDetector:
    """The wake word heard when the scenario says so (the real model is tested on its own). Like the real one it
    keeps what it was fed: fed again after a gap without a reset, it may fire on that old audio (1 in 10 calls
    started by "oye mius" in the Echo's log); here it always does. And a word takes several chunks in a row: reset
    in the middle of them, it is missed."""

    STALE_GAP_SECONDS = 1.0  # longer than a busy machine's hiccup; the gap in a call is seconds
    WORD_CHUNKS = 3

    def __init__(self) -> None:
        self.armed = False
        self.last_score = 0.9
        self._fed_at: float | None = None  # None: nothing kept since the last reset
        self._heard_of_word = 0

    def feed(self, pcm: bytes) -> bool:
        now = time.monotonic()
        stale = self._fed_at is not None and now - self._fed_at > self.STALE_GAP_SECONDS
        self._fed_at = now
        if self.armed:
            self._heard_of_word += 1
            if self._heard_of_word >= self.WORD_CHUNKS:
                self.armed, self._heard_of_word = False, 0
                return True
        return stale

    def reset(self) -> None:
        self._fed_at, self._heard_of_word = None, 0
