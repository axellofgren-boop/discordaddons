// `npm run doctor` checks that everything the bot needs is in place,
// without joining Discord. Run it first when something doesn't work.
import { execFileSync } from 'node:child_process';
import { generateDependencyReport } from '@discordjs/voice';
import { config, missingSecrets } from './config.js';
import { speak, voiceInstalled, voicePath } from './tts.js';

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

if (voiceInstalled()) {
  pass(`Piper voice found: ${config.piperVoice}`);
  try {
    const wav = await speak('Testing, one, two, three.');
    pass(`Piper speaks (made ${Math.round(wav.length / 1024)} KB of audio)`);
  } catch (err) {
    fail(`Piper could not speak: ${err.message}`);
  }
} else {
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

console.log('\nDiscord voice libraries:');
console.log(generateDependencyReport());
console.log(ok ? 'All good! Start the bot with: npm start\n' : 'Fix the items marked FIX, then run this again.\n');
process.exit(ok ? 0 : 1);
