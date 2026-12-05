// Talks to Groq's free API: Whisper for speech-to-text, a chat model for replies.
// Docs: https://console.groq.com/docs/speech-to-text and /docs/text-chat
import { config } from './config.js';

const BASE = 'https://api.groq.com/openai/v1';

export class OutOfFreeQuotaError extends Error {
  constructor(message, retryAfterSeconds) {
    super(message);
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

// Which part of Bosse each Groq call is, so the log can say what ran out.
const PARTS = {
  '/audio/transcriptions': 'listening (Whisper)',
  '/chat/completions': 'thinking',
  '/audio/speech': 'voice',
};

/** Groq's 429 text says which limit, e.g. "on tokens per day (TPD)". Keep just that bit. */
function limitKind(body) {
  try {
    const msg = JSON.parse(body)?.error?.message ?? '';
    const m = msg.match(/on ([a-z ]+\([A-Z]+\))/);
    return m ? m[1] : '';
  } catch {
    return '';
  }
}

async function groqFetch(path, init, label = '') {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${config.groqApiKey}`, ...init.headers },
  });
  if (res.status === 429) {
    const wait = res.headers.get('retry-after');
    const kind = limitKind(await res.text().catch(() => ''));
    const part = [PARTS[path], label].filter(Boolean).join(', ');
    throw new OutOfFreeQuotaError(
      `Groq free limit reached for ${part}${kind ? `, ${kind}` : ''}` +
        `${wait ? ` (try again in ${wait} s)` : ''}`,
      Number(wait) || 0,
    );
  }
  if (!res.ok) {
    const body = await res.text().catch(() => '');
    throw new Error(`Groq ${path} failed: ${res.status} ${body.slice(0, 300)}`);
  }
  return init.raw ? Buffer.from(await res.arrayBuffer()) : res.json();
}

// Groq's free limits count per model, so when one model is busy we can often
// use another. Each model "rests" until Groq says it may be asked again.
const restsUntil = new Map();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * Tries each model in turn, skipping those that are resting. If all of them are
 * resting but one is free again within `maxWaitS` seconds, waits for it once.
 */
async function withFreeModel(models, call, { maxWaitS = 0 } = {}) {
  let lastErr;
  for (let round = 0; round < 2; round++) {
    for (const model of models) {
      if (Date.now() < (restsUntil.get(model) ?? 0)) continue;
      try {
        return await call(model);
      } catch (err) {
        if (!(err instanceof OutOfFreeQuotaError)) throw err;
        lastErr = err;
        const first = Date.now() >= (restsUntil.get(model) ?? 0);
        restsUntil.set(model, Date.now() + Math.max(1, err.retryAfterSeconds) * 1000);
        const next = models.find((m) => m !== model && Date.now() >= (restsUntil.get(m) ?? 0));
        if (first) console.log(`${err.message}${next ? `; using ${next} meanwhile` : ''}`);
      }
    }
    const soonest = Math.min(...models.map((m) => restsUntil.get(m) ?? 0));
    const waitMs = soonest - Date.now();
    if (round > 0 || waitMs > maxWaitS * 1000) break;
    await sleep(Math.max(0, waitMs) + 100);
  }
  throw lastErr ?? new OutOfFreeQuotaError('Groq free limit reached', 5);
}

const WHISPER_MODELS = ['whisper-large-v3-turbo', 'whisper-large-v3'];

/** WAV bytes in, text out. */
export async function transcribe(wav) {
  const models = [config.sttModel, ...WHISPER_MODELS.filter((m) => m !== config.sttModel)];
  const data = await withFreeModel(
    models,
    (model) => {
      const form = new FormData();
      form.append('file', new Blob([wav], { type: 'audio/wav' }), 'speech.wav');
      form.append('model', model);
      form.append('language', config.language);
      form.append('response_format', 'json');
      form.append('temperature', '0');
      // A hint that this name comes up, so Whisper spells it right more often.
      form.append('prompt', `${config.botName}.`);
      return groqFetch('/audio/transcriptions', { method: 'POST', body: form }, model);
    },
    { maxWaitS: 5 },
  );
  return (data.text ?? '').trim();
}

// Some models "think" before answering. For a quick spoken reply we keep that
// short or off, and leave room in the token budget for it.
function thinkingOptions(model) {
  if (model.startsWith('openai/gpt-oss')) {
    // The backup model has a small per-minute budget, so it thinks briefly.
    const effort = model === config.chatModel ? config.chatReasoning : 'low';
    return { reasoning_effort: effort, include_reasoning: false, max_completion_tokens: 2048 };
  }
  if (model.startsWith('qwen/')) {
    return { reasoning_effort: 'none', max_completion_tokens: 300 };
  }
  return { max_completion_tokens: 300 };
}

/** Chat history in, the bot's reply out. */
/** Can this model search the web? Turned off for good if Groq says no. */
let searchAllowed = true;
export function webSearchActive() {
  return config.webSearch && searchAllowed && config.chatModel.startsWith('openai/gpt-oss');
}

// When the main chat model hits its free limit, think with the backup model
// (it has its own separate limit) until the main one is free again.
export async function reply(system, messages, { temperature = config.chatTemperature, search = false } = {}) {
  const backup = config.chatBackupModel;
  const models = backup && backup !== config.chatModel ? [config.chatModel, backup] : [config.chatModel];
  return withFreeModel(models, (model) => replyWith(model, system, messages, { temperature, search }), {
    maxWaitS: 6,
  });
}

async function replyWith(model, system, messages, { temperature, search }) {
  const useSearch = search && webSearchActive() && model.startsWith('openai/gpt-oss');
  const body = {
    model,
    messages: [{ role: 'system', content: system }, ...messages],
    ...thinkingOptions(model),
    temperature,
    ...(useSearch ? { tools: [{ type: 'browser_search' }], tool_choice: 'auto' } : {}),
  };
  const post = () =>
    groqFetch(
      '/chat/completions',
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) },
      model,
    );
  let data;
  try {
    data = await post();
  } catch (err) {
    // If Groq won't do web search on this key, carry on without it.
    if (!useSearch || err instanceof OutOfFreeQuotaError || !/\b4\d\d\b/.test(err.message)) throw err;
    searchAllowed = false;
    console.log(`Web search isn't available (${err.message.slice(0, 160)}); answering without it`);
    delete body.tools;
    delete body.tool_choice;
    data = await post();
  }
  const text = data.choices?.[0]?.message?.content ?? '';
  // Some models think out loud inside <think> tags; never read that aloud.
  return text.replace(/<think>[\s\S]*?<\/think>/g, '').trim();
}

/**
 * A snapshot of a shared screen in, a short description out (Groq's free image
 * model). `question` is what was just said to the bot, so it looks for that.
 */
export async function describeScreen(jpeg, question = '') {
  const prompt =
    'This is a snapshot of a screen being watched together in a Discord voice call, ' +
    'often a game or a friend\'s stream. In at most 4 short sentences, say concretely what is ' +
    'going on: which game or app, what the player is doing, anything funny or notable, and ' +
    'important text, scores or health you can read. No guessing beyond what is visible.' +
    (question ? ` Someone just said: "${question}". Pay special attention to that.` : '');
  const data = await groqFetch(
    '/chat/completions',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        model: config.visionModel,
        messages: [
          {
            role: 'user',
            content: [
              { type: 'text', text: prompt },
              { type: 'image_url', image_url: { url: `data:image/jpeg;base64,${jpeg.toString('base64')}` } },
            ],
          },
        ],
        ...thinkingOptions(config.visionModel),
        temperature: 0.2,
      }),
    },
    config.visionModel,
  );
  const text = data.choices?.[0]?.message?.content ?? '';
  return text.replace(/<think>[\s\S]*?<\/think>/g, '').trim();
}

/** Text (at most 200 characters) in, WAV bytes out, using Groq's Orpheus voice. */
export function synthesize(text) {
  return groqFetch('/audio/speech', {
    method: 'POST',
    raw: true,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      model: config.groqTtsModel,
      voice: config.groqVoice,
      input: text,
      response_format: 'wav',
    }),
  });
}
