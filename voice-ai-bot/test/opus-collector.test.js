import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Readable } from 'node:stream';
import OpusScript from 'opusscript';
import { collectSpeech } from '../src/opus-collector.js';
import { pcmDurationMs } from '../src/audio.js';

function tonePackets(count) {
  const enc = new OpusScript(48_000, 2, OpusScript.Application.VOIP);
  const packets = [];
  for (let f = 0; f < count; f++) {
    const frame = Buffer.alloc(960 * 4);
    for (let i = 0; i < 960; i++) {
      const s = Math.round(Math.sin((2 * Math.PI * 440 * (f * 960 + i)) / 48_000) * 10_000);
      frame.writeInt16LE(s, i * 4);
      frame.writeInt16LE(s, i * 4 + 2);
    }
    packets.push(Buffer.from(enc.encode(frame, 960)));
  }
  enc.delete();
  return packets;
}

test('a bad packet in the middle is skipped and the sentence still finishes', async () => {
  const good = tonePackets(50); // 1 second
  const bad = Buffer.from([0xff, 0xff, 0xff, 0xff, 0x00, 0x01]);
  const opus = Readable.from([bad, ...good.slice(0, 25), bad, ...good.slice(25)]);
  const notes = [];
  const pcm = await collectSpeech(opus, { maxBytes: 10_000_000, onBadPacket: (e) => notes.push(e) });
  assert.equal(Math.round(pcmDurationMs(pcm.length)), 1000);
  assert.equal(notes.length, 1);
  assert.match(notes[0].message, /skipped 2/);
});

test('long speech is cut off at maxBytes', async () => {
  const opus = new Readable({ read() {} });
  const done = collectSpeech(opus, { maxBytes: 48_000 * 4 }); // 1 second
  for (const p of tonePackets(100)) opus.push(p);
  const pcm = await done;
  const ms = pcmDurationMs(pcm.length);
  assert.ok(ms >= 1000 && ms < 1100, `got ${ms} ms`);
});
