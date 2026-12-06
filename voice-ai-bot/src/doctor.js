// `npm run doctor` checks that everything the bot needs is in place,
// without joining Discord. Run it first when something doesn't work.
import { execFileSync } from 'node:child_process';
import { generateDependencyReport } from '@discordjs/voice';
import { config, missingSecrets } from './config.js';
import { existsSync } from 'node:fs';
import { speakClone, speakEdge, speakGroq, speakPiper, voiceOrder, voicePath } from './tts.js';
import { kokoroInstalled, speakKokoro, stopKokoro } from './kokoro.js';

let ok = true;
const pass = (msg) => console.log(`  OK    ${msg}`);
const fail = (msg) => {
  ok = false;
  console.log(`  FIX   ${msg}`);
};

console.log('\nChecking the voice bot setup...\n');

const [major] = process.versions.node.split('.').map(Number);
if (major >= 22) pass(`Node.js ${process.versions.node}`);
else fail(`Node.js ${process.versions.node} is too old; use 22.12 or newer`);

try {
  execFileSync('ffmpeg', ['-version'], { stdio: 'ignore' });
  pass('FFmpeg is installed');
} catch {
  fail('FFmpeg is missing (Codespaces installs it automatically; locally, install it)');
}

const missing = missingSecrets();
if (missing.length) fail(`Missing in .env: ${missing.join(', ')}`);
else pass('Discord token and Groq key are set');

if (config.ttsEngine === 'groq') {
  if (!config.replyLanguage.startsWith('en')) {
    fail(`The groq voice only speaks English, but REPLY_LANGUAGE is ${config.replyLanguage}`);
  }
  try {
    const wav = await speakGroq('[sarcastic] Oh great, a voice test. My favorite.');
    pass(`Groq voice speaks: ${config.groqVoice} (made ${Math.round(wav.length / 1024)} KB of audio)`);
  } catch (err) {
    const terms = /terms/i.test(err.message);
    fail(
      `Groq voice failed: ${err.message.slice(0, 200)}` +
        (terms
          ? '\n         Accept the model terms once at https://console.groq.com/playground?model=canopylabs/orpheus-v1-english'
          : ''),
    );
  }
}
if (config.ttsEngine === 'clone') {
  if (!config.cloneUrl || !config.cloneVoice) {
    fail('TTS_ENGINE=clone needs CLONE_URL and CLONE_VOICE in .env (see README: "A cloned voice")');
  } else {
    try {
      const started = Date.now();
      const wav = await speakClone('Oh great, a voice test. My favorite.', { timeoutMs: 120_000 });
      pass(
        `Clone voice speaks: ${config.cloneVoice} (${Math.round(wav.length / 1024)} KB of audio, ` +
          `${((Date.now() - started) / 1000).toFixed(1)} s)`,
      );
    } catch (err) {
      fail(`Clone voice failed: ${err.message.slice(0, 200)} (is the server and the tunnel running on your PC?)`);
    }
  }
}
if (kokoroInstalled()) {
  try {
    const started = Date.now();
    const wav = await speakKokoro('Oh great, a voice test. My favorite.');
    pass(
      `Kokoro speaks: ${config.kokoroVoice} (${Math.round(wav.length / 1024)} KB of audio, ` +
        `${((Date.now() - started) / 1000).toFixed(1)} s including loading)`,
    );
  } catch (err) {
    fail(`Kokoro failed: ${err.message} (run: npm run voices)`);
  } finally {
    stopKokoro();
  }
} else if (config.ttsEngine === 'kokoro') {
  fail('Kokoro voice is not downloaded; run: npm run voices');
}
if (config.ttsEngine !== 'piper') {
  try {
    const mp3 = await speakEdge('Hej, nu testar vi rösten.');
    pass(`Edge voice speaks: ${config.edgeVoice} (made ${Math.round(mp3.length / 1024)} KB of audio)`);
  } catch (err) {
    fail(`Edge voice failed: ${err.message} (install it with: pip install edge-tts)`);
  }
}
if (existsSync(voicePath())) {
  try {
    await speakPiper('Testing, one, two, three.');
    pass(`Piper speaks: ${config.piperVoice} (backup voice)`);
  } catch (err) {
    fail(`Piper could not speak: ${err.message}`);
  }
} else if (config.ttsEngine === 'piper') {
  fail(`Piper voice missing at ${voicePath()}; run: npm run voices`);
}

if (config.groqApiKey) {
  try {
    const res = await fetch('https://api.groq.com/openai/v1/models', {
      headers: { Authorization: `Bearer ${config.groqApiKey}` },
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const { data } = await res.json();
    const ids = new Set(data.map((m) => m.id));
    pass('Groq key works');
    for (const model of [config.sttModel, config.chatModel]) {
      if (ids.has(model)) pass(`Groq model available: ${model}`);
      else fail(`Groq model not found: ${model} (pick another in .env)`);
    }
    if (!ids.has(config.chatModel)) {
      const chat = [...ids].filter((id) => !/whisper|guard|tts|orpheus/i.test(id)).sort();
      console.log(`        Chat models your key can use: ${chat.join(', ')}`);
    }
  } catch (err) {
    fail(`Groq key check failed: ${err.message}`);
  }
}

console.log(
  config.friends
    ? `\nFRIENDS is set: Bosse knows ${config.friends.length} characters of facts about you`
    : '\nFRIENDS is empty (optional): add fun facts about your group to .env',
);
console.log(`\nVoices, in the order Bosse tries them: ${voiceOrder().join(' -> ')}`);
console.log('\nDiscord voice libraries:');
console.log(generateDependencyReport());
console.log(ok ? 'All good! Start the bot with: npm start\n' : 'Fix the items marked FIX, then run this again.\n');
process.exit(ok ? 0 : 1);
