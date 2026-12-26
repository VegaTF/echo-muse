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


if __name__ == "__main__":
    unittest.main()
