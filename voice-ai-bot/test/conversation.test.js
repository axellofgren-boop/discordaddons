import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Conversation, isPhantom, mentionsName, normalize, formatLines, focusOnCall } from '../src/conversation.js';

const opts = { botName: 'Nova', wakeWord: true, followUpMs: 20_000, historyLines: 4 };

test('normalize strips punctuation, case and accents', () => {
  assert.equal(normalize('  Hej, NÖVA!  Hur mår du? '), 'hej nova hur mar du');
});

test('mentionsName matches whole words only', () => {
  assert.ok(mentionsName('Hey Nova, tell me a joke', 'Nova'));
  assert.ok(mentionsName('nova?', 'Nova'));
  assert.ok(!mentionsName('I talked to Novak today', 'Nova'));
  assert.ok(mentionsName('ok mister robot what time is it', 'Mister Robot'));
});

test('Whisper phantom phrases are ignored', () => {
  assert.ok(isPhantom('Thank you.'));
  assert.ok(isPhantom('  you '));
  assert.ok(!isPhantom('Thank you Nova, that was funny'));
});

test('wake word: answers when named, and for follow-ups shortly after', () => {
  const c = new Conversation(opts);
  assert.ok(!c.shouldRespond('u1', 'what is for dinner', 0));
  assert.ok(c.shouldRespond('u1', 'Nova what is for dinner', 0));
  c.addBot('Pizza, obviously.', 'u1', 1_000);
  assert.ok(c.shouldRespond('u1', 'why pizza', 10_000)); // follow-up
  assert.ok(!c.shouldRespond('u2', 'why pizza', 10_000)); // someone else
  assert.ok(!c.shouldRespond('u1', 'why pizza', 30_000)); // too late
});

test('wake word off: answers everything', () => {
  const c = new Conversation({ ...opts, wakeWord: false });
  assert.ok(c.shouldRespond('u1', 'anything at all'));
});

test('history merges speakers into turns and keeps only recent lines', () => {
  const c = new Conversation(opts);
  c.addUser('Julia', 'hi');
  c.addUser('Alex', 'hello');
  c.addBot('Hey both!', 'u1');
  c.addUser('Julia', 'Nova tell a joke');
  assert.deepEqual(c.toMessages(), [
    { role: 'user', content: 'Julia: hi\nAlex: hello' },
    { role: 'assistant', content: 'Hey both!' },
    { role: 'user', content: 'Julia: Nova tell a joke' },
  ]);
  c.addUser('Alex', 'one more');
  assert.equal(c.lines.length, 4); // oldest line dropped
  c.clear();
  assert.deepEqual(c.toMessages(), []);
});

test('follow-ups are off by default: the name is needed every time', () => {
  const c = new Conversation({ ...opts, botName: 'Bosse', followUpMs: 0 });
  c.addBot('Hej!', 'u1', 0);
  assert.ok(!c.shouldRespond('u1', 'vad gör du', 1_000));
  assert.ok(c.shouldRespond('u1', 'Bosse vad gör du', 1_000));
});

test('stripOwnName removes a leading name label from replies', async () => {
  const { stripOwnName } = await import('../src/conversation.js');
  assert.equal(stripOwnName('Bosse: Hej allihopa!', 'Bosse'), 'Hej allihopa!');
  assert.equal(stripOwnName('**Bosse:** Hej!', 'Bosse'), 'Hej!');
  assert.equal(stripOwnName('Bosse, hej!', 'Bosse'), 'hej!');
  assert.equal(stripOwnName('Bosse: Bosse: Hej', 'Bosse'), 'Hej');
  assert.equal(stripOwnName('Jag heter Bosse!', 'Bosse'), 'Jag heter Bosse!');
  assert.equal(stripOwnName('[sarcastic] Bosse: Oh great.', 'Bosse'), '[sarcastic] Oh great.');
  assert.equal(stripOwnName('"Bosse: Oh great."', 'Bosse'), 'Oh great.');
  assert.equal(stripOwnName('Bosse (laughing): No way.', 'Bosse'), 'No way.');
  assert.equal(stripOwnName('**Bosse**: Hej!', 'Bosse'), 'Hej!');
  assert.equal(stripOwnName('Bosse: Sure.\nJulia: haha\nBosse: Whatever.', 'Bosse'), 'Sure.');
  assert.equal(stripOwnName('Line one.\nBosse: line two.', 'Bosse'), 'Line one.\nline two.');
});

test('fuzzy name: one wrong letter counts for names of 5+ letters', () => {
  assert.ok(mentionsName('Bose, berätta ett skämt', 'Bosse'));
  assert.ok(mentionsName('busse vad tycker du', 'Bosse'));
  assert.ok(mentionsName('hej bosses', 'Bosse'));
  assert.ok(!mentionsName('vi tar bussen hem', 'Bosse'));
  assert.ok(!mentionsName('Novak', 'Nova')); // short names stay exact
});

test('aliases are accepted as the name', () => {
  assert.ok(mentionsName('hörru Bossan, vad händer', 'Bosse', ['Bossan']));
  const c = new Conversation({ ...opts, botName: 'Bosse', botAliases: ['Bossan'], followUpMs: 0 });
  assert.ok(c.shouldRespond('u1', 'Bossan kom igen'));
});

test('system prompt: reply language can differ from the spoken one', async () => {
  const { systemPrompt } = await import('../src/conversation.js');
  const same = systemPrompt({ botName: 'Bosse', persona: 'x', language: 'sv' });
  assert.match(same, /reply in Swedish/);
  const mixed = systemPrompt({ botName: 'Bosse', persona: 'x', language: 'sv', replyLanguage: 'en' });
  assert.match(mixed, /always answer in English, never in Swedish/);
});

test('lines that fall out of the recent history are kept for the memory notes', () => {
  const c = new Conversation({ botName: 'Bosse', wakeWord: true, followUpMs: 0, historyLines: 6 });
  for (let i = 1; i <= 10; i++) c.addUser('Julia', `line ${i}`);
  assert.equal(c.lines.length, 6);
  const old = c.takeForgotten();
  assert.deepEqual(old.map((l) => l.text), ['line 1', 'line 2', 'line 3', 'line 4']);
  assert.equal(formatLines(old.slice(0, 1)), 'Julia: line 1');
  assert.equal(c.takeForgotten().length, 0);
  c.notes = 'Andreas owes Julia 100 kr.';
  c.clear();
  assert.equal(c.notes, '');
});

test('the reply is pointed at the line that called Bosse', () => {
  const messages = [{ role: 'user', content: 'Julia: pizza tonight?\nAndreas: Bosse, are you awake?' }];
  const focused = focusOnCall(messages, { speaker: 'Andreas', line: 'Bosse, are you awake?' });
  assert.match(focused[0].content, /Andreas just said to you: "Bosse, are you awake\?"/);
  assert.match(focused[0].content, /only background/);
  assert.equal(messages[0].content.includes('background'), false); // original untouched
  assert.deepEqual(focusOnCall(messages, null), messages);
});
