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
import { synthesize } from './groq.js';

const here = path.dirname(fileURLToPath(import.meta.url));
export const VOICES_DIR = path.join(here, '..', 'voices');

export function voicePath() {
  return path.join(VOICES_DIR, `${config.piperVoice}.onnx`);
}

/** True when the configured engine can be used (Piper needs its voice file). */
export function voiceInstalled() {
  return config.ttsEngine === 'edge' || existsSync(voicePath());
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
export function streamEdge(text) {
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
    child.stderr.on('data', (c) => (errors += c));
    child.on('error', (err) => {
      clearTimeout(timer);
      if (!started) reject(err);
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      if (!started) reject(new Error(`edge-tts failed (exit ${code}): ${errors.trim().slice(-300)}`));
    });
    child.stdout.once('data', (first) => {
      started = true;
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

let lastFallbackNote = 0;

/** Text in, audio out (MP3/WAV bytes or a stream of them; FFmpeg plays either). */
export async function speak(text) {
  if (config.ttsEngine === 'groq') {
    try {
      return await speakGroq(text);
    } catch (err) {
      // Usually the small daily free limit for this voice. Edge takes over.
      if (Date.now() - lastFallbackNote > 10 * 60_000) {
        lastFallbackNote = Date.now();
        console.log(`Groq voice failed (${err.message.slice(0, 160)}); using the Edge voice for now`);
      }
    }
  }
  const plain = stripVocalTags(text);
  if (config.ttsEngine === 'piper') return speakPiper(plain);
  try {
    return await streamEdge(plain);
  } catch (err) {
    if (!existsSync(voicePath())) throw err;
    console.log(`Edge voice failed (${err.message.slice(0, 120)}); using Piper instead`);
    return speakPiper(plain);
  }
}
