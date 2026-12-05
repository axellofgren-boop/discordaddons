"""Real-time audio effects that work on small blocks of mono audio.

Every effect keeps its own state between blocks, so audio flows smoothly
from one block to the next. Each effect is a callable: effect(block) -> block,
where block is a 1-D float32 numpy array with values roughly in -1..1.
"""

import math

import numpy as np
import pedalboard as pb


class PitchShift:
    """Low-latency pitch shifter (a streaming phase vocoder).

    pedalboard's own PitchShift buffers about a second of audio, which is far
    too slow for a live call. This one adds about 21 ms of delay at 48 kHz.
    """

    def __init__(self, semitones: float, samplerate: int, frame: int = 1024, overlap: int = 4):
        self.ratio = 2.0 ** (semitones / 12.0)
        self.frame = frame
        self.hop = frame // overlap
        self.overlap = overlap
        self.window = np.hanning(frame).astype(np.float32)
        bins = frame // 2 + 1
        self.bins = np.arange(bins)
        self.expected = 2.0 * np.pi * self.hop / frame  # phase advance per bin per hop
        self.last_phase = np.zeros(bins)
        self.sum_phase = np.zeros(bins)
        self.in_buf = np.zeros(frame, dtype=np.float32)
        self.out_acc = np.zeros(frame, dtype=np.float32)
        self.pending = 0  # new input samples since the last frame
        self.out_queue = np.zeros(frame, dtype=np.float32)  # the fixed delay
        # Hann window used twice at this overlap sums to overlap * 3/8.
        self.scale = np.float32(1.0 / (overlap * 0.375))

    def _process_frame(self):
        spectrum = np.fft.rfft(self.in_buf * self.window)
        magnitude = np.abs(spectrum)
        phase = np.angle(spectrum)

        # How far each bin's phase moved tells its true frequency.
        delta = phase - self.last_phase - self.bins * self.expected
        self.last_phase = phase
        delta = (delta + np.pi) % (2.0 * np.pi) - np.pi
        true_bin = self.bins + delta * self.overlap / (2.0 * np.pi)

        # Move every bin up or down by the pitch ratio.
        target = np.round(self.bins * self.ratio).astype(np.int64)
        keep = target < len(self.bins)
        new_mag = np.zeros(len(self.bins))
        new_bin = np.zeros(len(self.bins))
        np.add.at(new_mag, target[keep], magnitude[keep])
        new_bin[target[keep]] = true_bin[keep] * self.ratio

        self.sum_phase = (self.sum_phase + new_bin * 2.0 * np.pi / self.overlap) % (2.0 * np.pi)
        frame_out = np.fft.irfft(new_mag * np.exp(1j * self.sum_phase), n=self.frame)
        self.out_acc += (frame_out * self.window).astype(np.float32) * self.scale

        ready = self.out_acc[: self.hop].copy()
        self.out_acc = np.concatenate([self.out_acc[self.hop :], np.zeros(self.hop, dtype=np.float32)])
        self.out_queue = np.concatenate([self.out_queue, ready])

    def __call__(self, block: np.ndarray) -> np.ndarray:
        pos = 0
        n = len(block)
        while pos < n:
            take = min(self.hop - self.pending, n - pos)
            self.in_buf = np.concatenate([self.in_buf[take:], block[pos : pos + take]])
            self.pending += take
            pos += take
            if self.pending == self.hop:
                self.pending = 0
                self._process_frame()
        out = self.out_queue[:n]
        self.out_queue = self.out_queue[n:]
        return out


class RingModulator:
    """Multiplies the voice by a sine wave: the classic robot sound."""

    def __init__(self, freq: float, samplerate: int, mix: float = 1.0):
        self.step = 2.0 * math.pi * freq / samplerate
        self.phase = 0.0
        self.mix = mix

    def __call__(self, block: np.ndarray) -> np.ndarray:
        n = len(block)
        carrier = np.sin(self.phase + self.step * np.arange(n)).astype(np.float32)
        self.phase = (self.phase + self.step * n) % (2.0 * math.pi)
        return block * (1.0 - self.mix) + block * carrier * self.mix


class Pedalboard:
    """Wraps a pedalboard chain (reverb, filters, distortion...) for streaming."""

    def __init__(self, plugins, samplerate: int):
        self.board = pb.Pedalboard(plugins)
        self.samplerate = samplerate

    def __call__(self, block: np.ndarray) -> np.ndarray:
        out = self.board(block[np.newaxis, :], self.samplerate, reset=False)[0]
        if len(out) != len(block):  # never hand back a short block
            out = np.pad(out, (0, len(block) - len(out)))[: len(block)]
        return out.astype(np.float32, copy=False)


class Gain:
    def __init__(self, db: float):
        self.factor = np.float32(10.0 ** (db / 20.0))

    def __call__(self, block: np.ndarray) -> np.ndarray:
        return block * self.factor


def soft_limit(block: np.ndarray) -> np.ndarray:
    """Keeps loud effects from clipping harshly in the call."""
    return np.tanh(block).astype(np.float32, copy=False)
