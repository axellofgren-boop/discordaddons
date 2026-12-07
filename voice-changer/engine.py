"""Moves audio from your microphone, through the current preset, to the
virtual cable (and, if you want, to your headphones so you can hear yourself).
"""

import collections
import sys
import threading

import numpy as np
import sounddevice as sd

from effects import soft_limit
from presets import OFF, PRESETS

SAMPLERATE = 48000  # Discord's own rate, so nothing gets resampled twice


def _wasapi_index():
    for i, api in enumerate(sd.query_hostapis()):
        if "WASAPI" in api["name"]:
            return i
    return None


def find_devices(input_hint=None, output_hint="CABLE Input"):
    """Picks the mic and the virtual cable.

    On Windows it prefers WASAPI devices, which have far less delay than the
    default MME ones. Hints are matched against device names, ignoring case.
    Returns (input_index, output_index, hostapi_name).
    """
    devices = sd.query_devices()
    api = _wasapi_index() if sys.platform == "win32" else None

    def matches(dev, hint, kind):
        if dev[f"max_{kind}_channels"] < 1:
            return False
        if api is not None and dev["hostapi"] != api:
            return False
        return hint is None or hint.lower() in dev["name"].lower()

    def pick(hint, kind, default):
        if hint is not None and hint.isdigit():
            return int(hint)
        for i, dev in enumerate(devices):
            if hint is not None and matches(dev, hint, kind):
                return i
        if hint is not None and kind == "output":
            raise RuntimeError(
                f"Couldn't find an output device named like '{hint}'. "
                "Is VB-CABLE installed? Run with --list-devices to see what's there."
            )
        if api is not None:
            return sd.query_hostapis(api)[f"default_{kind}_device"]
        return default

    default_in, default_out = sd.default.device
    in_idx = pick(input_hint, "input", default_in)
    out_idx = pick(output_hint, "output", default_out)
    api_name = sd.query_hostapis(devices[in_idx]["hostapi"])["name"]
    return in_idx, out_idx, api_name


def list_inputs():
    """Microphones the app can use, as (index, name), on the same audio system."""
    api = _wasapi_index() if sys.platform == "win32" else None
    return [
        (i, dev["name"])
        for i, dev in enumerate(sd.query_devices())
        if dev["max_input_channels"] > 0 and (api is None or dev["hostapi"] == api)
        and "CABLE" not in dev["name"]
    ]


def list_outputs():
    """Speakers and headphones (never the virtual cable), as (index, name)."""
    api = _wasapi_index() if sys.platform == "win32" else None
    return [
        (i, dev["name"])
        for i, dev in enumerate(sd.query_devices())
        if dev["max_output_channels"] > 0 and (api is None or dev["hostapi"] == api)
        and "CABLE" not in dev["name"]
    ]


def find_monitor_device():
    """Your normal speakers or headphones, on the same audio system.

    Installing VB-CABLE can make the cable Windows' default output; playing
    "hear myself" into the cable would be silent, so skip it.
    """
    api = _wasapi_index() if sys.platform == "win32" else None
    default = sd.query_hostapis(api)["default_output_device"] if api is not None else sd.default.device[1]
    if default is not None and default >= 0 and "CABLE" not in sd.query_devices(default)["name"]:
        return default
    outputs = list_outputs()
    return outputs[0][0] if outputs else default


class VoiceChanger:
    def __init__(self, input_device, output_device, blocksize=480, soundboard=None):
        self.input_device = input_device
        self.output_device = output_device
        self.blocksize = blocksize  # 480 samples = 10 ms at 48 kHz
        self.preset_name = OFF
        self._chain = []
        self.volume = 1.0
        self.level = 0.0  # mic level for the meter, 0..1
        self.monitor = False
        self.soundboard = soundboard  # optional Soundboard mixed into the output
        self.replay = None  # optional ReplayBuffer ("clip that"), memory only
        self.monitor_device = None  # None = pick speakers/headphones automatically
        self._monitor_queue = collections.deque(maxlen=8)
        self._lock = threading.Lock()
        self._stream = None
        self._monitor_stream = None

    # ---- presets -------------------------------------------------------
    def set_preset(self, name):
        chain = [] if name == OFF else PRESETS[name](SAMPLERATE)
        with self._lock:
            self._chain = chain
            self.preset_name = name

    def process(self, block):
        with self._lock:
            chain = self._chain
        out = block
        for effect in chain:
            out = effect(out)
        return soft_limit(out * self.volume)

    # ---- audio streams -------------------------------------------------
    def _callback(self, indata, outdata, frames, time, status):
        mono = indata[:, 0].astype(np.float32, copy=True)
        self.level = float(np.sqrt(np.mean(mono * mono)))
        try:
            out = self.process(mono)
        except Exception as exc:  # keep the stream alive, pass voice through
            print(f"Effect error: {exc}", file=sys.stderr)
            out = mono
        if self.soundboard is not None:
            clips = self.soundboard.mix(len(out))
            if clips is not None:
                out = np.tanh(out + clips).astype(np.float32)
        outdata[:] = out[:, np.newaxis]
        replay = self.replay
        if replay is not None:
            # With "hear myself" on, your voice already reaches the replay
            # through the headphones' loopback, so don't add it twice.
            mute = self.monitor and not replay.voice_always
            replay.add_voice(np.zeros_like(out) if mute else out)
        if self.monitor:
            self._monitor_queue.append(out.copy())

    def _monitor_callback(self, outdata, frames, time, status):
        try:
            block = self._monitor_queue.popleft()
        except IndexError:
            outdata.fill(0)
            return
        n = min(len(block), frames)
        outdata[:n, 0] = block[:n]
        outdata[n:, 0] = 0
        if outdata.shape[1] > 1:
            outdata[:, 1:] = outdata[:, :1]

    def _extra_settings(self):
        if sys.platform == "win32":
            return sd.WasapiSettings(auto_convert=True)
        return None

    def start(self):
        in_channels = min(2, sd.query_devices(self.input_device)["max_input_channels"])
        out_channels = min(2, sd.query_devices(self.output_device)["max_output_channels"])
        extra = self._extra_settings()
        self._stream = sd.Stream(
            device=(self.input_device, self.output_device),
            samplerate=SAMPLERATE,
            blocksize=self.blocksize,
            dtype="float32",
            channels=(in_channels, out_channels),
            latency="low",
            callback=self._callback,
            extra_settings=(extra, extra) if extra else None,
        )
        self._stream.start()

    def set_monitor(self, on):
        self.monitor = on
        if on and self._monitor_stream is None:
            device = self.monitor_device if self.monitor_device is not None else find_monitor_device()
            channels = min(2, sd.query_devices(device)["max_output_channels"])
            self._monitor_queue.clear()
            self._monitor_stream = sd.OutputStream(
                device=device,
                samplerate=SAMPLERATE,
                blocksize=self.blocksize,
                dtype="float32",
                channels=channels,
                latency="low",
                callback=self._monitor_callback,
                extra_settings=self._extra_settings(),
            )
            self._monitor_stream.start()
        elif not on and self._monitor_stream is not None:
            self._monitor_stream.stop()
            self._monitor_stream.close()
            self._monitor_stream = None

    def set_monitor_device(self, index):
        """Switch which headphones "hear myself" plays on."""
        was_on = self.monitor
        self.set_monitor(False)
        self.monitor_device = index
        if was_on:
            self.set_monitor(True)

    def latency_ms(self):
        if self._stream is None:
            return None
        lat_in, lat_out = self._stream.latency
        return round((lat_in + lat_out) * 1000)

    def stop(self):
        self.set_monitor(False)
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
