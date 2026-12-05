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
import { collectSpeech } from './opus-collector.js';
import { config } from './config.js';
import { downmixTo16kMono, pcmDurationMs, pcmToWav, rms } from './audio.js';
import {
  Conversation,
  focusOnCall,
  formatLines,
  isPhantom,
  notesPrompt,
  stripOwnName,
  stripVocalTags,
  systemPrompt,
} from './conversation.js';
import { detectSinging, hasMusicNotes, stripMusicNotes } from './singing.js';
import { transcribe, reply, describeScreen, OutOfFreeQuotaError, webSearchActive } from './groq.js';
import { latestFrame, forgetFrames } from './eyes.js';
import { lastVoice, speak } from './tts.js';

const secs = (since) => `${((Date.now() - since) / 1000).toFixed(1)} s`;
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
    this.transcribing = 0; // sentences being turned into text right now
    this.replying = false; // true while Bosse is thinking or talking
    this.pendingReplyTo = null; // who called him while he was busy
    this.linesAnswered = 0; // how many lines of conversation his last answer had seen
    this.hushCount = 0; // goes up on /tyst; replies started before that are dropped
    this.quotaWarned = false;
    this.conversation = new Conversation(config);
    this.system = systemPrompt({
      ...config,
      vocalTags: config.vocalTags,
      friends: config.friends,
      webSearch: webSearchActive(),
    });
    this.player = createAudioPlayer({
      behaviors: {
        noSubscriber: NoSubscriberBehavior.Pause,
        // Voices that stream (Edge, Kokoro) can pause briefly between pieces. By
        // default the player gives up after 0.1 s without audio and cuts the
        // sentence off; wait up to 15 s instead.
        maxMissedFrames: 750,
      },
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
    forgetFrames(); // and anything seen on screen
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
    // Decode the Opus packets into raw PCM sound samples until the sentence ends.
    const maxBytes = (config.maxSpeechMs / 1000) * 48_000 * 2 * 2;
    collectSpeech(opus, {
      maxBytes,
      onBadPacket: (err) => log(`Note: ${err.message} (harmless)`),
    }).then((pcm) => {
      if (!this.listening.delete(userId)) return;
      this.#enqueue(userId, pcm);
    });
  }

  #enqueue(userId, pcm) {
    const ms = pcmDurationMs(pcm.length);
    if (ms < config.minSpeechMs) return; // a cough or click, not words
    // Everyone's sentences are transcribed side by side, so nothing waits
    // behind a reply that is being thought up or spoken.
    if (this.transcribing >= 6) {
      log('Too many people talking at once; skipping a sentence');
      return;
    }
    this.transcribing++;
    this.#hear(userId, pcm)
      .catch((err) => log('Error:', err.message))
      .finally(() => this.transcribing--);
  }

  /** Step 3: turn one sentence into text, remember it, and decide whether to answer. */
  async #hear(userId, pcm) {
    if (this.stopped) return;
    const mono = downmixTo16kMono(pcm);
    if (rms(mono) < 0.005) return; // basically silence
    const t0 = Date.now();
    let text;
    try {
      text = await transcribe(pcmToWav(mono));
    } catch (err) {
      return this.#handleError(err);
    }

    // Singing or talking? Whisper's ♪ marks, or our own ear for held notes.
    const notes = hasMusicNotes(text);
    const words = stripMusicNotes(text);
    let line = words;
    if (config.singDetect && (notes || detectSinging(mono).singing)) {
      line = words && !isPhantom(words) ? `(singing) ${words}` : '(humming a tune)';
    } else if (isPhantom(text)) {
      return;
    }

    const speaker = await this.#nameOf(userId);
    this.conversation.addUser(speaker, line);
    if (config.transcript) {
      log(`${speaker}: ${line}  (heard in ${secs(t0)})`);
      this.#post(`**${speaker}:** ${line}`); // no waiting: answering matters more
    }

    // Wake word: only answer when called by name.
    if (this.conversation.shouldRespond(userId, text)) {
      this.calledBy = { speaker, line }; // what to answer; the rest is background
      this.#requestReply(userId);
    }
  }

  /**
   * Bosse answers one thing at a time. If someone calls him while he is busy,
   * he answers once he is done, using the whole conversation so far
   * (several calls while busy become one answer).
   */
  #requestReply(userId) {
    if (this.replying) {
      this.pendingReplyTo = userId;
      return;
    }
    this.replying = true;
    this.#answer(userId)
      .catch((err) => log('Error:', err.message))
      .finally(() => {
        this.replying = false;
        const next = this.pendingReplyTo;
        this.pendingReplyTo = null;
        // Only answer again if someone said something new after he started thinking.
        const somethingNew = (this.conversation.userLines ?? 0) > this.linesAnswered;
        if (next && somethingNew && !this.stopped) this.#requestReply(next);
      });
  }

  /** Steps 4 and 5: think up a reply, turn it into speech, play it. */
  async #answer(userId) {
    if (this.stopped) return;
    const hushAtStart = this.hushCount;

    const t1 = Date.now();
    this.linesAnswered = this.conversation.userLines ?? 0;
    let answer;
    try {
      const screen = await this.#lookAtScreen();
      answer = stripOwnName(
        await reply(this.#systemWithNotes(screen), focusOnCall(this.conversation.toMessages(), this.calledBy), { search: true }),
        config.botName,
      );
    } catch (err) {
      return this.#handleError(err);
    }
    if (!answer || this.hushCount !== hushAtStart) return;
    this.conversation.addBot(answer, userId);
    this.#updateNotes(); // in the background, never delays the reply
    const thinkTime = secs(t1);
    if (config.transcript) {
      const said = stripVocalTags(answer);
      log(`${config.botName}: ${said}`);
      this.#post(`**${config.botName}:** ${said}`);
    }

    const t2 = Date.now();
    const audio = await speak(answer);
    if (this.hushCount !== hushAtStart) {
      audio.destroy?.(); // someone used /tyst meanwhile
      return;
    }
    log(`Reply ready: thinking ${thinkTime}, voice (${lastVoice}) starts after ${secs(t2)}`);
    await this.#play(audio);
  }

  #systemWithNotes(screen = '') {
    let system = this.system;
    const notes = this.conversation.notes;
    if (notes) {
      system += `\n\nWhat you remember from earlier in this call (use it for callbacks ` +
        `and running jokes, now and then):\n${notes}`;
    }
    if (screen) {
      system += `\n\nYou are watching a screen together with them right now. What is on it ` +
        `this moment: ${screen}\nIf they ask about the stream or the game, react to this like a ` +
        `friend watching along. Otherwise only mention it if it fits.`;
    }
    return system;
  }

  /**
   * If someone shares their screen through the /eyes page, describe the latest
   * snapshot (once per snapshot) so the bot can comment on it.
   */
  async #lookAtScreen() {
    const frame = latestFrame();
    if (!frame) return '';
    if (this.seen?.at === frame.at) return this.seen.text;
    try {
      const t = Date.now();
      const text = await describeScreen(frame.jpeg, this.calledBy?.line ?? '');
      this.seen = { at: frame.at, text };
      log(`Looked at ${frame.from}'s screen in ${secs(t)}`);
      return text;
    } catch (err) {
      log(`Couldn't look at the screen: ${err.message.slice(0, 200)}`);
      return '';
    }
  }

  /**
   * Memory for the whole call: once enough lines have fallen out of the recent
   * history, the chat model squeezes them into short notes. Kept in memory only;
   * forgotten on /leave.
   */
  async #updateNotes() {
    if (!config.memory || this.summarizing || this.conversation.forgotten.length < 12) return;
    this.summarizing = true;
    const lines = this.conversation.takeForgotten();
    try {
      const notes = await reply(
        notesPrompt(config.botName),
        [
          {
            role: 'user',
            content:
              `Current notes:\n${this.conversation.notes || '(none yet)'}\n\n` +
              `Older lines from the call:\n${formatLines(lines)}`,
          },
        ],
        { temperature: 0.3 },
      );
      if (!this.stopped && notes) this.conversation.notes = stripVocalTags(notes);
    } catch (err) {
      log('Could not update memory notes:', err.message);
      if (!this.stopped) this.conversation.forgotten.unshift(...lines); // try again later
    } finally {
      this.summarizing = false;
    }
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
    if (this.stopped) return audio.destroy?.();
    // FFmpeg (inside @discordjs/voice) converts the MP3 or WAV into Opus for Discord.
    // The audio is either finished bytes (Piper) or a stream still being made (Edge).
    const input = Buffer.isBuffer(audio) ? Readable.from(audio) : audio;
    const resource = createAudioResource(input, {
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
