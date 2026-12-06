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

function ttsEngine(value) {
  const v = (value ?? 'edge').trim().toLowerCase();
  return ['groq', 'kokoro', 'piper', 'clone'].includes(v) ? v : 'edge';
}

export const config = {
  discordToken: env.DISCORD_TOKEN?.trim() ?? '',
  groqApiKey: env.GROQ_API_KEY?.trim() ?? '',

  botName: env.BOT_NAME?.trim() || 'Nova',
  wakeWord: (env.WAKE_WORD ?? 'on').trim().toLowerCase() !== 'off',
  // The language people speak (what speech recognition listens for).
  language: env.LANGUAGE?.trim() || 'en',
  // The language the bot answers in. Defaults to the same as LANGUAGE.
  replyLanguage: env.REPLY_LANGUAGE?.trim() || env.LANGUAGE?.trim() || 'en',
  // Other names Whisper may write instead of the bot's name, comma-separated.
  botAliases: (env.BOT_ALIASES ?? '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean),
  // Voice engine: "groq" (Orpheus, the most human-sounding, English only, small daily
  // free limit), "edge" (natural Microsoft voices) or "piper" (local, robotic).
  ttsEngine: ttsEngine(env.TTS_ENGINE),
  // Orpheus voices: troy, austin, daniel (men); autumn, diana, hannah (women).
  groqVoice: env.GROQ_VOICE?.trim() || 'troy',
  groqTtsModel: env.GROQ_TTS_MODEL?.trim() || 'canopylabs/orpheus-v1-english',
  // Kokoro voices (English): am_michael, am_adam, am_fenrir, am_puck, am_eric (men);
  // af_heart, af_bella, af_nicole (women). Speed 1.0 = normal.
  // "clone": a cloned voice from a Chatterbox TTS Server running on your own PC
  // (reached through a tunnel URL). CLONE_VOICE is the reference file's name there.
  cloneUrl: (env.CLONE_URL ?? '').trim().replace(/\/+$/, ''),
  cloneVoice: env.CLONE_VOICE?.trim() || '',
  kokoroVoice: env.KOKORO_VOICE?.trim() || 'am_michael',
  kokoroSpeed: Number(env.KOKORO_SPEED) || 1.0,
  // Kokoro model size: fp32 (safest speed on any processor), fp16, or int8
  // (smallest, but very slow on processors without special int8 support).
  kokoroModel: ['fp16', 'int8'].includes(env.KOKORO_MODEL?.trim()) ? env.KOKORO_MODEL.trim() : 'fp32',
  // Let the bot add [sarcastic]-style tone directions (only the groq voice acts them out).
  get vocalTags() {
    return this.ttsEngine === 'groq';
  },
  edgeVoice: env.EDGE_VOICE?.trim() || defaultEdgeVoice(env.REPLY_LANGUAGE?.trim() || env.LANGUAGE?.trim() || 'en'),
  // Speaking speed for the edge voice, like +10% or -5%.
  edgeRate: env.EDGE_RATE?.trim() || '+0%',
  piperVoice: env.PIPER_VOICE?.trim() || 'en_US-ryan-high',
  chatModel: env.GROQ_CHAT_MODEL?.trim() || 'openai/gpt-oss-20b',
  // Used while the main model is out of free quota. "off" turns this off.
  chatBackupModel: (() => {
    const v = (env.GROQ_BACKUP_CHAT_MODEL ?? '').trim();
    if (v.toLowerCase() === 'off') return '';
    return v || 'openai/gpt-oss-20b';
  })(),
  // How hard gpt-oss thinks before answering: low (fastest), medium (smarter, ~1 s slower).
  chatReasoning: ['low', 'medium', 'high'].includes(env.CHAT_REASONING?.trim().toLowerCase())
    ? env.CHAT_REASONING.trim().toLowerCase()
    : 'medium',
  chatTemperature: clampNumber(env.CHAT_TEMPERATURE, 0, 1.5, 0.6),
  // Let the bot search the web for news, weather and other current things (gpt-oss only).
  webSearch: (env.WEB_SEARCH ?? 'on').trim().toLowerCase() !== 'off',
  // "Eyes": a web page that sends snapshots of a shared screen, so the bot can
  // comment on a live stream. Snapshots stay in memory only.
  eyes: (env.EYES ?? 'on').trim().toLowerCase() !== 'off',
  eyesPort: Number(env.EYES_PORT) || 8787,
  // Seconds between snapshots, and how old the last one may be to still count.
  eyesEverySeconds: clampNumber(env.EYES_EVERY_SECONDS, 3, 60, 10),
  eyesFreshSeconds: 45,
  visionModel: env.GROQ_VISION_MODEL?.trim() || 'qwen/qwen3.8-27b',
  sttModel: env.GROQ_STT_MODEL?.trim() || 'whisper-large-v3-turbo',
  // Notice when people sing (held notes) and tell the bot, so it can react to it.
  singDetect: (env.SING_DETECT ?? 'on').trim().toLowerCase() !== 'off',
  // Fun facts about the people in your calls, so the bot "knows" you. One line.
  friends: env.FRIENDS?.trim() || '',
  persona:
    env.PERSONA?.trim() || 'You are cheerful, a little cheeky, and love bad puns.',

  // Post a written transcript of the call in the text channel (and the console)?
  // Off by default: then nothing anyone says is written down anywhere.
  transcript: (env.TRANSCRIPT ?? 'off').trim().toLowerCase() === 'on',

  // How long someone must be quiet before we treat their sentence as finished.
  silenceMs: Number(env.SILENCE_MS) || 700,
  // Clips shorter than this are coughs, clicks and "uh"; we ignore them.
  minSpeechMs: 400,
  // Clips are cut off at this length so one person can't hog the bot.
  maxSpeechMs: 20_000,
  // After the bot answers someone, they can reply without saying its name for this
  // many seconds. 0 (the default) = the name is needed every time.
  followUpMs: (Number(env.FOLLOW_UP_SECONDS) || 0) * 1000,
  // How many recent lines of conversation the bot remembers.
  // How many recent lines the bot sees word for word. Older lines are squeezed into
  // short notes (MEMORY=on), so he still remembers the whole call.
  historyLines: Math.max(6, Number(env.HISTORY_LINES) || 30),
  memory: (env.MEMORY ?? 'on').trim().toLowerCase() !== 'off',
};

function defaultEdgeVoice(language) {
  const voices = {
    sv: 'sv-SE-MattiasNeural',
    en: 'en-US-GuyNeural',
    da: 'da-DK-JeppeNeural',
    no: 'nb-NO-FinnNeural',
    nb: 'nb-NO-FinnNeural',
    fi: 'fi-FI-HarriNeural',
    de: 'de-DE-ConradNeural',
  };
  return voices[language] ?? 'en-US-GuyNeural';
}

export function missingSecrets() {
  const missing = [];
  if (!config.discordToken) missing.push('DISCORD_TOKEN');
  if (!config.groqApiKey) missing.push('GROQ_API_KEY');
  return missing;
}

function clampNumber(value, min, max, fallback) {
  const n = Number.parseFloat(value);
  return Number.isFinite(n) ? Math.min(max, Math.max(min, n)) : fallback;
}
