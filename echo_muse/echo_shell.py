"""Commands run on the Echo over adb (root, over Wi-Fi): its buttons, its configuration, its log."""
import asyncio
import os

ADB_TIMEOUT_SECONDS = 15
HASSMIC_DIR = "/data/local/hassmic"
CONF = f"{HASSMIC_DIR}/hassmic.conf"
SAVED_CONF = f"{CONF}.wyoming"  # the normal configuration while pairing runs on ESPHome
BUTTONS = "/dev/input/event3"  # gpio-keys on the Echo Dot 4
KEY_ACTION = 138               # the action button (KEY_HELP)
RESTART_HASSMIC = "kill -TERM $(pidof hassmic); sleep 3; setprop ctl.restart hassmic"


async def adb(*command: str) -> tuple[int, str]:
    # ADB_HOME: the account whose adb key the Echo trusts, when the service runs as another user.
    env = {**os.environ, "HOME": os.environ.get("ADB_HOME") or os.environ.get("HOME") or "/root"}
    process = await asyncio.create_subprocess_exec("adb", *command, env=env, stdout=asyncio.subprocess.PIPE,
                                                   stderr=asyncio.subprocess.STDOUT)
    output, _ = await asyncio.wait_for(process.communicate(), ADB_TIMEOUT_SECONDS)
    return process.returncode, output.decode(errors="replace")


# adb's own words when there is no working link to the device, as opposed to the script itself failing.
NOT_CONNECTED = ("not found", "offline", "error: closed", "no devices", "cannot connect")


async def shell(target: str, script: str) -> str:
    """Runs a script over the adb link that is already up, connecting only when there is none.  "adb connect" on a
    connected device still opens a TCP connection that the Echo's adbd never closes: run every few seconds, they
    piled up until adbd took no more and adb over Wi-Fi was gone until a reboot."""
    code, output = await adb("-s", target, "shell", script)
    if code != 0 and any(words in output for words in NOT_CONNECTED):
        await adb("disconnect", target)  # a stale link would keep answering "offline"
        await adb("connect", target)
        code, output = await adb("-s", target, "shell", script)
    if code != 0:
        raise OSError(f"adb failed: {output.strip()[:120]}")
    return output


class EchoShell:
    def __init__(self, target: str) -> None:
        self.target = target

    async def run(self, script: str) -> str:
        return await shell(self.target, script)

    async def use_esphome(self) -> None:
        await self.run(f"cp {CONF} {SAVED_CONF} && sed -i 's/^PROTO=.*/PROTO=esphome/' {CONF} && "
                       f"{RESTART_HASSMIC}")

    async def restore_protocol(self) -> bool:
        """Back to the saved configuration, if pairing left it changed (also after a crash); True if it was."""
        output = await self.run(f"if [ -f {SAVED_CONF} ]; then mv {SAVED_CONF} {CONF} && {RESTART_HASSMIC}; "
                                f"echo restored; fi")
        return "restored" in output

    async def output_running(self) -> bool:
        output = await self.run("cat /proc/asound/card0/pcm*p/sub0/status")
        return "RUNNING" in output

    async def press_action(self, times: int) -> None:
        press = f"sendevent {BUTTONS} 1 {KEY_ACTION} 1; sendevent {BUTTONS} 0 0 0; " \
                f"sendevent {BUTTONS} 1 {KEY_ACTION} 0; sendevent {BUTTONS} 0 0 0; sleep 0.12; "
        await self.run(press * times)

    async def log_lines(self) -> int:
        return int((await self.run(f"wc -l < {HASSMIC_DIR}/boot.log")).strip() or 0)

    async def log_since(self, line: int) -> str:
        return await self.run(f"tail -n +{line + 1} {HASSMIC_DIR}/boot.log")
