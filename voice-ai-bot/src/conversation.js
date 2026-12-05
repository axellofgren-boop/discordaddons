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

/** True when the bot's name appears as a whole word ("hey Nova, ..." but not "Novak"). */
export function mentionsName(text, name) {
  const words = normalize(text).split(' ');
  const nameWords = normalize(name).split(' ');
  for (let i = 0; i + nameWords.length <= words.length; i++) {
    if (nameWords.every((w, j) => words[i + j] === w)) return true;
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
  constructor({ botName, wakeWord, followUpMs, historyLines }) {
    this.botName = botName;
    this.wakeWord = wakeWord;
    this.followUpMs = followUpMs;
    this.historyLines = historyLines;
    this.lines = []; // { role: 'user' | 'assistant', speaker, text }
    this.lastAnswered = new Map(); // userId -> time the bot last answered them
  }

  /** Should the bot answer this sentence? */
  shouldRespond(userId, text, now = Date.now()) {
    if (!this.wakeWord) return true;
    if (mentionsName(text, this.botName)) return true;
    if (this.followUpMs <= 0) return false;
    const last = this.lastAnswered.get(userId);
    return last !== undefined && now - last <= this.followUpMs;
  }

  addUser(speaker, text) {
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

  clear() {
    this.lines = [];
    this.lastAnswered.clear();
  }

  #push(line) {
    this.lines.push(line);
    if (this.lines.length > this.historyLines) {
      this.lines.splice(0, this.lines.length - this.historyLines);
    }
  }
}

/**
 * Models sometimes copy the "Name: text" style of the history and start their
 * reply with their own name ("Bosse: Hej!"). Remove that so it isn't read aloud.
 */
export function stripOwnName(reply, botName) {
  const escaped = botName.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const prefix = new RegExp(`^\\s*\\**${escaped}\\**\\s*[:,\\-–—]\\**\\s*`, 'i');
  let text = reply;
  while (prefix.test(text)) text = text.replace(prefix, '');
  return text.trim();
}

export function systemPrompt({ botName, persona, language }) {
  return [
    `You are ${botName}, an AI friend hanging out in a Discord voice call with a group of friends.`,
    persona,
    'Everything you write is read aloud by a text-to-speech voice, so:',
    '- Answer in one to three short spoken sentences.',
    '- No lists, markdown, emoji, links or stage directions.',
    "- Each user line starts with the speaker's name, like \"Julia: hi\". Use names naturally.",
    `- Never start your reply with your own name or a "${botName}:" label; just say the words.`,
    '- The text comes from speech recognition and may have mistakes; guess the meaning.',
    `- Reply in the language the people speak (usually "${language}").`,
    'Keep it friendly and fun.',
  ].join('\n');
}
