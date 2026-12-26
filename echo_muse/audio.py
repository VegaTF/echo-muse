"""Audio plumbing between the Echo (16 kHz) and Muse (24 kHz), both mono PCM16LE."""
import array
import time

ECHO_RATE = 16000
MUSE_RATE = 24000
BYTES_PER_SECOND = MUSE_RATE * 2


class Upsampler16To24:
    """Linear 2:3 interpolation that keeps state across chunks, enough for speech recognition."""

    STEP = ECHO_RATE / MUSE_RATE

    def __init__(self) -> None:
        self._carry = 0  # last sample of the previous chunk
        self._base = -1  # input index of the carried sample
        self._time = 0.0  # input position of the next output sample

    def feed(self, pcm: bytes) -> bytes:
        samples = array.array("h", [self._carry]) + array.array("h", pcm)
        out = array.array("h")
        while True:
            index = int(self._time) - self._base
            if index + 1 >= len(samples):
                break
            fraction = self._time - int(self._time)
            left, right = samples[index], samples[index + 1]
            out.append(int(left + (right - left) * fraction))
            self._time += self.STEP
        self._base += len(samples) - 1
        self._carry = samples[-1]
        return out.tobytes()


def split_frames(pcm: bytes, frame_bytes: int):
    for start in range(0, len(pcm), frame_bytes):
        yield pcm[start:start + frame_bytes]


class PlaybackClock:
    """Estimates how much sent audio the Echo has not played yet, since Wyoming gives no buffer level."""

    def __init__(self) -> None:
        self._ends_at = 0.0

    def add(self, byte_count: int) -> None:
        now = time.monotonic()
        self._ends_at = max(self._ends_at, now) + byte_count / BYTES_PER_SECOND

    def pending_bytes(self) -> int:
        return max(0, int((self._ends_at - time.monotonic()) * BYTES_PER_SECOND))

    def reset(self) -> None:
        self._ends_at = 0.0


def rms(pcm: bytes) -> float:
    samples = array.array("h", pcm)
    if not samples:
        return 0.0
    return (sum(sample * sample for sample in samples) / len(samples)) ** 0.5


class VoiceActivity:
    """Tells speech from the room's background by comparing each chunk with a learned noise floor."""

    MIN_SPEECH_RMS = 600
    FLOOR_FACTOR = 3.0

    def __init__(self, floor: float = 200.0) -> None:
        self.floor = floor

    def learn_background(self, pcm: bytes) -> None:
        # Falls fast to a quieter room but rises slowly, so a long stretch of talking is not taken for background.
        level = rms(pcm)
        rate = 0.1 if level < self.floor else 0.002
        self.floor += rate * (level - self.floor)

    def is_speech(self, pcm: bytes) -> bool:
        return rms(pcm) >= max(self.MIN_SPEECH_RMS, self.floor * self.FLOOR_FACTOR)
