// Reads settings from environment variables (or a .env file).
// Every setting except the two secrets has a sensible default.
import dotenv from 'dotenv';

// Load .env. A variable that already exists but is empty (Codespaces can create
// empty ones for secrets you skipped) is filled from .env instead of winning.
const fromFile = dotenv.config({ quiet: true }).parsed ?? {};
for (const [key, value] of Object.entries(fromFile)) {
  if (!process.env[key]?.trim()) process.env[key] = value;
}

const env = process.env;

export const config = {
  discordToken: env.DISCORD_TOKEN?.trim() ?? '',
  groqApiKey: env.GROQ_API_KEY?.trim() ?? '',

  botName: env.BOT_NAME?.trim() || 'Nova',
  wakeWord: (env.WAKE_WORD ?? 'on').trim().toLowerCase() !== 'off',
  language: env.LANGUAGE?.trim() || 'en',
  piperVoice: env.PIPER_VOICE?.trim() || 'en_US-lessac-medium',
  chatModel: env.GROQ_CHAT_MODEL?.trim() || 'llama-3.3-70b-versatile',
  sttModel: env.GROQ_STT_MODEL?.trim() || 'whisper-large-v3-turbo',
  persona:
    env.PERSONA?.trim() || 'You are cheerful, a little cheeky, and love bad puns.',

  // Post a written transcript of the call in the text channel (and the console)?
  // Off by default: then nothing anyone says is written down anywhere.
  transcript: (env.TRANSCRIPT ?? 'off').trim().toLowerCase() === 'on',

  // How long someone must be quiet before we treat their sentence as finished.
  silenceMs: Number(env.SILENCE_MS) || 900,
  // Clips shorter than this are coughs, clicks and "uh"; we ignore them.
  minSpeechMs: 400,
  // Clips are cut off at this length so one person can't hog the bot.
  maxSpeechMs: 20_000,
  // After the bot answers someone, they can keep talking without its name for this long.
  followUpMs: 20_000,
  // How many recent lines of conversation the bot remembers.
  historyLines: 16,
};

export function missingSecrets() {
  const missing = [];
  if (!config.discordToken) missing.push('DISCORD_TOKEN');
  if (!config.groqApiKey) missing.push('GROQ_API_KEY');
  return missing;
}
