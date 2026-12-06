// Turns the bot's reply into speech. Two free engines:
//
// - "edge" (default): Microsoft's neural voices, the same ones the Edge browser's
//   read-aloud uses, through the edge-tts program. Natural-sounding and good at
//   Swedish. Needs internet, and only the bot's reply text is sent (never your voices).
//   It is an unofficial use of Edge's service, so it could stop working one day.
// - "piper": runs fully inside the Codespace. More robotic, but always works.
//
// If edge fails, the bot falls back to Piper automatically (when a Piper voice is installed).
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { config } from './config.js';
import { joinWavs } from './audio.js';
import { splitForSpeech, stripVocalTags } from './conversation.js';
import { OutOfFreeQuotaError, synthesize } from './groq.js';
import { kokoroInstalled, streamKokoro } from './kokoro.js';

const here = path.dirname(fileURLToPath(import.meta.url));
export const VOICES_DIR = path.join(here, '..', 'voices');

export function voicePath() {
  return path.join(VOICES_DIR, `${config.piperVoice}.onnx`);
}

/** True when the configured engine can be used (Piper needs its voice file). */
export function voiceInstalled() {
  return voiceOrder().length > 0;
}

/** Runs a program, optionally writes text to its input, and returns its output bytes. */
function run(command, args, input) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, {
      stdio: [input === undefined ? 'ignore' : 'pipe', 'pipe', 'pipe'],
    });
    const chunks = [];
    let errors = '';
    const timer = setTimeout(() => child.kill('SIGKILL'), 30_000);
    child.stdout.on('data', (c) => chunks.push(c));
    child.stderr.on('data', (c) => (errors += c));
    child.on('error', (err) => {
      clearTimeout(timer);
      reject(err);
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      if (code === 0 && chunks.length) resolve(Buffer.concat(chunks));
      else reject(new Error(`${command} failed (exit ${code}): ${errors.trim().slice(-300)}`));
    });
    if (input !== undefined) {
      child.stdin.on('error', () => {}); // the program may exit before reading it all
      child.stdin.end(input);
    }
  });
}

function oneLine(text) {
  return text.replace(/\s*\n+\s*/g, ' ').trim();
}

/** Microsoft Edge neural voice. Returns MP3 bytes. */
export function speakEdge(text) {
  return run('edge-tts', [
    '--voice',
    config.edgeVoice,
    `--rate=${config.edgeRate}`,
    '--text',
    oneLine(text),
  ]);
}

/** Piper, running locally. Returns WAV bytes. */
export function speakPiper(text) {
  return run('python3', ['-m', 'piper', '-m', voicePath(), '-f', '-'], oneLine(text) + '\n');
}

/**
 * Starts Edge talking and hands back the audio as a stream as soon as the first
 * bytes arrive, so Discord can start playing while the rest is still being made.
 * Rejects if Edge fails before any audio comes out.
 */
export function streamEdge(text, { firstAudioWithinMs = 30_000 } = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(
      'edge-tts',
      ['--voice', config.edgeVoice, `--rate=${config.edgeRate}`, '--text', oneLine(text)],
      // PYTHONUNBUFFERED: pass each piece of audio on at once instead of collecting 8 KB first.
      { stdio: ['ignore', 'pipe', 'pipe'], env: { ...process.env, PYTHONUNBUFFERED: '1' } },
    );
    const timer = setTimeout(() => child.kill('SIGKILL'), 30_000);
    let errors = '';
    let started = false;
    // If Microsoft hasn't sent any audio in time, the connection is stuck: give up.
    const firstAudioTimer = setTimeout(() => {
      if (started) return;
      child.kill('SIGKILL');
      child.stdout.destroy();
      reject(new Error(`no audio within ${firstAudioWithinMs / 1000} s`));
    }, firstAudioWithinMs);
    child.stderr.on('data', (c) => (errors += c));
    child.on('error', (err) => {
      clearTimeout(timer);
      clearTimeout(firstAudioTimer);
      if (!started) reject(err);
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      if (!started) reject(new Error(`edge-tts failed (exit ${code}): ${errors.trim().slice(-300)}`));
    });
    child.stdout.once('data', (first) => {
      started = true;
      clearTimeout(firstAudioTimer);
      child.stdout.pause();
      child.stdout.unshift(first); // put it back so the player gets every byte
      resolve(child.stdout);
    });
  });
}

