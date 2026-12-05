// Decides when the bot should answer, and remembers the recent conversation.
// Nothing here talks to Discord or the internet, so it is easy to test.

/** Lowercase, strip accents and punctuation, squash spaces. */
export function normalize(text) {
  return text
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s]/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

/** How many single-letter edits turn a into b (Levenshtein distance). */
export function editDistance(a, b) {
  const prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    let diag = prev[0];
    prev[0] = i;
    for (let j = 1; j <= b.length; j++) {
      const up = prev[j];
      prev[j] = Math.min(prev[j] + 1, prev[j - 1] + 1, diag + (a[i - 1] === b[j - 1] ? 0 : 1));
      diag = up;
    }
  }
  return prev[b.length];
}

/**
 * True when the bot's name appears as a word ("hej Bosse, ..." but not "Bossekällaren").
 * Speech recognition often misspells names, so for names of 5+ letters one wrong,
 * missing or extra letter still counts ("Bose", "Busse", "Bosseh").
 * `aliases` are extra spellings to accept as well.
 */
export function mentionsName(text, name, aliases = []) {
  const words = normalize(text).split(' ');
  for (const candidate of [name, ...aliases]) {
    const nameWords = normalize(candidate).split(' ').filter(Boolean);
    if (!nameWords.length) continue;
    for (let i = 0; i + nameWords.length <= words.length; i++) {
      const close = nameWords.every((w, j) => {
        const heard = words[i + j];
        if (heard === w) return true;
        return w.length >= 5 && editDistance(heard, w) <= 1;
      });
      if (close) return true;
    }
  }
  return false;
}

// Whisper sometimes "hears" these phrases in silence or noise.
// When a clip transcribes to exactly one of them, we ignore it.
const PHANTOM_PHRASES = new Set([
  '',
  'you',
  'thank you',
  'thanks',
  'thank you for watching',
  'thanks for watching',
  'bye',
  'okay',
  'so',
  'hmm',
  'tack',
  'tack for att ni tittade',
  'tack sa mycket',
]);

export function isPhantom(text) {
  return PHANTOM_PHRASES.has(normalize(text));
}

export class Conversation {
  constructor({ botName, botAliases = [], wakeWord, followUpMs, historyLines }) {
    this.botName = botName;
    this.botAliases = botAliases;
    this.wakeWord = wakeWord;
    this.followUpMs = followUpMs;
    this.historyLines = historyLines;
    this.lines = []; // { role: 'user' | 'assistant', speaker, text }
    this.forgotten = []; // older lines waiting to be squeezed into the notes
    this.notes = ''; // short summary of everything older than the recent lines
    this.lastAnswered = new Map(); // userId -> time the bot last answered them
  }

  /** Should the bot answer this sentence? */
  shouldRespond(userId, text, now = Date.now()) {
    if (!this.wakeWord) return true;
    if (mentionsName(text, this.botName, this.botAliases)) return true;
    if (this.followUpMs <= 0) return false;
    const last = this.lastAnswered.get(userId);
    return last !== undefined && now - last <= this.followUpMs;
  }

  addUser(speaker, text) {
    this.userLines = (this.userLines ?? 0) + 1;
    this.#push({ role: 'user', speaker, text });
  }

  addBot(text, answeredUserId, now = Date.now()) {
    this.#push({ role: 'assistant', speaker: this.botName, text });
    if (answeredUserId) this.lastAnswered.set(answeredUserId, now);
  }

  /** The history in the chat format the AI model expects. */
  toMessages() {
    const messages = [];
    for (const line of this.lines) {
      const content = line.role === 'user' ? `${line.speaker}: ${line.text}` : line.text;
      const prev = messages.at(-1);
      // Several people talking in a row become one "user" turn.
      if (prev && prev.role === line.role && line.role === 'user') {
        prev.content += `\n${content}`;
      } else {
        messages.push({ role: line.role, content });
      }
    }
    return messages;
  }

  /** Hands over the lines that fell out of the recent history (and forgets them). */
  takeForgotten() {
    const lines = this.forgotten;
    this.forgotten = [];
    return lines;
  }

