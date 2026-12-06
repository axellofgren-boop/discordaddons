"""Discord voice changer: start this, then pick "CABLE Output" as your
microphone in Discord (User Settings > Voice & Video > Input Device).

    python app.py                  window + hotkeys
    python app.py --list-devices   show audio devices and their numbers
    python app.py --input "Blue"   use the mic whose name contains "Blue"
    python app.py --no-gui         run in the terminal, hotkeys only
"""

import argparse
import queue
import sys
import time

import sounddevice as sd

from engine import VoiceChanger, find_devices, find_monitor_device, list_inputs, list_outputs
from presets import OFF, PRESETS

NAMES = [OFF] + list(PRESETS)  # index 0 = off, 1.. = presets


def start_hotkeys(on_preset):
    """Ctrl+Alt+0 switches effects off, Ctrl+Alt+1..9 picks a preset."""
    try:
        from pynput import keyboard
    except ImportError:
        print("pynput isn't installed, so hotkeys are off.")
        return None
    bindings = {}
    for i, name in enumerate(NAMES[:10]):
        bindings[f"<ctrl>+<alt>+{i}"] = (lambda n=name: on_preset(n))
    listener = keyboard.GlobalHotKeys(bindings)
    listener.start()
    return listener


def run_gui(vc, device_text):
    import tkinter as tk
    from tkinter import ttk

    events = queue.Queue()  # hotkeys arrive on another thread
    root = tk.Tk()
    root.report_callback_exception = lambda *exc: show_error(f"Something went wrong:\n\n{exc[1]}")
    root.title("Discord voice changer")
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=14)
    frame.grid()

    choice = tk.StringVar(value=vc.preset_name)

    def pick(name):
        vc.set_preset(name)
        choice.set(name)

    ttk.Label(frame, text="Voice", font=("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w")
    for i, name in enumerate(NAMES):
        hint = f"Ctrl+Alt+{i}" if i < 10 else ""
        ttk.Radiobutton(
            frame, text=f"{name}    {hint}", value=name, variable=choice,
            command=lambda n=name: pick(n),
        ).grid(row=1 + i, column=0, sticky="w", pady=1)

    row = len(NAMES) + 1
    ttk.Label(frame, text="Mic level").grid(row=row, column=0, sticky="w", pady=(10, 0))
    meter = ttk.Progressbar(frame, length=220, maximum=100)
    meter.grid(row=row + 1, column=0, sticky="w")

    ttk.Label(frame, text="Volume to Discord").grid(row=row + 2, column=0, sticky="w", pady=(10, 0))
    volume = tk.DoubleVar(value=100)
    ttk.Scale(
        frame, from_=0, to=200, variable=volume, length=220,
        command=lambda v: setattr(vc, "volume", float(v) / 100),
    ).grid(row=row + 3, column=0, sticky="w")

    monitor = tk.BooleanVar(value=False)

    def toggle_monitor():
        try:
            vc.set_monitor(monitor.get())
        except Exception as exc:
            monitor.set(False)
            vc.monitor = False
            show_error(f"Couldn't play to your headphones:\n\n{exc}")

    ttk.Checkbutton(
        frame, text="Let me hear myself (use headphones)", variable=monitor,
        command=toggle_monitor,
    ).grid(row=row + 4, column=0, sticky="w", pady=(10, 0))

    speakers = list_outputs()
    speaker_names = [name for _, name in speakers]
    first = find_monitor_device()
    speaker = tk.StringVar(value=sd.query_devices(first)["name"] if first is not None and first >= 0 else "")
    ttk.Label(frame, text="Hear myself on").grid(row=row + 5, column=0, sticky="w", pady=(4, 0))
    speaker_box = ttk.Combobox(frame, values=speaker_names, textvariable=speaker, state="readonly", width=34)
    speaker_box.grid(row=row + 6, column=0, sticky="w")

    def change_speaker(_event=None):
        index = speakers[speaker_names.index(speaker.get())][0]
        try:
            vc.set_monitor_device(index)
        except Exception as exc:
            monitor.set(False)
            vc.monitor = False
            show_error(f"Couldn't play to that device:\n\n{exc}")

    speaker_box.bind("<<ComboboxSelected>>", change_speaker)

    ttk.Label(frame, text="Microphone").grid(row=row + 7, column=0, sticky="w", pady=(10, 0))
    mics = list_inputs()
    mic_names = [name for _, name in mics]
    mic = tk.StringVar(value=sd.query_devices(vc.input_device)["name"])
    mic_box = ttk.Combobox(frame, values=mic_names, textvariable=mic, state="readonly", width=34)
    mic_box.grid(row=row + 8, column=0, sticky="w")

    def change_mic(_event=None):
        index = mics[mic_names.index(mic.get())][0]
        vc.stop()
        monitor.set(False)
        vc.input_device = index
        try:
            vc.start()
        except Exception as exc:
            show_error(f"Couldn't open that microphone:\n\n{exc}")

    mic_box.bind("<<ComboboxSelected>>", change_mic)

    ttk.Label(frame, text=device_text, foreground="#666", justify="left").grid(
        row=row + 9, column=0, sticky="w", pady=(10, 0)
    )

    def tick():
        while not events.empty():
            pick(events.get_nowait())
        meter["value"] = min(100, vc.level * 400)
        root.after(50, tick)

    listener = start_hotkeys(events.put)
    tick()
    try:
        root.mainloop()
    finally:
        if listener:
            listener.stop()


def run_console(vc):
    def announce(name):
        vc.set_preset(name)
        print(f"Voice: {name}")

    listener = start_hotkeys(announce)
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


def show_error(text):
    """Shows an error even when there's no console (the .exe has none)."""
    print(text, file=sys.stderr)
    if sys.stderr is None or getattr(sys, "frozen", False):
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Discord voice changer", text)
            root.destroy()
        except Exception:
            pass
    elif sys.platform == "win32":
        input("Press Enter to close...")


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

    vc = VoiceChanger(in_idx, out_idx, blocksize=args.blocksize)
    vc.set_preset(args.preset)
    vc.start()
    print(f"Delay through this app: about {vc.latency_ms()} ms")
    try:
        if args.no_gui:
            run_console(vc)
        else:
            run_gui(vc, device_text)
    finally:
        vc.stop()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        show_error(f"Something went wrong:\n\n{exc}")
        sys.exit(1)
