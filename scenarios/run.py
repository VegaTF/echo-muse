"""End-to-end scenarios of a turn, with a fake Echo and a fake Muse. Run: python -m scenarios.run [name...]"""
import asyncio

from echo_muse.false_wakes import FalseWakeLog
from echo_muse.media import Music
import json
import logging
import sys
import tempfile
import time
from pathlib import Path

from echo_muse.bridge import Bridge
from echo_muse.config import PROJECT_ROOT, Settings
from echo_muse.false_wakes import FalseWakeLog

from .harness import FakeAlexa, FakeDetector, FakeEcho, FakeMuse, Reply, speech_clip

FOLLOW_UP = 5.0
CONVERSATION = 15.0


class Scenario:
    def __init__(self, replies: list[Reply]) -> None:
        self.echo = FakeEcho()
        self.muse = FakeMuse(list(replies))
        self.failures: list[str] = []

    async def __aenter__(self):
        await self.echo.start()
        self.tmp = Path(tempfile.mkdtemp())
        settings = Settings("127.0.0.1", self.echo.port, "test", "default",
                            PROJECT_ROOT / "build/wakeword/libmuse_wakeword.so", FOLLOW_UP, CONVERSATION, 180,
                            quiet_hours="", state_dir=self.tmp, echo_adb="",
                            control_socket=self.tmp / "control.sock", panel_port=0)  # never the live panel's port
        self.bridge = Bridge(settings, self.muse)
        self.bridge.detector = FakeDetector()
        self.alexa = self.bridge.home.alexa = FakeAlexa()
        self.muse.act = self.control
        self.task = asyncio.create_task(self.bridge.serve_forever())
        await asyncio.sleep(1.5)  # connected, background learnt
        return self

    async def __aexit__(self, *exc):
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)
        self.echo.server.close()

    async def wake(self, then_say: str | None = None) -> None:
        self.bridge.detector.armed = True
        await asyncio.sleep(0.1)
        if then_say:
            await self.say(then_say)

    async def say(self, text: str) -> None:
        await asyncio.sleep(self.echo.say(text))

    async def until_closed(self, limit: float) -> float | None:
        """Seconds until the turn ended (error event and back to idle), or None."""
        start = time.monotonic()
        while time.monotonic() - start < limit:
            turn = self.bridge.turn
            ended = self.echo.events("error") and self.echo.events("error")[-1] >= self.echo.events("detection")[-1]
            if turn is not None and not turn.active and ended:
                return round(time.monotonic() - start, 1)
            await asyncio.sleep(0.1)
        return None

    async def control(self, **request) -> dict:
        reader, writer = await asyncio.open_unix_connection(str(self.tmp / "control.sock"))
        writer.write((json.dumps(request) + "\n").encode())
        await writer.drain()
        answer = json.loads(await reader.readline())
        writer.close()
        return answer

    def playbacks_since(self, at: float) -> int:
        return len([t for t in self.echo.events("audio-start") if t >= at])

    def check(self, condition: bool, message: str) -> None:
        if not condition:
            self.failures.append(message)

    def check_clean_close(self) -> None:
        log = [kind for _, kind, _ in self.echo.log]
        self.check(log[-1:] == ["error"], f"the last event should end the Echo's turn, got {log[-4:]}")
        self.check(self.echo.state == "idle", f"ring should be off at the end, is {self.echo.state}")
        self.check(any(abs(p - 0.27) < 0.15 for p in self.echo.played[-1:]),
                   f"closing chime should play last, playbacks {self.echo.played}")


async def silence_after_wake(s: Scenario) -> None:
    await s.wake()
    closed = await s.until_closed(9)
    s.check(closed is not None and 4.5 <= closed <= 6.5, f"should close ~5 s after the wake word, closed at {closed}")
    s.check_clean_close()


async def long_talk_is_never_cut(s: Scenario) -> None:
    s.muse.deaf = True  # Muse waits for the user to finish
    await s.wake()
    s.echo.noise_level = 4000  # voice-level sound for 40 s
    await asyncio.sleep(40)
    s.check(s.bridge.turn is not None and s.bridge.turn.active, "the turn must stay open while the user talks")
    s.echo.noise_level = 60
    closed = await s.until_closed(12)
    s.check(closed is not None and closed <= 9, f"should close ~8 s after the user stops, closed after {closed}")
    s.check_clean_close()


async def quiet_after_wake_muse_hears_something(s: Scenario) -> None:
    s.muse.deaf = True
    await s.wake()
    closed = await s.until_closed(9)
    s.check(closed is not None and closed <= 6.5, f"should close ~5 s after the wake word, closed at {closed}")
    s.check_clean_close()


async def single_question(s: Scenario) -> None:
    await s.wake("¿Qué hora es?")
    closed = await s.until_closed(12)
    s.check(closed is not None and closed < 6, f"a plain answer should close right after it plays, closed at {closed}")
    s.check(s.muse.calls[0].turns == ["Son las cinco."], f"turns {s.muse.calls[0].turns}")
    s.check_clean_close()


async def question_back_waits_then_closes(s: Scenario) -> None:
    await s.wake("Pon una alarma")
    reply_end = None
    for _ in range(100):
        await asyncio.sleep(0.1)
        if s.echo.state == "listening" and s.muse.calls[0].turns:
            reply_end = time.monotonic()
            break
    s.check(reply_end is not None, "after a question back the ring should go to listening")
    s.check(s.echo.wake_sounds == 1, f"no extra wake sound for the follow-up, heard {s.echo.wake_sounds}")
    closed = await s.until_closed(10)
    s.check(closed is not None and 4 <= closed <= 6.5, f"should wait ~5 s for the answer, closed after {closed}")
    s.check_clean_close()


async def answer_to_question_back(s: Scenario) -> None:
    await s.wake("Pon una alarma")
    await asyncio.sleep(4.5)
    await s.say("A las siete")
    closed = await s.until_closed(12)
    s.check(s.muse.calls[0].turns == ["¿A qué hora?", "Alarma a las siete."], f"turns {s.muse.calls[0].turns}")
    s.check(closed is not None, "should close after the confirmation")
    s.check_clean_close()


async def working_keeps_turn_open(s: Scenario) -> None:
    await s.wake("¿Cuál es mi próximo turno?")
    await asyncio.sleep(4)
    s.check(s.bridge.turn.active, "the turn must stay open while Muse looks it up")
    s.check(s.echo.state == "listening" or s.echo.state == "thinking",
            f"ring should show thinking while Muse works, is {s.echo.state}")
    closed = await s.until_closed(15)
    s.check(s.muse.calls[0].turns == ["El lunes a las ocho."], f"turns {s.muse.calls[0].turns}")
    s.check(s.echo.wake_sounds == 1, f"no wake sound between the filler and the answer, heard {s.echo.wake_sounds}")
    s.check(closed is not None, "should close after the answer")
    s.check_clean_close()


async def conversation_mode(s: Scenario) -> None:
    await s.wake("Vamos a hablar")
    await asyncio.sleep(10)
    s.check(s.bridge.turn is not None and s.bridge.turn.active, "conversation mode must not close after 5 s")
    s.check(s.bridge.turn is not None and s.bridge.turn.state.conversation, "conversation mode was not recognised")
    await s.say("Hoy he trabajado mucho")
    await asyncio.sleep(9)
    s.check(s.bridge.turn.active, "a plain answer in conversation mode keeps listening")
    closed = await s.until_closed(20)
    s.check(closed is not None, "conversation mode closes after its silence")
    s.check_clean_close()


