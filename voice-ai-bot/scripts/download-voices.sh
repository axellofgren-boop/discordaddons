#!/bin/sh
# Downloads the Piper voice named in .env (PIPER_VOICE) into ./voices.
# Piper voices are free and come from huggingface.co/rhasspy/piper-voices.
set -e
cd "$(dirname "$0")/.."

VOICE="${PIPER_VOICE:-}"
if [ -z "$VOICE" ] && [ -f .env ]; then
  VOICE=$(grep -E '^PIPER_VOICE=' .env | tail -n 1 | cut -d= -f2-)
fi
VOICE="${VOICE:-en_US-lessac-medium}"

mkdir -p voices
echo "Downloading Piper voice: $VOICE"
python3 -m piper.download_voices --download-dir voices "$VOICE"
echo "Done. Voices in ./voices:"
ls voices
