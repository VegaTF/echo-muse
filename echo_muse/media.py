"""Music a phone plays on the Echo over Bluetooth, controlled by voice as on Alexa. hassmic gives no playback state
over Wyoming, so the bridge watches the Echo's audio output while idle, and presses the Echo's action button the way
a person would: once pauses or resumes, twice skips forward, three times back (with "Double and triple press" on)."""
import logging

log = logging.getLogger(__name__)

LOOK_SECONDS = 3  # how often the output is looked at while idle


class Music:
    def __init__(self, echo) -> None:
        self.echo = echo
        self.state = "none"  # "playing", "paused" (by voice, so resumable) or "none"
        self._running_looks = 0

    async def look(self) -> None:
        """Called while nothing of the speaker's own plays: a running output is then the phone's music."""
        if await self.echo.output_running():
            self._running_looks += 1
            if self._running_looks >= 2:
                self.state = "playing"
        else:
            self._running_looks = 0
            if self.state == "playing":
                self.state = "none"

    async def pause(self) -> bool:
        return await self._press("playing", 1, "paused")

    async def resume(self) -> bool:
        return await self._press("paused", 1, "playing")

    async def next(self) -> bool:
        return await self._press_any(2)

    async def previous(self) -> bool:
        return await self._press_any(3)

    async def _press(self, needed: str, times: int, then: str) -> bool:
        if self.state != needed:
            return False
        await self.echo.press_action(times)
        self.state = then
        log.info("music %s", then)
        return True

    async def _press_any(self, times: int) -> bool:
        if self.state == "none":
            return False
        await self.echo.press_action(times)
        self.state = "playing"
        log.info("music skipped %s", "forward" if times == 2 else "back")
        return True
