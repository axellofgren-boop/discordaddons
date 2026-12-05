"""The voices you can switch between. Add your own here.

Each preset is a function that takes the sample rate and returns a list of
effects from effects.py, applied in order. Hotkeys follow the order below:
Ctrl+Alt+1 is the first preset, Ctrl+Alt+2 the second, and so on.
Ctrl+Alt+0 always switches effects off.
"""

import pedalboard as pb

from effects import Gain, Pedalboard, PitchShift, RingModulator

PRESETS = {
    "Deep voice": lambda sr: [
        PitchShift(-5, sr),
        Gain(2),
        Pedalboard([pb.LowShelfFilter(cutoff_frequency_hz=200, gain_db=3)], sr),
    ],
    "Chipmunk": lambda sr: [
        PitchShift(+7, sr),
        Gain(3),
    ],
    "Robot": lambda sr: [
        RingModulator(55, sr),
        Pedalboard([pb.Chorus(rate_hz=0.5, depth=0.3, mix=0.4)], sr),
        Gain(3),
    ],
    "Cave": lambda sr: [
        Pedalboard([pb.Reverb(room_size=0.9, damping=0.3, wet_level=0.45, dry_level=0.7)], sr),
    ],
    "Radio": lambda sr: [
        Pedalboard(
            [
                pb.HighpassFilter(cutoff_frequency_hz=400),
                pb.LowpassFilter(cutoff_frequency_hz=3200),
                pb.Distortion(drive_db=12),
            ],
            sr,
        ),
        Gain(-6),
    ],
    "Demon": lambda sr: [
        PitchShift(-9, sr),
        Pedalboard(
            [
                pb.Distortion(drive_db=8),
                pb.Reverb(room_size=0.5, wet_level=0.25, dry_level=0.8),
            ],
            sr,
        ),
        Gain(-4),
    ],
}

OFF = "Off (normal voice)"