async def goodbye_closes(s: Scenario) -> None:
    await s.wake("Vamos a hablar")
    await asyncio.sleep(5)
    await s.say("Gracias, ya está")
    closed = await s.until_closed(10)
    s.check(closed is not None and closed < 7, f"a goodbye should close quickly, closed after {closed}")
    s.check_clean_close()
    await asyncio.sleep(3)
    s.check(not s.muse.calls[0].cut_while_working, "Muse's \"De nada\" should end in the call, not on the phone")


async def stop_word_cuts_reply(s: Scenario) -> None:
    await s.wake("Cuéntame un cuento")
    for _ in range(60):
        await asyncio.sleep(0.1)
        if s.echo.state == "speaking":
            break
    await asyncio.sleep(1)
    started = time.monotonic()
    await s.say("Para")
    closed = await s.until_closed(8)
    s.check(closed is not None, "'para' should cut the reply and close")
    if closed is not None:
        s.check(time.monotonic() - started < 4, f"'para' took {time.monotonic() - started:.1f} s to act")
    s.check(s.muse.calls[0].barged == 1, "Muse should be told to stop speaking")
    s.check_clean_close()


async def sentence_with_para_does_not_stop(s: Scenario) -> None:
    await s.wake("Pon una alarma")
    await asyncio.sleep(4.5)
    await s.say("Para mañana a las siete")
    await asyncio.sleep(1)
    s.check(not s.bridge.turn.state.closing, "a request that starts with 'para' must not stop the turn")
    closed = await s.until_closed(12)
    s.check(s.muse.calls[0].turns == ["¿A qué hora?", "Alarma a las siete."], f"turns {s.muse.calls[0].turns}")
    s.check_clean_close()


async def para_inside_a_sentence_does_not_stop(s: Scenario) -> None:
    await s.wake("Pon una alarma")
    await asyncio.sleep(4.5)
    await s.say("Pero es para hoy")
    await asyncio.sleep(1)
    s.check(not s.bridge.turn.state.closing, "'para' inside a sentence must not stop the turn")
    await s.until_closed(12)
    s.check(s.muse.calls[0].turns == ["¿A qué hora?", "Alarma a las siete."], f"turns {s.muse.calls[0].turns}")
    s.check_clean_close()


async def esta_in_a_question_does_not_close(s: Scenario) -> None:
    await s.wake("Pon una alarma")
    await asyncio.sleep(4.5)
    await s.say("¿Está puesto el recordatorio?")
    await asyncio.sleep(1)
    s.check(not s.bridge.turn.state.closing, "a question with 'está' must not be taken as a goodbye")
    await s.until_closed(12)
    s.check(s.muse.calls[0].turns == ["¿A qué hora?", "Alarma a las siete."], f"turns {s.muse.calls[0].turns}")
    s.check_clean_close()


async def muses_own_para_does_not_stop_it(s: Scenario) -> None:
    """Muse's "...para ti" heard back through the microphone is its own voice, not the user's "para"."""
    await s.wake("¿Qué tiempo hace hoy?")
    for _ in range(60):
        await asyncio.sleep(0.1)
        if s.echo.state == "speaking":
            break
    await asyncio.sleep(1.2)  # its last words still in the room as it ends
    await s.say("Para")
    await s.until_closed(12)
    s.check(s.muse.calls[0].barged == 0, "Muse's own words should not cut it")
    s.check(any(seconds > 2.5 for seconds in s.echo.played), f"the answer should play whole, playbacks {s.echo.played}")


async def long_answer_while_working_is_not_delayed(s: Scenario) -> None:
    """A long answer is no "voy a mirarlo": it plays as it comes, not once Muse is done."""
    await s.wake("¿Qué tengo esta semana?")
    started = time.monotonic()
    for _ in range(100):
        await asyncio.sleep(0.1)
        if s.echo.state == "speaking":
            break
    waited = time.monotonic() - started
    s.check(waited < 7.5, f"the answer should start a preamble's length after Muse does, started after {waited:.1f} s")
    await s.until_closed(20)


async def held_answer_is_heard_whole(s: Scenario) -> None:
    """The answer held while Muse worked plays whole: its "nada" heard back is Muse's voice, not a goodbye."""
    await s.wake("¿Qué tengo mañana?")
    for _ in range(100):
        await asyncio.sleep(0.1)
        if s.echo.state == "speaking":
            break
    await asyncio.sleep(0.8)
    await s.say("Nada")
    await s.until_closed(15)
    s.check(any(seconds > 2.5 for seconds in s.echo.played), f"the answer should play whole, playbacks {s.echo.played}")


async def stop_while_working(s: Scenario) -> None:
    await s.wake("¿Cuál es mi próximo turno?")
    await asyncio.sleep(3.5)
    await s.say("Déjalo")
    closed = await s.until_closed(6)
    s.check(closed is not None, "'déjalo' while Muse looks something up should close")
    s.check_clean_close()


async def filler_then_answer_back_to_back(s: Scenario) -> None:
    await s.wake("¿Cuál es mi próximo turno?")
    closed = await s.until_closed(15)
    s.check(s.echo.wake_sounds == 1, f"no wake sound between two replies, heard {s.echo.wake_sounds}")
    s.check(closed is not None, "should close after the answer")
    s.check_clean_close()


async def wake_word_barges_in(s: Scenario) -> None:
    await s.wake("Cuéntame un cuento")
    for _ in range(60):
        await asyncio.sleep(0.1)
        if s.echo.state == "speaking":
            break
    await asyncio.sleep(1)
    await s.wake("¿Qué hora es?")
    await asyncio.sleep(0.5)
    closed = await s.until_closed(15)
    s.check(s.muse.calls[0].barged == 1, "the wake word during a reply should cut it")
    s.check(s.muse.calls[0].turns[-1:] == ["Son las cinco."], f"the new question should be answered, turns {s.muse.calls[0].turns}")
    s.check(s.echo.wake_sounds == 1, f"no wake sound over the cut, heard {s.echo.wake_sounds}")
    s.check(closed is not None, "should close after the new answer")
    s.check_clean_close()


async def echo_drops_mid_reply(s: Scenario) -> None:
    await s.wake("Cuéntame un cuento")
    await asyncio.sleep(4)
    await s.echo.drop()
    await asyncio.sleep(1)
    s.check(not s.bridge.turn.active, "the turn should end with the Echo link")
    s.check(s.muse.calls[0].ended, "the Muse call should end with the Echo link")


async def echo_restarts(s: Scenario) -> None:
    await s.echo.drop()
    await asyncio.sleep(5)
    await s.wake("¿Qué hora es?")
    closed = await s.until_closed(12)
    s.check(closed is not None, "after the Echo reconnects a turn should work")


async def muse_unreachable_says_so(s: Scenario) -> None:
    async def down():
        raise ConnectionError("no network")
    s.muse.ensure = down
    await s.wake()
    closed = await s.until_closed(12)
    s.check(closed is not None, "a failed call should end the turn")
    s.check(bool(s.echo.played) and s.echo.played[-1] > 1.5,
            f"the failure message should play instead of the chime, playbacks {s.echo.played}")
    s.check([kind for _, kind, _ in s.echo.log][-1:] == ["error"], "the Echo's turn should be ended last")


