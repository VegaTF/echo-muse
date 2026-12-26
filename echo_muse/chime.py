"""The short sound that tells the user the speaker has stopped listening."""
import math
from array import array

from .audio import MUSE_RATE

# Two soft falling notes, like closing a door gently.
NOTES = ((880.0, 0.11), (660.0, 0.16))
VOLUME = 0.18
FADE_SECONDS = 0.015


def closing_chime(rate: int = MUSE_RATE) -> bytes:
    samples = array("h")
    for frequency, seconds in NOTES:
        count = int(rate * seconds)
        fade = int(rate * FADE_SECONDS)
        for index in range(count):
            envelope = min(1.0, index / fade, (count - index) / fade) * (1 - 0.5 * index / count)
            samples.append(int(32767 * VOLUME * envelope * math.sin(2 * math.pi * frequency * index / rate)))
    return samples.tobytes()
