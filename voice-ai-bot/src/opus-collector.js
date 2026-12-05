// Collects one person's sentence: Opus packets in, one buffer of raw PCM out.
//
// Each packet is decoded on its own. A packet that can't be decoded (this happens
// now and then, for example right after the bot joins while encryption is still
// being set up) is skipped. Before, one bad packet stopped the decoder, so that
// person's sentence never finished and the bot stopped hearing them.
import OpusScript from 'opusscript';

const RATE = 48_000;
const CHANNELS = 2;
const FRAME_SIZE = 960; // 20 ms per packet

/**
 * @param {import('node:stream').Readable} opus stream of Opus packets
 * @param {{ maxBytes: number, onBadPacket?: (err: Error) => void }} options
 * @returns {Promise<Buffer>} the decoded PCM, once the stream has ended
 */
export function collectSpeech(opus, { maxBytes, onBadPacket = () => {} }) {
  return new Promise((resolve) => {
    const decoder = new OpusScript(RATE, CHANNELS, OpusScript.Application.VOIP);
    const chunks = [];
    let bytes = 0;
    let badPackets = 0;
    let done = false;

    const finish = () => {
      if (done) return;
      done = true;
      try {
        decoder.delete(); // frees the decoder's memory
      } catch {
        // already freed
      }
      if (badPackets) onBadPacket(new Error(`skipped ${badPackets} unreadable audio packet(s)`));
      resolve(Buffer.concat(chunks));
    };

    opus.on('data', (packet) => {
      if (done || bytes >= maxBytes) return;
      try {
        const pcm = Buffer.from(decoder.decode(packet, FRAME_SIZE));
        chunks.push(pcm);
        bytes += pcm.length;
        if (bytes >= maxBytes) opus.destroy(); // talked for too long; cut it here
      } catch {
        badPackets++;
      }
    });
    opus.on('end', finish);
    opus.on('close', finish);
    opus.on('error', finish);
  });
}
