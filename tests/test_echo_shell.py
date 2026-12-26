import asyncio
import unittest
from unittest import mock

from echo_muse import echo_shell


class FakeAdb:
    def __init__(self, answers: list[tuple[int, str]]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, ...]] = []

    async def __call__(self, *command: str) -> tuple[int, str]:
        self.calls.append(command)
        return self.answers.pop(0) if command[0] == "-s" else (0, "")


def run_shell(fake: FakeAdb, script: str = "true") -> str:
    with mock.patch.object(echo_shell, "adb", fake):
        return asyncio.run(echo_shell.shell("echo:5555", script))


class ShellTest(unittest.TestCase):
    def test_uses_the_link_already_up_without_connecting(self):
        fake = FakeAdb([(0, "ok\n")])
        self.assertEqual(run_shell(fake), "ok\n")
        self.assertEqual([call[0] for call in fake.calls], ["-s"])

    def test_reconnects_once_when_there_is_no_link(self):
        fake = FakeAdb([(1, "error: device 'echo:5555' not found"), (0, "ok\n")])
        self.assertEqual(run_shell(fake), "ok\n")
        self.assertEqual([call[0] for call in fake.calls], ["-s", "disconnect", "connect", "-s"])

    def test_a_failing_script_is_not_run_twice(self):
        fake = FakeAdb([(1, "sendevent: no such device")])
        with self.assertRaises(OSError):
            run_shell(fake)
        self.assertEqual(len(fake.calls), 1)


class GuardTest(unittest.TestCase):
    def test_only_the_bridge_reaches_the_ports(self):
        script = echo_shell.guard_script("192.168.1.169", [5555, 16700])
        self.assertIn("-s 192.168.1.169 -j RETURN", script)
        self.assertIn("--dports 5555,16700 -j DROP", script)
        self.assertIn("ip6tables", script)  # adbd listens on IPv6 too
        self.assertIn("-t raw", script)  # the table the Echo's own firewall never rebuilds

    def test_refuses_anything_but_an_address(self):
        with self.assertRaises(ValueError):
            echo_shell.guard_script("1.2.3.4; reboot", [5555])


if __name__ == "__main__":
    unittest.main()