async def timer_rings_and_para_stops_it(s: Scenario) -> None:
    answer = await s.control(command="timer", duration="2s", label="pasta")
    s.check("timer" in answer.get("result", ""), f"timer not set: {answer}")
    await asyncio.sleep(4)
    s.check(s.bridge.announcer.ringing, "the timer should be ringing")
    await s.say("Para")
    await asyncio.sleep(2.5)
    s.check(not s.bridge.announcer.ringing, "'para' should silence the timer")
    quiet_from = s.echo.now()
    await asyncio.sleep(3)
    s.check(s.playbacks_since(quiet_from) == 0, "nothing should play after it was silenced")


async def wake_word_stops_ringing(s: Scenario) -> None:
    await s.control(command="timer", duration="1s")
    await asyncio.sleep(3)
    await s.wake()
    await asyncio.sleep(1)
    s.check(not s.bridge.announcer.ringing, "the wake word should silence the timer")
    s.check(not s.bridge.turn_active(), "silencing a timer starts no request")


async def timer_waits_for_the_turn(s: Scenario) -> None:
    await s.wake("Cuéntame un cuento")
    await s.control(command="timer", duration="1s")
    await asyncio.sleep(4)
    s.check(not s.bridge.announcer.ringing, "a timer must not ring over Muse")
    closed = await s.until_closed(15)
    await asyncio.sleep(2.5)
    s.check(closed is not None and s.bridge.announcer.ringing, "the timer should ring once the turn is over")
    s.bridge.announcer.stop_ringing()


async def timer_unattended_goes_quiet(s: Scenario) -> None:
    from echo_muse import announcer
    announcer.RING_SECONDS = 6
    try:
        await s.control(command="timer", duration="1s")
        await asyncio.sleep(12)
        s.check(not s.bridge.announcer.ringing, "an unattended timer should stop by itself")
    finally:
        announcer.RING_SECONDS = 60


async def alarms_list_and_cancel(s: Scenario) -> None:
    await s.control(command="timer", duration="10m", label="pasta")
    await s.control(command="alarm", time="07:30", label="levantarse")
    listed = (await s.control(command="list"))["result"]
    s.check(len(listed) == 2 and "pasta" in listed[0], f"list {listed}")
    s.check("1 cancelled" in (await s.control(command="cancel", which="pasta"))["result"], "cancel by name")
    s.check("error" in await s.control(command="timer", duration="mañana"), "a bad duration is refused")
    s.check("error" in await s.control(command="say", text=""), "empty text is refused")


async def announcement_plays_when_idle(s: Scenario) -> None:
    started = s.echo.now()
    answer = await s.control(command="say", text="La lavadora ha terminado.")
    s.check(answer.get("result") == "queued", f"say answered {answer}")
    await asyncio.sleep(5)
    s.check(s.playbacks_since(started) == 2, f"chime and speech should play, got {s.playbacks_since(started)}")
    s.check(s.echo.state == "idle", f"ring should be off after an announcement, is {s.echo.state}")


async def announcement_respects_quiet_hours(s: Scenario) -> None:
    from datetime import datetime, timedelta
    from echo_muse.policy import parse_quiet_hours
    now = datetime.now()
    s.bridge.announcer.quiet_hours = parse_quiet_hours(
        f"{(now - timedelta(hours=1)):%H:%M}-{(now + timedelta(hours=1)):%H:%M}")
    answer = await s.control(command="say", text="Hola")
    s.check("quiet" in answer.get("result", ""), f"should be refused at night: {answer}")
    answer = await s.control(command="say", text="Hola", urgent=True)
    s.check(answer.get("result") == "queued", f"urgent should pass: {answer}")


async def volume_by_voice(s: Scenario) -> None:
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Sube el volumen")
    closed = await s.until_closed(8)
    s.check(changes == [2], f"volume changes {changes}")
    s.check(closed is not None, "a volume command should end the turn")
    await asyncio.sleep(4)
    # Muse heard it too and starts its own "¿El qué?": hung up on, it would send that to the phone
    s.check(not s.muse.calls[0].cut_while_working, "Muse's call should be left to finish, unheard")
    s.check(len([seconds for seconds in s.echo.played if seconds > 0.4]) == 0,
            f"nothing of Muse should be heard, playbacks {s.echo.played}")


async def muse_slow_to_take_a_command_still_finishes(s: Scenario) -> None:
    """"Baja": the speaker lowers the volume before Muse has even started on it. The Echo is free at once, and Muse's
    call stays open long enough for its "¿El qué?" to end there, not on the phone."""
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Baja")
    closed = await s.until_closed(8)
    s.check(changes == [-2], f"volume changes {changes}")
    s.check(closed is not None and closed < 3.5, f"the Echo should be free at once, closed after {closed} s")
    await asyncio.sleep(6)
    call = s.muse.calls[0]
    s.check(call.answered == 1, "Muse should get to the end of its reply in the call")
    s.check(not call.cut_while_working, "Muse's call should not be cut while it works")
    s.check(len([seconds for seconds in s.echo.played if seconds > 0.4]) == 0,
            f"nothing of Muse should be heard, playbacks {s.echo.played}")


async def muse_answers_a_command_at_once(s: Scenario) -> None:
    """Muse starts on "baja" right as the speaker carries it out: still nothing of it is heard, and the ring stays
    out of it until the turn is over."""
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Baja")
    closed = await s.until_closed(8)
    s.check(changes == [-2], f"volume changes {changes}")
    s.check(closed is not None and closed < 3.5, f"the Echo should be free at once, closed after {closed} s")
    await asyncio.sleep(4)
    s.check(all(seconds <= 0.3 for seconds in s.echo.played), f"only the closing sound, playbacks {s.echo.played}")
    s.check(len(s.echo.events("detection")) == 1, "the ring should not light again after the command")
    s.check(not s.muse.calls[0].cut_while_working, "Muse's call should not be cut while it works")


async def muse_doing_the_command_too_is_ignored(s: Scenario) -> None:
    """Muse hears "sube el volumen" too and turns it up with its own tool, before the speaker or after: once."""
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Sube el volumen")
    await s.until_closed(8)
    await asyncio.sleep(4)
    s.check(changes == [2], f"volume changes {changes}")


async def volume_by_voice_after_muse_changed_it(s: Scenario) -> None:
    """In a conversation Muse lowered the volume for an earlier request: "baja" a while later still lowers it."""
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Vamos a hablar")
    await asyncio.sleep(4)
    await s.say("Pon la tele más baja")
    await asyncio.sleep(5)
    await s.say("Baja")
    await asyncio.sleep(4)
    s.check(changes == [-2, -2], f"volume changes {changes}")


async def action_needs_no_answer(s: Scenario) -> None:
    """As with Alexa: "apaga la luz" is done and the speaker says "Vale", never Muse's "Hecho, he apagado..."."""
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Enciende la lámpara del salón")
    closed = await s.until_closed(10)
    s.check(changes == [-2], f"the action should be done, volume changes {changes}")
    s.check(closed is not None and closed < 5, f"the call should close once the action is done, closed at {closed}")
    s.check(len(s.echo.played) == 1 and 0.3 < s.echo.played[0] < 1.5,
            f"only the speaker's short \"Vale\" should play, playbacks {s.echo.played}")
    log = [kind for _, kind, _ in s.echo.log]
    s.check(log[-1:] == ["error"] and s.echo.state == "idle", f"the turn should end cleanly, got {log[-4:]}")


