"""Downloads room impulse responses and background audio for augmentation (as openWakeWord's notebook does)."""
import os
import subprocess
from pathlib import Path

import datasets
import numpy as np
import scipy.io.wavfile
from tqdm import tqdm

DATA = Path(__file__).parent / "data"


def save(path: Path, audio) -> None:
    scipy.io.wavfile.write(path, 16000, (np.clip(audio, -1, 1) * 32767).astype(np.int16))


def rirs() -> None:
    out = DATA / "mit_rirs"
    if out.exists():
        return
    out.mkdir(parents=True)
    for row in tqdm(datasets.load_dataset("davidscripka/MIT_environmental_impulse_responses", split="train",
                                          streaming=True), desc="rirs"):
        save(out / row["audio"]["path"].split("/")[-1], row["audio"]["array"])


def audioset() -> None:
    """One shard (about 2000 clips) of AudioSet's balanced set: everyday sounds the model must not wake on."""
    out = DATA / "audioset_16k"
    if out.exists():
        return
    shard = DATA / "bal_train09.parquet"
    if not shard.exists():
        subprocess.run(["curl", "-sSfL", "-o", str(shard), "https://huggingface.co/datasets/agkphysics/AudioSet/"
                        "resolve/main/data/bal_train/09.parquet"], check=True)
    # Read with pyarrow and decode each clip ourselves: this shard's metadata is newer than our `datasets`.
    import io
    from math import gcd

    import pyarrow.parquet as pq
    import soundfile
    from scipy.signal import resample_poly
    out.mkdir()
    table = pq.read_table(shard, columns=["video_id", "audio"]).to_pylist()
    for row in tqdm(table, desc="audioset"):
        try:
            samples, rate = soundfile.read(io.BytesIO(row["audio"]["bytes"]), dtype="float32", always_2d=True)
        except RuntimeError:
            continue  # a clip in a format soundfile cannot read
        samples = samples.mean(axis=1)
        if rate != 16000:
            common = gcd(16000, rate)
            samples = resample_poly(samples, 16000 // common, rate // common)
        save(out / f"{row['video_id']}.wav", samples)
    shard.unlink()


def fma(hours: float = 1.0) -> None:
    out = DATA / "fma"
    if out.exists():
        return
    out.mkdir()
    rows = datasets.load_dataset("rudraml/fma", name="small", split="train", streaming=True)
    rows = iter(rows.cast_column("audio", datasets.Audio(sampling_rate=16000)))
    for _ in tqdm(range(int(hours * 3600 / 30)), desc="fma"):
        row = next(rows)
        save(out / (row["audio"]["path"].split("/")[-1].replace(".mp3", ".wav")), row["audio"]["array"])


if __name__ == "__main__":
    os.chdir(Path(__file__).parent)
    rirs()
    audioset()
    fma()
    print("AUDIO_DONE")
