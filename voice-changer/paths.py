"""Where the app keeps your files: next to VoiceChanger.exe (or next to app.py)."""

import sys
from pathlib import Path


def app_folder() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent
