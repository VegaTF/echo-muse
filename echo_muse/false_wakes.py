"""Keeps the audio around wake words that led nowhere, as negative examples for training the wake word model."""
import time
import wave
from collections import deque
from pathlib import Path

PRE_ROLL_SECONDS = 2.5
MAX_CLIPS = 300
BYTES_PER_SECOND = 32000  # 16 kHz, 16-bit mono


class PreRoll:
    """The last seconds of microphone audio, so the wake word itself can be kept once it turns out false."""

    def __init__(self, seconds: float = PRE_ROLL_SECONDS) -> None:
        self._chunks: deque[bytes] = deque()
        self._size = 0
        self._limit = int(seconds * BYTES_PER_SECOND)

    def feed(self, pcm16k: bytes) -> None:
        self._chunks.append(pcm16k)
        self._size += len(pcm16k)
        while self._chunks and self._size - len(self._chunks[0]) >= self._limit:
            self._size -= len(self._chunks.popleft())

    def snapshot(self) -> bytes:
        return b"".join(self._chunks)[-self._limit:]


class FalseWakeLog:
    def __init__(self, directory: Path, max_clips: int = MAX_CLIPS) -> None:
        self.directory = directory
        self.max_clips = max_clips

    def save(self, pcm16k: bytes) -> Path | None:
        if not pcm16k:
            return None
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.monotonic_ns() % 1000000}.wav"
        with wave.open(str(path), "wb") as clip:
            clip.setnchannels(1)
            clip.setsampwidth(2)
            clip.setframerate(16000)
            clip.writeframes(pcm16k)
        self._drop_oldest()
        return path

    def _drop_oldest(self) -> None:
        clips = sorted(self.directory.glob("*.wav"))
        for old in clips[:max(0, len(clips) - self.max_clips)]:
            old.unlink(missing_ok=True)


class OwnWakeClips:
    """Labels the audio of each call the own wake word started, from how the call went: the owner asking something
    after it is a real "oye mius" (positive), nobody speaking a false wake (negative). Everyday use trains it."""

    def __init__(self, directory: Path) -> None:
        self.positive = FalseWakeLog(directory / "positive")
        self.negative = FalseWakeLog(directory / "negative")

    def keep(self, pcm16k: bytes, spoke: bool) -> Path | None:
        return (self.positive if spoke else self.negative).save(pcm16k)
