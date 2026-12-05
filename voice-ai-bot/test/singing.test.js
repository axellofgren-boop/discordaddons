import test from 'node:test';
import assert from 'node:assert/strict';
import { detectSinging, hasMusicNotes, stripMusicNotes } from '../src/singing.js';

const RATE = 16_000;

/** Builds 16 kHz audio from [hz, seconds] pieces (hz 0 = silence), with harmonics like a voice. */
function voice(pieces, { glide = 0 } = {}) {
  const total = pieces.reduce((s, [, sec]) => s + Math.round(sec * RATE), 0);
  const buf = Buffer.alloc(total * 2);
  let i = 0;
  let phase = 0;
  for (const [hz, sec] of pieces) {
    const n = Math.round(sec * RATE);
    for (let k = 0; k < n; k++, i++) {
      if (!hz) continue;
      // glide: pitch slides by this many semitones over the piece, like speech
      const f = hz * 2 ** ((glide * k) / n / 12);
      phase += (2 * Math.PI * f) / RATE;
      const s = 0.5 * Math.sin(phase) + 0.25 * Math.sin(2 * phase) + 0.12 * Math.sin(3 * phase);
      buf.writeInt16LE(Math.round(s * 12000), i * 2);
    }
  }
  return buf;
}

test('held notes count as singing', () => {
  const song = voice([[220, 0.6], [0, 0.05], [247, 0.6], [0, 0.05], [262, 0.8], [196, 0.5]]);
  const result = detectSinging(song);
  assert.ok(result.singing, JSON.stringify(result));
});

test('short sliding syllables count as talking', () => {
  const pieces = [];
  for (let k = 0; k < 14; k++) pieces.push([140 + (k % 5) * 15, 0.12], [0, 0.06]);
  const result = detectSinging(voice(pieces, { glide: 4 }));
  assert.ok(!result.singing, JSON.stringify(result));
});

test('silence is not singing', () => {
  assert.ok(!detectSinging(Buffer.alloc(RATE * 2)).singing);
});

test('Whisper music notes are spotted and removed', () => {
  assert.ok(hasMusicNotes('♪ Happy birthday to you ♪'));
  assert.equal(stripMusicNotes('♪ Happy birthday to you ♪'), 'Happy birthday to you');
  assert.ok(!hasMusicNotes('vad gör du'));
});

test('long vowels whose pitch slides (like stretched speech) are not singing', () => {
  const pieces = [];
  for (let k = 0; k < 6; k++) pieces.push([150 + k * 10, 0.4], [0, 0.1]);
  const result = detectSinging(voice(pieces, { glide: 5 }));
  assert.ok(!result.singing, JSON.stringify(result));
});
