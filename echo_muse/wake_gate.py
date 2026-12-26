"""Takes the wake word only when it starts a request, not when it comes up in the middle of talking.

Smart speakers are called after a pause: "...and then I said oye mius..." in a conversation in the room is someone
talking, not someone calling. The detector fires at the end of the phrase, so the gate looks at the stretch of audio
just before it: mostly voice there means it was said mid-sentence.
"""
from collections import deque

WORD_SECONDS = 1.1       # the wake phrase itself, voice of course
LOOKBACK_SECONDS = 0.8   # the stretch before it that has to be mostly quiet
MAX_VOICE_SHARE = 0.4


class WakeGate:
    def __init__(self) -> None:
        self._history: deque[tuple[bool, float]] = deque()
        self._kept = 0.0

    def feed(self, speech: bool, seconds: float) -> None:
        self._history.append((speech, seconds))
        self._kept += seconds
        while self._history and self._kept - self._history[0][1] >= WORD_SECONDS + LOOKBACK_SECONDS:
            self._kept -= self._history.popleft()[1]

    def allows(self) -> bool:
        voice = quiet = 0.0
        skipped = 0.0
        for speech, seconds in reversed(self._history):
            if skipped < WORD_SECONDS:
                skipped += seconds
                continue
            if speech:
                voice += seconds
            else:
                quiet += seconds
        if voice + quiet == 0:
            return True
        return voice / (voice + quiet) <= MAX_VOICE_SHARE
