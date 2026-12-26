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


def alarm_tone(rate: int = MUSE_RATE, loudness: float = 1.0) -> bytes:
    """An alarm clock: four quick square-ish beeps and a pause (about 1 s), as bedside clocks do."""
    samples = array("h")
    beep, gap, pause = int(rate * 0.09), int(rate * 0.06), int(rate * 0.45)
    amplitude = 32767 * 0.5 * max(0.1, min(1.0, loudness))
    for _ in range(4):
        for index in range(beep):
            envelope = min(1.0, index / 120, (beep - index) / 120)
            # A sine with its third harmonic: the hard edge of a buzzer without its harshness.
            phase = 2 * math.pi * 2000 * index / rate
            samples.append(int(amplitude * envelope * (0.8 * math.sin(phase) + 0.2 * math.sin(3 * phase))))
        samples.extend([0] * gap)
    samples.extend([0] * pause)
    return samples.tobytes()


def attention_chime(rate: int = MUSE_RATE) -> bytes:
    """The closing notes rising: the speaker is about to say something on its own."""
    rising = array("h")
    for frequency, seconds in reversed(NOTES):
        count = int(rate * seconds)
        fade = int(rate * FADE_SECONDS)
        for index in range(count):
            envelope = min(1.0, index / fade, (count - index) / fade)
            rising.append(int(32767 * VOLUME * envelope * math.sin(2 * math.pi * frequency * index / rate)))
    return rising.tobytes()
