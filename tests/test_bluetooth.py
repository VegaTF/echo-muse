import asyncio
import unittest

from echo_muse.bluetooth import Pairing


class FakeShell:
    def __init__(self, log_after=""):
        self.calls = []
        self.log_after = log_after

    async def use_esphome(self):
        self.calls.append("esphome")

    async def restore_protocol(self):
        self.calls.append("wyoming")
        return True

    async def log_lines(self):
        return 100

    async def log_since(self, line):
        return self.log_after


class FakeSwitch:
    def __init__(self, turns_off_after=None, fails=False):
        self.states = []
        self.turns_off_after = turns_off_after
        self.fails = fails
        self.closed = False

    async def open(self):
        if self.fails:
            raise OSError("no ESPHome")

    async def set(self, on):
        self.states.append(on)

    async def is_on(self):
        if self.turns_off_after is not None and len(self.states) and self.turns_off_after <= 0:
            return False
        if self.turns_off_after is not None:
            self.turns_off_after -= 1
        return bool(self.states and self.states[-1])

    async def close(self):
        self.closed = True


def run(pairing):
    return asyncio.run(pairing.run())


class PairingTest(unittest.TestCase):
    def test_a_phone_pairs(self):
        shell = FakeShell("boot+1 a2dp: paired with 0a1b2c3d4e5f (key type 4)\n")
        switch = FakeSwitch()
        self.assertEqual(run(Pairing(shell, switch, poll_seconds=0.01, timeout_seconds=1)), "paired")
        self.assertEqual(shell.calls, ["esphome", "wyoming"])
        self.assertEqual(switch.states, [True, False])
        self.assertTrue(switch.closed)

    def test_nobody_pairs_in_time(self):
        shell, switch = FakeShell(), FakeSwitch()
        self.assertEqual(run(Pairing(shell, switch, poll_seconds=0.01, timeout_seconds=0.1)), "timeout")
        self.assertEqual(shell.calls[-1], "wyoming")

    def test_the_echo_ends_pairing_by_itself(self):
        shell, switch = FakeShell(), FakeSwitch(turns_off_after=2)
        self.assertEqual(run(Pairing(shell, switch, poll_seconds=0.01, timeout_seconds=5)), "timeout")

    def test_esphome_unreachable_still_goes_back_to_muse(self):
        shell, switch = FakeShell(), FakeSwitch(fails=True)
        pairing = Pairing(shell, switch, poll_seconds=0.01, timeout_seconds=1, connect_seconds=0.05)
        self.assertEqual(run(pairing), "failed")
        self.assertEqual(shell.calls, ["esphome", "wyoming"])

    def test_a_known_phone_reconnecting_counts(self):
        shell = FakeShell("boot+1 a2dp: 0a1b2c3d4e5f connected\n")
        self.assertEqual(run(Pairing(shell, FakeSwitch(), poll_seconds=0.01, timeout_seconds=1)), "paired")


if __name__ == "__main__":
    unittest.main()
