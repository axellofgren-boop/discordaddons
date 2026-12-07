"""Global hotkeys: they work even while a game or Discord has focus."""

from presets import OFF, PRESETS

NAMES = [OFF] + list(PRESETS)  # index 0 = off, 1.. = built-in presets


def start_hotkeys(on_preset, on_sound=None, on_clip=None):
    """Ctrl+Alt+0 switches effects off, Ctrl+Alt+1..9 picks a preset.
    Ctrl+Shift+1..9 plays a sound, Ctrl+Shift+0 stops all sounds.
    Ctrl+Shift+C saves the last few seconds as a clip (when replay is on)."""
    try:
        from pynput import keyboard
    except ImportError:
        print("pynput isn't installed, so hotkeys are off.")
        return None
    bindings = {}
    for i, name in enumerate(NAMES[:10]):
        bindings[f"<ctrl>+<alt>+{i}"] = (lambda n=name: on_preset(n))
    if on_sound is not None:
        for i in range(10):
            bindings[f"<ctrl>+<shift>+{i}"] = (lambda k=i: on_sound(k - 1))  # 0 -> -1 = stop
    if on_clip is not None:
        bindings["<ctrl>+<shift>+c"] = on_clip
    listener = keyboard.GlobalHotKeys(bindings)
    listener.start()
    return listener
