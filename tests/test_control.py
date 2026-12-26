import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from echo_muse.announcer import Announcer, failed_action_text, missed_alarm_text, reminder_text
from echo_muse.control import Control, describe_action, when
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


def bridge(directory: Path, home=None):
    fake = SimpleNamespace(home=home or FakeHome(), notices=[])
    fake.add_notice = fake.notices.append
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