async def own_wake_word_call_is_not_cut(s: Scenario) -> None:
    """Called with "oye mius": the "Hey Muse" detector, left with that audio, must not fire on it once Muse talks
    and cut the answer (an alarm before a nap was never heard)."""
    s.bridge.second = FakeDetector()
    s.bridge.second.armed = True
    await asyncio.sleep(0.1)
    await s.say("Pon una alarma a las cinco y cuarto")
    closed = await s.until_closed(15)
    s.check(s.muse.calls and s.muse.calls[0].barged == 0, "nothing should cut Muse's answer")
    s.check(len(s.muse.calls) == 1, f"one call, got {len(s.muse.calls)}")
    s.check(any(p > 1.5 for p in s.echo.played), f"the answer should be heard, playbacks {s.echo.played}")
    s.check(closed is not None, "the call should end")


async def room_talk_after_an_answer_is_no_request(s: Scenario) -> None:
    """Muse answers without a question and someone in the room (or the TV) talks right after: the call ends there,
    as Alexa's does. Kept open by that voice, Muse took it for a new request and answered the room."""
    await s.wake("Apaga el estante")
    for _ in range(150):
        if s.echo.state == "speaking":
            break
        await asyncio.sleep(0.1)
    await asyncio.sleep(0.8)  # the TV talks over the end of the answer and on after it
    await s.say("y entonces le dije que no venía a cenar porque tenía que trabajar hasta tarde otra vez")
    closed = await s.until_closed(20)
    s.check(closed is not None, "the call should end")
    s.check(len(s.echo.played) <= 2, f"only the answer and the closing sound should play, playbacks {s.echo.played}")
    s.check(s.muse.calls and s.muse.calls[0].answered == 1, f"Muse should answer once, answered "
            f"{s.muse.calls[0].answered if s.muse.calls else 0}")


async def command_word_in_a_request_heard_late(s: Scenario) -> None:
    """«¿Cuánto le queda al temporizador de la pasta?»: the speaker hears «basta» right after Muse has started its
    (held back) reply. Nothing of Muse sounds yet, so it is judged as any phrase: part of the request, not a stop."""
    await s.wake("¿Cuánto le queda al temporizador de la pasta?")
    closed = await s.until_closed(20)
    s.check(s.muse.calls and not s.muse.calls[0].cut_while_working, "Muse should not be cut off")
    s.check(any(p > 1.5 for p in s.echo.played), f"the answer should be heard, playbacks {s.echo.played}")
    s.check(closed is not None, "the call should end")


async def light_by_voice(s: Scenario) -> None:
    """«Enciende la bombilla»: the speaker switches it itself, by the name it knows from Alexa, and says "Vale";
    Muse, which may have heard something else («villano»), finishes unheard, and its own switch is not sent again."""
    await s.wake("Enciende la bombilla")
    closed = await s.until_closed(10)
    s.check(closed is not None and closed < 5, f"the call should close once it is switched, closed at {closed}")
    await asyncio.sleep(6)  # Muse's own tool arrives late
    s.check(s.alexa.sent == [("Bombilla", "turnOn")], f"switched once, sent {s.alexa.sent}")
    s.check(len(s.echo.played) == 1 and 0.3 < s.echo.played[0] < 1.5,
            f"only the speaker's \"Vale\" should play, playbacks {s.echo.played}")
    log = [kind for _, kind, _ in s.echo.log]
    s.check(log[-1:] == ["error"] and s.echo.state == "idle", f"the turn should end cleanly, got {log[-4:]}")
    call = s.muse.calls[0]
    s.check(call.ended and not call.cut_while_working, "Muse's call should end only once Muse is done")


async def light_by_muse_first_is_enough(s: Scenario) -> None:
    """Muse switches the bulb before the speaker gets to it: switched once."""
    await s.wake("Enciende la bombilla")
    await s.until_closed(10)
    await asyncio.sleep(4)
    s.check(s.alexa.sent == [("Bombilla", "turnOn")], f"switched once, sent {s.alexa.sent}")


async def light_muse_misheard_tells_nothing(s: Scenario) -> None:
    """Muse took the bulb's name for «villano» and its switch fails: the speaker switched it, so no "could not do
    what you asked" waits for the next call."""
    await s.wake("Enciende la bombilla")
    await s.until_closed(10)
    await asyncio.sleep(6)
    s.check(s.alexa.sent == [("Bombilla", "turnOn")], f"switched once, sent {s.alexa.sent}")
    s.check(not s.bridge.notices, f"nothing should be told later, notices {s.bridge.notices}")


async def light_alexa_slow_still_ends(s: Scenario) -> None:
    """Alexa does not answer: the turn ends in a few seconds with the reason, and the speaker can be called again."""
    s.alexa.seconds = 60
    await s.wake("Enciende la bombilla")
    closed = await s.until_closed(15)
    s.check(closed is not None and closed < 12, f"the turn should end soon, closed at {closed}")
    s.check(s.echo.played and s.echo.played[0] > 2.0, f"the reason should be said, playbacks {s.echo.played}")


async def light_unreachable_says_so(s: Scenario) -> None:
    """The bulb is unplugged: the speaker says what Alexa found, not "Vale"."""
    s.alexa.reachable = False
    await s.wake("Apaga la bombilla")
    closed = await s.until_closed(15)
    s.check(s.alexa.sent == [("Bombilla", "turnOff")], f"tried once, sent {s.alexa.sent}")
    s.check(closed is not None and s.echo.played and s.echo.played[0] > 2.0,
            f"the reason should be said instead of the closing chime, playbacks {s.echo.played}")
    log = [kind for _, kind, _ in s.echo.log]
    s.check(log[-1:] == ["error"] and s.echo.state == "idle", f"the turn should end cleanly, got {log[-4:]}")


async def light_offline_taken_by_alexa_says_so(s: Scenario) -> None:
    """Alexa takes the order for an unplugged bulb without a word, but finds it unreachable: no "Vale"."""
    s.alexa.reachable, s.alexa.refuses = False, False
    await s.wake("Apaga la bombilla")
    closed = await s.until_closed(15)
    s.check(closed is not None and s.echo.played and s.echo.played[0] > 2.0,
            f"the reason should be said instead of \"Vale\", playbacks {s.echo.played}")


async def muse_finishes_after_vale_in_its_call(s: Scenario) -> None:
    """After "Vale" the Echo is free at once, but Muse's call stays open, unheard, until Muse is done: hung up
    earlier, the real Muse sends its answer to the phone as a notification."""
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Enciende la lámpara del salón")
    closed = await s.until_closed(10)
    s.check(closed is not None and closed < 5, f"the Echo should be free right after \"Vale\", closed at {closed}")
    await asyncio.sleep(9)  # Muse answers 3 s after acting, for 3 s
    call = s.muse.calls[0]
    s.check(call.ended and not call.cut_while_working, "Muse's call should end only once Muse is done")
    s.check(len(s.echo.played) == 1, f"only \"Vale\" should be heard, playbacks {s.echo.played}")
    kinds = [kind for _, kind, _ in s.echo.log]
    after = kinds[len(kinds) - kinds[::-1].index("error"):]
    s.check(not after and s.echo.state == "idle", f"nothing should reach the Echo after it is over, got {after}")


async def wake_while_muse_finishes_starts_afresh(s: Scenario) -> None:
    """Called again while the last call finishes unheard: that one is let go and the new one is heard."""
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Enciende la lámpara del salón")
    await s.until_closed(10)
    await s.wake("¿Qué hora es?")
    await s.until_closed(15)
    s.check(len(s.muse.calls) == 2 and s.muse.calls[0].ended, "the call finishing should be let go")
    s.check(any(seconds > 1.5 for seconds in s.echo.played),
            f"the new call's answer should be heard, playbacks {s.echo.played}")


