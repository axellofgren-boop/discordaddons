"""Instant replay: "clip that!" for funny moments in a call.

When you switch it on, the app keeps the last 30 seconds of what you hear
(your friends in Discord, through Windows' loopback of your headphones) plus
your own changed voice, in memory only. Nothing touches the disk until you
press "Clip it" (Ctrl+Shift+C): then the last few seconds are saved as a
.wav in the sounds folder, ready for the soundboard. Switching it off throws
the memory away.
"""

import collections
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from pedalboard.io import AudioFile

BUFFER_SECONDS = 30


class ReplayBuffer:
    """A ring buffer the mic callback writes to every 10 ms.

    The loopback thread drops what it hears into a small queue; each mic
    block takes the same amount from it, so both stay in step even when
    Discord is silent and the loopback delivers nothing.
    """

    def __init__(self, samplerate: int, seconds: int = BUFFER_SECONDS):
        self.samplerate = samplerate
        self.size = samplerate * seconds
        self._ring = np.zeros(self.size, dtype=np.float32)
        self._pos = 0
        self._filled = 0
        self._incoming = collections.deque()
        self._incoming_len = 0
        self._lock = threading.Lock()

    def add_heard(self, block: np.ndarray):
        """Audio from the loopback (what you hear), any block size."""
        with self._lock:
            self._incoming.append(block.astype(np.float32, copy=False))
            self._incoming_len += len(block)
            limit = self.samplerate // 5  # keep at most 200 ms waiting
            while self._incoming_len > limit and self._incoming:
                self._incoming_len -= len(self._incoming.popleft())

    def _take_heard(self, frames: int) -> np.ndarray:
        out = np.zeros(frames, dtype=np.float32)
        filled = 0
        while filled < frames and self._incoming:
            chunk = self._incoming[0]
            n = min(frames - filled, len(chunk))
            out[filled : filled + n] = chunk[:n]
            filled += n
            if n == len(chunk):
                self._incoming.popleft()
            else:
                self._incoming[0] = chunk[n:]
            self._incoming_len -= n
        return out

    def add_voice(self, block: np.ndarray):
        """Your own (changed) voice, called from the mic callback."""
        with self._lock:
            mixed = block + self._take_heard(len(block))
            n = len(mixed)
            end = self._pos + n
            if end <= self.size:
                self._ring[self._pos : end] = mixed
            else:
                first = self.size - self._pos
                self._ring[self._pos :] = mixed[:first]
                self._ring[: n - first] = mixed[first:]
            self._pos = end % self.size
            self._filled = min(self.size, self._filled + n)

    def last(self, seconds: float) -> np.ndarray:
        with self._lock:
            n = min(self._filled, int(seconds * self.samplerate))
            start = (self._pos - n) % self.size
            if start + n <= self.size:
                return self._ring[start : start + n].copy()
            return np.concatenate([self._ring[start:], self._ring[: self._pos]])

    def clear(self):
        with self._lock:
            self._ring[:] = 0
            self._pos = self._filled = 0
            self._incoming.clear()
            self._incoming_len = 0


def trim_silence(audio: np.ndarray, samplerate: int, threshold: float = 0.01) -> np.ndarray:
    """Cuts quiet bits from the start and end, keeping 0.1 s of padding."""
    loud = np.flatnonzero(np.abs(audio) > threshold)
    if len(loud) == 0:
        return audio[:0]
    pad = samplerate // 10
    return audio[max(0, loud[0] - pad) : loud[-1] + pad]


def save_clip(audio: np.ndarray, samplerate: int, folder: Path) -> Path | None:
    """Saves a clip as a .wav in the sounds folder. None if it was silent."""
    audio = trim_silence(audio, samplerate)
    if len(audio) < samplerate // 4:
        return None
    peak = float(np.max(np.abs(audio)))
    audio = audio * np.float32(0.9 / peak)
    name = datetime.now().strftime("Clip %Y-%m-%d %H.%M.%S.wav")
    path = folder / name
    with AudioFile(str(path), "w", samplerate, 1) as f:
        f.write(audio[np.newaxis, :])
    return path


def list_loopbacks():
    """Names of things you can record from (your speakers and headphones)."""
    import soundcard as sc

    return [m.name for m in sc.all_microphones(include_loopback=True) if m.isloopback]


def default_loopback():
    import soundcard as sc

    return sc.default_speaker().name


class LoopbackListener:
    """Reads what plays on a speaker/headphones and feeds the replay buffer."""

    def __init__(self, replay: ReplayBuffer, device_name: str):
        self.replay = replay
        self.device_name = device_name
        self.error = None
        self._running = False
        self._thread = None

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self):
        if sys.platform == "win32":
            try:  # audio APIs need COM set up on this thread
                import ctypes

                ctypes.windll.ole32.CoInitializeEx(None, 0)
            except Exception:
                pass
        try:
            import soundcard as sc

            mic = sc.get_microphone(self.device_name, include_loopback=True)
            sr = self.replay.samplerate
            with mic.recorder(samplerate=sr, channels=2, blocksize=sr // 50) as rec:
                while self._running:
                    data = rec.record(numframes=sr // 100)
                    if len(data):
                        self.replay.add_heard(data.mean(axis=1).astype(np.float32))
                    else:
                        time.sleep(0.005)
        except Exception as exc:
            self.error = str(exc)
            self._running = False
