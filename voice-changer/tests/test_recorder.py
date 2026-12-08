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


def test_disk_recorder_writes_rotates_and_prunes(tmp_path, monkeypatch):
    import time

    import recorder

    monkeypatch.setattr(recorder, "CHUNK_SECONDS", 1)
    old = tmp_path / "2000-01-01 00.00.00.flac"
    old.write_bytes(b"old")
    os.utime(old, (time.time() - 3600, time.time() - 3600))
    disk = recorder.DiskRecorder(SR, tmp_path, keep_minutes=10)
    rb = ReplayBuffer(SR)
    rb.sink = disk
    disk.start()
    for _ in range(150):  # 1.5 s -> two files
        rb.add_voice(np.full(480, 0.2, dtype=np.float32))
    disk.stop()
    assert disk.error is None
    files = recorder.list_recordings(tmp_path)
    assert old not in files  # older than 10 minutes: deleted
    total = sum(len(recorder.load_recording(f, SR)) for f in files)
    assert total == 150 * 480
    assert recorder.delete_recordings(tmp_path) == len(files)
    assert recorder.list_recordings(tmp_path) == []


def test_new_file_splits_the_recording(tmp_path):
    import recorder

    disk = recorder.DiskRecorder(SR, tmp_path, keep_minutes=10)
    disk.start()
    disk.push(np.zeros(480, dtype=np.float32))
    disk.new_file()
    disk.push(np.zeros(480, dtype=np.float32))
    disk.stop()
    assert len(recorder.list_recordings(tmp_path)) == 2


def test_save_selection_keeps_both_when_names_clash(tmp_path):
    import recorder

    part = (0.3 * np.ones(SR // 2)).astype(np.float32)
    a = recorder.save_selection(part, SR, tmp_path, "bruh: moment?")
    b = recorder.save_selection(part, SR, tmp_path, "bruh: moment?")
    assert a.name == "bruh moment.wav" and b.name == "bruh moment (2).wav"


def test_trimming_a_sound_keeps_the_original_as_backup(tmp_path):
    import recorder

    original = tmp_path / "airhorn.wav"
    from pedalboard.io import AudioFile as AF

    with AF(str(original), "w", SR, 1) as f:
        f.write((0.2 * np.ones((1, SR * 4))).astype(np.float32))
    part = (0.2 * np.ones(SR)).astype(np.float32)
    new = recorder.replace_with_trimmed(original, part, SR, "airhorn", backup=tmp_path / "Originals")
    assert new == tmp_path / "airhorn.wav"
    assert (tmp_path / "Originals" / "airhorn.wav").exists()
    sb = Soundboard(SR, tmp_path)
    assert [name for name, _ in sb.clips] == ["airhorn"]
    assert abs(len(sb.clips[0][1]) - SR) < 10
    assert sb.sound_paths == [new]
