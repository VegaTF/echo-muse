"""Listens to the Echo's microphone stream, wakes on the wake word and hands each turn to a Muse voice call."""
import asyncio
import json
import logging
import os
import signal
import time
import wave
from pathlib import Path

from musegadget.voice_call import FRAME_BYTES, ResponseDone, ResponseStarted, TranscriptDelta, TranscriptDone, Working

from .audio import Upsampler16To24, VoiceActivity, split_frames
from .announcer import Announcer
from .chime import closing_chime
from .config import Settings
from .control import Control
from .policy import parse_quiet_hours
from .schedule import Alarms
from .tts import PhraseCache
from .volume import change_volume
from .echo_output import EchoOutput
from .intents import Intent, announces, classify, home_power, normalise, snooze_minutes
from .muse import MuseLink
from .commands import RING_VOCABULARY, CommandRecognizer, turn_vocabulary
from .stt import UtteranceSegmenter
from .wake_gate import NoWakeWord, WakeGate, hey_muse_on
from .echo_web import EchoWeb, NoticeRing
from .false_wakes import FalseWakeLog, OwnWakeClips, PreRoll
from .health import Health, command_notifier
from .bluetooth import EsphomeSwitch, Pairing
from .bluetooth import ESPHOME_PORT
from .echo_shell import EchoShell
from .media import LOOK_SECONDS, Music
from .muse_voice import MuseVoice
from .music import EchoPlayer, MusicAssistant, MusicError
from .home import AlexaAccount, Home, HomeError

WAKE_RETRY_SECONDS = 8
HEALTH_CHECK_SECONDS = 30
RING_REPLY_SECONDS = 6  # after the wake word silences an alarm: time to say "pospón" or "para"
from .turn import Next, TurnState
from .wyoming import encode_event, read_event

log = logging.getLogger(__name__)

# The Echo streams all the time while unmuted; quiet longer than this means a dead link (or the mute).
LINK_QUIET_SECONDS = 8
PING_TIMEOUT_SECONDS = 5
# Muse's own inactivity limit only as a backstop: the follow-up window ends calls sooner.
CALL_IDLE_BACKSTOP_SECONDS = 30
RECORDINGS_DIR = Path(__file__).resolve().parents[1] / "recordings"
CHIME_SECONDS = 0.6
FAILURE_PHRASE = "Ahora mismo no puedo conectar con Muse. Inténtalo en un momento."
DONE_PHRASE = "Vale."  # what the speaker itself says after an action, as Alexa does
# Each reply of Muse is held back until its first words, which come ahead of its voice, tell what it is: an
# announcement ("Voy a mirarlo", "Intento encender la luz") stays held and is left out once the answer or the action
# comes, as with Alexa, whose ring alone shows it is on it; anything else plays at once. An announcement that turns
# out to be all Muse says plays when it is done working.
# Muse's voice comes back through the microphone while it plays and a moment after: a command heard then that is
# made of words Muse has just said ("...para ti") is its own voice. The wake word still cuts it at any time.
ECHO_TAIL_SECONDS = 1.5
# A command said while asking waits this long: if the user goes on, it was the start of a request for Muse.
COMMAND_SETTLE_SECONDS = 0.7
# A failure this soon after a call ended was most likely that call's: told at the next one.
LATE_ACTION_SECONDS = 60.0
# After "Vale" Muse's call stays open this long at most for Muse to finish: hung up earlier, Muse sends its answer to
# the phone as a notification.
FINISH_UNHEARD_SECONDS = 15.0
LET_GO_SECONDS = 2.0  # a new call waits this much at most for the one finishing to hang up
# Muse hears what the speaker itself carried out ("baja") and starts on it a moment later: its call stays open at
# least this long, so that what it starts ends in the call too.
MUSE_STARTS_SECONDS = 1.5
# Muse doing what the speaker is about to do, for the same words: the speaker's command comes this soon after.
# Later it is a new request ("baja" said again in a conversation).
SAME_ACTION_SECONDS = 2.0
# Its words arrive just ahead of its voice: only those of the last moments can be coming back. Longer, and the user's
# own "para" would be dropped whenever Muse had said "para" earlier in a long answer.
MUSE_WORDS_SECONDS = 3.0
# ...and its last few words however early they came: a long last piece is heard back well after it arrived.
MUSE_LAST_WORDS = 8
# Volume and music go over adb: when it stops answering, saying so beats a silent failure.
NO_ADB_PHRASE = "No puedo controlar el altavoz. Si sigue así, desenchúfalo y vuelve a enchufarlo."
# One phrase for whatever went wrong, ready in Muse's voice from the start: the reasons Alexa gives are long and
# written for Muse, and making a new phrase leaves the Echo silent for seconds.
NO_HOME_PHRASE = "No he podido. Mira si está enchufado y con wifi."
HOME_SECONDS = 5.0  # Alexa's own client waits up to 300 s; the turn ends on its answer
DEVICE_NAMES_SECONDS = 600.0  # how often the names the speaker knows are read again from Alexa
NO_DEVICE_NAMES_SECONDS = 60.0  # until it has some: just signed in to Amazon from the panel
VOLUME_STEPS = 2
# After the user speaks Muse can take several seconds to start on it: wait this long before giving up.
MUSE_RESPONSE_WAIT_SECONDS = 8  # the sound plus the Echo's playback latency
# 10 s of microphone audio at most while Muse admits the call.
MIC_QUEUE_CHUNKS = 400


def music_answers(state: str, muse_heard: bool, intent: Intent) -> bool:
    """Music words are the speaker's only while music plays (or was paused by voice); "para" pauses it only
    before anything of Muse was heard, as "Alexa, para" does: Muse is often already answering "para" itself."""
    if intent is Intent.STOP:
        return state == "playing" and not muse_heard
    if intent is Intent.MEDIA_RESUME:
        return state == "paused"
    if intent in (Intent.MEDIA_PAUSE, Intent.MEDIA_NEXT, Intent.MEDIA_PREVIOUS):
        return state != "none"
    return False


def _note_cut_while_working(turn: "Turn") -> None:
    # Muse sends what it was about to say to the phone as a notification: logged, to match one with its call.
    if turn.state.working or turn.state.speaking:
        log.warning("call hung up while Muse was still at it: its answer may reach the phone")


