"""Checks the audio callback without real sound hardware (sounddevice is faked)."""

import os
import sys
import types

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if "sounddevice" not in sys.modules:
    try:
        import sounddevice  # noqa: F401
    except OSError:  # no PortAudio on this machine
        sys.modules["sounddevice"] = types.ModuleType("sounddevice")

from engine import VoiceChanger  # noqa: E402
from presets import OFF, PRESETS  # noqa: E402


def feed(vc, blocks=20, channels=2):
    t = np.arange(480 * blocks) / 48000
    voice = (0.3 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)
    out = []
    for i in range(blocks):
        indata = np.repeat(voice[i * 480 : (i + 1) * 480, None], 1, axis=1)
        outdata = np.zeros((480, channels), dtype=np.float32)
        vc._callback(indata, outdata, 480, None, None)
        out.append(outdata.copy())
    return np.concatenate(out)


def test_off_passes_voice_through_to_both_channels():
    vc = VoiceChanger(0, 1)
    out = feed(vc)
    assert np.allclose(out[:, 0], out[:, 1])
    assert np.max(np.abs(out)) > 0.2
    assert vc.level > 0


def test_every_preset_runs_in_the_callback():
    vc = VoiceChanger(0, 1)
    for name in PRESETS:
        vc.set_preset(name)
        out = feed(vc)
        assert np.all(np.isfinite(out)), name
        assert np.max(np.abs(out)) <= 1.0, name
    vc.set_preset(OFF)
    assert vc.preset_name == OFF


def test_monitor_queue_gets_audio_when_on():
    vc = VoiceChanger(0, 1)
    vc.monitor = True
    feed(vc, blocks=3)
    out = np.zeros((480, 2), dtype=np.float32)
    vc._monitor_callback(out, 480, None, None)
    assert np.max(np.abs(out)) > 0


def test_monitor_device_switch_keeps_choice():
    vc = VoiceChanger(0, 1)
    vc.set_monitor_device(5)  # monitor is off, so nothing opens
    assert vc.monitor_device == 5 and vc.monitor is False


def test_hear_myself_skips_the_cable_when_it_is_the_windows_default(monkeypatch):
    import engine

    devices = [
        {"name": "Microphone", "max_input_channels": 2, "max_output_channels": 0, "hostapi": 0},
        {"name": "Headphones", "max_input_channels": 0, "max_output_channels": 2, "hostapi": 0},
        {"name": "CABLE Input (VB-Audio Virtual Cable)", "max_input_channels": 0, "max_output_channels": 2, "hostapi": 0},
    ]
    api = {"name": "Windows WASAPI", "default_input_device": 0, "default_output_device": 2}
    fake = types.SimpleNamespace(
        query_devices=lambda i=None: devices if i is None else devices[i],
        query_hostapis=lambda i=None: [api] if i is None else api,
        default=types.SimpleNamespace(device=(0, 2)),
    )
    monkeypatch.setattr(engine, "sd", fake)
    monkeypatch.setattr(engine.sys, "platform", "win32")
    assert engine.find_monitor_device() == 1
    assert [name for _, name in engine.list_outputs()] == ["Headphones"]


def test_replay_gets_the_voice_only_when_not_monitoring():
    from recorder import ReplayBuffer

    vc = VoiceChanger(0, 1)
    vc.replay = ReplayBuffer(48000)
    feed(vc, blocks=5)
    assert np.max(np.abs(vc.replay.last(1))) > 0.2
    vc.replay.clear()
    vc.monitor = True
    feed(vc, blocks=5)
    assert np.max(np.abs(vc.replay.last(1))) == 0
