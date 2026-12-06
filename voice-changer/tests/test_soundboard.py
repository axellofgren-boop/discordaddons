"""Checks the soundboard: loading clips, mixing, stopping, and mixing into the mic."""

import os
import sys
import types

import numpy as np
from pedalboard.io import AudioFile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if "sounddevice" not in sys.modules:
    try:
        import sounddevice  # noqa: F401
    except OSError:  # no PortAudio on this machine
        sys.modules["sounddevice"] = types.ModuleType("sounddevice")

from engine import VoiceChanger  # noqa: E402
from soundboard import Soundboard  # noqa: E402


def write_tone(path, seconds=0.5, samplerate=44100, channels=2):
    t = np.arange(int(seconds * samplerate)) / samplerate
    tone = (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    with AudioFile(str(path), "w", samplerate, channels) as f:
        f.write(np.tile(tone, (channels, 1)))


def test_loads_sorted_mono_clips_at_48k_and_skips_other_files(tmp_path):
    write_tone(tmp_path / "b second.wav")
    write_tone(tmp_path / "A first.wav", channels=1)
    (tmp_path / "notes.txt").write_text("not a sound")
    (tmp_path / "broken.wav").write_bytes(b"nope")
    sb = Soundboard(48000, tmp_path)
    assert [name for name, _ in sb.clips] == ["A first", "b second"]
    for _, clip in sb.clips:
        assert clip.ndim == 1
        assert abs(len(clip) - 24000) < 100  # 0.5 s resampled to 48 kHz
    assert len(sb.errors) == 1 and "broken.wav" in sb.errors[0]


def test_mix_plays_to_the_end_then_goes_silent(tmp_path):
    write_tone(tmp_path / "beep.wav", seconds=0.1, samplerate=48000)
    sb = Soundboard(48000, tmp_path)
    assert sb.mix(480) is None
    sb.play(0)
    sb.play(5)  # no such clip: ignored
    total = 0
    while (chunk := sb.mix(480)) is not None:
        assert len(chunk) == 480
        total += 480
    assert total == 4800
    assert not sb.active


def test_stop_and_volume(tmp_path):
    write_tone(tmp_path / "beep.wav", samplerate=48000)
    sb = Soundboard(48000, tmp_path)
    sb.volume = 0.5
    sb.play(0)
    loud = np.max(np.abs(sb.mix(4800)))
    assert 0.2 < loud < 0.3
    sb.stop()
    assert sb.mix(480) is None


def test_sounds_are_mixed_into_mic_output(tmp_path):
    write_tone(tmp_path / "beep.wav", samplerate=48000)
    sb = Soundboard(48000, tmp_path)
    vc = VoiceChanger(0, 1, soundboard=sb)
    silence = np.zeros((480, 1), dtype=np.float32)
    out = np.zeros((480, 2), dtype=np.float32)
    vc._callback(silence, out, 480, None, None)
    assert np.max(np.abs(out)) == 0
    sb.play(0)
    vc._callback(silence, out, 480, None, None)
    assert np.max(np.abs(out)) > 0.1
    assert np.max(np.abs(out)) < 1.0
