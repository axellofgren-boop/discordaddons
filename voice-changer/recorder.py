"""Instant replay: "clip that!" for funny moments in a call.

Optionally (Keep on disk), the same audio is also written to the
"recordings" folder in 5-minute .flac files, so you can cut clips later.
Old files are deleted once they're older than the time you picked, and
Clear memory deletes them all.

When you switch it on, the app keeps the last 30 seconds of what you hear
(your friends in Discord, through Windows' loopback of your headphones) plus
your own changed voice, in memory only. Nothing touches the disk until you
press "Clip it" (Ctrl+Shift+C): then the last few seconds are saved as a
.wav in the sounds folder, ready for the soundboard. Switching it off throws
the memory away.
"""

import collections
import queue
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from pedalboard.io import AudioFile

from paths import app_folder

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
        self.sink = None  # optional DiskRecorder
        self.voice_always = False  # True when hearing one app (your voice isn't in it)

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
        sink = self.sink
        if sink is not None:
            sink.push(mixed)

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


def default_clip_name() -> str:
    return datetime.now().strftime("Clip %d %b %H.%M.%S")


def unique_path(folder: Path, name: str, suffix: str = ".wav") -> Path:
    """A file name Windows accepts that doesn't overwrite another file."""
    safe = "".join(c for c in name if c not in '\\/:*?"<>|').strip().rstrip(".") or default_clip_name()
    path = folder / f"{safe}{suffix}"
    n = 2
    while path.exists():
        path = folder / f"{safe} ({n}){suffix}"
        n += 1
    return path


def save_clip(audio: np.ndarray, samplerate: int, folder: Path, name: str | None = None) -> Path | None:
    """Saves a clip as a .wav (quiet ends trimmed). None if it was silent."""
    audio = trim_silence(audio, samplerate)
    if len(audio) < samplerate // 4:
        return None
    return save_selection(audio, samplerate, folder, name or default_clip_name())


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


CHUNK_SECONDS = 300  # one file per 5 minutes


def recordings_folder() -> Path:
    folder = app_folder() / "recordings"
    folder.mkdir(exist_ok=True)
    return folder


def list_recordings(folder: Path) -> list[Path]:
    """Recording files, oldest first (names start with date and time)."""
    return sorted(folder.glob("*.flac"))


def delete_recordings(folder: Path) -> int:
    count = 0
    for path in list_recordings(folder):
        try:
            path.unlink()
            count += 1
        except OSError:
            pass  # still being written; it goes next time
    return count


class DiskRecorder:
    """Writes replay audio to 5-minute .flac files on a background thread,
    and deletes files older than keep_minutes."""

    def __init__(self, samplerate: int, folder: Path, keep_minutes: int):
        self.samplerate = samplerate
        self.folder = folder
        self.keep_minutes = keep_minutes
        self.error = None
        self._queue = queue.Queue(maxsize=3000)  # 30 s of 10 ms blocks
        self._running = False
        self._thread = None
        self._file = None
        self._path = None
        self._file_frames = 0

    def push(self, block):
        try:
            self._queue.put_nowait(block.copy())
        except queue.Full:
            pass  # disk too slow: skip rather than stall the audio

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None

    def new_file(self):
        """Closes the current file; the next audio starts a fresh one."""
        self._queue.put(None)

    def _close(self):
        if self._file is not None:
            self._file.close()
            self._file = None
            self._file_frames = 0

    def _open(self):
        stem = datetime.now().strftime("%Y-%m-%d %H.%M.%S")
        self._path = self.folder / f"{stem}.flac"
        n = 2
        while self._path.exists():
            self._path = self.folder / f"{stem} ({n}).flac"
            n += 1
        self._file = AudioFile(str(self._path), "w", self.samplerate, 1)
        self._file_frames = 0
        self.prune()

    def prune(self):
        cutoff = time.time() - self.keep_minutes * 60
        for path in list_recordings(self.folder):
            if path == self._path:
                continue
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
            except OSError:
                pass

    def _run(self):
        try:
            while self._running or not self._queue.empty():
                try:
                    block = self._queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                if block is None:
                    self._close()
                    continue
                if self._file is None:
                    self._open()
                self._file.write(block[np.newaxis, :])
                self._file_frames += len(block)
                if self._file_frames >= CHUNK_SECONDS * self.samplerate:
                    self._close()
        except Exception as exc:
            self.error = str(exc)
        finally:
            self._close()


def load_recording(path: Path, samplerate: int) -> np.ndarray:
    with AudioFile(str(path)).resampled_to(samplerate) as f:
        audio = f.read(f.frames)
    return (audio.mean(axis=0) if audio.ndim == 2 else audio).astype(np.float32)


def save_selection(audio: np.ndarray, samplerate: int, folder: Path, name: str) -> Path:
    """Saves part of a recording as a sound (no silence trimming)."""
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if peak > 0:
        audio = audio * np.float32(0.9 / peak)
    path = unique_path(folder, name)
    with AudioFile(str(path), "w", samplerate, 1) as f:
        f.write(audio[np.newaxis, :])
    return path


def rename_clip(path: Path, new_name: str) -> Path:
    if new_name.strip() == path.stem:
        return path
    target = unique_path(path.parent, new_name, path.suffix)
    path.rename(target)
    return target


def replace_with_trimmed(path: Path, audio: np.ndarray, samplerate: int, name: str, backup: Path | None = None) -> Path:
    """Saves `audio` as name.wav next to `path` and removes `path`, or moves
    it into the `backup` folder when one is given."""
    new_path = save_selection(audio, samplerate, path.parent, f"{name} (trimmed)")
    try:
        if backup is not None:
            backup.mkdir(exist_ok=True)
            path.rename(unique_path(backup, path.stem, path.suffix))
        else:
            path.unlink()
    except OSError:
        new_path.unlink(missing_ok=True)
        raise
    return rename_clip(new_path, name)
