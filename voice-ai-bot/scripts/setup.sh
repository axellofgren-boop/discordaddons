#!/bin/sh
# Installs everything the bot needs. Codespaces runs this automatically when it is
# created; you can also run it yourself any time: sh scripts/setup.sh
set -e
cd "$(dirname "$0")/.."

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "Installing FFmpeg..."
  sudo apt-get update -y && sudo apt-get install -y ffmpeg
fi

echo "Installing the voice engines (Kokoro, Edge and Piper)..."
python3 -m pip install --user --quiet piper-tts edge-tts kokoro-onnx soundfile

echo "Installing the bot's packages..."
npm install

npm run voices

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env: paste your DISCORD_TOKEN and GROQ_API_KEY into it."
fi

echo "Setup done. Next: npm run doctor"
