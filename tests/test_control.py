import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from echo_muse.announcer import Announcer, failed_action_text, missed_alarm_text, reminder_text
from echo_muse.control import Control, describe_action, same_action, when
from echo_muse.schedule import Alarms


class FakeHome:
    def __init__(self, fail=None):
        self.done, self.fail = [], fail

    async def check(self, name, routine=False):
        if name == "nada":
            from echo_muse.home import HomeError
            raise HomeError("no hay ningún aparato llamado 'nada'")

    async def power(self, name, on):
        if self.fail:
            raise self.fail
        self.done.append((name, on))
        return f"{name} {'on' if on else 'off'}"


class FakePlayer:
    def __init__(self):
        self.asked = []

    async def play(self, query, kind=""):
        from echo_muse.music import MusicError
        if query == "zzz":
            raise MusicError("No encuentro «zzz» en tus servicios de música.")
        self.asked.append((query, kind))
        return "Solamente Tú, de Pablo Alborán"

    async def pause(self):
        self.asked.append("pause")


def bridge(directory: Path, home=None):
    fake = SimpleNamespace(home=home or FakeHome(), notices=[], silent_actions=0, answered=0,
                           echo_player=FakePlayer())
    fake.add_notice = fake.notices.append

    def acted_silently():
        fake.silent_actions += 1
    fake.acted_silently = acted_silently

    def let_muse_answer():
        fake.answered += 1
    fake.let_muse_answer = let_muse_answer
    fake.action_failed = lambda error: let_muse_answer()
    fake.by_speaker, fake.by_muse = set(), []
    fake.done_by_speaker = lambda command: command in fake.by_speaker
    fake.muse_did = fake.by_muse.append

    async def change_volume(steps):
        pass
    fake.change_volume = change_volume
    fake.announcer = Announcer(fake, Alarms(directory / "alarms.json"), None, None, [])
    return fake


class WhenTest(unittest.TestCase):
    def test_a_delay_is_from_now_and_never_repeats(self):
        due, clock, days = when("10m")
        self.assertAlmostEqual(due, time.time() + 600, delta=2)
        self.assertEqual((clock, days), ("", ""))
        with self.assertRaises(ValueError):
            when("10m", "diario")

    def test_a_clock_time_can_repeat(self):
        _, clock, days = when("07:30", "laborables")
        self.assertEqual((clock, days), ("07:30", "01234"))


class DescribeActionTest(unittest.TestCase):
    def test_reads_as_spanish(self):
        self.assertEqual(describe_action({"action": "off", "name": "aire"}), "apagar aire")
        self.assertEqual(describe_action({"action": "brightness", "name": "luz", "value": 30}),
                         "poner el brillo de luz a 30")
        self.assertEqual(describe_action({"action": "operate", "name": "puerta", "value": "lock"}), "hacer puerta lock")


class ScheduleCommandsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.bridge = bridge(Path(self.directory.name))
        self.control = Control(self.bridge)

    async def asyncTearDown(self):
        self.directory.cleanup()

    async def test_a_reminder_is_kept_with_its_text(self):
        answer = await self.control.handle({"command": "reminder", "when": "1h", "text": "sacar la basura"})
        self.assertIn("reminder", answer["result"])
        [alarm] = self.bridge.announcer.alarms.pending()
        self.assertEqual((alarm.kind, alarm.label), ("reminder", "sacar la basura"))

    async def test_a_home_request_with_a_time_is_scheduled_not_done(self):
        answer = await self.control.handle({"command": "home", "action": "off", "name": "aire", "when": "1h"})
        self.assertTrue(answer["result"].startswith("apagar aire"))
        self.assertEqual(self.bridge.home.done, [])
        [alarm] = self.bridge.announcer.alarms.pending()
        self.assertEqual(alarm.action, {"action": "off", "name": "aire"})

    async def test_an_unknown_device_is_refused_when_scheduled(self):
        with self.assertRaises(ValueError):
            await self.control.handle({"command": "home", "action": "off", "name": "nada", "when": "1h"})
        self.assertEqual(self.bridge.announcer.alarms.pending(), [])

    async def test_only_actions_that_change_something_are_scheduled(self):
        with self.assertRaises(ValueError):
            await self.control.handle({"command": "home", "action": "list", "when": "1h"})

    async def test_kept_actions_survive_a_restart(self):
        await self.control.handle({"command": "home", "action": "on", "name": "luz", "when": "07:00",
                                   "repeat": "diario"})
        [alarm] = Alarms(Path(self.directory.name) / "alarms.json").pending()
        self.assertEqual((alarm.action, alarm.days), ({"action": "on", "name": "luz"}, "0123456"))

    async def test_a_bare_hour_is_still_an_alarm(self):
        answer = await self.control.handle({"command": "alarm", "time": "7"})
        self.assertIn("at 07:00", answer["result"])


