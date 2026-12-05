// One VoiceSession = the bot sitting in one voice channel.
// It runs the loop: hear -> transcribe -> think -> speak.
//
// Privacy: audio is only ever held in memory. Each sentence is sent to Groq to be
// turned into text and then thrown away; nothing is saved to disk. The text is kept
// in memory (the last few lines, for context) and forgotten when the bot leaves.
import { Readable } from 'node:stream';
import {
  joinVoiceChannel,
  entersState,
  createAudioPlayer,
  createAudioResource,
  AudioPlayerStatus,
  EndBehaviorType,
  NoSubscriberBehavior,
  StreamType,
  VoiceConnectionStatus,
} from '@discordjs/voice';
import prism from 'prism-media';
import { config } from './config.js';
import { downmixTo16kMono, pcmDurationMs, pcmToWav, rms } from './audio.js';
import { Conversation, isPhantom, stripOwnName, systemPrompt } from './conversation.js';
import { transcribe, reply, OutOfFreeQuotaError } from './groq.js';
import { speak } from './tts.js';

const log = (...args) => console.log(new Date().toISOString().slice(11, 19), ...args);

export class VoiceSession {
  /**
   * @param {import('discord.js').VoiceBasedChannel} voiceChannel where to listen and talk
   * @param {import('discord.js').TextBasedChannel} textChannel where to post the live transcript
   * @param {() => void} onEnd called when the session is over
   */
  constructor(voiceChannel, textChannel, onEnd) {
    this.voiceChannel = voiceChannel;
    this.textChannel = textChannel;
    this.onEnd = onEnd;
    this.guild = voiceChannel.guild;
    this.listening = new Set(); // user ids whose current sentence we are capturing
    this.ignored = new Set(); // user ids who asked not to be listened to (/ignore-me)
    this.queue = Promise.resolve(); // replies happen one at a time, in order
    this.queued = 0;
    this.hushCount = 0; // goes up on /tyst; replies started before that are dropped
    this.quotaWarned = false;
    this.conversation = new Conversation(config);
    this.system = systemPrompt(config);
    this.player = createAudioPlayer({
      behaviors: { noSubscriber: NoSubscriberBehavior.Pause },
    });
    this.player.on('error', (err) => log('Player error:', err.message));
  }

  async start() {
    // Step 1: join the channel. selfDeaf must be false, or Discord sends us no audio.
    this.connection = joinVoiceChannel({
      channelId: this.voiceChannel.id,
      guildId: this.guild.id,
      adapterCreator: this.guild.voiceAdapterCreator,
      selfDeaf: false,
      selfMute: false,
    });
    this.connection.subscribe(this.player);

    this.connection.on(VoiceConnectionStatus.Disconnected, async () => {
      // A short disconnect can be a channel move; give it 5 seconds to recover.
      try {
        await Promise.race([
          entersState(this.connection, VoiceConnectionStatus.Signalling, 5_000),
          entersState(this.connection, VoiceConnectionStatus.Connecting, 5_000),
        ]);
      } catch {
        this.stop();
      }
    });

    await entersState(this.connection, VoiceConnectionStatus.Ready, 20_000);
    log(`Joined voice channel "${this.voiceChannel.name}" in "${this.guild.name}"`);

    // Step 2: every time someone starts talking, start recording them.
    this.connection.receiver.speaking.on('start', (userId) => this.#record(userId));
  }

  stop() {
    if (this.stopped) return;
    this.stopped = true;
    this.player.stop(true);
    this.conversation.clear(); // forget everything that was said
    try {
      this.connection?.destroy();
    } catch {
      // already destroyed
    }
    log(`Left voice channel "${this.voiceChannel.name}"`);
    this.onEnd();
  }

  #record(userId) {
    // Never capture people who opted out with /ignore-me.
    if (this.stopped || this.ignored.has(userId) || this.listening.has(userId)) return;
    const member = this.guild.members.cache.get(userId);
    if (member?.user.bot) return; // don't listen to other bots
    this.listening.add(userId);

    // Discord gives us this person's voice as a stream of Opus packets.
    // It ends by itself after `silenceMs` of quiet: that is the end of their sentence.
    const opus = this.connection.receiver.subscribe(userId, {
      end: { behavior: EndBehaviorType.AfterSilence, duration: config.silenceMs },
    });
    // The decoder turns Opus into raw PCM sound samples.
    const decoder = new prism.opus.Decoder({ rate: 48_000, channels: 2, frameSize: 960 });
    const chunks = [];
    let bytes = 0;
    const maxBytes = (config.maxSpeechMs / 1000) * 48_000 * 2 * 2;

    const finish = () => {
      if (!this.listening.delete(userId)) return;
      const pcm = Buffer.concat(chunks);
      this.#enqueue(userId, pcm);
    };

    decoder.on('data', (chunk) => {
      chunks.push(chunk);
      bytes += chunk.length;
      if (bytes >= maxBytes) opus.destroy(); // talked for too long; cut it here
    });
    decoder.on('error', (err) => log('Decode error:', err.message));
    // When the Opus stream stops (silence, or cut off), let the decoder finish
    // its last packets, then hand the whole sentence on.
    opus.on('close', () => decoder.end());
    decoder.on('end', finish);
    opus.pipe(decoder);
  }

