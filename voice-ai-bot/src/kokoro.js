// Kokoro: a small, free voice model that runs inside the Codespace itself.
// No internet and no daily limit. A Python helper (scripts/kokoro_server.py)
// keeps the model loaded, so each reply only has to be spoken, not loaded first.
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { config } from './config.js';

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
export const KOKORO_MODEL = path.join(root, 'voices', 'kokoro-v1.0.int8.onnx');
export const KOKORO_VOICES = path.join(root, 'voices', 'voices-v1.0.bin');
const SERVER = path.join(root, 'scripts', 'kokoro_server.py');

export function kokoroInstalled() {
  return existsSync(KOKORO_MODEL) && existsSync(KOKORO_VOICES);
}

let helper = null; // { child, buffer, waiting: [{ resolve, reject, timer }] }

function start() {
  const child = spawn('python3', [SERVER, KOKORO_MODEL, KOKORO_VOICES], {
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  const h = { child, buffer: Buffer.alloc(0), waiting: [], errors: '' };
  child.stdout.on('data', (chunk) => {
    h.buffer = Buffer.concat([h.buffer, chunk]);
    // Each answer: 4 bytes saying how long the WAV is, then the WAV itself.
    while (h.buffer.length >= 4) {
      const size = h.buffer.readUInt32LE(0);
      if (h.buffer.length < 4 + size) break;
      const wav = h.buffer.subarray(4, 4 + size);
      h.buffer = h.buffer.subarray(4 + size);
      const job = h.waiting.shift();
      if (!job) continue;
      clearTimeout(job.timer);
      if (size) job.resolve(Buffer.from(wav));
      else job.reject(new Error(`Kokoro could not speak: ${h.errors.trim().slice(-200)}`));
    }
  });
  child.stderr.on('data', (c) => (h.errors = (h.errors + c).slice(-2000)));
  child.stdin.on('error', () => {});
  const fail = (why) => {
    if (helper === h) helper = null;
    for (const job of h.waiting.splice(0)) {
      clearTimeout(job.timer);
      job.reject(new Error(`Kokoro stopped (${why}): ${h.errors.trim().slice(-200)}`));
    }
  };
  child.on('error', (err) => fail(err.message));
  child.on('exit', (code) => fail(`exit ${code}`));
  return h;
}

/** Starts the helper ahead of time, so the first reply isn't slowed by loading. */
export function warmUpKokoro() {
  if (kokoroInstalled() && !helper) helper = start();
}

/** Text in, WAV bytes out. */
export function speakKokoro(text) {
  if (!kokoroInstalled()) return Promise.reject(new Error('Kokoro voice not downloaded (npm run voices)'));
  if (!helper) helper = start();
  const h = helper;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      // Something is stuck: restart the helper next time.
      h.child.kill('SIGKILL');
      reject(new Error('Kokoro took too long'));
    }, 30_000);
    h.waiting.push({ resolve, reject, timer });
    h.child.stdin.write(
      JSON.stringify({ text, voice: config.kokoroVoice, speed: config.kokoroSpeed }) + '\n',
    );
  });
}

export function stopKokoro() {
  helper?.child.kill();
  helper = null;
}