class SilentActionTest(unittest.IsolatedAsyncioTestCase):
    """As with Alexa, an action needs no answer: the speaker closes the call itself once it is done."""

    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.bridge = bridge(Path(self.directory.name))
        self.control = Control(self.bridge)

    async def asyncTearDown(self):
        self.directory.cleanup()

    async def test_what_the_speaker_did_itself_is_not_done_again(self):
        changes = []
        async def change_volume(steps):
            changes.append(steps)
        self.bridge.change_volume = change_volume
        self.bridge.by_speaker.add(("volume", 1))
        await self.control.handle({"command": "volume", "steps": 2})
        self.assertEqual(changes, [])
        self.assertEqual(self.bridge.silent_actions, 0)

    async def test_what_muse_does_is_told_to_the_speaker(self):
        self.bridge.change_volume = lambda steps: asyncio.sleep(0)
        await self.control.handle({"command": "volume", "steps": 2})
        self.assertEqual(self.bridge.by_muse, [("volume", 1)])

    async def test_the_other_way_is_still_done(self):
        changes = []
        async def change_volume(steps):
            changes.append(steps)
        self.bridge.change_volume = change_volume
        self.bridge.by_speaker.add(("volume", -1))
        await self.control.handle({"command": "volume", "steps": 2})
        self.assertEqual(changes, [2])

    async def test_an_action_done_now_needs_no_answer(self):
        self.bridge.announcer.alarms.add(time.time() + 600, "pasta", "timer")
        await self.control.handle({"command": "home", "action": "off", "name": "techo"})
        await self.control.handle({"command": "volume", "steps": -2})
        await self.control.handle({"command": "cancel", "which": "pasta"})
        self.assertEqual(self.bridge.silent_actions, 3)

    async def test_nothing_to_cancel_or_skip_is_for_muse_to_say(self):
        for request in ({"command": "cancel", "which": "pasta"}, {"command": "skip", "which": "pasta"}):
            with self.assertRaisesRegex(ValueError, "nada"):
                await self.control.handle(request)
        self.assertEqual((self.bridge.silent_actions, self.bridge.answered), (0, 2))

    async def test_a_failed_action_is_left_to_muse_to_tell(self):
        self.bridge.home.fail = ValueError("Alexa no llega a ese aparato")
        with self.assertRaises(ValueError):
            await self.control.handle({"command": "home", "action": "off", "name": "techo"})
        self.assertEqual((self.bridge.silent_actions, self.bridge.answered), (0, 1))

    async def test_music_asked_for_plays_and_needs_no_answer(self):
        answer = await self.control.handle({"command": "music", "query": "solamente tú", "kind": "canción"})
        await self.control.handle({"command": "music", "action": "pause"})
        self.assertEqual(self.bridge.echo_player.asked, [("solamente tú", "canción"), "pause"])
        self.assertIn("Solamente Tú", answer["result"])
        self.assertEqual(self.bridge.silent_actions, 2)

    async def test_music_not_found_is_for_muse_to_say(self):
        with self.assertRaisesRegex(ValueError, "No encuentro"):
            await self.control.handle({"command": "music", "query": "zzz"})
        self.assertEqual(self.bridge.silent_actions, 0)

    async def test_questions_and_things_for_later_still_get_their_answer(self):
        await self.control.handle({"command": "home", "action": "off", "name": "techo", "when": "1h"})
        await self.control.handle({"command": "timer", "duration": "5m"})
        await self.control.handle({"command": "list"})
        self.assertEqual((self.bridge.silent_actions, self.bridge.answered), (0, 2))


class ScheduledActionTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()

    async def asyncTearDown(self):
        self.directory.cleanup()

    def scheduled(self, fake, late=0.0):
        return fake.announcer.alarms.add(time.time() - late, "apagar aire", "action",
                                         action={"action": "off", "name": "aire"})

    async def test_runs_through_the_home_without_a_word(self):
        fake = bridge(Path(self.directory.name))
        await fake.announcer._act(self.scheduled(fake))
        self.assertEqual((fake.home.done, fake.notices), ([("aire", False)], []))

    async def test_a_failure_is_told_at_the_next_call(self):
        fake = bridge(Path(self.directory.name), FakeHome(fail=ValueError("Alexa no llega a ese aparato")))
        await fake.announcer._act(self.scheduled(fake))
        self.assertEqual(len(fake.notices), 1)
        self.assertIn("No pude apagar aire", fake.notices[0])

    async def test_hours_late_it_is_not_done(self):
        fake = bridge(Path(self.directory.name))
        await fake.announcer._act(self.scheduled(fake, late=3600))
        self.assertEqual(fake.home.done, [])
        self.assertIn("el sistema no estaba funcionando", fake.notices[0])


class ReminderTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_reminder_is_said_once_after_its_chime(self):
        fake = bridge(Path(tempfile.mkdtemp()))
        played = []

        async def play(writer, pcm, rate, stop=None):
            played.append(pcm)

        async def phrase(text):
            return (text.encode(), 24000)
        fake.announcer._play, fake.announcer.phrases = play, SimpleNamespace(get=phrase)
        alarm = fake.announcer.alarms.add(time.time(), "sacar la basura", "reminder")
        await fake.announcer._remind(None, alarm, await fake.announcer.phrases.get(reminder_text(alarm)))
        self.assertEqual(played[1:], [b"Recordatorio: sacar la basura."])


class LookupsTest(unittest.IsolatedAsyncioTestCase):
    async def test_looking_something_up_is_not_the_answer_yet(self):
        fake = bridge(Path(tempfile.mkdtemp()))
        control = Control(fake)
        fake.busy = lambda: False
        await control.handle({"command": "list"})
        await control.handle({"command": "status"})
        self.assertEqual((fake.silent_actions, fake.answered), (0, 0))


class PreparedVoiceTest(unittest.IsolatedAsyncioTestCase):
    """What a reminder or timer will say is fetched in Muse's voice when it is set, so it is ready on time."""

    async def test_reminders_and_named_timers_are_prepared(self):
        fake = bridge(Path(tempfile.mkdtemp()))
        asked = []

        async def phrase(text):
            asked.append(text)
            return (b"", 24000)
        fake.announcer.phrases = SimpleNamespace(get=phrase)
        control = Control(fake)
        await control.handle({"command": "reminder", "when": "1h", "text": "sacar la basura"})
        await control.handle({"command": "timer", "duration": "5m", "label": "pasta"})
        await control.handle({"command": "timer", "duration": "5m"})
        await asyncio.sleep(0)
        self.assertEqual(asked, ["Recordatorio: sacar la basura.", "Pasta."])


class TextsTest(unittest.TestCase):
    def test_reminders_and_actions_read_well(self):
        alarms = Alarms(Path(tempfile.mkdtemp()) / "a.json")
        reminder = alarms.add(time.time(), "sacar la basura.", "reminder")
        self.assertEqual(reminder_text(reminder), "Recordatorio: sacar la basura.")
        self.assertTrue(missed_alarm_text(reminder).startswith("Recordatorio de las"))
        action = alarms.add(time.time(), "apagar aire", "action")
        self.assertTrue(failed_action_text(action, ValueError("sin wifi.")).endswith("sin wifi."))


if __name__ == "__main__":
    unittest.main()


class SameActionTest(unittest.TestCase):
    def test_the_volume_counts_by_its_direction(self):
        self.assertEqual(same_action({"command": "volume", "steps": 2}), ("volume", 1))
        self.assertEqual(same_action({"command": "volume", "steps": -4}), ("volume", -1))
        self.assertIsNone(same_action({"command": "volume", "steps": 0}))

    def test_music_counts_by_its_button(self):
        self.assertEqual(same_action({"command": "music", "action": "stop"}), ("music", "pause"))
        self.assertEqual(same_action({"command": "music", "action": "resume"}), ("music", "resume"))
        self.assertIsNone(same_action({"command": "music", "action": "play", "query": "jazz"}))

    def test_any_switch_is_the_speakers_switch(self):
        # Muse may have misheard the name («villano»): one switch was asked for, and the speaker did it
        self.assertEqual(same_action({"command": "home", "action": "on", "name": "villano"}), ("home",))
        self.assertEqual(same_action({"command": "home", "action": "off", "name": "Bombilla"}), ("home",))
        self.assertIsNone(same_action({"command": "home", "action": "on", "name": "Bombilla", "when": "mañana"}))
        self.assertIsNone(same_action({"command": "home", "action": "color", "name": "Bombilla", "value": "azul"}))

    def test_other_commands_are_never_the_speakers(self):
        self.assertIsNone(same_action({"command": "timer", "duration": "3 minutos"}))
