#!/usr/bin/env bash
# Prepares the openWakeWord training environment and datasets (several GB, run once).
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$PATH"
[ -d piper-sample-generator ] || git clone -q https://github.com/rhasspy/piper-sample-generator
[ -f piper-sample-generator/models/en_US-libritts_r-medium.pt ] || \
  curl -sSfL -o piper-sample-generator/models/en_US-libritts_r-medium.pt \
  https://github.com/rhasspy/piper-sample-generator/releases/download/v2.0.0/en_US-libritts_r-medium.pt
[ -d openwakeword ] || git clone -q https://github.com/dscripka/openwakeword
[ -d .venv ] || uv venv -q --python 3.10 .venv
. .venv/bin/activate
uv pip install -q --index-strategy unsafe-best-match --extra-index-url https://download.pytorch.org/whl/cpu \
  "torch==2.1.2+cpu" "torchaudio==2.1.2+cpu" piper-phonemize webrtcvad mutagen==1.47.0 torchinfo==1.8.0 \
  torchmetrics==1.2.0 speechbrain==0.5.14 audiomentations==0.33.0 torch-audiomentations==0.11.0 acoustics==0.2.6 \
  tensorflow-cpu==2.8.1 tensorflow_probability==0.16.0 onnx_tf==1.10.0 pronouncing==0.2.0 datasets==2.14.6 \
  deep-phonemizer==0.0.19 "pyarrow<15" soundfile librosa "numpy<1.24" "protobuf<3.21" scipy pyyaml tqdm onnxruntime "setuptools<70"
uv pip install -q -e ./openwakeword
M=openwakeword/openwakeword/resources/models; mkdir -p $M
for f in embedding_model.onnx embedding_model.tflite melspectrogram.onnx melspectrogram.tflite; do
  [ -f $M/$f ] || curl -sSfL -o $M/$f https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/$f
done
mkdir -p data && cd data
for f in openwakeword_features_ACAV100M_2000_hrs_16bit.npy validation_set_features.npy; do
  [ -f $f ] || curl -sSfL -o $f.part https://huggingface.co/datasets/davidscripka/openwakeword_features/resolve/main/$f && mv $f.part $f
done
echo SETUP_DONE
