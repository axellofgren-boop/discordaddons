// Is someone singing or just talking? A simple listener for "held notes".
//
// When people talk, their pitch slides around all the time and vowels are short.
// When they sing, they hold notes: the pitch stays almost still for a while.
// We measure the pitch every 30 ms and look for stretches where it stays within
// about half a semitone for at least 0.24 s. Lots of those = singing.
// It's a rule of thumb, not magic: very monotone talking or quick rap can fool it.

const RATE = 16_000;
const FRAME = 480; // 30 ms
const MIN_HZ = 80;
const MAX_HZ = 900;

/** The pitch of one 30 ms frame in Hz, or 0 if it isn't a clear voiced sound. */
export function framePitch(samples, start) {
  let energy = 0;
  for (let i = 0; i < FRAME; i++) energy += samples[start + i] ** 2;
  if (energy / FRAME < 1e-4) return 0; // too quiet

  const minLag = Math.floor(RATE / MAX_HZ);
  const maxLag = Math.floor(RATE / MIN_HZ);
  let bestLag = 0;
  let best = 0;
  for (let lag = minLag; lag <= maxLag; lag++) {
    let sum = 0;
    let normA = 0;
    let normB = 0;
    for (let i = 0; i + lag < FRAME; i++) {
      const a = samples[start + i];
      const b = samples[start + i + lag];
      sum += a * b;
      normA += a * a;
      normB += b * b;
    }
    const corr = sum / Math.sqrt(normA * normB || 1);
    if (corr > best) {
      best = corr;
      bestLag = lag;
    }
  }
  return best > 0.75 ? RATE / bestLag : 0;
}

const semitones = (hz, ref) => 12 * Math.log2(hz / ref);

/**
 * Looks at 16 kHz mono 16-bit audio.
 * Returns { singing, heldSeconds, heldShare } where heldShare is the part of the
 * voiced sound that was held notes.
 */
export function detectSinging(pcm) {
  const count = Math.floor(pcm.length / 2);
  const samples = new Float32Array(count);
  for (let i = 0; i < count; i++) samples[i] = pcm.readInt16LE(i * 2) / 32768;

  const pitches = [];
  for (let start = 0; start + FRAME <= count; start += FRAME) {
    pitches.push(framePitch(samples, start));
  }

  let voiced = 0;
  let held = 0;
  let run = []; // pitches of the current steady stretch
  const endRun = () => {
    if (run.length >= 8) held += run.length; // 8 frames = 0.24 s
    run = [];
  };
  for (const hz of pitches) {
    if (!hz) {
      endRun();
      continue;
    }
    voiced++;
    if (run.length && Math.abs(semitones(hz, run[0])) > 0.6) endRun();
    run.push(hz);
  }
  endRun();

  const heldSeconds = (held * FRAME) / RATE;
  const heldShare = voiced ? held / voiced : 0;
  return { singing: heldSeconds >= 0.7 && heldShare >= 0.35, heldSeconds, heldShare };
}

/** Whisper writes ♪ when it hears music or singing. */
export function hasMusicNotes(text) {
  return /[♪♫🎵🎶]/u.test(text);
}

/** Removes Whisper's music notes, leaving just the words. */
export function stripMusicNotes(text) {
  return text.replace(/[♪♫🎵🎶]/gu, '').replace(/\s{2,}/g, ' ').trim();
}
