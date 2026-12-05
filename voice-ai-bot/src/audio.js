// Turns the raw sound Discord gives us into a small WAV file for speech-to-text.
//
// Discord sends each speaker's voice as Opus packets (a compressed format).
// We decode them to PCM: 48,000 samples per second, 2 channels, 16-bit.
// Whisper only needs 16,000 samples per second in 1 channel, so we shrink it
// to a third of the rate and mix to mono. That makes the upload 6x smaller.

export const DISCORD_RATE = 48_000;
export const DISCORD_CHANNELS = 2;
export const WHISPER_RATE = 16_000;

/** How many milliseconds of audio a 48 kHz stereo 16-bit PCM buffer holds. */
export function pcmDurationMs(byteLength) {
  const bytesPerSecond = DISCORD_RATE * DISCORD_CHANNELS * 2;
  return (byteLength / bytesPerSecond) * 1000;
}

/**
 * 48 kHz stereo 16-bit PCM -> 16 kHz mono 16-bit PCM.
 * Each output sample is the average of 3 input frames (both channels),
 * which also acts as a simple low-pass filter.
 */
export function downmixTo16kMono(pcm) {
  const frameBytes = DISCORD_CHANNELS * 2; // 4 bytes per stereo frame
  const frames = Math.floor(pcm.length / frameBytes);
  const outSamples = Math.floor(frames / 3);
  const out = Buffer.alloc(outSamples * 2);
  for (let i = 0; i < outSamples; i++) {
    let sum = 0;
    for (let f = 0; f < 3; f++) {
      const offset = (i * 3 + f) * frameBytes;
      sum += pcm.readInt16LE(offset) + pcm.readInt16LE(offset + 2);
    }
    out.writeInt16LE(Math.round(sum / 6), i * 2);
  }
  return out;
}

/** Wraps 16-bit mono PCM in a WAV header so it can be uploaded as a file. */
export function pcmToWav(pcm, sampleRate = WHISPER_RATE, channels = 1) {
  const header = Buffer.alloc(44);
  const byteRate = sampleRate * channels * 2;
  header.write('RIFF', 0);
  header.writeUInt32LE(36 + pcm.length, 4);
  header.write('WAVE', 8);
  header.write('fmt ', 12);
  header.writeUInt32LE(16, 16); // size of the fmt chunk
  header.writeUInt16LE(1, 20); // format 1 = plain PCM
  header.writeUInt16LE(channels, 22);
  header.writeUInt32LE(sampleRate, 24);
  header.writeUInt32LE(byteRate, 28);
  header.writeUInt16LE(channels * 2, 32); // bytes per frame
  header.writeUInt16LE(16, 34); // bits per sample
  header.write('data', 36);
  header.writeUInt32LE(pcm.length, 40);
  return Buffer.concat([header, pcm]);
}

/** Rough loudness (0 to 1) so we can skip clips that are just background hiss. */
export function rms(pcm) {
  const samples = Math.floor(pcm.length / 2);
  if (samples === 0) return 0;
  let sum = 0;
  for (let i = 0; i < samples; i++) {
    const s = pcm.readInt16LE(i * 2) / 32768;
    sum += s * s;
  }
  return Math.sqrt(sum / samples);
}
