# Discord voice changer (Windows)

Changes your voice live in Discord calls, for free. It runs on your own PC:

```
your mic  ->  this app (effects)  ->  VB-CABLE  ->  Discord
```

A Discord bot can't change your microphone audio, so this is a small desktop
app instead. Discord simply uses the virtual cable as your microphone.

## One-time setup

1. **Install VB-CABLE** (free): download it from https://vb-audio.com/Cable/,
   unzip it, right-click `VBCABLE_Setup_x64.exe` and choose
   **Run as administrator**, click **Install Driver**, then restart your PC.
2. **Install Python 3.12 or newer** from https://www.python.org/downloads/.
   On the first installer screen, tick **Add python.exe to PATH**.
3. **Double-click `setup.bat`** in this folder. It downloads what the app needs
   (takes a minute or two).

## Every time you use it

1. Double-click **`start.bat`**. A small window opens.
2. In Discord: **User Settings > Voice & Video > Input Device** = **CABLE Output (VB-Audio Virtual Cable)**.
   You only need to change this once; switch it back to your normal mic when
   the app isn't running.
3. In the same Discord page, turn **Noise Suppression** off (or to Standard);
   Krisp can strip out the effects.
4. Pick a voice in the window, or use the hotkeys, which work even while
   Discord or a game is in front:

| Hotkey | Voice |
| --- | --- |
| Ctrl+Alt+0 | Off (normal voice) |
| Ctrl+Alt+1 | Deep voice |
| Ctrl+Alt+2 | Chipmunk |
| Ctrl+Alt+3 | Robot |
| Ctrl+Alt+4 | Cave |
| Ctrl+Alt+5 | Radio |
| Ctrl+Alt+6 | Demon |

Tick **Let me hear myself** to hear the changed voice in your headphones
(use headphones, or your speakers will echo into the mic).

## If something is off

- **"Couldn't find an output device named like 'CABLE Input'"**: VB-CABLE
  isn't installed, or you haven't restarted since installing it.
- **Wrong microphone**: run `start.bat --list-devices` in a terminal in this
  folder, find your mic's name, then `start.bat --input "part of the name"`.
- **Crackling**: run `start.bat --blocksize 960` (adds 10 ms of delay).
- **Friends hear nothing**: check Discord's Input Device is *CABLE Output*
  and the mic level bar in the app moves when you talk.

## Adding your own voices

Open `presets.py`: each voice is a short list of effects. Copy one, change
the numbers (for example the semitones in `PitchShift`), and restart the app.
`python -m pytest tests` checks every preset still works.

## How it works

- `engine.py` opens your mic and the cable through Windows' WASAPI audio
  system at 48 kHz in 10 ms blocks, and runs each block through the preset.
- `effects.py` has the effects. Pitch shifting is a streaming phase vocoder
  that adds about 21 ms of delay; the pitch shifter in the `pedalboard`
  library buffers about a second, which is too slow for a call. Reverb,
  filters, chorus and distortion come from `pedalboard` (by Spotify).
- `app.py` is the window and the hotkeys.
