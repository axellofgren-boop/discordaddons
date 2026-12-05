"""Offline checks: run with `python -m pytest tests` from the voice-changer folder."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from effects import PitchShift, soft_limit  # noqa: E402
from presets import PRESETS  # noqa: E402

SR = 48000
BLOCK = 480


def run_blocks(effect_chain, signal):
    out = []
    for i in range(0, len(signal), BLOCK):
        block = signal[i : i + BLOCK]
        for effect in effect_chain:
            block = effect(block)
        out.append(block)
    return np.concatenate(out)


def dominant_freq(signal):
    spectrum = np.abs(np.fft.rfft(signal * np.hanning(len(signal))))
    return np.fft.rfftfreq(len(signal), 1 / SR)[np.argmax(spectrum)]


def sine(freq, seconds=1.0):
    t = np.arange(int(SR * seconds)) / SR
    return (0.5 * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def test_pitch_up_one_octave_doubles_frequency():
    out = run_blocks([PitchShift(12, SR)], sine(220))
    assert abs(dominant_freq(out[SR // 4 :]) - 440) < 10


def test_pitch_down_lowers_frequency():
    out = run_blocks([PitchShift(-12, SR)], sine(440))
    assert abs(dominant_freq(out[SR // 4 :]) - 220) < 10


def test_every_preset_keeps_block_size_and_stays_finite():
    voice = sine(180) + 0.3 * sine(900)
    for name, make in PRESETS.items():
        chain = make(SR)
        for i in range(0, len(voice), BLOCK):
            block = voice[i : i + BLOCK]
            for effect in chain:
                block = effect(block)
            assert len(block) == BLOCK, name
            assert np.all(np.isfinite(block)), name


def test_presets_are_fast_enough_for_live_use():
    import time

    voice = sine(200, 2.0)
    for name, make in PRESETS.items():
        start = time.perf_counter()
        run_blocks(make(SR), voice)
        # 2 s of audio must take well under 2 s to process
        assert time.perf_counter() - start < 0.5, name


def test_soft_limit_never_exceeds_one():
    assert np.max(np.abs(soft_limit(np.array([5.0, -5.0], dtype=np.float32)))) <= 1.0