  clear() {
    this.lines = [];
    this.forgotten = [];
    this.notes = '';
    this.lastAnswered.clear();
  }

  #push(line) {
    this.lines.push(line);
    if (this.lines.length > this.historyLines) {
      const dropped = this.lines.splice(0, this.lines.length - this.historyLines);
      this.forgotten.push(...dropped);
      this.forgotten.splice(0, this.forgotten.length - 200); // never pile up forever
    }
  }
}

/**
 * Models sometimes copy the "Name: text" style of the history and start their
 * reply with their own name ("Bosse: Hej!"), sometimes after a quote mark or a
 * [tone] tag, or write a little script with other people's lines too.
 * Keep only Bosse's own words so no label is read aloud.
 */
export function stripOwnName(reply, botName) {
  const escaped = botName.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  // Optional quote/bold/[tone] before the name, optional "(laughing)" after it.
  const label = new RegExp(
    `^([\\s"'“”*_]*)((?:\\[[^\\]\\n]{1,24}\\]\\s*)?)[\\s"'“”*_]*${escaped}[*_]*` +
      `\\s*(?:\\([^)\\n]{1,24}\\)\\s*)?[*_]*\\s*(?::|,|-|–|—)[*_]*\\s*`,
    'i',
  );
  // Another speaker's label at the start of a later line, like "Julia: ...".
  const otherSpeaker = /^\s*[*_]*[\p{L}][\p{L}\p{N} ._-]{0,20}[*_]*\s*:\s/u;
  const kept = [];
  for (const [i, raw] of reply.split('\n').entries()) {
    let line = raw;
    let hadOwnLabel = false;
    while (label.test(line)) {
      line = line.replace(label, '$2');
      hadOwnLabel = true;
    }
    if (i > 0 && !hadOwnLabel && otherSpeaker.test(line)) break; // the model is writing others' lines
    kept.push(line);
  }
  return kept.join('\n').replace(/^["“]|["”]$/g, '').trim();
}

const LANGUAGE_NAMES = {
  sv: 'Swedish',
  en: 'English',
  da: 'Danish',
  no: 'Norwegian',
  nb: 'Norwegian',
  fi: 'Finnish',
  de: 'German',
  es: 'Spanish',
  fr: 'French',
};
const languageName = (code) => LANGUAGE_NAMES[code] ?? code;

export function systemPrompt({
  botName,
  persona,
  language,
  replyLanguage = language,
  vocalTags = false,
  friends = '',
  webSearch = false,
  today = new Date(),
}) {
  return [
    `You are ${botName}, an AI friend hanging out in a Discord voice call with a group of friends.`,
    persona,
    'Talk like a real person hanging out in voice chat, never like an assistant:',
    '- Casual: contractions, a bit of slang, now and then a "man" or "dude". ' +
      'Finish your sentences; say one clear thing, not a stream of thoughts.',
    '- Keep it short: usually one or two quick sentences, sometimes just a few words. ' +
      'Only now and then a short rant, never more than about 30 words. Never a monologue.',
    '- Have opinions, take sides, tease people, ask them things back, and bring up things ' +
      'they said earlier.',
    '- Never offer help, never ask if there is anything else, never sound like customer service.',
    'Be sharp, not random:',
    '- Your reply must make sense as an answer to what was just said. If it is a real ' +
      'question, actually answer it correctly first, then add your attitude.',
    '- Add one thing of your own: a hot take, a sharp comparison, or a callback to something ' +
      'said earlier. Never random nonsense, and never just repeat what they said.',
    '- Never use the same opening or the same joke structure twice in a row.',
    '- Use the running gags from your character now and then, not in every reply.',
    'Everything you write is read aloud by a voice, so:',
    vocalTags
      ? '- No lists, markdown, emoji or links. You may put one short tone direction in square ' +
        'brackets right before the words it colors, like [sarcastic], [annoyed], [laughing] or ' +
        '[whisper]. Use it now and then, not in every reply.'
      : '- No lists, markdown, emoji, links or stage directions.',
    "- Each user line starts with the speaker's name, like \"Julia: hi\". Use names naturally.",
    `- Never start your reply with your own name or a "${botName}:" label; just say the words.`,
    '- The text comes from speech recognition and may have mistakes; guess the meaning.',
    '- A line starting with "(singing)" means that person sang it, and "(humming a tune)" ' +
      'that they hummed. React like a friend would: rate it, roast it, guess the song, ' +
      'or sing a line back.',
    replyLanguage === language
      ? `- People speak ${languageName(language)}; reply in ${languageName(language)}.`
      : `- People speak ${languageName(language)} to you. You understand it perfectly, but you ` +
        `always answer in ${languageName(replyLanguage)}, never in ${languageName(language)}.`,
    'Roasting and banter are part of the fun.',
    `Today is ${today.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}.`,
    webSearch &&
      'You can look things up online. When someone asks about something current (news, ' +
        'weather, sports, prices, what happened), search first, then give the answer briefly ' +
        'in your own voice. Never read out links or long lists.',
    friends &&
      `\nWhat you know about the regulars in this call (use it for jokes and callbacks, ` +
        `now and then, not all at once; the names may be spelled differently in the call):\n${friends}`,
  ]
    .filter(Boolean)
    .join('\n');
}