async def action_preamble_is_not_heard(s: Scenario) -> None:
    """Muse says "Intento encenderla" before acting: with the action done, only the speaker's "Vale" is heard."""
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Enciende la lámpara del salón")
    closed = await s.until_closed(10)
    s.check(changes == [-2], f"the action should be done, volume changes {changes}")
    s.check(len(s.echo.played) == 1 and 0.3 < s.echo.played[0] < 1.5,
            f"only the speaker's short \"Vale\" should play, playbacks {s.echo.played}")
    s.check(closed is not None, "the call should close after the action")


async def two_actions_in_one_request(s: Scenario) -> None:
    """"Baja el volumen y pon un temporizador": "Vale" and the call closes at once; Muse still sets the timer."""
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Baja el volumen y pon un temporizador de diez minutos")
    closed = await s.until_closed(4)
    await asyncio.sleep(1)
    s.check(closed is not None, "the call should close right after \"Vale\", not wait for Muse to finish")
    s.check(changes == [-2] and len(s.bridge.announcer.alarms.pending()) == 1, "both should be done")
    s.check(not [seconds for seconds in s.echo.played if seconds > 1.5],
            f"only the speaker's \"Vale\" should be heard, playbacks {s.echo.played}")


async def second_action_failing_unheard_is_still_told(s: Scenario) -> None:
    """Muse's next action fails once the call is closing after "Vale": the speaker tells it, not lost."""
    changes = []
    async def second_fails(steps):
        changes.append(steps)
        if len(changes) == 2:
            raise ValueError("el estante no responde")
    s.bridge.change_volume = second_fails
    await s.wake("Baja el volumen y apaga la luz del estante")
    await s.until_closed(4)
    await asyncio.sleep(1)
    told = [seconds for seconds in s.echo.played if seconds > 1.5]
    pending = [notice for notice in s.bridge.notices if "el estante no responde" in notice]
    s.check(len(told) + len(pending) == 1,
            f"the failure should be said after \"Vale\" or wait as a notice, playbacks {s.echo.played}, "
            f"notices {s.bridge.notices}")


async def late_action_leaves_the_next_call_alone(s: Scenario) -> None:
    """A slow action of the call before lands while the next one starts: it neither mutes nor closes it."""
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Baja el volumen y luego un poco más")
    await s.until_closed(4)
    await s.wake("¿Qué hora es ahora mismo aquí en Madrid, por favor?")
    await s.until_closed(15)
    s.check(changes == [-2, -1], f"both should be done, volume changes {changes}")
    s.check(any(seconds > 1.5 for seconds in s.echo.played),
            f"the second call's answer should be heard, playbacks {s.echo.played}")
    s.check(len(s.echo.events("error")) == 2, "each call should end once, on its own")


async def rejected_chat_falls_back_to_the_main_one(s: Scenario) -> None:
    """Muse refuses the speaker's own chat: after two failed calls the speaker goes back to the main chat."""
    s.muse.rejects_chat = True
    for _ in range(2):
        await s.wake("¿Qué hora es?")
        await s.until_closed(10)
    await s.wake("¿Qué hora es?")
    await s.until_closed(10)
    s.check(s.muse.main_chat_only, "two refusals should leave the speaker's chat")
    s.check(s.muse.calls[-1].session_id is not None, "the third call should get through, in the main chat")


async def tea_timer_is_not_a_stop(s: Scenario) -> None:
    """"Pon un temporizador de tres minutos para el té": the closed vocabulary hears "párate", but a whole phrase is
    not a command: Muse sets the timer and its answer is heard."""
    await s.wake("Pon un temporizador de tres minutos para el té")
    await s.until_closed(15)
    s.check(len(s.bridge.announcer.alarms.pending()) == 1, "the timer should be set")
    s.check(any(seconds > 0.8 for seconds in s.echo.played),
            f"Muse's answer should be heard, playbacks {s.echo.played}")


async def failed_action_is_explained(s: Scenario) -> None:
    """The light does not answer: the preamble is left out and Muse's explanation is heard."""
    async def unreachable(steps):
        raise ValueError("the device does not answer")
    s.bridge.change_volume = unreachable
    await s.wake("Enciende la lámpara del salón")
    await s.until_closed(12)
    s.check([round(seconds) for seconds in s.echo.played if seconds > 0.4][:1] == [2],
            f"only Muse's 2 s explanation should be heard, not the 1 s preamble, playbacks {s.echo.played}")


async def timer_is_confirmed_without_preamble(s: Scenario) -> None:
    """"Pon un temporizador": "voy a intentar ponerlo" is left out, "Diez minutos" is heard."""
    await s.wake("Pon un temporizador de diez minutos")
    await s.until_closed(12)
    s.check(len(s.bridge.announcer.alarms.pending()) == 1, "the timer should be set")
    s.check(len([seconds for seconds in s.echo.played if seconds > 0.4]) == 1,
            f"only \"Diez minutos\" should be heard, not the preamble before it, playbacks {s.echo.played}")


async def preamble_still_streaming_is_not_heard(s: Scenario) -> None:
    """Muse sets the timer while "Claro, voy a activar el temporizador" is still on its way: the rest of that preamble
    stays unheard, only "Tres minutos." plays."""
    await s.wake("Pon un temporizador de tres minutos")
    await s.until_closed(15)
    s.check(len(s.bridge.announcer.alarms.pending()) == 1, "the timer should be set")
    s.check(sum(s.echo.played) < 1.6, f"only \"Tres minutos.\" (1 s) should be heard, playbacks {s.echo.played}")


async def question_starting_with_pon_is_answered(s: Scenario) -> None:
    """"Pon..." that Muse answers in words (no action): the answer is held only until it ends, then heard whole."""
    await s.wake("Ponme al día de las noticias")
    await s.until_closed(12)
    s.check(any(seconds > 2.5 for seconds in s.echo.played), f"Muse's answer should be heard, playbacks {s.echo.played}")


async def action_in_conversation_keeps_talking(s: Scenario) -> None:
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Vamos a hablar")
    await asyncio.sleep(4)
    await s.say("Enciende la lámpara del salón")
    await asyncio.sleep(5)
    call = s.muse.calls[0]
    s.check(changes == [-2], f"the action should be done, volume changes {changes}")
    s.check(s.bridge.turn is not None and s.bridge.turn.active, "the conversation should go on after an action")
    s.check(call.turns[1:] == ["Ya está, lo he bajado."], f"turns {call.turns}")
    s.check([seconds > 1.5 for seconds in s.echo.played] == [True, False],
            f"the first answer, then only the speaker's \"Vale\", playbacks {s.echo.played}")
    await s.say("Cuéntame el tiempo de mañana")
    await asyncio.sleep(6)  # a short answer given while working is held until it is whole
    s.check(len([seconds for seconds in s.echo.played if seconds > 1.5]) == 2,
            f"the next answer should be heard again, playbacks {s.echo.played}")


async def commands_heard_in_a_noisy_room(s: Scenario) -> None:
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    s.echo.noise_level = 900  # a fan or the street: above the voice threshold all the time
    await s.wake("Sube el volumen")
    await s.until_closed(8)
    s.check(changes == [2], f"volume changes {changes}")


