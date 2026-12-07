"""Discord voice changer: start this, then pick "CABLE Output" as your
microphone in Discord (User Settings > Voice & Video > Input Device).

    python app.py                  window + hotkeys
    python app.py --list-devices   show audio devices and their numbers
    python app.py --input "Blue"   use the mic whose name contains "Blue"
    python app.py --no-gui         run in the terminal, hotkeys only

Your own voices: use the "Make a voice" tab (saved in custom_voices.json).
Soundboard: put clips in the "sounds" folder next to the app.
Ctrl+Shift+1..9 plays the first nine, Ctrl+Shift+0 stops all sounds.
"""

import argparse
import sys
import time

import sounddevice as sd

from engine import SAMPLERATE, VoiceChanger, find_devices, find_monitor_device, list_inputs, list_outputs
from gui import run_gui, show_error
from hotkeys import NAMES, start_hotkeys
from presets import OFF
import app_capture
import recorder
from soundboard import Soundboard, open_folder

def run_console(vc, sb):
    def announce(name):
        vc.set_preset(name)
        print(f"Voice: {name}")

    def sound(index):
        if index < 0:
            sb.stop()
        else:
            sb.play(index)

    listener = start_hotkeys(announce, sound)
    print(f"Soundboard: {len(sb.clips)} sounds from {sb.folder} (Ctrl+Shift+1..9, Ctrl+Shift+0 stops)")
    print("Running. Ctrl+Alt+0..9 switches voices, Ctrl+C quits.")
    for i, name in enumerate(NAMES):
        print(f"  Ctrl+Alt+{i}  {name}")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        if listener:
            listener.stop()


def safe(func, fallback):
    """Instant replay is optional: if it can't list devices, the app still runs."""
    def call():
        try:
            return func()
        except Exception as exc:
            print(f"Instant replay unavailable: {exc}", file=sys.stderr)
            return fallback

    return call


def gui_devices(vc):
    def monitor_name():
        index = find_monitor_device()
        return sd.query_devices(index)["name"] if index is not None and index >= 0 else ""

    def headphones():
        index = find_monitor_device()
        return index if index is not None and index >= 0 else None

    return {
        "list_inputs": list_inputs,
        "list_outputs": list_outputs,
        "monitor_name": monitor_name,
        "input_name": lambda: sd.query_devices(vc.input_device)["name"],
        "open_folder": open_folder,
        "preview": lambda audio: sd.play(audio, SAMPLERATE, device=headphones()),
        "stop_preview": sd.stop,
        "list_loopbacks": safe(recorder.list_loopbacks, []),
        "discord_pid": safe(app_capture.discord_pid, None),
        "app_listener": app_capture.AppListener,
        "default_loopback": safe(recorder.default_loopback, ""),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list-devices", action="store_true", help="show audio devices and quit")
    parser.add_argument("--input", help="mic name (part of it) or number; default is your default mic")
    parser.add_argument("--output", default="CABLE Input", help='output name or number (default "CABLE Input")')
    parser.add_argument("--blocksize", type=int, default=480, help="samples per block; raise to 960 if it crackles")
    parser.add_argument("--preset", default=OFF, choices=NAMES, help="voice to start with")
    parser.add_argument("--no-gui", action="store_true", help="no window, hotkeys only")
    args = parser.parse_args()

    if args.list_devices:
        print(sd.query_devices())
        return

    in_idx, out_idx, api = find_devices(args.input, args.output)
    device_text = (
        f"Sending to: {sd.query_devices(out_idx)['name']}\n"
        f"Audio system: {api}"
    )
    print(f"Mic: {sd.query_devices(in_idx)['name']}\n{device_text}")

    sb = Soundboard(SAMPLERATE)
    vc = VoiceChanger(in_idx, out_idx, blocksize=args.blocksize, soundboard=sb)
    vc.set_preset(args.preset)
    vc.start()
    print(f"Delay through this app: about {vc.latency_ms()} ms")
    try:
        if args.no_gui:
            run_console(vc, sb)
        else:
            run_gui(vc, device_text, sb, gui_devices(vc))
    finally:
        vc.stop()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        show_error(f"Something went wrong:\n\n{exc}")
        sys.exit(1)