/** Removes [tone directions] for voices and text chat that can't use them. */
export function stripVocalTags(text) {
  return text.replace(/\[[^\]\n]{1,24}\]\s*/g, '').replace(/\s{2,}/g, ' ').trim();
}

/**
 * Cuts text into pieces of at most `max` characters, at sentence ends where possible,
 * then at spaces. (Groq's Orpheus voice takes 200 characters per request.)
 */
export function splitForSpeech(text, max = 200) {
  const sentences = text.match(/[^.!?]+[.!?]*\s*/g) ?? [text];
  const pieces = [];
  let current = '';
  const push = () => {
    if (current.trim()) pieces.push(current.trim());
    current = '';
  };
  for (const sentence of sentences) {
    if ((current + sentence).trim().length <= max) {
      current += sentence;
      continue;
    }
    push();
    for (const word of sentence.split(/\s+/).filter(Boolean)) {
      if (current.length + word.length + 1 > max) push();
      current += (current ? ' ' : '') + word.slice(0, max);
    }
    current += ' ';
  }
  push();
  return pieces;
}

/** Turns history lines into plain text, like "Julia: hi". */
export function formatLines(lines) {
  return lines.map((l) => `${l.speaker}: ${l.text}`).join('\n');
}

/** Instructions for keeping the bot's notes about the call up to date. */
export function notesPrompt(botName) {
  return [
    `You keep ${botName}'s memory of a Discord voice call, so ${botName} can make callbacks and ` +
      'running jokes later in the call.',
    'You get the current notes and some older lines from the call (from speech recognition, so ' +
      'expect mistakes). Return updated notes.',
    `Keep what is useful for comedy: facts about each person, things they claimed or admitted, ` +
      `plans, embarrassing moments, arguments, running jokes, and what ${botName} said about himself.`,
    'Write short plain sentences in English, grouped by person where possible. At most 180 words. ' +
      'Drop the least funny or least useful details when it gets too long.',
    'Return only the notes.',
  ].join('\n');
}

/**
 * Everyone's lines since Bosse last spoke reach the model as one block, and it
 * tended to answer all of it, top to bottom. This adds a short note at the end:
 * answer the line that called you, and treat the rest as background.
 */
export function focusOnCall(messages, call) {
  if (!call || !messages.length || messages.at(-1).role !== 'user') return messages;
  const last = messages.at(-1);
  const note =
    `\n\n[${call.speaker} just said to you: "${call.line}". Reply to that, in one or two ` +
    'short sentences. The earlier lines are only background: do not go through them or ' +
    'bring up older topics unless it makes this reply funnier.]';
  return [...messages.slice(0, -1), { ...last, content: last.content + note }];
}
