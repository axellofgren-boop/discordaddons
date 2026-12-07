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
2. **Download `VoiceChanger.exe`**: open the latest successful run of
   [Build voice changer](../../actions/workflows/voice-changer-exe.yml),
   scroll to **Artifacts**, download **VoiceChanger-windows** and unzip it.
   No Python needed.
3. The first time you open it, Windows may say **"Windows protected your PC"**
   because the app isn't from a big publisher. Click **More info**, then
   **Run anyway**.

(Developers can instead run from source: install Python 3.12+, double-click
`setup.bat`, then `start.bat`.)

## Every time you use it

1. Double-click **`VoiceChanger.exe`**. A window opens; drag its edges to make it bigger or smaller.
2. In Discord: **User Settings > Voice & Video > Input Device** = **CABLE Output (VB-Audio Virtual Cable)**.
   You only need to change this once; switch it back to your normal mic when
   the app isn't running.
3. In the same Discord page, turn **Noise Suppression** off (or to Standard);
   Krisp can strip out the effects.
4. Pick a voice on the **Voices** tab, or use the hotkeys, which work even while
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
| Ctrl+Alt+7 | Giant |
| Ctrl+Alt+8 | Mouse |
| Ctrl+Alt+9 | Alien |

More voices without a hotkey: Ghost, Megaphone, Walkie-talkie, Underwater,
Echo canyon and Retro game.

On the **Settings** tab, tick **Let me hear myself** to hear the changed voice in your headphones
(use headphones, or your speakers will echo into the mic).

## Soundboard

Friends in Discord hear the sounds mixed with your voice, and you hear them
too if "Hear myself" is on.

1. Start VoiceChanger.exe once. It makes a folder called **sounds** next to
   it. Click **Open sounds folder** in the window to go there.
2. Put sound files in it: .mp3, .wav, .ogg or .flac (up to 30 seconds each).
3. Click **Reload**. Each sound gets a button.
4. Click a button, or use the hotkeys, which work even while you're in a game:

| Hotkey | Sound |
|---|---|
| Ctrl+Shift+1 to 9 | the first nine sounds, in name order |
| Ctrl+Shift+0 | stop all sounds |

To choose the order, start file names with a number, like `01 airhorn.mp3`.
The **Sound volume** slider sets how loud sounds are next to your voice.
Sounds stay on your PC: nothing is uploaded or recorded.

### Clip funny moments (instant replay)

Tick **Instant replay** on the Soundboard tab. From then on the app keeps the
last 30 seconds of what you hear (picked under **Hear from**, normally your
headphones) plus your own voice, **in memory only**. When something funny
happens, press **Clip it** or **Ctrl+Shift+C**: the last few seconds (set with
**Clip length**) are saved as a .wav in the sounds folder and get a button
right away. Quiet bits at the start and end are cut off. Rename the file in
the sounds folder and click Reload to give it a nicer name.

**Keep on disk** (off by default) also saves what replay hears to the
**recordings** folder next to the app, in 5-minute .flac files, keeping the
last 10 minutes, hour or 3 hours (or everything until you clear it). Older
files are deleted automatically. Click **Cut a clip...** to open a recording,
drag across the wave to pick a part (up to 30 s), press **Play** to hear it in
your headphones, then type a name and click **Save to soundboard**. An hour
takes roughly 150 MB. **Clear memory** asks whether to delete the recording
files too.

Nothing is kept or saved while Instant replay is off, and switching it off
throws the memory away. **Clear memory** empties it while replay stays on.
The memory is your PC's RAM (about 6 MB) and never grows: running it for
hours still only keeps the last 30 seconds. Ask your friends if they're OK with their voices
ending up on your soundboard.

## If something is off

- **"Couldn't find an output device named like 'CABLE Input'"**: VB-CABLE
  isn't installed, or you haven't restarted since installing it.
- **Wrong microphone**: pick yours in the **Microphone** list in the window.
- **Crackling**: start it from a terminal with `VoiceChanger.exe --blocksize 960`
  (adds 10 ms of delay).
- **Friends hear nothing**: check Discord's Input Device is *CABLE Output*
  and the mic level bar in the app moves when you talk.

## Make your own voice

On the **Make a voice** tab, move the sliders (pitch, robot, echo, room size,
bass, distortion, retro crunch, wobble, volume) and you hear the result right
away. Type a name and click **Save voice**: it shows up on the Voices tab.
Pick a saved voice under **Your voices** to edit or delete it. Your voices are
saved as settings (numbers, not audio) in `custom_voices.json` next to the app.

## Adding voices in code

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
- `app.py` starts everything; `gui.py` is the window; `hotkeys.py` the hotkeys.
- `custom_voices.py` turns the Make a voice sliders into effects and saves them.
- `recorder.py` is instant replay: a 30-second memory buffer fed by Windows'
  loopback of your headphones (via the `soundcard` library) and your voice.
- `soundboard.py` loads the sounds folder and mixes playing sounds into your mic.
