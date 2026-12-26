"""The Echo's volume, stepped with its own volume buttons (pressed over adb, as root on the Echo)."""
import logging

from .echo_shell import BUTTONS, shell

log = logging.getLogger(__name__)

KEY_VOLUME_DOWN, KEY_VOLUME_UP = 114, 115
MAX_STEPS = 10


async def change_volume(target: str, steps: int) -> None:
    """Positive steps louder, negative quieter."""
    steps = max(-MAX_STEPS, min(MAX_STEPS, steps))
    if not steps:
        return
    key = KEY_VOLUME_UP if steps > 0 else KEY_VOLUME_DOWN
    press = (f"sendevent {BUTTONS} 1 {key} 1; sendevent {BUTTONS} 0 0 0; "
             f"sendevent {BUTTONS} 1 {key} 0; sendevent {BUTTONS} 0 0 0; sleep 0.15; ")
    await shell(target, press * abs(steps))
    log.info("volume %+d", steps)
