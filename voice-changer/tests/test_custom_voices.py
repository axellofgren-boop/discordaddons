"""Checks voices made with the sliders: building, saving and loading."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import custom_voices  # noqa: E402


def run(chain, blocks=50):
    t = np.arange(480 * blocks) / 48000
    voice = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    out = []
    for i in range(blocks):
        block = voice[i * 480 : (i + 1) * 480]
        for effect in chain:
            block = effect(block)
        assert len(block) == 480
        out.append(block)
    return np.concatenate(out)


def test_all_defaults_is_a_clean_passthrough():
    assert custom_voices.build(custom_voices.DEFAULT)(48000) == []


def test_every_slider_at_both_ends_works():
    for key, (_label, low, high, _help) in custom_voices.SLIDERS.items():
        for value in (low, high):
            out = run(custom_voices.build({key: value})(48000))
            assert np.all(np.isfinite(out)), (key, value)
    everything = {key: spec[2] for key, spec in custom_voices.SLIDERS.items()} | {"phone": True}
    out = run(custom_voices.build(everything)(48000))
    assert np.all(np.isfinite(out))


def test_save_and_load_round_trip(tmp_path):
    path = tmp_path / "custom_voices.json"
    voices = {"Squeaky robot": custom_voices.DEFAULT | {"pitch": 6, "robot": 40}, "Åsa": custom_voices.DEFAULT}
    custom_voices.save(voices, path)
    assert custom_voices.load(path) == voices


def test_broken_or_missing_file_gives_no_voices(tmp_path):
    assert custom_voices.load(tmp_path / "missing.json") == {}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert custom_voices.load(bad) == {}
    old = tmp_path / "old.json"
    old.write_text('{"Mine": {"pitch": 3, "unknown": 1}}')
    assert custom_voices.load(old)["Mine"] == custom_voices.DEFAULT | {"pitch": 3}
