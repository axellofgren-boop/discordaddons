import test from 'node:test';
import assert from 'node:assert/strict';
import { splitForSpeech, stripVocalTags, systemPrompt } from '../src/conversation.js';
import { joinWavs, pcmToWav } from '../src/audio.js';

test('tone directions are removed for text and other voices', () => {
  assert.equal(stripVocalTags('[sarcastic] Oh wow, Andreas. [laughing] Classic.'), 'Oh wow, Andreas. Classic.');
  assert.equal(stripVocalTags('No tags here.'), 'No tags here.');
});

test('long replies are cut into pieces of at most 200 characters', () => {
  const short = 'Hello there. How are you?';
  assert.deepEqual(splitForSpeech(short), [short]);
  const long = 'This is a sentence that goes on for a while. '.repeat(10);
  const pieces = splitForSpeech(long);
  assert.ok(pieces.length > 1);
  for (const p of pieces) assert.ok(p.length <= 200, p.length);
  assert.equal(pieces.join(' ').replace(/\s+/g, ' '), long.trim());
  const noStops = 'word '.repeat(100);
  for (const p of splitForSpeech(noStops)) assert.ok(p.length <= 200);
});

test('WAV clips are glued into one', () => {
  const a = pcmToWav(Buffer.alloc(100, 1), 24000);
  const b = pcmToWav(Buffer.alloc(50, 2), 24000);
  const joined = joinWavs([a, b]);
  assert.equal(joined.readUInt32LE(24), 24000);
  assert.equal(joined.length, 44 + 150);
  assert.equal(joined.readUInt32LE(40), 150);
  assert.equal(joined[44 + 100], 2);
});

test('the prompt only invites tone directions for the groq voice', () => {
  const base = { botName: 'Bosse', persona: 'Rude.', language: 'sv', replyLanguage: 'en' };
  assert.match(systemPrompt({ ...base, vocalTags: true }), /\[sarcastic\]/);
  assert.doesNotMatch(systemPrompt(base), /\[sarcastic\]/);
});

test('the friends file is added to the prompt, without its comments', async () => {
  const { loadFriends } = await import('../src/friends.js');
  const text = loadFriends(new URL('../friends.example.md', import.meta.url).pathname);
  assert.doesNotMatch(text, /Copy this file/);
  assert.match(text, /^Julia:/);
  const prompt = systemPrompt({ botName: 'Bosse', persona: 'Rude.', language: 'sv', replyLanguage: 'en', friends: text });
  assert.match(prompt, /regulars in this call[\s\S]*Andreas/);
  assert.equal(loadFriends('/no/such/file.md'), '');
});