/**
 * Groq's Orpheus voice: the most human-sounding, and it acts out [tone] directions.
 * Takes 200 characters per request, so longer replies are made in pieces at once
 * and glued together. Returns WAV bytes.
 */
export async function speakGroq(text) {
  const pieces = splitForSpeech(oneLine(text), 200);
  return joinWavs(await Promise.all(pieces.map((piece) => synthesize(piece))));
}

const lastNote = new Map(); // engine -> when we last said it failed

function noteFailure(engine, err, next) {
  if (Date.now() - (lastNote.get(engine) ?? 0) < 10 * 60_000) {
    if (engine !== 'groq') console.log(`${engine} voice failed again; trying ${next}`);
    return;
  }
  lastNote.set(engine, Date.now());
  console.log(`${engine} voice failed (${err.message.slice(0, 160)}); trying ${next}`);
}

/** Which voice spoke the last reply (for the log). */
export let lastVoice = '';

/**
 * The voices to try, best first: the one in TTS_ENGINE, then the backups
 * Edge (fast), Kokoro and Piper (each only if it is set up).
 */
export function voiceOrder() {
  const backups = ['edge', 'kokoro', 'piper'].filter((e) => e !== config.ttsEngine);
  return [config.ttsEngine, ...backups].filter(
    (e) =>
      (e !== 'kokoro' || (kokoroInstalled() && config.replyLanguage.startsWith('en'))) &&
      (e !== 'piper' || existsSync(voicePath())) &&
      (e !== 'clone' || (config.cloneUrl && config.cloneVoice)),
  );
}

/**
 * Edge normally starts within about a second, but its connection sometimes gets
 * stuck. Give it 2.5 s, then start over once (a fresh try is usually quick)
 * before falling back to the slower voices.
 */
async function speakEdgeWithRetry(text) {
  const started = Date.now();
  try {
    return await streamEdge(text, { firstAudioWithinMs: 2500 });
  } catch (err) {
    const waited = ((Date.now() - started) / 1000).toFixed(1);
    console.log(`Edge voice stuck or failed after ${waited} s (${err.message.slice(-80)}); trying again`);
    return streamEdge(text, { firstAudioWithinMs: 6000 });
  }
}

/**
 * A cloned voice from Chatterbox TTS Server on your own PC (its GPU does the work).
 * Only the reply text is sent; the reference recording stays on the PC.
 */
export async function speakClone(text, { timeoutMs = 20_000 } = {}) {
  const res = await fetch(`${config.cloneUrl}/tts`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      text: oneLine(text),
      voice_mode: 'clone',
      reference_audio_filename: config.cloneVoice,
      output_format: 'wav',
      split_text: true,
      chunk_size: 200,
    }),
    signal: AbortSignal.timeout(timeoutMs),
  });
  if (!res.ok) {
    const body = await res.text().catch(() => '');
    throw new Error(`clone voice server said ${res.status}: ${body.slice(0, 200)}`);
  }
  return Buffer.from(await res.arrayBuffer());
}

let groqVoiceRestsUntil = 0; // after "free limit reached", don't ask again until then

const engines = {
  groq: (text) => {
    if (Date.now() < groqVoiceRestsUntil) throw new Error('Groq voice limit reached');
    return speakGroq(text).catch((err) => {
      if (err instanceof OutOfFreeQuotaError) {
        groqVoiceRestsUntil = Date.now() + Math.max(60, err.retryAfterSeconds) * 1000;
      }
      throw err;
    });
  }, // acts out [tone] directions
  kokoro: (text) => streamKokoro(stripVocalTags(text)),
  edge: (text) => speakEdgeWithRetry(stripVocalTags(text)),
  piper: (text) => speakPiper(stripVocalTags(text)),
  clone: (text) => speakClone(stripVocalTags(text)),
};

/** Text in, audio out (MP3/WAV bytes or a stream of them; FFmpeg plays either). */
export async function speak(text) {
  const order = voiceOrder();
  let lastError = new Error('No voice is set up');
  for (const [i, engine] of order.entries()) {
    try {
      const audio = await engines[engine](text);
      lastVoice = engine;
      return audio;
    } catch (err) {
      lastError = err;
      noteFailure(engine, err, order[i + 1] ?? 'nothing else');
    }
  }
  throw lastError;
}
