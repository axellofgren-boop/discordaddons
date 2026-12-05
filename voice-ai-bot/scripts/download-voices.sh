#!/bin/sh
# Downloads the Piper voice named in .env (PIPER_VOICE) into ./voices.
# Piper voices are free and come from huggingface.co/rhasspy/piper-voices.
set -e
cd "$(dirname "$0")/.."

VOICE="${PIPER_VOICE:-}"
if [ -z "$VOICE" ] && [ -f .env ]; then
  VOICE=$(grep -E '^PIPER_VOICE=' .env | tail -n 1 | cut -d= -f2-)
fi
VOICE="${VOICE:-en_US-ryan-high}"

mkdir -p voices
echo "Downloading Piper voice: $VOICE"
python3 -m piper.download_voices --download-dir voices "$VOICE"
# Kokoro: a natural English voice that runs here, used as a backup (about 350 MB).
KOKORO_URL=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
SIZE="${KOKORO_MODEL:-}"
if [ -z "$SIZE" ] && [ -f .env ]; then
  SIZE=$(grep -E '^KOKORO_MODEL=' .env | tail -n 1 | cut -d= -f2- | tr -d ' "')
fi
case "$SIZE" in
  int8) MODEL=kokoro-v1.0.int8.onnx ;;
  fp16) MODEL=kokoro-v1.0.fp16.onnx ;;
  *) MODEL=kokoro-v1.0.onnx ;;
esac
for FILE in "$MODEL" voices-v1.0.bin; do
  if [ ! -s "voices/$FILE" ]; then
    echo "Downloading Kokoro: $FILE"
    curl -fsSL -o "voices/$FILE.part" "$KOKORO_URL/$FILE" && mv "voices/$FILE.part" "voices/$FILE"
  fi
done
python3 -c "import kokoro_onnx" 2>/dev/null || python3 -m pip install --user --quiet kokoro-onnx soundfile

echo "Done. Voices in ./voices:"
ls voices
