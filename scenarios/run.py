"""End-to-end scenarios of a turn, with a fake Echo and a fake Muse. Run: python -m scenarios.run [name...]"""
import asyncio
import logging
import sys
import time

from echo_muse.bridge import Bridge
from echo_muse.config import PROJECT_ROOT, Settings

from .harness import FakeDetector, FakeEcho, FakeMuse, Reply

FOLLOW_UP = 5.0
CONVERSATION = 15.0


class Scenario:
    def __init__(self, replies: list[Reply]) -> None:
        self.echo = FakeEcho()
        self.muse = FakeMuse(list(replies))
        self.failures: list[str] = []

    async def __aenter__(self):
        await self.echo.start()
        settings = Settings("127.0.0.1", self.echo.port, "test", "default",
                            PROJECT_ROOT / "build/wakeword/libmuse_wakeword.so", FOLLOW_UP, CONVERSATION, 180)
        self.bridge = Bridge(settings, self.muse)
        self.bridge.detector = FakeDetector()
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


SCENARIOS = {
    "silence_after_wake": ([], silence_after_wake),
    "long_talk_is_never_cut": ([], long_talk_is_never_cut),
    "quiet_after_wake_muse_hears_something": ([], quiet_after_wake_muse_hears_something),
    "single_question": ([Reply("Son las cinco.")], single_question),
    "question_back_waits_then_closes": ([Reply("¿A qué hora?")], question_back_waits_then_closes),
    "answer_to_question_back": ([Reply("¿A qué hora?"), Reply("Alarma a las siete.")], answer_to_question_back),
    "working_keeps_turn_open": ([Reply("El lunes a las ocho.", filler="Lo miro.", work_before=6)], working_keeps_turn_open),
    "conversation_mode": ([Reply("Claro, ¿de qué hablamos?"), Reply("Vaya, descansa luego.")], conversation_mode),
    "goodbye_closes": ([Reply("Claro, ¿de qué hablamos?"), Reply("De nada.", seconds=0.6)], goodbye_closes),
    "stop_word_cuts_reply": ([Reply("Había una vez...", seconds=15)], stop_word_cuts_reply),
    "sentence_with_para_does_not_stop": ([Reply("¿A qué hora?"), Reply("Alarma a las siete.")], sentence_with_para_does_not_stop),
    "stop_while_working": ([Reply("El lunes a las ocho.", filler="Lo miro.", work_before=8)], stop_while_working),
    "filler_then_answer_back_to_back": ([Reply("El lunes a las ocho.", filler="Lo miro.", work_before=0)], filler_then_answer_back_to_back),
    "wake_word_barges_in": ([Reply("Había una vez...", seconds=15), Reply("Son las cinco.")], wake_word_barges_in),
    "echo_drops_mid_reply": ([Reply("Había una vez...", seconds=15)], echo_drops_mid_reply),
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
