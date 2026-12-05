// Turns the bot's reply into speech with Piper, a free voice that runs on the CPU.
// Piper is a Python program; we start it, hand it the text, and get WAV audio back.
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { config } from './config.js';

const here = path.dirname(fileURLToPath(import.meta.url));
export const VOICES_DIR = path.join(here, '..', 'voices');

export function voicePath() {
  return path.join(VOICES_DIR, `${config.piperVoice}.onnx`);
}

export function voiceInstalled() {
  return existsSync(voicePath());
}

/** Text in, WAV bytes out. */
export function speak(text) {
  return new Promise((resolve, reject) => {
    const piper = spawn('python3', ['-m', 'piper', '-m', voicePath(), '-f', '-'], {
      stdio: ['pipe', 'pipe', 'pipe'],
    });
    const chunks = [];
    let errors = '';
    piper.stdout.on('data', (c) => chunks.push(c));
    piper.stderr.on('data', (c) => (errors += c));
    piper.on('error', reject);
    piper.on('close', (code) => {
      if (code === 0 && chunks.length) resolve(Buffer.concat(chunks));
      else reject(new Error(`Piper failed (exit ${code}): ${errors.slice(-300)}`));
    });
    // Piper reads one line per sentence, so keep it on a single line.
    piper.stdin.end(text.replace(/\s*\n+\s*/g, ' ') + '\n');
  });
}
