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

/** WAV bytes in, text out. */
export async function transcribe(wav) {
  const form = new FormData();
  form.append('file', new Blob([wav], { type: 'audio/wav' }), 'speech.wav');
  form.append('model', config.sttModel);
  form.append('language', config.language);
  form.append('response_format', 'json');
  form.append('temperature', '0');
  // A hint that this name comes up, so Whisper spells it right more often.
  form.append('prompt', `${config.botName}.`);
  const data = await groqFetch('/audio/transcriptions', { method: 'POST', body: form });
  return (data.text ?? '').trim();
}

// Some models "think" before answering. For a quick spoken reply we keep that
// short or off, and leave room in the token budget for it.
function thinkingOptions(model) {
  if (model.startsWith('openai/gpt-oss')) {
    return { reasoning_effort: config.chatReasoning, include_reasoning: false, max_completion_tokens: 2048 };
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
let mainModelRestsUntil = 0;

export async function reply(system, messages, { temperature = config.chatTemperature, search = false } = {}) {
  const backup = config.chatBackupModel;
  const useBackup = backup && backup !== config.chatModel && Date.now() < mainModelRestsUntil;
  try {
    return await replyWith(useBackup ? backup : config.chatModel, system, messages, { temperature, search });
  } catch (err) {
    if (useBackup || !(err instanceof OutOfFreeQuotaError) || !backup || backup === config.chatModel) throw err;
    mainModelRestsUntil = Date.now() + Math.max(60, err.retryAfterSeconds) * 1000;
    console.log(`${err.message}. Thinking with ${backup} until then.`);
    return replyWith(backup, system, messages, { temperature, search });
  }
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