class Turn:
    """One activation: the Muse call, its playback and what the user has said to the speaker itself."""

    def __init__(self, writer: asyncio.StreamWriter) -> None:
        self.writer = writer
        self.state = TurnState()
        self.output = EchoOutput(writer, on_start=self._playback_started, on_stop=self._playback_stopped)
        self.mic: asyncio.Queue = asyncio.Queue(maxsize=MIC_QUEUE_CHUNKS)
        self.upsampler = Upsampler16To24()
        self.commands = None  # a CommandStream, set by the bridge
        self.call = None
        self.task: asyncio.Task | None = None
        self.deadline: float | None = None  # when to close if nobody speaks
        self.window = 0.0                   # seconds of silence the current listening allows
        self.answered = False               # Muse answered with nothing to ask back: closing, deaf to the room
        self.last_voice: float | None = None
        self.wake_audio = b""
        self.own_wake = False  # started by the second wake word: its clip is kept for training
        self.muted_at: float | None = None  # when a silent action muted Muse's voice
        self.muse_said: list[list] = []  # [when, words] as Muse's words come, to tell its echo from the user
        self._reply_had_words = False
        self.playing, self.played_at = False, 0.0
        self.acknowledged: asyncio.Task | None = None  # the speaker's own "Vale." after an action, once a turn
        self.unmute_next = False  # muted after a silent action, Muse has a result to tell in its next reply
        self.answering = False  # an action has reported: Muse's words until it is done working are its answer
        self.deciding = ""  # the first words of a reply held until they tell whether it only announces
        self.drain_pending = False  # a reply ended while held: it counts as played once it is let go and heard
        self.ring = "listening"             # what the Echo's light shows: listening, thinking or speaking
        # The speaker ended it itself, after a silent action or its own command: Muse may still be finishing.
        self.closed_by_action = False
        self.speaker_closed = False  # by its own command ("baja", "para"): nothing more of Muse is heard or shown
        self.done_by_speaker: set[tuple] = set()  # actions it carried out itself, ("volume", -1): Muse's come late
        self.done_by_muse: dict[tuple, float] = {}  # those Muse did with its tools, with when
        self.over_on_the_echo = asyncio.Event()  # its closing sound has played; Muse's call may still be finishing
        self.finishing = False  # over on the Echo after "Vale"; Muse's call still open, unheard, until Muse is done
        self.let_go = False     # called again meanwhile: the call finishing is ended at once

    @property
    def active(self) -> bool:
        """Holding the speaker: a turn finishing unheard does not."""
        return self.task is not None and not self.task.done() and not self.finishing

    def send(self, event_type: str, data: dict | None = None) -> None:
        if not self.writer.is_closing() and not self.finishing:  # over on the Echo: nothing more of it is sent
            self.writer.write(encode_event(event_type, data))

    def _playback_started(self) -> None:
        self.ring = "speaking"
        self.playing = True

    def _playback_stopped(self) -> None:
        self.playing, self.played_at = False, time.monotonic()
        # A ring set during the reply (duplex) survives its end; otherwise the Echo goes dark.
        if self.ring == "speaking":
            self.ring = "idle"

    def muse_words(self, text: str, new: bool = False, whole: bool = False) -> None:
        """Muse's words as they come (new: a reply starts; whole: its full text, kept only if no words came)."""
        now = time.monotonic()
        self.muse_said = self.muse_said[-20:]
        if new:
            self._reply_had_words = False
        elif not whole or not self._reply_had_words:
            self.muse_said.append([now, text])
            self._reply_had_words = self._reply_had_words or not whole

    def muse_audible(self) -> bool:
        """Muse's voice may still be reaching the microphone, or what Vosk heard of it be on its way."""
        return self.playing or time.monotonic() - self.played_at <= ECHO_TAIL_SECONDS

    def echoes_muse(self, text: str) -> bool:
        now = time.monotonic()
        if not self.muse_audible():
            return False
        recent = {word for when, reply in self.muse_said if now - when < MUSE_WORDS_SECONDS
                  for word in normalise(reply).split()}
        last = normalise(" ".join(reply for _, reply in self.muse_said)).split()[-MUSE_LAST_WORDS:]
        said = recent | set(last)
        words = set(normalise(text).split())
        return bool(words) and words <= said

    def listen(self, window: float) -> None:
        """Wait for the user: close after this much silence."""
        now = time.monotonic()
        self.window, self.deadline = window, now + window
        self.answered = False

    def end_now(self) -> None:
        """Muse has answered and asks nothing back: close, whatever is heard meanwhile. Voice in the room then (the
        TV, people, the tail of Muse's own) kept the call open, and Muse took it for a new request."""
        self.deadline, self.answered = time.monotonic(), True

    def hold(self) -> None:
        """Muse has the turn (working or speaking): no silence limit."""
        if not self.speaker_closed:
            self.deadline = None

    def heard_voice(self) -> None:
        # While the user talks the turn never closes, however long; it closes once they have been quiet a while.
        if self.deadline is not None and not self.state.closing and not self.answered:
            self.last_voice = time.monotonic()
            self.deadline = max(self.deadline, self.last_voice + max(self.window, MUSE_RESPONSE_WAIT_SECONDS))

    def show_listening(self) -> None:
        # Sent while a reply still plays (duplex) this lights the ring with no wake sound.
        if self.ring != "listening" and not self.finishing and not self.speaker_closed:
            log.info("ring: %s -> listening", self.ring)
            self.send("detection", {"name": "wake_word"})
            self.ring = "listening"

    def show_thinking(self) -> None:
        if self.ring == "thinking" or self.finishing or self.speaker_closed:
            return
        self.show_listening()
        log.info("ring: listening -> thinking")
        self.send("voice-stopped")
        self.ring = "thinking"

    def queue_audio(self, pcm16k: bytes) -> None:
        # Muse's SDK closes the microphone while it knows its voice plays, but not for voice let go late here: that
        # is kept from it too, or Muse takes its own words back as the user's.
        if self.output.playing_released:
            pcm16k = bytes(len(pcm16k))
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
        self.shadow = self._shadow_detector(settings)
        self.second = self._second_detector(settings)
        if settings.wake_model is None and not hey_muse_on(settings.hey_muse, self.second is not None):
            self.detector = NoWakeWord()
            log.info("Hey Muse off: only the second wake word wakes it")
        else:
            if not settings.hey_muse and settings.wake_model is None:
                log.warning("Hey Muse stays on: switching it off needs «oye mius» working")
            self.detector = self._wake_detector(settings)
        # The SDK's own detector, also when WAKE_MODEL failed and it came back: what the panel says to call it with.
        self.hey_muse = type(self.detector).__module__.startswith("musegadget")
        self.own_clips = OwnWakeClips(settings.state_dir / "wake-clips") if self.second is not None else None
        self._own_wake = False
        # The wake word models keep what they were fed. In a call they are fed only while Muse talks: picking up again
        # on audio from seconds before ("oye mius" itself), "Hey Muse" fired on it in 1 of 10 calls and cut the
        # answer. Counted in chunks, not seconds: a late chunk is no gap, and a reset mid-word would miss the word.
        self._mic_chunks = 0
        self._wake_fed_chunk = 0
        self._background: set[asyncio.Task] = set()
        self._restarting: asyncio.Task | None = None
        self.activity = VoiceActivity()
        self.turn: Turn | None = None
        self.idle_segmenter = UtteranceSegmenter()
        self.ring_commands = None
        self._ring_reply_until = 0.0
        self.wake_gate = WakeGate()
        self._forced_wake = False  # the test hook's wake skips the gate
        self._wake_ignored_at = float("-inf")
        self.pre_roll = PreRoll()
        self.health = Health(command_notifier(settings.notify_command), speak=self._say_alert)
        self.heartbeat = settings.state_dir / "heartbeat"
        # Said at the end of the owner's next call, never on their own; kept on disk through restarts.
        # Hooks beside the control socket (another Echo's carry its name first). While "record" exists, idle speech is
        # saved as WAV clips to train the wake word with; creating "wake" acts as a wake word, and 16 kHz PCM in
        # "inject.pcm" then replaces the microphone: a scripted request checked on the real Echo without speaking.
        hooks = settings.control_socket.parent
        prefix = "" if settings.control_socket.name == "control.sock" else settings.control_socket.stem + "-"
        self.recording_flag, self.wake_flag = hooks / f"{prefix}record", hooks / f"{prefix}wake"
        self.inject_file = hooks / f"{prefix}inject.pcm"
        self.notices_file = settings.state_dir / "notices.json"
        self.ring = NoticeRing(EchoWeb(settings.echo_host, settings.state_dir / "echo-web.key"))
        self.notices: list[str] = self._load_notices()
        self.call_ended_at = float("-inf")  # when the last call over the speaker ended
        self.finishing: Turn | None = None  # the last call, after "Vale", until Muse is done
        self._note_time_off()
        self.pairing: asyncio.Task | None = None
        self.music = Music(EchoShell(settings.echo_adb))  # a phone's, over Bluetooth
        self.echo_player = EchoPlayer(MusicAssistant(settings.music_assistant_url,
                                                     settings.state_dir / "music-assistant.token"),
                                      settings.music_player)  # Spotify, Apple Music... through Music Assistant
        self.home = Home(AlexaAccount(settings.alexa_login or settings.state_dir / "alexa-login.json"))
        self.device_names: list[str] = []  # what «enciende/apaga» reach, as named in Alexa
        self._quiet_since = time.monotonic()  # when the speaker's own last sound ended
        self.make_pairing = lambda: Pairing(EchoShell(settings.echo_adb), EsphomeSwitch(settings.echo_host))
        self.false_wakes = FalseWakeLog(settings.state_dir / "false-wakes") if settings.save_false_wakes else None
        self.injected = bytearray()
        self.writer: asyncio.StreamWriter | None = None
        self.phrases = PhraseCache(MuseVoice(self.muse, settings.state_dir / "muse-voice-chat"),
                                   settings.state_dir / "voice")
        self.announcer = Announcer(self, Alarms(settings.state_dir / "alarms.json"), self.phrases,
                                   parse_quiet_hours(settings.quiet_hours), list(settings.presence_hosts))
        self.control = Control(self)
        self.commands = CommandRecognizer()

    def turn_active(self) -> bool:
        return self.turn is not None and self.turn.active

    async def change_volume(self, steps: int) -> None:
        await change_volume(self.settings.echo_adb, steps)

    # --- the Echo link -------------------------------------------------------------------------

    @staticmethod
    def _wake_detector(settings: Settings):
        if settings.wake_model:  # a model of your own, such as the "oye mius" one trained in training/
            try:
                from .wake_word import OwnWakeWord
                detector = OwnWakeWord(settings.wake_model, settings.wake_sensitivity, settings.wake_verifier)
                log.info("wake word model: %s", settings.wake_model.name)
                return detector
            except Exception as error:  # openWakeWord gone (an SDK update) or a bad model: "Hey Muse" still works
                log.warning("own wake word not usable (%s): back to Hey Muse", error)
        os.environ.setdefault("MUSE_WAKEWORD_LIBRARY", str(settings.wake_library))
        from musegadget.wakeword import WakeWordDetector
        return WakeWordDetector(sensitivity=settings.wake_sensitivity)

    @staticmethod
    def _shadow_detector(settings: Settings):
        if not settings.shadow_wake_model:
            return None
        try:
            from .wake_word import OwnWakeWord, ShadowWakeWord
            shadow = ShadowWakeWord(OwnWakeWord(settings.shadow_wake_model, "default", settings.wake_verifier))
        except Exception as error:  # only a trial: it must never keep the speaker from starting
            log.warning("shadow wake word not usable: %s", error)
            return None
        log.info("shadow wake word model: %s", settings.shadow_wake_model.name)
        return shadow

    @staticmethod
    def _second_detector(settings: Settings):
        if not settings.second_wake_model:
            return None
        try:
            from .wake_word import OwnWakeWord
            detector = OwnWakeWord(settings.second_wake_model, settings.wake_sensitivity, settings.wake_verifier)
        except Exception as error:  # "Hey Muse" alone still works
            log.warning("second wake word not usable: %s", error)
            return None
        log.info("second wake word model: %s", settings.second_wake_model.name)
        return detector

    async def serve_forever(self) -> None:
        background = [asyncio.create_task(job) for job in (
            self.announcer.run(), self.announcer.watch_alarms(), self.control.serve(), self.phrases.get(FAILURE_PHRASE),
            self.phrases.get(DONE_PHRASE), self.phrases.get(NO_HOME_PHRASE),
            self._watch_health(), self._restore_echo_protocol(), self._watch_music(), self._watch_devices(),
            self._serve_panel())]
        try:
            await self._keep_echo_link()
        finally:
            for task in background:
                task.cancel()

    async def _serve_panel(self) -> None:
        if not self.settings.panel_port:
            return
        from .panel import Panel
        try:
            panel = Panel(self, self.settings.conf_file, Path(__file__).resolve().parents[1])
            await panel.serve(self.settings.panel_host, self.settings.panel_port)
        except OSError as error:  # the speaker works without it
            log.warning("panel not started: %s", error)

    def busy(self) -> bool:
        pairing = self.pairing is not None and not self.pairing.done()
        return (self.turn_active() or self.finishing is not None or self.announcer.ringing
                or not self.announcer.queue.empty() or pairing)

    def restart_when_idle(self) -> None:
        """For a changed setting: systemd starts the bridge again at once (Restart=always), between calls."""
        async def wait_then_exit():
            while self.busy():
                await asyncio.sleep(1)
            log.info("restarting for the new settings")
            os.kill(os.getpid(), signal.SIGTERM)
        if self._restarting is None:
            self._restarting = asyncio.get_running_loop().create_task(wait_then_exit())

    async def _keep_echo_link(self) -> None:
        while True:
            try:
                await self._serve_echo()
            except (OSError, ConnectionError, asyncio.IncompleteReadError) as error:
                pairing = self.pairing is not None and not self.pairing.done()  # the Echo is on ESPHome meanwhile
                log.log(logging.DEBUG if pairing else logging.WARNING, "Echo link lost (%s); retrying in 3 s", error)
            self.health.echo_down(time.monotonic())
            await asyncio.sleep(3)

    async def _guard_echo(self, bridge_ip: str) -> None:
        """adb, the microphone and the pairing port answer only this server (see echo_shell.guard_script)."""
        if not self.settings.echo_adb:
            return
        ports = [int(self.settings.echo_adb.rsplit(":", 1)[-1]), self.settings.echo_port, ESPHOME_PORT]
        try:
            await EchoShell(self.settings.echo_adb).guard(bridge_ip, ports)
            log.info("Echo ports %s open only to %s", ports, bridge_ip)
        except (OSError, ValueError, asyncio.TimeoutError) as error:
            log.warning("could not limit the Echo's ports to this server: %s", str(error) or "adb did not answer")

    async def _restore_echo_protocol(self) -> None:
        """A pairing cut short by a restart leaves the Echo on ESPHome: put it back."""
        if not self.settings.echo_adb:
            return
        try:
            if await EchoShell(self.settings.echo_adb).restore_protocol():
                log.warning("the Echo was left on ESPHome by an interrupted pairing: restored")
        except (OSError, asyncio.TimeoutError) as error:
            log.warning("could not check the Echo's protocol: %s", error)

    def start_pairing(self) -> str:
        if self.pairing is not None and not self.pairing.done():
            return "already pairing"
        self.pairing = asyncio.create_task(self._pair())
        return "pairing open for 2 minutes"

    async def _pair(self) -> None:
        if self.turn is not None:
            await self._until_over_on_the_echo(self.turn)  # its closing sound first
        result = await self.make_pairing().run()
        log.info("Bluetooth pairing: %s", result)
        if result == "failed":
            await self.announcer.say(NO_ADB_PHRASE, urgent=True)

    async def _watch_devices(self) -> None:
        """The names of the devices that switch on and off, for the speaker to know them when it hears them."""
        while True:
            try:
                devices = await self.home.alexa.devices()
                self.device_names = sorted({d["name"] for d in devices if "power" in d["features"]})
            except Exception as error:  # not signed in to Amazon, or no network: the names known stay
                log.debug("device names not read: %s", type(error).__name__)
            await asyncio.sleep(DEVICE_NAMES_SECONDS if self.device_names else NO_DEVICE_NAMES_SECONDS)

    async def _watch_music(self) -> None:
        if not self.settings.echo_adb:
            return
        while True:
            await asyncio.sleep(LOOK_SECONDS)
            busy = self.turn_active() or self.announcer.ringing or not self.announcer.queue.empty()
            if busy or self.writer is None:
                self._quiet_since = time.monotonic()
            elif time.monotonic() - self._quiet_since > LOOK_SECONDS:  # the closing sound is over
                try:
                    await self.music.look()
                except (OSError, asyncio.TimeoutError) as error:
                    log.debug("could not look at the music: %s", error)

    async def _control_music(self, turn: Turn, intent: Intent, player) -> None:
        """Ends the call, then presses the button once the closing sound has played."""
        button = {Intent.STOP: "pause", Intent.MEDIA_PAUSE: "pause", Intent.MEDIA_RESUME: "resume",
                  Intent.MEDIA_NEXT: "next", Intent.MEDIA_PREVIOUS: "previous"}[intent]
        turn.done_by_speaker.add(("music", button))
        await self._interrupt(turn, keep_listening=False)
        await self._until_over_on_the_echo(turn)
        try:
            await getattr(player, button)()
        except MusicError as error:
            log.warning("music control failed: %s", error)
        except (OSError, asyncio.TimeoutError) as error:
            log.warning("music control failed: %s", str(error) or "adb did not answer in time")
            await self.announcer.say(NO_ADB_PHRASE, urgent=True)

    async def _music_for(self, turn: Turn, intent: Intent):
        """Which music a music word is for, if any: Music Assistant's on this Echo, else a phone's."""
        if intent is not Intent.STOP and not intent.value.startswith("media_"):
            return None
        state = await self.echo_player.state()
        log.debug("music on the Echo: %s", state)
        if music_answers(state, turn.output.voiced, intent):
            return self.echo_player
        if music_answers(self.music.state, turn.output.voiced, intent):
            return self.music
        return None

    async def _watch_health(self) -> None:
        self.health.echo_down(time.monotonic())  # until the first connection
        while True:
            self._beat()
            await asyncio.sleep(HEALTH_CHECK_SECONDS)
            await self.health.check(time.monotonic())

    def _note_time_off(self) -> None:
        """The heartbeat's age is how long the bridge did not run: a server that was off counts as an outage too."""
        try:
            last = float(self.heartbeat.read_text())
        except (OSError, ValueError):
            return
        self.health.was_off(time.time() - last, time.monotonic())

    def _beat(self) -> None:
        try:
            self.heartbeat.parent.mkdir(parents=True, exist_ok=True)
            self.heartbeat.write_text(f"{time.time():.0f}")
        except OSError as error:
            log.debug("could not write the heartbeat: %s", error)

    async def _say_alert(self, text: str) -> bool:
        self.add_notice(text)
        return True

    def done_by_speaker(self, action: tuple) -> bool:
        """Muse heard the speaker's own command ("sube el volumen") and does it too with its tool: once is enough."""
        turn = self.finishing or self.turn
        return (turn is not None and (turn is self.finishing or turn.active)
                and action in turn.done_by_speaker)

    def muse_did(self, action: tuple) -> None:
        turn = self._call_acting()
        if turn is not None:
            turn.done_by_muse[action] = time.monotonic()

    def acted_silently(self) -> None:
        """Muse did something plain to see or hear (a light, the volume): as with Alexa, the speaker says "Vale" and
        nothing else. Outside a conversation the call closes right after it, as Alexa's does: whatever else Muse was
        asked it still does, unheard ("baja el volumen y pon un temporizador" sets the timer)."""
        turn = self._call_acting()
        if turn is None:
            return  # asked from the phone, or a slow action of a call already over: nothing to keep quiet
        log.info("silent action: Muse's answer is left out")
        turn.output.drop_held()
        if turn.drain_pending:
            self._drain(turn)
        turn.output.flush()
        turn.output.muted = True
        turn.muted_at = time.monotonic()
        if turn.acknowledged is None:
            turn.acknowledged = asyncio.get_running_loop().create_task(self._say_done(turn))
        if not turn.state.conversation:
            turn.closed_by_action = True
            turn.state.close()
            self._advance(turn)

    def _release_held(self, turn: Turn) -> None:
        turn.deciding = ""
        if not turn.active:
            turn.output.drop_held()
        elif turn.output.holding:
            log.debug("Muse's held answer let go (%.1f s)", turn.output.held_seconds)
            turn.output.release()
        if turn.drain_pending:
            self._drain(turn)

    def let_muse_answer(self) -> None:
        """An action is done or failed and Muse has to say so: what it said before is left out, what follows heard."""
        turn = self._call_acting()
        if turn is None:
            return
        turn.unmute_next = turn.output.muted  # after a silent action too ("apaga la luz y pon un temporizador"):
        # heard again from its next reply, not from the middle of the one muted
        turn.output.forget_held()  # and the rest of that reply, still on its way ("...el temporizador"), too
        turn.deciding = ""  # its words no longer decide whether it plays
        turn.answering = True  # its next reply is the answer: live, not held

    def action_failed(self, error: Exception) -> None:
        """Muse tells what went wrong if its call can still be heard; if it already closed (after a "Vale"), the
        speaker tells it at the next call instead of losing it."""
        turn = self._call_acting()
        if turn is not None and not turn.state.closing:
            self.let_muse_answer()
        elif time.monotonic() - self.call_ended_at < LATE_ACTION_SECONDS or self.turn_active():
            # Only the speaker's own reasons are said (ValueError, in Spanish); anything else is too technical.
            reason = str(error).rstrip(".") if isinstance(error, ValueError) else ""
            self.add_notice(f"No se pudo hacer lo último que pediste: {reason}." if reason
                            else "No se pudo hacer lo último que pediste.")

    def _call_acting(self) -> Turn | None:
        """The call an action came from: one where Muse is at work. A slow action of a call already over must not
        mute or close the next one."""
        turn = self.turn
        if turn is None or not turn.active or turn.call is None or not turn.state.working:
            return None
        return turn

    async def _say_done(self, turn: Turn) -> bool:
        return await self._say(turn, DONE_PHRASE)

    async def _say(self, turn: Turn, text: str) -> bool:
        """True once said in the turn; False with no voice right now, and the closing sound says it instead."""
        try:
            spoken = await self.phrases.get(text)
            if spoken is None or not turn.active:
                return False
            await asyncio.sleep(turn.output.play(*spoken))
            return True
        except Exception as error:  # the turn must still end on its error event
            log.warning("could not say %r: %s", text, error)
            return False

    def add_notice(self, text: str) -> None:
        self.announcer.prepare_text(text)  # said at the end of the next call: ready by then
        if text not in self.notices:
            self.notices.append(text)
            self._save_notices()
        self._update_ring()

    def _update_ring(self) -> None:
        """An amber breath on the ring while notices wait, as a stock Echo's notifications: seen, never heard."""
        try:
            task = asyncio.get_running_loop().create_task(self.ring.show(bool(self.notices)))
        except RuntimeError:  # not serving yet: the Echo's connection sets the ring
            return
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    def _load_notices(self) -> list[str]:
        try:
            notices = json.loads(self.notices_file.read_text())
        except (OSError, ValueError):
            return []
        return [text for text in notices if isinstance(text, str)] if isinstance(notices, list) else []

    def _save_notices(self) -> None:
        try:
            self.notices_file.write_text(json.dumps(self.notices, ensure_ascii=False))
        except OSError as error:
            log.warning("could not keep the notices: %s", error)

    async def _serve_echo(self) -> None:
        reader, writer = await asyncio.open_connection(self.settings.echo_host, self.settings.echo_port)
        log.info("connected to the Echo at %s", self.settings.echo_host)
        self.health.echo_up(time.monotonic())
        writer.write(encode_event("run-satellite"))
        await writer.drain()
        self.writer = writer
        asyncio.create_task(self._prewarm())
        asyncio.create_task(self._guard_echo(writer.get_extra_info("sockname")[0]))
        self.ring.forget()  # a restarted Echo has lost it
        self._wake_fed_chunk = -1  # the wake word models start afresh: what they hold is from before the link fell
        self._update_ring()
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
            self.writer = None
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
        except ValueError as error:  # which Muse to call: its message names what to set, without any token
            log.error("Muse not ready: %s", error)
        except Exception as error:
            log.warning("Muse not ready yet (%s)", type(error).__name__)

    # --- the microphone ------------------------------------------------------------------------

    def _on_microphone(self, pcm16k: bytes, writer: asyncio.StreamWriter) -> None:
        self._mic_chunks += 1
        if self.injected:
            pcm16k, self.injected[:len(pcm16k)] = bytes(self.injected[:len(pcm16k)]).ljust(len(pcm16k), b"\0"), b""
        if self.finishing is not None:
            self.finishing.queue_audio(bytes(len(pcm16k)))  # keeps Muse's call going, with nothing of the room in it
        turn = self.turn if self.turn is not None and self.turn.active else None
        if turn is None:
            if self.announcer.ringing or time.monotonic() < self._ring_reply_until:
                self._while_ringing(pcm16k)
                return
            self.ring_commands = None
            self.activity.learn_background(pcm16k)
            if self._maybe_record(pcm16k):
                return  # recording wake word samples: no calls meanwhile
            self.wake_gate.feed(self.activity.is_speech(pcm16k), len(pcm16k) / 32000)
            self.pre_roll.feed(pcm16k)
            if self.shadow is not None:
                self.shadow.feed(pcm16k)
            if self._heard_wake_word(pcm16k):
                # Said again right after being ignored, it is a call over a noisy room (a TV), not chat.
                repeated = time.monotonic() - self._wake_ignored_at < WAKE_RETRY_SECONDS
                if self.wake_gate.allows() or self._forced_wake or repeated:
                    self._start_turn(writer)
                else:
                    self._wake_ignored_at = time.monotonic()
                    log.info("wake word ignored: said in the middle of talking")
            return
        speech = self.activity.is_speech(pcm16k)
        if turn.state.speaking and self._heard_wake_word(pcm16k):
            asyncio.create_task(self._interrupt(turn, keep_listening=True))
            return
        if speech:
            turn.heard_voice()
        # Muse's voice in the microphone, not its reply started: a held back one is silent, and a request's last word
        # («…de la pasta» heard as «basta») may come out of Vosk just after Muse starts
        text = turn.commands.feed(pcm16k, alone=not turn.muse_audible())
        if text is not None:
            asyncio.create_task(self._handle_phrase(turn, text))
        turn.queue_audio(pcm16k)

    def _while_ringing(self, pcm16k: bytes) -> None:
        """As on Alexa: the wake word silences a timer or alarm and listens a moment for "para" or "pospón";
        either also works on its own while it rings."""
        if self.announcer.ringing and self._heard_wake_word(pcm16k):
            self.announcer.stop_ringing()
            self._ring_reply_until = time.monotonic() + RING_REPLY_SECONDS
            return
        if self.ring_commands is None:
            self.ring_commands = self.commands.stream(RING_VOCABULARY, lenient=True)
        text = self.ring_commands.feed(pcm16k)
        if not text:
            return
        minutes = snooze_minutes(text)
        if minutes is not None:
            self.announcer.snooze(minutes)
        elif classify(text) in (Intent.STOP, Intent.GOODBYE):
            self.announcer.stop_ringing()
        else:
            return
        log.info("while ringing heard %r", text)
        self._ring_reply_until = 0.0

    def _maybe_record(self, pcm16k: bytes) -> bool:
        if not self.recording_flag.exists():
            return False
        utterance = self.idle_segmenter.feed(pcm16k, self.activity.is_speech(pcm16k))
        if utterance is None:
            return True
        RECORDINGS_DIR.mkdir(exist_ok=True)
        path = RECORDINGS_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{len(utterance)}.wav"
        with wave.open(str(path), "wb") as clip:
            clip.setnchannels(1)
            clip.setsampwidth(2)
            clip.setframerate(16000)
            clip.writeframes(utterance)
        log.info("recorded %s (%d so far)", path.name, len(list(RECORDINGS_DIR.glob("*.wav"))))
        return True

    def _heard_wake_word(self, pcm16k: bytes) -> bool:
        if self.wake_flag.exists():
            self.wake_flag.unlink(missing_ok=True)
            log.info("wake from %s", self.wake_flag)
            self._forced_wake = True
            if self.inject_file.exists():
                self.injected += self.inject_file.read_bytes()
                self.inject_file.unlink()
            return True
        self._forced_wake = False
        if self._mic_chunks - self._wake_fed_chunk > 1:  # some audio went unheard by them: start afresh
            self.detector.reset()
            if self.second is not None:
                self.second.reset()
        self._wake_fed_chunk = self._mic_chunks
        heard = self.detector.feed(pcm16k)
        own = self.second is not None and self.second.feed(pcm16k)  # fed even when "Hey Muse" fires: no gap in it
        if own and not heard:
            self.second.reset()
            log.info("own wake word heard (score %.2f)", self.second.last_score)
            self._own_wake = True
            return True
        if not heard:
            return False
        self.detector.reset()
        if self.second is not None:
            self.second.reset()
        self._own_wake = False
        log.info("wake word heard")
        return True

    async def _handle_phrase(self, turn: Turn, text: str) -> None:
        """Short phrases meant for the speaker itself: stop, goodbye, volume, conversation mode."""
        intent = classify(text)
        # Not over Muse's voice: «no he podido encender la bombilla» or «¿apago el techo?», its last words, come out
        # as «enciende la bombilla», «apaga el techo»
        power = home_power(text, self.device_names) if intent is Intent.NONE and not turn.muse_audible() else None
        if text:
            log.info("heard %r -> %s", text, "power" if power else intent.value)
        if (intent is Intent.NONE and power is None) or not turn.active:
            return
        if turn.echoes_muse(text):
            log.info("%r was Muse's own voice: ignored", text)
            return
        if not turn.state.speaking and not turn.state.working:
            # Said while asking for something: "baja el volumen y pon un temporizador" goes on after a pause, and
            # then it is all for Muse. While Muse talks, "para" acts at once.
            heard_at = time.monotonic()
            await asyncio.sleep(COMMAND_SETTLE_SECONDS)
            if turn.last_voice is not None and turn.last_voice > heard_at:
                log.info("%r was part of a longer request: left to Muse", text)
                return
            if not turn.active:
                return
        if power is not None:
            await self._switch(turn, *power)
            return
        player = await self._music_for(turn, intent)
        if player is not None:
            log.info("speaker command: %s (music)", intent.value)
            await self._control_music(turn, intent, player)
            return
        if intent.value.startswith("media_"):
            log.info("no music playing: %r left to Muse", text)
            return
        log.info("speaker command: %s", intent.value)
        if intent is Intent.STOP:
            await self._interrupt(turn, keep_listening=False)
        elif intent is Intent.GOODBYE:
            turn.closed_by_action = True  # Muse answers it ("De nada"): hung up on, it would send that to the phone
            turn.state.close()
            self._advance(turn)
        elif intent in (Intent.LOUDER, Intent.QUIETER):
            action = ("volume", 1 if intent is Intent.LOUDER else -1)
            if time.monotonic() - turn.done_by_muse.get(action, -SAME_ACTION_SECONDS) < SAME_ACTION_SECONDS:
                log.info("Muse changed the volume already")
                return
            turn.done_by_speaker.add(action)
            await self._interrupt(turn, keep_listening=False)
            try:
                await self.change_volume(VOLUME_STEPS if intent is Intent.LOUDER else -VOLUME_STEPS)
            except (OSError, asyncio.TimeoutError) as error:
                log.warning("volume change failed: %s", str(error) or "adb did not answer in time")
                await self.announcer.say(NO_ADB_PHRASE, urgent=True)
        elif intent is Intent.PAIRING:
            await self._interrupt(turn, keep_listening=False)
            self.start_pairing()
        elif intent is Intent.CONVERSATION:
            turn.state.start_conversation()
            if turn.deadline is not None:  # heard late, after the follow-up window had started
                turn.listen(self.settings.conversation_seconds)

    async def _switch(self, turn: Turn, on: bool, name: str) -> None:
        """«Enciende la bombilla»: done here and answered with "Vale", as Alexa does; Muse, which heard it too,
        finishes unheard and is kept from doing it again."""
        action = ("home",)  # as control.same_action: by any name
        if turn.speaker_closed:
            return  # said twice: the first is being done
        if time.monotonic() - turn.done_by_muse.get(action, -SAME_ACTION_SECONDS) < SAME_ACTION_SECONDS:
            log.info("Muse switched %s already", name)
            return
        log.info("speaker command: %s %s", "on" if on else "off", name)
        turn.done_by_speaker.add(action)
        turn.acknowledged = asyncio.get_running_loop().create_task(self._switch_then_say(turn, on, name))
        await self._interrupt(turn, keep_listening=False)

    async def _switch_then_say(self, turn: Turn, on: bool, name: str) -> bool:
        """True once the answer has played: "Vale", or what went wrong."""
        try:
            await asyncio.wait_for(self.home.power(name, on), HOME_SECONDS)
        except HomeError as error:
            log.warning("switching %s failed: %s", name, error)
        except Exception as error:
            log.warning("switching %s failed: %s", name, type(error).__name__)
        else:
            return await self._say_done(turn)
        return await self._say(turn, NO_HOME_PHRASE)

    async def _interrupt(self, turn: Turn, *, keep_listening: bool) -> None:
        """Cut Muse off: the wake word mid-reply asks something new, a stop word ends the turn."""
        if keep_listening:
            turn.show_listening()  # before the audio-stop: no wake sound over the cut
        turn.output.flush()
        turn.output.drop_held()  # and nothing more is held back: what Muse says next is heard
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
            turn.listen(self.settings.conversation_seconds if turn.state.conversation
                        else self.settings.follow_up_seconds)
        else:
            # Muse heard it too, and may be answering it ("¿El qué?"): from now on unheard, and the call is let finish
            turn.closed_by_action = turn.speaker_closed = True
            turn.output.muted = True
            turn.muted_at = time.monotonic()
            turn.state.close()
            turn.deadline = time.monotonic()

    # --- one turn ------------------------------------------------------------------------------

    def _start_turn(self, writer: asyncio.StreamWriter) -> None:
        previous = self.finishing
        if previous is not None:
            previous.let_go = True  # a new call: the last one is not waited for any more
        turn = Turn(writer)
        turn.commands = self.commands.stream(turn_vocabulary(self.device_names))
        turn.wake_audio = b"" if self._forced_wake else self.pre_roll.snapshot()
        turn.own_wake, self._own_wake = self._own_wake and not self._forced_wake, False
        turn.send("detection", {"name": "wake_word"})
        turn.listen(self.settings.follow_up_seconds)
        self.turn = turn
        turn.task = asyncio.create_task(self._run_turn(turn, previous))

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
            turn.end_now()
        elif turn.deadline is None:
            window = (self.settings.conversation_seconds if turn.state.conversation
                      else self.settings.follow_up_seconds)
            turn.listen(window)
            turn.show_listening()

    def _on_muse_event(self, turn: Turn, event) -> None:
        if isinstance(event, ResponseStarted):
            log.debug("Muse starts a reply")
            if turn.output.muted and not turn.finishing and not turn.speaker_closed and (
                    turn.unmute_next or turn.last_voice is not None and turn.last_voice > turn.muted_at):
                turn.output.muted = turn.unmute_next = False  # Muse's to tell, or the answer to what was said next
            if turn.output.holding:
                # Another reply: the one held was only "voy a mirarlo", this one may be the answer.
                if turn.output.held_seconds:
                    log.info("left out what Muse said before its answer (%.1f s)", turn.output.held_seconds)
                turn.output.drop_held()
                if turn.drain_pending:
                    turn.drain_pending = False
                    turn.state.reply_played()
            if not turn.answering:
                turn.output.hold()
                turn.deciding = " "
            turn.state.reply_started()
            turn.muse_words("", new=True)
            turn.hold()
            if turn.ring != "speaking":  # back to back with the last reply: it is still on the ring
                turn.show_thinking()  # then speaking once the audio starts
        elif isinstance(event, TranscriptDelta):
            turn.muse_words(event.text)
            self._tell_announcement(turn, event.text)
        elif isinstance(event, TranscriptDone):
            turn.muse_words(event.text, whole=True)
            self._tell_announcement(turn, event.text, whole=True)
            log.debug("Muse said: %s", event.text)
            turn.state.reply_text(event.text)
        elif isinstance(event, Working):
            log.info("Muse %s", "working" if event.working else "done working")
            turn.state.working_changed(event.working)
            if event.working:
                turn.hold()
                if not turn.state.speaking:
                    turn.show_thinking()
            else:
                turn.answering = False
                self._release_held(turn)  # what it said last is the answer
                self._advance(turn)
        elif isinstance(event, ResponseDone):
            if turn.output.holding and not turn.state.working:
                self._release_held(turn)  # no work follows it: whatever it said is the answer
            if turn.output.holding:
                turn.drain_pending = True  # it has not played yet: over once it is let go and heard, or dropped
            else:
                self._drain(turn)

    def _tell_announcement(self, turn: Turn, text: str, whole: bool = False) -> None:
        if not turn.deciding:
            return
        turn.deciding = text if whole else turn.deciding + text
        verdict = announces(turn.deciding)
        if verdict is True and turn.state.working:
            log.info("Muse announces what it is about to do: held back")
            turn.deciding = ""
        elif verdict is not None or whole:  # an answer, or nothing to act on: heard now
            self._release_held(turn)

    def _drain(self, turn: Turn) -> None:
        turn.drain_pending = False
        asyncio.get_running_loop().create_task(turn.output.end_when_drained(on_drained=lambda: self._played(turn)))

    def _played(self, turn: Turn) -> None:
        turn.state.reply_played()
        self._advance(turn)

    async def _run_turn(self, turn: Turn, previous: Turn | None = None) -> None:
        reason = "error"
        if previous is not None and previous.task is not None:
            # Hung up first: two calls at once in the same chat are not something Muse is known to take.
            await asyncio.wait({previous.task}, timeout=LET_GO_SECONDS)
        try:
            session = await self.muse.ensure()
            self.health.muse_ok()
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
        except asyncio.CancelledError:
            reason = "echo_lost"  # the Echo link went: nothing more can be played
            raise
        except Exception as error:
            log.exception("voice call failed: %s", type(error).__name__)
            if turn.call is not None and turn.call.thread_id and turn.call.session_id is None:
                self.muse.chat_failed()  # refused before Muse took it: maybe the speaker's chat
            self.health.muse_failed()
            await self.muse.close()
        finally:
            if turn.call is not None and turn.call.session_id is not None:
                self.muse.chat_worked()
            if not turn.finishing:  # one that finished unheard was over on the Echo already
                self.call_ended_at = time.monotonic()
                turn.output.end()
                if reason != "echo_lost" and not turn.writer.is_closing():
                    await self._end_on_the_echo(turn, reason)
                log.info("turn ended: %s", reason)
            self._keep_if_false_wake(turn)
            self._keep_own_wake(turn)

    def _keep_own_wake(self, turn: Turn) -> None:
        if self.own_clips is None or not turn.own_wake or not turn.wake_audio:
            return
        spoke = turn.last_voice is not None
        path = self.own_clips.keep(turn.wake_audio, spoke)
        if path is not None:
            log.info("own wake word clip kept as %s: %s", "positive" if spoke else "negative", path.name)

    def _keep_if_false_wake(self, turn: Turn) -> None:
        """Nobody spoke after the wake word and Muse said nothing: most likely the detector misfired."""
        if self.false_wakes is None or turn.last_voice is not None or turn.state.last_reply:
            return
        path = self.false_wakes.save(turn.wake_audio)
        if path is not None:
            log.info("kept a likely false wake: %s", path.name)

    async def _end_on_the_echo(self, turn: Turn, reason: str) -> None:
        # Under duplex the Echo treats any audio-stop as "the request goes on": only this error ends its turn,
        # so it always comes last, once the closing sound (or the failure message) has played.
        failure = await self.phrases.get(FAILURE_PHRASE) if reason == "error" else None
        if failure is not None:
            await asyncio.sleep(turn.output.play(*failure) + CHIME_SECONDS)
        else:
            acknowledged = turn.acknowledged is not None and await turn.acknowledged
            await self._say_notices(turn)
            if not acknowledged:  # after "Vale." the call is plainly over
                turn.output.play(closing_chime())
                await asyncio.sleep(CHIME_SECONDS)
        turn.send("error", {"code": "stt-no-text-recognized", "text": reason})
        turn.over_on_the_echo.set()

    async def _until_over_on_the_echo(self, turn: Turn) -> None:
        """Until the turn's closing sound has played, not until Muse has finished in its call, unheard."""
        if turn.task is None or turn.task.done():
            return
        over = asyncio.ensure_future(turn.over_on_the_echo.wait())
        try:
            await asyncio.wait({turn.task, over}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            over.cancel()

    async def _say_notices(self, turn: Turn) -> None:
        """What went wrong while nobody was listening, told once the owner calls again."""
        while self.notices:
            text = self.notices.pop(0)
            spoken = await self.phrases.get(text)
            if spoken is None:
                self.notices.insert(0, text)  # no voice right now: next call
                return
            log.info("notice said: %s", text)
            self._save_notices()
            await asyncio.sleep(turn.output.play(*spoken))
        self._update_ring()

    async def _finish_unheard(self, turn: Turn, running: asyncio.Task) -> str:
        """After "Vale", a goodbye or the speaker's own command the Echo is free at once, while Muse's call stays open,
        unheard, until Muse is done: so its answer stays in the call instead of reaching the phone as a notification."""
        turn.output.end()
        turn.output.muted = True  # from now on, closing sound included: whatever Muse says stays in the call
        turn.muted_at = turn.muted_at or time.monotonic()
        await self._end_on_the_echo(turn, "closed")
        turn.finishing = True
        self.finishing = turn
        self.call_ended_at = time.monotonic()
        log.info("turn ended: closed (Muse finishing unheard)")
        started = time.monotonic()
        limit = started + FINISH_UNHEARD_SECONDS
        try:
            while (not running.done() and not turn.let_go and time.monotonic() < limit
                   and (turn.state.working or turn.state.speaking or time.monotonic() < started + MUSE_STARTS_SECONDS)):
                await asyncio.wait({running}, timeout=0.1)
        finally:
            if self.finishing is turn:
                self.finishing = None
        if not running.done():
            _note_cut_while_working(turn)
            running.cancel()
        result = (await asyncio.gather(running, return_exceptions=True))[0]
        if isinstance(result, Exception):
            log.warning("Muse's call failed while it finished unheard: %s", type(result).__name__)
        return "closed"

    async def _until_closed(self, turn: Turn, running: asyncio.Task) -> str:
        while not running.done():
            now = time.monotonic()
            if turn.deadline is not None and now >= turn.deadline:
                if turn.closed_by_action:  # the Echo is free at once, whether Muse has started on it yet or not
                    return await self._finish_unheard(turn, running)
                _note_cut_while_working(turn)
                running.cancel()  # VoiceCall still sends its end-call while cancelled
                await asyncio.gather(running, return_exceptions=True)
                if turn.last_voice is not None and not turn.state.closing:
                    log.info("closing %.1f s after the last voice", now - turn.last_voice)
                return "closed" if turn.state.closing else "turn_done"
            await asyncio.wait({running}, timeout=0.1)
        return running.result()
