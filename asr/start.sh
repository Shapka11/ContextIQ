#!/bin/sh
set -eu
model="${ASR_MODEL:-auto}"
if [ "$model" = auto ]; then
  if [ -f /models/ggml-small-q5_1.bin ]; then model=small-q5_1; else model=base; fi
fi
case "$model" in
  base) weights=/models/ggml-base.bin ;;
  small-q5_1) weights=/models/ggml-small-q5_1.bin ;;
  *) echo 'ASR_MODEL must be auto, base or small-q5_1' >&2; exit 1 ;;
esac
if [ ! -r "$weights" ]; then
  echo "Whisper weights missing: $weights. Restore the weight bundle or run make asr-model." >&2
  exit 1
fi
echo "Whisper model: $model; language: ru"
exec whisper-server --host 0.0.0.0 --port 8080 --model "$weights" --language ru --threads 4 --no-context --suppress-nst "$@"
