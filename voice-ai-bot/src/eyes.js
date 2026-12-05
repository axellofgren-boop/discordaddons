// "Eyes": lets the bot see a live stream. Discord doesn't let bots watch Go Live
// streams, so the person streaming opens a small web page (served from here),
// picks the same window, and the page sends a snapshot every few seconds.
// Only the latest snapshot is kept, in memory, and it is thrown away when it gets old.
import { createServer } from 'node:http';
import { randomBytes } from 'node:crypto';
import { config } from './config.js';

const MAX_BYTES = 3 * 1024 * 1024;
// A secret in the link, so only people who got the link from /eyes can send pictures.
const key = randomBytes(12).toString('hex');
let latest = null; // { jpeg: Buffer, at: ms, from: string }
let server = null;

export function eyesLink() {
  const path = `/eyes?key=${key}`;
  const name = process.env.CODESPACE_NAME;
  const domain = process.env.GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN;
  if (name && domain) return `https://${name}-${config.eyesPort}.${domain}${path}`;
  return `http://localhost:${config.eyesPort}${path}`;
}

/** The last snapshot, if it is recent enough to describe what is on screen now. */
export function latestFrame() {
  if (!latest || Date.now() - latest.at > config.eyesFreshSeconds * 1000) return null;
  return latest;
}

export function forgetFrames() {
  latest = null;
}

export function startEyes() {
  if (!config.eyes || server) return;
  server = createServer((req, res) => {
    const url = new URL(req.url, 'http://x');
    if (url.searchParams.get('key') !== key) {
      res.writeHead(404).end();
      return;
    }
    if (req.method === 'GET' && url.pathname === '/eyes') {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' });
      res.end(page());
      return;
    }
    if (req.method === 'POST' && url.pathname === '/eyes/frame') {
      const chunks = [];
      let size = 0;
      req.on('data', (c) => {
        size += c.length;
        if (size > MAX_BYTES) req.destroy();
        else chunks.push(c);
      });
      req.on('end', () => {
        const from = (url.searchParams.get('name') || 'someone').slice(0, 32);
        latest = { jpeg: Buffer.concat(chunks), at: Date.now(), from };
        res.writeHead(204).end();
      });
      return;
    }
    if (req.method === 'POST' && url.pathname === '/eyes/stop') {
      latest = null;
      res.writeHead(204).end();
      return;
    }
    res.writeHead(404).end();
  });
  server.on('error', (err) => {
    console.log(`Eyes could not start on port ${config.eyesPort}: ${err.message}`);
    server = null;
  });
  server.listen(config.eyesPort, () => {
    console.log(`Eyes ready on port ${config.eyesPort}. Use /eyes in Discord to get the link.`);
  });
}

function page() {
  const bot = config.botName.replace(/[<>&"]/g, '');
  const every = config.eyesEverySeconds * 1000;
  return `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${bot}'s eyes</title>
<style>
 body{font:16px system-ui,sans-serif;background:#1e1f22;color:#dbdee1;max-width:640px;margin:40px auto;padding:0 16px}
 h1{font-size:22px} button{font:inherit;padding:10px 18px;border:0;border-radius:6px;background:#5865f2;color:#fff;cursor:pointer}
 button.stop{background:#da373c} input{font:inherit;padding:8px;border-radius:6px;border:1px solid #444;background:#2b2d31;color:#fff}
 video{width:100%;border-radius:8px;margin-top:16px;background:#000} .muted{color:#949ba4;font-size:14px}
</style></head><body>
<h1>Let ${bot} watch along</h1>
<p>Pick the window ${bot} should watch: your Discord window while you watch a friend's stream, or the game you're streaming yourself. ${bot} gets a snapshot every ${config.eyesEverySeconds} seconds and comments on it when someone says his name. Nothing is recorded; only the latest snapshot is kept, in memory.</p>
<p><label>Your name: <input id="name" placeholder="e.g. Julia"></label></p>
<p><button id="go">Start sharing</button></p>
<p id="status" class="muted">Not sharing.</p>
<video id="v" autoplay muted playsinline hidden></video>
<script>
const $ = (id) => document.getElementById(id);
$('name').value = localStorage.getItem('eyesName') || '';
let stream = null, timer = null;
const base = location.pathname.replace(/\\/eyes$/, '') + '/eyes';
const q = () => location.search + '&name=' + encodeURIComponent($('name').value || 'someone');
async function snap() {
  const v = $('v');
  if (!v.videoWidth) return;
  const scale = Math.min(1, 1280 / v.videoWidth);
  const c = document.createElement('canvas');
  c.width = Math.round(v.videoWidth * scale); c.height = Math.round(v.videoHeight * scale);
  c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
  const blob = await new Promise((r) => c.toBlob(r, 'image/jpeg', 0.7));
  try {
    const res = await fetch(base + '/frame' + q(), { method: 'POST', body: blob, headers: { 'Content-Type': 'image/jpeg' } });
    $('status').textContent = res.ok ? '${bot} last saw your screen at ' + new Date().toLocaleTimeString() : 'Could not send (' + res.status + '). Is the bot running?';
  } catch { $('status').textContent = 'Could not reach ${bot}. Is the bot running?'; }
}
function stop() {
  stream?.getTracks().forEach((t) => t.stop()); stream = null;
  clearInterval(timer); $('v').hidden = true;
  $('go').textContent = 'Start sharing'; $('go').className = '';
  $('status').textContent = 'Not sharing.';
  fetch(base + '/stop' + location.search, { method: 'POST' }).catch(() => {});
}
$('go').onclick = async () => {
  if (stream) return stop();
  localStorage.setItem('eyesName', $('name').value);
  try { stream = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 2 }, audio: false }); }
  catch { $('status').textContent = 'Sharing was cancelled.'; return; }
  stream.getVideoTracks()[0].onended = stop;
  $('v').srcObject = stream; $('v').hidden = false;
  $('go').textContent = 'Stop sharing'; $('go').className = 'stop';
  setTimeout(snap, 1500); timer = setInterval(snap, ${every});
};
</script></body></html>`;
}