  #enqueue(userId, pcm) {
    const ms = pcmDurationMs(pcm.length);
    if (ms < config.minSpeechMs) return; // a cough or click, not words
    if (this.queued >= 3) {
      log('Too much at once; dropping a sentence');
      return;
    }
    this.queued++;
    this.queue = this.queue
      .then(() => this.#handle(userId, pcm))
      .catch((err) => log('Error:', err.message))
      .finally(() => this.queued--);
  }

  async #handle(userId, pcm) {
    if (this.stopped) return;
    const started = Date.now();
    const hushAtStart = this.hushCount;

    // Step 3: shrink the audio and send it to Whisper (Groq) to get text back.
    const mono = downmixTo16kMono(pcm);
    if (rms(mono) < 0.005) return; // basically silence
    let text;
    try {
      text = await transcribe(pcmToWav(mono));
    } catch (err) {
      return this.#handleError(err);
    }
    if (isPhantom(text)) return;

    const speaker = await this.#nameOf(userId);
    this.conversation.addUser(speaker, text);
    if (config.transcript) {
      log(`${speaker}: ${text}`);
      await this.#post(`**${speaker}:** ${text}`);
    }

    // Wake word: only answer when called by name (or in a follow-up right after).
    if (!this.conversation.shouldRespond(userId, text)) return;

    // Step 4: ask the AI model (Groq) for a short reply.
    let answer;
    try {
      answer = stripOwnName(
        await reply(this.system, this.conversation.toMessages()),
        config.botName,
      );
    } catch (err) {
      return this.#handleError(err);
    }
    if (!answer) return;
    this.conversation.addBot(answer, userId);
    if (config.transcript) {
      log(`${config.botName}: ${answer}`);
      await this.#post(`**${config.botName}:** ${answer}`);
    }

    // Step 5: turn the reply into speech and play it in the channel.
    const audio = await speak(answer);
    if (this.hushCount !== hushAtStart) return; // someone used /tyst meanwhile
    log(`Reply ready in ${((Date.now() - started) / 1000).toFixed(1)} s`);
    await this.#play(audio);
  }

  /** /tyst: stop talking now and drop replies that are on their way. */
  hush() {
    this.hushCount++;
    this.player.stop(true);
  }

  /** Toggle /ignore-me for a user. Returns true if they are now ignored. */
  toggleIgnore(userId) {
    if (this.ignored.delete(userId)) return false;
    this.ignored.add(userId);
    return true;
  }

  async #play(audio) {
    if (this.stopped) return;
    // FFmpeg (inside @discordjs/voice) converts the MP3 or WAV into Opus for Discord.
    const resource = createAudioResource(Readable.from(audio), {
      inputType: StreamType.Arbitrary,
    });
    this.player.play(resource);
    try {
      await entersState(this.player, AudioPlayerStatus.Playing, 5_000);
      await entersState(this.player, AudioPlayerStatus.Idle, 60_000);
    } catch {
      this.player.stop(true);
    }
  }

  async #handleError(err) {
    if (err instanceof OutOfFreeQuotaError) {
      log(err.message);
      if (!this.quotaWarned) {
        this.quotaWarned = true;
        setTimeout(() => (this.quotaWarned = false), 60_000);
        await this.#post(`*${err.message}. I'll keep listening and try again shortly.*`);
      }
      return;
    }
    log('Error:', err.message);
  }

  async #nameOf(userId) {
    try {
      const member = await this.guild.members.fetch(userId);
      return member.displayName;
    } catch {
      return 'Someone';
    }
  }

  async #post(content) {
    try {
      await this.textChannel?.send({ content, allowedMentions: { parse: [] } });
    } catch (err) {
      log('Could not post transcript:', err.message);
    }
  }
}
