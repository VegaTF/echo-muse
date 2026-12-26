"""A wake word model of your own (openWakeWord, ONNX), in place of the SDK's "Hey Muse": same interface, feed()
on 16 kHz PCM and reset()."""
from pathlib import Path

import numpy as np

FRAME_SAMPLES = 1280  # 80 ms, the step openWakeWord scores at
THRESHOLDS = {"low": 0.7, "default": 0.5, "high": 0.35}


class OwnWakeWord:
    def __init__(self, model_path: Path, sensitivity: str = "default") -> None:
        from openwakeword.model import Model
        self.threshold = THRESHOLDS[sensitivity]
        self._model = Model(wakeword_models=[str(model_path)], inference_framework="onnx")
        self._name = next(iter(self._model.models))
        self._pending = b""
        self.last_score = 0.0

    def feed(self, pcm16k: bytes) -> bool:
        self._pending += pcm16k
        heard = False
        while len(self._pending) >= FRAME_SAMPLES * 2:
            frame, self._pending = self._pending[:FRAME_SAMPLES * 2], self._pending[FRAME_SAMPLES * 2:]
            self.last_score = float(self._model.predict(np.frombuffer(frame, dtype=np.int16))[self._name])
            heard = heard or self.last_score >= self.threshold
        return heard

    def reset(self) -> None:
        self._model.reset()
        self._pending = b""
