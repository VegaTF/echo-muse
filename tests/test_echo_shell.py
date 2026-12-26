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


if __name__ == "__main__":
    unittest.main()
