"""Per-app capture: finding Discord's main process, and (on Windows) that
asking Windows for per-app sound answers cleanly instead of crashing."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app_capture  # noqa: E402


def test_root_pid_finds_the_top_discord_process():
    processes = [
        (4, 0, "System"),
        (100, 50, "explorer.exe"),
        (200, 100, "Discord.exe"),  # the main one, started by Explorer
        (210, 200, "Discord.exe"),  # helpers
        (220, 200, "Discord.exe"),
        (300, 100, "game.exe"),
    ]
    assert app_capture.root_pid(processes, app_capture.DISCORD_NAMES) == 200
    assert app_capture.root_pid(processes, ["spotify.exe"]) is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_listing_processes_includes_this_one():
    pids = {pid for pid, _parent, _exe in app_capture.list_processes()}
    assert os.getpid() in pids


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_activation_answers_without_crashing():
    try:
        client = app_capture.activate_process_loopback(os.getpid(), timeout=10)
    except (RuntimeError, OSError) as exc:  # e.g. no audio service on a build server
        print(f"Per-app capture not available here: {exc}")
    else:
        assert client is not None
