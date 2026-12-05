import { test } from 'node:test';
import assert from 'node:assert/strict';
import { downmixTo16kMono, pcmDurationMs, pcmToWav, rms } from '../src/audio.js';

// One second of a 440 Hz tone as Discord would deliver it: 48 kHz, stereo, 16-bit.
function tone(seconds = 1) {
  const frames = 48_000 * seconds;
  const buf = Buffer.alloc(frames * 4);
  for (let i = 0; i < frames; i++) {
    const s = Math.round(Math.sin((2 * Math.PI * 440 * i) / 48_000) * 10_000);
    buf.writeInt16LE(s, i * 4);
    buf.writeInt16LE(s, i * 4 + 2);
  }
  return buf;
}

test('duration of 48 kHz stereo PCM', () => {
  assert.equal(pcmDurationMs(tone(1).length), 1000);
});

test('downmix gives 16,000 mono samples per second and keeps the loudness', () => {
  const pcm = tone(1);
  const mono = downmixTo16kMono(pcm);
  assert.equal(mono.length, 16_000 * 2);
  assert.ok(Math.abs(rms(mono) - rms(pcm)) < 0.01);
});

test('WAV header describes 16 kHz mono 16-bit audio', () => {
  const mono = downmixTo16kMono(tone(1));
  const wav = pcmToWav(mono);
  assert.equal(wav.toString('ascii', 0, 4), 'RIFF');
  assert.equal(wav.toString('ascii', 8, 12), 'WAVE');
  assert.equal(wav.readUInt16LE(22), 1); // channels
  assert.equal(wav.readUInt32LE(24), 16_000); // sample rate
  assert.equal(wav.readUInt16LE(34), 16); // bits
  assert.equal(wav.readUInt32LE(40), mono.length);
  assert.equal(wav.length, 44 + mono.length);
});

test('silence has zero loudness', () => {
  assert.equal(rms(Buffer.alloc(3200)), 0);
});
