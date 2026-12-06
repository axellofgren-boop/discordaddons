"""Voices you make yourself with the sliders in the "Make a voice" tab.

They are saved in custom_voices.json next to the app, as plain settings
(numbers), never as audio.
"""

import json

import pedalboard as pb

from effects import Gain, Pedalboard, PitchShift, RingModulator
from paths import app_folder

# name: (label, lowest, highest, what it does)
SLIDERS = {
    "pitch": ("Pitch", -12, 12, "Lower or higher voice, in semitones"),
    "robot": ("Robot", 0, 100, "Metallic robot buzz"),
    "echo": ("Echo", 0, 100, "Repeats, like shouting in a canyon"),
    "room": ("Room size", 0, 100, "From a small room to a huge hall"),
    "bass": ("Bass", -100, 100, "Thinner or boomier"),
    "distortion": ("Distortion", 0, 100, "Rough, overdriven voice"),
    "crunch": ("Retro crunch", 0, 100, "Old video game, low quality"),
    "wobble": ("Wobble", 0, 100, "Wavy, underwater feel"),
    "volume": ("Volume", -12, 12, "Louder or quieter, in dB"),
}
SWITCHES = {
    "phone": "Phone / walkie-talkie filter",
}

DEFAULT = {key: 0 for key in SLIDERS} | {key: False for key in SWITCHES}


def voices_file():
    return app_folder() / "custom_voices.json"


def build(settings):
    """Turns slider settings into a preset: a function sr -> list of effects."""
    s = DEFAULT | dict(settings)

    def chain(sr):
        effects = []
        if round(s["pitch"]) != 0:
            effects.append(PitchShift(round(s["pitch"]), sr))
        if s["robot"] > 0:
            effects.append(RingModulator(50, sr, mix=s["robot"] / 100))

        plugins = []
        if s["bass"]:
            plugins.append(pb.LowShelfFilter(cutoff_frequency_hz=250, gain_db=s["bass"] / 100 * 9))
        if s["phone"]:
            plugins += [pb.HighpassFilter(cutoff_frequency_hz=350), pb.LowpassFilter(cutoff_frequency_hz=3400)]
        if s["distortion"] > 0:
            plugins.append(pb.Distortion(drive_db=s["distortion"] * 0.3))
        if s["crunch"] > 0:
            plugins.append(pb.Bitcrush(bit_depth=16 - s["crunch"] / 100 * 12))
        if s["wobble"] > 0:
            w = s["wobble"] / 100
            plugins.append(pb.Chorus(rate_hz=0.5 + 2 * w, depth=0.3 + 0.6 * w, mix=0.3 + 0.5 * w))
        if s["echo"] > 0:
            e = s["echo"] / 100
            plugins.append(pb.Delay(delay_seconds=0.3, feedback=0.6 * e, mix=0.5 * e))
        if s["room"] > 0:
            r = s["room"] / 100
            plugins.append(pb.Reverb(room_size=0.3 + 0.65 * r, wet_level=0.5 * r, dry_level=1 - 0.4 * r))
        if plugins:
            effects.append(Pedalboard(plugins, sr))

        # Distortion makes everything louder; take some of that back.
        db = s["volume"] - s["distortion"] * 0.12 + (3 if s["phone"] else 0)
        if db:
            effects.append(Gain(db))
        return effects

    return chain


def load(path=None):
    """Returns {name: settings}. A missing or broken file gives {}."""
    path = path or voices_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(name): DEFAULT | {k: v for k, v in s.items() if k in DEFAULT} for name, s in data.items() if isinstance(s, dict)}


def save(voices, path=None):
    path = path or voices_file()
    path.write_text(json.dumps(voices, indent=2, ensure_ascii=False), encoding="utf-8")
