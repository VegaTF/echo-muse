import asyncio
import unittest

from echo_muse.health import Health


class HealthTest(unittest.TestCase):
    def setUp(self):
        self.sent = []

        async def notify(text):
            self.sent.append(text)
        self.health = Health(notify, echo_grace_seconds=300, muse_failures=3)

    def check(self, now):
        asyncio.run(self.health.check(now))

    def test_a_short_echo_drop_is_not_reported(self):
        self.health.echo_down(0)
        self.check(200)
        self.health.echo_up(250)
        self.check(260)
        self.assertEqual(self.sent, [])

    def test_a_long_echo_drop_is_reported_once_then_its_recovery(self):
        self.health.echo_down(0)
        self.check(301)
        self.check(400)
        self.health.echo_up(500)
        self.check(501)
        self.assertEqual(len(self.sent), 2)
        self.assertIn("Echo", self.sent[0])
        self.assertIn("vuelve", self.sent[1])

    def test_muse_failing_several_times_in_a_row(self):
        for _ in range(2):
            self.health.muse_failed()
        self.health.muse_ok()
        self.health.muse_failed()
        self.check(10)
        self.assertEqual(self.sent, [])
        self.health.muse_failed()
        self.health.muse_failed()
        self.check(20)
        self.assertEqual(len(self.sent), 1)
        self.health.muse_ok()
        self.check(30)
        self.assertEqual(len(self.sent), 2)

    def test_a_failing_notifier_does_not_break_the_check(self):
        async def broken(text):
            raise OSError("no network")
        health = Health(broken, echo_grace_seconds=1, muse_failures=1)
        health.echo_down(0)
        asyncio.run(health.check(5))


class SpokenAlertTest(unittest.TestCase):
    def setUp(self):
        self.said = []
        self.speaker_free = True

        async def notify(text):
            pass

        async def speak(text):
            if self.speaker_free:
                self.said.append(text)
            return self.speaker_free
        self.health = Health(notify, echo_grace_seconds=300, speak=speak)

    def check(self, now):
        asyncio.run(self.health.check(now))

    def test_says_how_long_it_was_down_once_back(self):
        self.health.echo_down(0)
        self.check(301)
        self.assertEqual(self.said, [])  # nothing can be said while the Echo is gone
        self.health.echo_up(600)
        self.check(601)
        self.assertEqual(self.said, ["Aviso: el altavoz ha estado 10 minutos sin funcionar."])

    def test_a_short_drop_is_not_said(self):
        self.health.echo_down(0)
        self.health.echo_up(100)
        self.check(101)
        self.assertEqual(self.said, [])

    def test_the_bridge_being_off_counts_as_down(self):
        self.health.was_off(1800, now=1000)
        self.health.echo_up(1001)
        self.check(1002)
        self.assertEqual(self.said, ["Aviso: el altavoz ha estado 30 minutos sin funcionar."])

    def test_a_brief_restart_is_not_said(self):
        self.health.was_off(20, now=1000)
        self.health.echo_up(1001)
        self.check(1002)
        self.assertEqual(self.said, [])

    def test_kept_until_it_can_be_said(self):
        self.health.was_off(1800, now=1000)
        self.health.echo_up(1001)
        self.speaker_free = False  # quiet hours
        self.check(1002)
        self.speaker_free = True
        self.check(1030)
        self.assertEqual(len(self.said), 1)


if __name__ == "__main__":
    unittest.main()
