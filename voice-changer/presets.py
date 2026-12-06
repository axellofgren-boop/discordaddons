"""The voices you can switch between. Add your own here.

Each preset is a function that takes the sample rate and returns a list of
effects from effects.py, applied in order. Hotkeys follow the order below:
Ctrl+Alt+1 is the first preset, Ctrl+Alt+2 the second, up to Ctrl+Alt+9.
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
    "Giant": lambda sr: [
        PitchShift(-12, sr),
        Pedalboard(
            [
                pb.LowShelfFilter(cutoff_frequency_hz=250, gain_db=4),
                pb.Reverb(room_size=0.6, wet_level=0.2, dry_level=0.9),
            ],
            sr,
        ),
        Gain(3),
    ],
    "Mouse": lambda sr: [
        PitchShift(+12, sr),
        Pedalboard([pb.HighpassFilter(cutoff_frequency_hz=250)], sr),
        Gain(3),
    ],
    "Alien": lambda sr: [
        PitchShift(+4, sr),
        RingModulator(30, sr, mix=0.5),
        Pedalboard([pb.Phaser(rate_hz=1.5, depth=0.8, mix=0.6)], sr),
        Gain(3),
    ],
    "Ghost": lambda sr: [
        PitchShift(+2, sr),
        Pedalboard(
            [
                pb.Chorus(rate_hz=0.3, depth=0.6, mix=0.5),
                pb.Delay(delay_seconds=0.25, feedback=0.4, mix=0.3),
                pb.Reverb(room_size=0.95, wet_level=0.5, dry_level=0.5),
            ],
            sr,
        ),
        Gain(2),
    ],
    "Megaphone": lambda sr: [
        Pedalboard(
            [
                pb.HighpassFilter(cutoff_frequency_hz=600),
                pb.LowpassFilter(cutoff_frequency_hz=4000),
                pb.Distortion(drive_db=20),
            ],
            sr,
        ),
        Gain(-10),
    ],
    "Walkie-talkie": lambda sr: [
        Pedalboard(
            [
                pb.HighpassFilter(cutoff_frequency_hz=350),
                pb.LowpassFilter(cutoff_frequency_hz=3000),
                pb.Bitcrush(bit_depth=7),
            ],
            sr,
        ),
        Gain(2),
    ],
    "Underwater": lambda sr: [
        Pedalboard(
            [
                pb.LowpassFilter(cutoff_frequency_hz=700),
                pb.Chorus(rate_hz=1.5, depth=0.8, mix=0.7),
                pb.Reverb(room_size=0.7, wet_level=0.3, dry_level=0.8),
            ],
            sr,
        ),
        Gain(6),
    ],
    "Echo canyon": lambda sr: [
        Pedalboard(
            [
                pb.Delay(delay_seconds=0.35, feedback=0.45, mix=0.4),
                pb.Reverb(room_size=0.8, wet_level=0.2, dry_level=0.9),
            ],
            sr,
        ),
    ],
    "Retro game": lambda sr: [
        PitchShift(+3, sr),
        Pedalboard([pb.Bitcrush(bit_depth=5), pb.LowpassFilter(cutoff_frequency_hz=6000)], sr),
        Gain(-4),
    ],
}

OFF = "Off (normal voice)"
