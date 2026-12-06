"""Personal soundboard: plays clips into your mic output, mixed with your voice.

Put .mp3, .wav, .ogg or .flac files in the "sounds" folder next to the app.
They are sorted by name: the first nine get Ctrl+Shift+1..9, and
Ctrl+Shift+0 stops all sounds. Name files like "01 airhorn.mp3" to pick
the order.
"""

import os
import sys
import threading
from pathlib import Path

import numpy as np
from pedalboard.io import AudioFile

EXTENSIONS = {".mp3", ".wav", ".ogg", ".flac"}
MAX_SECONDS = 30  # longer files are cut, so one file can't hog the mic


def sounds_folder() -> Path:
    """The "sounds" folder next to VoiceChanger.exe (or next to app.py)."""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).parent
    else:
        base = Path(__file__).resolve().parent
    folder = base / "sounds"
    folder.mkdir(exist_ok=True)
    return folder


def load_clip(path: Path, samplerate: int) -> np.ndarray:
    """Reads an audio file as mono float32 at the given sample rate."""
    with AudioFile(str(path)).resampled_to(samplerate) as f:
        frames = min(f.frames, samplerate * MAX_SECONDS)
        audio = f.read(frames)
    mono = audio.mean(axis=0) if audio.ndim == 2 else audio
    peak = float(np.max(np.abs(mono))) if len(mono) else 0.0
    if peak > 1.0:
        mono = mono / peak
    return mono.astype(np.float32)


class Soundboard:
    def __init__(self, samplerate: int, folder: Path | None = None):
        self.samplerate = samplerate
        self.folder = folder or sounds_folder()
        self.volume = 0.8
        self.clips: list[tuple[str, np.ndarray]] = []
        self.errors: list[str] = []
        self._playing: list[list] = []  # [clip, position]
        self._lock = threading.Lock()
        self.reload()

    def reload(self):
        clips, errors = [], []
        for path in sorted(self.folder.iterdir(), key=lambda p: p.name.lower()):
            if path.suffix.lower() not in EXTENSIONS:
                continue
            try:
                clips.append((path.stem, load_clip(path, self.samplerate)))
            except Exception as exc:  # a broken file shouldn't stop the others
                errors.append(f"{path.name}: {exc}")
        with self._lock:
            self.clips = clips
            self._playing = []
        self.errors = errors

    def play(self, index: int):
        if 0 <= index < len(self.clips):
            with self._lock:
                self._playing.append([self.clips[index][1], 0])

    def stop(self):
        with self._lock:
            self._playing = []

    @property
    def active(self) -> bool:
        return bool(self._playing)

    def mix(self, frames: int) -> np.ndarray | None:
        """Next `frames` samples of all playing clips, or None if silent."""
        with self._lock:
            if not self._playing:
                return None
            out = np.zeros(frames, dtype=np.float32)
            still = []
            for item in self._playing:
                clip, pos = item
                chunk = clip[pos : pos + frames]
                out[: len(chunk)] += chunk
                item[1] = pos + frames
                if item[1] < len(clip):
                    still.append(item)
            self._playing = still
        return out * np.float32(self.volume)


def open_folder(folder: Path):
    if sys.platform == "win32":
        os.startfile(folder)  # noqa: S606 - opens Explorer on the user's own folder
