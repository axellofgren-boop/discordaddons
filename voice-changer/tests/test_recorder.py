"""Checks instant replay: the memory buffer, trimming and saving clips."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from recorder import ReplayBuffer, save_clip, trim_silence  # noqa: E402
from soundboard import Soundboard  # noqa: E402

SR = 48000


def test_keeps_only_the_last_seconds_and_wraps_around():
    rb = ReplayBuffer(SR, seconds=1)
    for i in range(150):  # 1.5 s of 10 ms blocks, each block holds its number
        rb.add_voice(np.full(480, i, dtype=np.float32))
    last = rb.last(5)  # asks for more than is kept
    assert len(last) == SR
    assert last[0] == 50 and last[-1] == 149
    assert np.all(np.diff(last) >= 0)  # in order across the wrap


def test_heard_audio_is_mixed_in_step_with_the_voice():
    rb = ReplayBuffer(SR)
    rb.add_heard(np.full(960, 0.5, dtype=np.float32))  # loopback sends 20 ms at once
    for _ in range(4):
        rb.add_voice(np.full(480, 0.1, dtype=np.float32))
    last = rb.last(1)
    assert len(last) == 1920
    assert np.allclose(last[:960], 0.6) and np.allclose(last[960:], 0.1)


def test_heard_queue_never_lags_far_behind():
    rb = ReplayBuffer(SR)
    for _ in range(100):  # a second of loopback with no mic blocks taken
        rb.add_heard(np.ones(480, dtype=np.float32))
    assert rb._incoming_len <= SR // 5


def test_clear_forgets_everything():
    rb = ReplayBuffer(SR)
    rb.add_voice(np.ones(480, dtype=np.float32))
    rb.clear()
    assert len(rb.last(10)) == 0


def test_trim_and_save_a_clip_that_the_soundboard_loads(tmp_path):
    t = np.arange(SR) / SR
    audio = np.concatenate([np.zeros(SR), 0.3 * np.sin(2 * np.pi * 300 * t), np.zeros(SR)]).astype(np.float32)
    trimmed = trim_silence(audio, SR)
    assert SR <= len(trimmed) < SR * 1.3
    path = save_clip(audio, SR, tmp_path)
    assert path is not None and path.suffix == ".wav"
    sb = Soundboard(SR, tmp_path)
    assert len(sb.clips) == 1 and sb.clips[0][0].startswith("Clip ")
    assert 0.8 < np.max(np.abs(sb.clips[0][1])) <= 1.0


def test_silence_is_not_saved(tmp_path):
    assert save_clip(np.zeros(SR * 3, dtype=np.float32), SR, tmp_path) is None
    assert list(tmp_path.iterdir()) == []