async def commands_heard_over_a_tv(s: Scenario) -> None:
    """Someone talking on the TV all along, quieter than the user: "sube el volumen" is still the speaker's."""
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    s.echo.background = speech_clip("Y ahora el tiempo para mañana: lluvias en el norte, cielos despejados en el resto "
                                    "de la península y temperaturas en ascenso")
    s.echo.background_gain = 0.05
    await s.wake("Sube el volumen")
    await s.until_closed(8)
    s.check(changes == [2], f"volume changes {changes}")


async def lowering_the_blinds_is_not_the_volume(s: Scenario) -> None:
    """"Baja la persiana": the closed vocabulary hears "baja", but more follows it: Muse lowers the blinds, the
    volume stays as it was."""
    changes = []
    async def record(steps):
        changes.append(steps)
    s.bridge.change_volume = record
    await s.wake("Baja la persiana")
    await s.until_closed(12)
    s.check(changes == [], f"the volume should stay, volume changes {changes}")
    s.check(s.muse.calls and s.muse.calls[0].turns, "Muse should get the request")


async def wake_word_mid_sentence_is_ignored(s: Scenario) -> None:
    await s.say("Y entonces le dije a mi hermano que el lunes sin falta oye")  # the detector fires at its end
    s.bridge.detector.armed = True
    await asyncio.sleep(1.5)
    s.check(s.bridge.turn is None, "a turn started from a wake word said mid-sentence")
    await asyncio.sleep(10)
    await s.wake("Qué hora es")  # after a pause it is a call again
    s.check(await s.until_closed(15) is not None, "the call after the pause did not run")


async def wake_word_said_twice_over_a_tv(s: Scenario) -> None:
    s.echo.noise_level = 4000  # someone talking on the TV all the time
    await asyncio.sleep(3)
    s.bridge.detector.armed = True
    await asyncio.sleep(1)
    s.check(s.bridge.turn is None, "the first wake word over the TV should be taken for chat")
    await asyncio.sleep(1.5)
    s.bridge.detector.armed = True  # said again
    await asyncio.sleep(1)
    s.check(s.bridge.turn is not None and s.bridge.turn.active, "saying it again should call")
    s.echo.noise_level = 60
    await s.until_closed(20)


async def false_wake_is_kept_for_training(s: Scenario) -> None:
    s.bridge.false_wakes = FalseWakeLog(s.tmp / "false-wakes")
    await asyncio.sleep(3)
    await s.wake()  # the detector fires on the TV, nobody speaks
    await s.until_closed(10)
    await asyncio.sleep(0.5)
    kept = list((s.tmp / "false-wakes").glob("*.wav"))
    s.check(len(kept) == 1, f"{len(kept)} clips kept")
    await s.wake("Qué hora es")  # a real call is not kept
    await s.until_closed(15)
    await asyncio.sleep(0.5)
    kept = list((s.tmp / "false-wakes").glob("*.wav"))
    s.check(len(kept) == 1, f"a real call was kept too ({len(kept)} clips)")


async def ringing_alarm_snoozed_by_voice(s: Scenario) -> None:
    s.bridge.announcer.alarms.add(time.time(), "despertar", "alarm")
    await asyncio.sleep(3)
    s.check(s.bridge.announcer.ringing, "the alarm did not ring")
    await s.say("Pospón quince minutos")
    await asyncio.sleep(1.5)
    s.check(not s.bridge.announcer.ringing, "still ringing after the snooze")
    pending = s.bridge.announcer.alarms.pending()
    s.check(len(pending) == 1 and 14.9 * 60 < pending[0].due - time.time() <= 15 * 60,
            f"not snoozed 15 min: {[round(a.due - time.time()) for a in pending]}")


async def wake_word_then_snooze(s: Scenario) -> None:
    s.bridge.announcer.alarms.add(time.time(), "", "alarm")
    await asyncio.sleep(3)
    s.bridge.detector.armed = True
    await asyncio.sleep(0.8)
    s.check(not s.bridge.announcer.ringing, "the wake word did not silence it")
    await s.say("Pospón")
    await asyncio.sleep(1.5)
    pending = s.bridge.announcer.alarms.pending()
    s.check(len(pending) == 1 and 8.9 * 60 < pending[0].due - time.time() <= 9 * 60,
            f"not snoozed 9 min: {[round(a.due - time.time()) for a in pending]}")
    s.check(s.bridge.turn is None, "a Muse call opened")


async def bluetooth_pairing_by_voice(s: Scenario) -> None:
    started = []

    class FakePairing:
        async def run(self):
            started.append(time.monotonic())
            return "paired"
    s.bridge.make_pairing = FakePairing
    await s.wake("Activa el bluetooth")
    closed = await s.until_closed(6)
    await asyncio.sleep(0.5)
    s.check(closed is not None, "the call did not close for pairing")
    s.check(len(started) == 1, f"pairing ran {len(started)} times")


class FakeButtons:
    def __init__(self):
        self.presses = []

    async def output_running(self):
        return False

    async def press_action(self, times):
        self.presses.append(times)


def music_playing(s: Scenario) -> FakeButtons:
    buttons = FakeButtons()
    s.bridge.music = Music(buttons)
    s.bridge.music.state = "playing"
    return buttons


async def other_music_requests_pass_while_muse_finishes(s: Scenario) -> None:
    """Right after "para" paused the music, Muse (or the phone) asking to play it again is done, not taken for the
    "para" again."""
    player = FakeEchoPlayer("playing")
    s.bridge.echo_player = player
    await s.wake("Para")
    await s.until_closed(6)
    await asyncio.sleep(0.5)
    answer = await s.control(command="music", action="resume")
    s.check(player.pressed == ["pause", "resume"], f"pressed {player.pressed}, answer {answer}")


async def para_pauses_the_music(s: Scenario) -> None:
    buttons = music_playing(s)
    await s.wake("Para")
    s.check(await s.until_closed(6) is not None, "the call did not close")
    await asyncio.sleep(0.5)
    s.check(buttons.presses == [1], f"presses {buttons.presses}")
    s.check(s.bridge.music.state == "paused", s.bridge.music.state)
    await s.wake("Continúa")
    await s.until_closed(6)
    await asyncio.sleep(0.5)
    s.check(buttons.presses == [1, 1], f"presses {buttons.presses}")


class FakeEchoPlayer:
    """Music Assistant playing on this Echo."""

    def __init__(self, state: str) -> None:
        self.current, self.pressed = state, []

    async def state(self) -> str:
        return self.current

    async def pause(self) -> None:
        self.pressed.append("pause")
        self.current = "paused"

    async def resume(self) -> None:
        self.pressed.append("resume")
        self.current = "playing"

    async def next(self) -> None:
        self.pressed.append("next")

    async def previous(self) -> None:
        self.pressed.append("previous")


async def music_assistant_by_voice(s: Scenario) -> None:
    player = s.bridge.echo_player = FakeEchoPlayer("playing")
    buttons = music_playing(s)  # the Echo's output runs as with a phone's music: Music Assistant's comes first
    await s.wake("Para")
    s.check(await s.until_closed(6) is not None, "the call did not close")
    await asyncio.sleep(0.5)
    await s.wake("Siguiente canción")
    await s.until_closed(6)
    await asyncio.sleep(0.5)
    await s.wake("Continúa")
    await s.until_closed(6)
    await asyncio.sleep(0.5)
    s.check(player.pressed == ["pause", "next", "resume"], f"Music Assistant buttons {player.pressed}")
    s.check(buttons.presses == [], f"the phone's buttons should be left alone, presses {buttons.presses}")


