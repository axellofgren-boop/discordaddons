"""Kokoro voice, kept running so the model loads only once.

Reads one JSON request per line on stdin: {"text": "...", "voice": "am_michael", "speed": 1.0}
Answers each on stdout with a 4-byte length (little-endian) and then that many
bytes of WAV audio. A length of 0 means it failed; the reason goes to stderr.
"""
import io
import json
import struct
import sys

import soundfile as sf
from kokoro_onnx import Kokoro

model_path, voices_path = sys.argv[1], sys.argv[2]
kokoro = Kokoro(model_path, voices_path)
out = sys.stdout.buffer
print("ready", file=sys.stderr, flush=True)

for line in sys.stdin:
    try:
        req = json.loads(line)
        samples, rate = kokoro.create(
            req["text"], voice=req.get("voice", "am_michael"),
            speed=float(req.get("speed", 1.0)), lang="en-us",
        )
        buf = io.BytesIO()
        sf.write(buf, samples, rate, format="WAV", subtype="PCM_16")
        wav = buf.getvalue()
    except Exception as err:  # keep serving the next request
        print(f"kokoro failed: {err}", file=sys.stderr, flush=True)
        wav = b""
    out.write(struct.pack("<I", len(wav)) + wav)
    out.flush()
