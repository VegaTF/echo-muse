"""Trains the own wake word's voice verifier again from everything recorded so far: the first recording session and
the clips the speaker kept from everyday use (false_wakes.OwnWakeClips). A minute of CPU, no GPU."""
import logging
from pathlib import Path

from .config import Settings

log = logging.getLogger(__name__)

RECORDINGS_DIR = Path(__file__).resolve().parents[1] / "recordings"
MIN_CLIPS = 10  # of each kind: fewer teaches it nothing


def clips(settings: Settings) -> tuple[list[Path], list[Path]]:
    kept = settings.state_dir / "wake-clips"
    positive = sorted(RECORDINGS_DIR.glob("positive/*.wav")) + sorted(kept.glob("positive/*.wav"))
    # background/: optional everyday sound (TV, music, other voices), which keeps it from taking any voice for yours
    negative = (sorted(RECORDINGS_DIR.glob("negative/*.wav")) + sorted(RECORDINGS_DIR.glob("background/*.wav"))
                + sorted(kept.glob("negative/*.wav"))
                + sorted((settings.state_dir / "false-wakes").glob("*.wav")))
    return positive, negative


def retrain(settings: Settings) -> tuple[Path, tuple[int, int]]:
    from openwakeword.custom_verifier_model import train_custom_verifier
    positive, negative = clips(settings)
    if len(positive) < MIN_CLIPS or len(negative) < MIN_CLIPS:
        raise ValueError(f"hacen falta al menos {MIN_CLIPS} grabaciones de cada tipo "
                         f"(hay {len(positive)} tuyas y {len(negative)} de otras cosas)")
    output = settings.state_dir / "wake-verifier.pkl"
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".tmp.pkl")
    train_custom_verifier(positive_reference_clips=[str(path) for path in positive],
                          negative_reference_clips=[str(path) for path in negative],
                          output_path=str(temporary), model_name=str(settings.second_wake_model),
                          inference_framework="onnx")
    temporary.replace(output)
    log.info("wake verifier trained on %d own and %d other clips", len(positive), len(negative))
    return output, (len(positive), len(negative))


def main() -> None:
    """Run apart from the bridge (the panel starts it niced), so a minute of training never stalls the microphone."""
    import json
    from .config import load_settings
    logging.basicConfig(level=logging.WARNING)
    path, (positive, negative) = retrain(load_settings())
    print(json.dumps({"path": str(path), "positive": positive, "negative": negative}))


if __name__ == "__main__":
    main()