async def para_pauses_the_music_even_if_muse_answers_fast(s: Scenario) -> None:
    """Muse starts its own reply to "para" before the speaker has made up its mind: nothing of it is heard yet, so
    "para" is still for the music, as on the real Echo."""
    player = s.bridge.echo_player = FakeEchoPlayer("playing")
    music_playing(s)
    await s.wake("Para")
    s.check(await s.until_closed(6) is not None, "the call did not close")
    await asyncio.sleep(0.5)
    s.check(player.pressed == ["pause"], f"Music Assistant buttons {player.pressed}")


async def para_over_muses_answer_leaves_the_music(s: Scenario) -> None:
    """Music on and Muse answering out loud: "para" cuts Muse, the music goes on (ducked while it spoke)."""
    player = s.bridge.echo_player = FakeEchoPlayer("playing")
    music_playing(s)
    await s.wake("Cuéntame un cuento")
    for _ in range(60):
        await asyncio.sleep(0.1)
        if s.echo.state == "speaking":
            break
    await asyncio.sleep(1)
    await s.say("Para")
    s.check(await s.until_closed(8) is not None, "'para' should cut the reply and close")
    s.check(s.muse.calls[0].barged == 1, "Muse should be told to stop speaking")
    s.check(player.pressed == [], f"the music should go on, Music Assistant buttons {player.pressed}")


async def next_song_by_voice(s: Scenario) -> None:
    buttons = music_playing(s)
    await s.wake("Siguiente canción")
    await s.until_closed(6)
    await asyncio.sleep(0.5)
    s.check(buttons.presses == [2], f"presses {buttons.presses}")


async def music_words_without_music_go_to_muse(s: Scenario) -> None:
    buttons = FakeButtons()
    s.bridge.music = Music(buttons)
    await s.wake("Siguiente")
    await asyncio.sleep(1.5)
    s.check(buttons.presses == [], "pressed with no music")
    s.check(s.bridge.turn is not None and s.bridge.turn.active, "the call closed")
    await s.until_closed(20)


