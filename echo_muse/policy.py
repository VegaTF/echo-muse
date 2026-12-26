"""When the speaker may talk on its own: not in quiet hours, and only with someone at home."""
import asyncio
from datetime import time


def parse_quiet_hours(text: str) -> tuple[time, time] | None:
    """"23:00-08:00", or "" for none."""
    if not text.strip():
        return None
    try:
        start, end = (time.fromisoformat(part.strip()) for part in text.split("-"))
    except ValueError:
        raise ValueError(f"QUIET_HOURS must look like 23:00-08:00, not {text!r}") from None
    return start, end


def in_quiet_hours(quiet: tuple[time, time] | None, now: time) -> bool:
    if quiet is None:
        return False
    start, end = quiet
    return start <= now < end if start <= end else now >= start or now < end


async def someone_home(hosts: list[str], timeout: float = 1.5) -> bool:
    """Whether any of these phones answers on the LAN; with none configured, assume yes.

    Phones sleep their Wi-Fi, so one missed ping is not absence: three tries.
    """
    if not hosts:
        return True
    for _ in range(3):
        for host in hosts:
            process = await asyncio.create_subprocess_exec(
                "ping", "-c", "1", "-W", str(int(timeout)), host,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            if await process.wait() == 0:
                return True
        await asyncio.sleep(1)
    return False
