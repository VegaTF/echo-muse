"""A wake word model of your own (openWakeWord, ONNX), in place of the SDK's "Hey Muse": same interface, feed()
on 16 kHz PCM and reset()."""
import logging
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

FRAME_SAMPLES = 1280  # 80 ms, the step openWakeWord scores at
THRESHOLDS = {"low": 0.7, "default": 0.5, "high": 0.35}
VERIFIER_GATE = 0.3  # the model's score above which the verifier is asked


class OwnWakeWord:
    def __init__(self, model_path: Path, sensitivity: str = "default", verifier_path: Path | None = None) -> None:
        from openwakeword.model import Model
        self.threshold = THRESHOLDS[sensitivity]
        name = model_path.stem
        # The verifier, trained on the owner's voice, rescores whatever the model lets through: other voices drop out.
        verifier = {"custom_verifier_models": {name: str(verifier_path)},
                    "custom_verifier_threshold": VERIFIER_GATE} if verifier_path else {}
        self._model = Model(wakeword_models=[str(model_path)], inference_framework="onnx", **verifier)
        self._name = name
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


class ShadowWakeWord:
    """Runs a candidate wake word next to the real one and only logs where it would have woken the speaker: its
    false wakes at home get counted from the journal before it is trusted with the job."""

    def __init__(self, detector) -> None:
        self._detector = detector

    def feed(self, pcm16k: bytes) -> None:
        if self._detector.feed(pcm16k):
            log.info("shadow wake word heard (score %.2f)", self._detector.last_score)
            self._detector.reset()