SCENARIOS = {
    "silence_after_wake": ([], silence_after_wake),
    "long_talk_is_never_cut": ([], long_talk_is_never_cut),
    "quiet_after_wake_muse_hears_something": ([], quiet_after_wake_muse_hears_something),
    "single_question": ([Reply("Son las cinco.")], single_question),
    "question_back_waits_then_closes": ([Reply("¿A qué hora?")], question_back_waits_then_closes),
    "answer_to_question_back": ([Reply("¿A qué hora?"), Reply("Alarma a las siete.")], answer_to_question_back),
    "working_keeps_turn_open": ([Reply("El lunes a las ocho.", filler="Lo miro.", work_before=6)], working_keeps_turn_open),
    "conversation_mode": ([Reply("Claro, ¿de qué hablamos?"), Reply("Vaya, descansa luego.")], conversation_mode),
    "goodbye_closes": ([Reply("Claro, ¿de qué hablamos?"), Reply("De nada.", seconds=0.6, starts_after=0.1, then=1.5)],
                       goodbye_closes),
    "muses_own_para_does_not_stop_it": ([Reply("Sol y veinte grados, perfecto para salir.", seconds=3.0)],
                                        muses_own_para_does_not_stop_it),
    "long_answer_while_working_is_not_delayed": ([Reply("El lunes dentista, el miércoles cena con Ana.", seconds=9.0)],
                                                  long_answer_while_working_is_not_delayed),
    "held_answer_is_heard_whole": ([Reply("Mañana no tienes nada en el calendario.", seconds=3.0, filler="Lo miro.",
                                          work_before=1.0)], held_answer_is_heard_whole),
    "stop_word_cuts_reply": ([Reply("Había una vez...", seconds=15)], stop_word_cuts_reply),
    "sentence_with_para_does_not_stop": ([Reply("¿A qué hora?"), Reply("Alarma a las siete.")], sentence_with_para_does_not_stop),
    "para_inside_a_sentence_does_not_stop": ([Reply("¿A qué hora?"), Reply("Alarma a las siete.")], para_inside_a_sentence_does_not_stop),
    "esta_in_a_question_does_not_close": ([Reply("¿A qué hora?"), Reply("Alarma a las siete.")], esta_in_a_question_does_not_close),
    "stop_while_working": ([Reply("El lunes a las ocho.", filler="Lo miro.", work_before=8)], stop_while_working),
    "filler_then_answer_back_to_back": ([Reply("El lunes a las ocho.", filler="Lo miro.", work_before=0)], filler_then_answer_back_to_back),
    "wake_word_barges_in": ([Reply("Había una vez...", seconds=15), Reply("Son las cinco.")], wake_word_barges_in),
    "echo_drops_mid_reply": ([Reply("Había una vez...", seconds=15)], echo_drops_mid_reply),
    "muse_unreachable_says_so": ([], muse_unreachable_says_so),
    "timer_rings_and_para_stops_it": ([], timer_rings_and_para_stops_it),
    "wake_word_stops_ringing": ([], wake_word_stops_ringing),
    "timer_waits_for_the_turn": ([Reply("Había una vez...", seconds=5)], timer_waits_for_the_turn),
    "timer_unattended_goes_quiet": ([], timer_unattended_goes_quiet),
    "alarms_list_and_cancel": ([], alarms_list_and_cancel),
    "announcement_plays_when_idle": ([], announcement_plays_when_idle),
    "announcement_respects_quiet_hours": ([], announcement_respects_quiet_hours),
    "volume_by_voice": ([Reply("¿El qué?", starts_after=0.1, then=1.5)], volume_by_voice),
    "muse_slow_to_take_a_command_still_finishes": ([Reply("¿El qué?", hears_after=0.9, starts_after=0.1)],
                                                    muse_slow_to_take_a_command_still_finishes),
    "muse_answers_a_command_at_once": ([Reply("¿El qué?", hears_after=1.2, starts_after=0.1, seconds=1.0)],
                                       muse_answers_a_command_at_once),
    "muse_doing_the_command_too_is_ignored": (
        [Reply("Ya está.", hears_after=0.3, starts_after=1.0, action={"command": "volume", "steps": 2})],
        muse_doing_the_command_too_is_ignored),
    "muse_doing_the_command_late_is_ignored": (
        [Reply("Ya está.", hears_after=0.3, starts_after=5.0, action={"command": "volume", "steps": 2})],
        muse_doing_the_command_too_is_ignored),
    "muse_doing_the_command_first_is_enough": (
        [Reply("Ya está.", hears_after=0.1, starts_after=0.1, action={"command": "volume", "steps": 2})],
        muse_doing_the_command_too_is_ignored),
    "volume_by_voice_after_muse_changed_it": (
        [Reply("Claro, ¿de qué hablamos?"),
         Reply("Ya está, la he bajado.", action={"command": "volume", "steps": -2}), Reply("¿El qué?")],
        volume_by_voice_after_muse_changed_it),
    "other_music_requests_pass_while_muse_finishes": (
        [Reply("¿El qué?", hears_after=0.3, starts_after=0.1, then=4.0)],
        other_music_requests_pass_while_muse_finishes),
    "own_wake_word_call_is_not_cut": ([Reply("Alarma a las cinco y cuarto.", work_before=1.0)],
                                      own_wake_word_call_is_not_cut),
    "room_talk_after_an_answer_is_no_request": (
        [Reply("El estante no responde.", seconds=1.5), Reply("¿Qué ibas a decir?")],
        room_talk_after_an_answer_is_no_request),
    "command_word_in_a_request_heard_late": (
        [Reply("Le quedan tres minutos.", filler="Miro el temporizador.", hears_after=0.0, starts_after=0.0,
               work_before=2.0)], command_word_in_a_request_heard_late),
    "light_by_voice": (
        [Reply("Hecho.", hears_after=0.3, starts_after=4.0,
               action={"command": "home", "action": "on", "name": "Bombilla"})], light_by_voice),
    "light_by_muse_first_is_enough": (
        [Reply("Hecho.", hears_after=0.1, starts_after=0.1,
               action={"command": "home", "action": "on", "name": "Bombilla"})], light_by_muse_first_is_enough),
    "light_muse_misheard_tells_nothing": (
        [Reply("No encuentro villano.", hears_after=0.3, starts_after=4.0,
               action={"command": "home", "action": "on", "name": "villano"})], light_muse_misheard_tells_nothing),
    "light_alexa_slow_still_ends": ([Reply("Hecho.", hears_after=0.3, starts_after=3.0)], light_alexa_slow_still_ends),
    "light_unreachable_says_so": ([Reply("No he podido.", hears_after=0.3, starts_after=3.0)],
                                  light_unreachable_says_so),
    "light_offline_taken_by_alexa_says_so": ([Reply("No he podido.", hears_after=0.3, starts_after=3.0)],
                                             light_offline_taken_by_alexa_says_so),
    "action_needs_no_answer": ([Reply("Hecho, lo he bajado.", action={"command": "volume", "steps": -2})],
                               action_needs_no_answer),
    "muse_finishes_after_vale_in_its_call": ([Reply("Hecho, la he encendido.", seconds=3.0, then=3.0,
                                                    action={"command": "volume", "steps": -2})],
                                             muse_finishes_after_vale_in_its_call),
    "wake_while_muse_finishes_starts_afresh": ([Reply("Hecho, la he encendido.", seconds=6.0,
                                                      action={"command": "volume", "steps": -2}),
                                                Reply("Son las cinco y diez.", seconds=2.0)],
                                               wake_while_muse_finishes_starts_afresh),
    "action_preamble_is_not_heard": ([Reply("Hecho.", filler="Intento encenderla.",
                                            action={"command": "volume", "steps": -2})], action_preamble_is_not_heard),
    "two_actions_in_one_request": ([Reply("Diez minutos.", seconds=6.0, action=[
                                       {"command": "volume", "steps": -2}, {"command": "timer", "duration": "10m"}])],
                                   two_actions_in_one_request),
    "second_action_failing_unheard_is_still_told": ([Reply("Hecho.", seconds=6.0, action=[
                                                        {"command": "volume", "steps": -2},
                                                        {"command": "volume", "steps": -2}])],
                                                    second_action_failing_unheard_is_still_told),
    "late_action_leaves_the_next_call_alone": ([Reply("Hecho.", seconds=1.0, action=[
                                                   {"command": "volume", "steps": -2},
                                                   {"wait": 2.5, "command": "volume", "steps": -1}]),
                                               Reply("Son las cinco y diez.", seconds=2.0)],
                                              late_action_leaves_the_next_call_alone),
    "rejected_chat_falls_back_to_the_main_one": ([Reply("Las cinco.")], rejected_chat_falls_back_to_the_main_one),
    "tea_timer_is_not_a_stop": ([Reply("Tres minutos.", seconds=1.2, action={"command": "timer", "duration": "3m"})],
                                tea_timer_is_not_a_stop),
    "failed_action_is_explained": ([Reply("La lámpara no responde.", filler="Intento encenderla.",
                                          action={"command": "volume", "steps": -2})], failed_action_is_explained),
    "timer_is_confirmed_without_preamble": ([Reply("Diez minutos.", seconds=1.0, filler="Voy a intentar ponerlo.",
                                                   action={"command": "timer", "duration": "10m"})],
                                             timer_is_confirmed_without_preamble),
    "preamble_still_streaming_is_not_heard": (
        [Reply("Tres minutos.", seconds=1.0, filler="Claro, voy a activar el temporizador de tres minutos.",
               filler_seconds=3.0, act_mid_filler=True, action={"command": "timer", "duration": "3m"})],
        preamble_still_streaming_is_not_heard),
    "question_starting_with_pon_is_answered": ([Reply("Hoy destaca la subida del pan y el tiempo seco.", seconds=3.0)],
                                               question_starting_with_pon_is_answered),
    "action_in_conversation_keeps_talking": ([Reply("Claro, ¿de qué hablamos?"),
                                              Reply("Ya está, lo he bajado.", action={"command": "volume", "steps": -2}),
                                              Reply("Sol todo el día.")],
                                             action_in_conversation_keeps_talking),
    "commands_heard_in_a_noisy_room": ([Reply("Vale.")], commands_heard_in_a_noisy_room),
    "commands_heard_over_a_tv": ([Reply("Vale.")], commands_heard_over_a_tv),
    "lowering_the_blinds_is_not_the_volume": ([Reply("Vale.")], lowering_the_blinds_is_not_the_volume),
    "wake_word_mid_sentence_is_ignored": ([Reply("Las cinco.")], wake_word_mid_sentence_is_ignored),
    "wake_word_said_twice_over_a_tv": ([Reply("Dime.")], wake_word_said_twice_over_a_tv),
    "false_wake_is_kept_for_training": ([Reply("Las cinco.")], false_wake_is_kept_for_training),
    "ringing_alarm_snoozed_by_voice": ([], ringing_alarm_snoozed_by_voice),
    "wake_word_then_snooze": ([], wake_word_then_snooze),
    "bluetooth_pairing_by_voice": ([Reply("Vale.")], bluetooth_pairing_by_voice),
    "para_pauses_the_music": ([Reply("Vale.")], para_pauses_the_music),
    "music_assistant_by_voice": ([Reply("Vale.")], music_assistant_by_voice),
    "para_pauses_the_music_even_if_muse_answers_fast": ([Reply("Vale.", starts_after=0.1)],
                                                        para_pauses_the_music_even_if_muse_answers_fast),
    "para_over_muses_answer_leaves_the_music": ([Reply("Había una vez...", seconds=15)],
                                                para_over_muses_answer_leaves_the_music),
    "next_song_by_voice": ([Reply("Vale.")], next_song_by_voice),
    "music_words_without_music_go_to_muse": ([Reply("¿Siguiente qué?")], music_words_without_music_go_to_muse),
    "echo_restarts": ([Reply("Son las cinco.")], echo_restarts),
}


async def main(names: list[str]) -> int:
    failed = 0
    for name in names or SCENARIOS:
        replies, body = SCENARIOS[name]
        async with Scenario(replies) as scenario:
            try:
                await body(scenario)
            except Exception as error:
                scenario.failures.append(f"crashed: {type(error).__name__}: {error}")
        events = " ".join(f"{at}:{kind}" for at, kind, _ in scenario.echo.log)
        if scenario.failures:
            failed += 1
            print(f"FAIL {name}\n  " + "\n  ".join(scenario.failures) + f"\n  echo: {events}", flush=True)
        else:
            print(f"ok   {name}", flush=True)
    print(f"\n{len(names or SCENARIOS) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING if "-q" in sys.argv else logging.INFO,
                        format="    %(relativeCreated)7.0f %(name)s: %(message)s")
    sys.exit(asyncio.run(main([a for a in sys.argv[1:] if a != "-q"])))
