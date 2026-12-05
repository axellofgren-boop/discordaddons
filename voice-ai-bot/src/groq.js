// Talks to Groq's free API: Whisper for speech-to-text, a chat model for replies.
// Docs: https://console.groq.com/docs/speech-to-text and /docs/text-chat
import { config } from './config.js';

const BASE = 'https://api.groq.com/openai/v1';

export class OutOfFreeQuotaError extends Error {}

async function groqFetch(path, init) {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${config.groqApiKey}`, ...init.headers },
  });
  if (res.status === 429) {
    const wait = res.headers.get('retry-after');
    throw new OutOfFreeQuotaError(
      `Groq free limit reached${wait ? ` (try again in ${wait} s)` : ''}`,
    );
  }
  if (!res.ok) {
    const body = await res.text().catch(() => '');
    throw new Error(`Groq ${path} failed: ${res.status} ${body.slice(0, 300)}`);
  }
  return res.json();
}

/** WAV bytes in, text out. */
export async function transcribe(wav) {
  const form = new FormData();
  form.append('file', new Blob([wav], { type: 'audio/wav' }), 'speech.wav');
  form.append('model', config.sttModel);
  form.append('language', config.language);
  form.append('response_format', 'json');
  form.append('temperature', '0');
  const data = await groqFetch('/audio/transcriptions', { method: 'POST', body: form });
  return (data.text ?? '').trim();
}

/** Chat history in, the bot's reply out. */
export async function reply(system, messages) {
  const data = await groqFetch('/chat/completions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      model: config.chatModel,
      messages: [{ role: 'system', content: system }, ...messages],
      max_tokens: 200,
      temperature: 0.8,
    }),
  });
  const text = data.choices?.[0]?.message?.content ?? '';
  // Some models think out loud inside <think> tags; never read that aloud.
  return text.replace(/<think>[\s\S]*?<\/think>/g, '').trim();
}
