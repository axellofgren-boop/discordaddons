// The bot's entry point: logs in to Discord and handles /join and /leave.
import {
  Client,
  Events,
  GatewayIntentBits,
  MessageFlags,
  SlashCommandBuilder,
} from 'discord.js';
import { warmUpKokoro } from './kokoro.js';
import { config, missingSecrets } from './config.js';
import { voiceInstalled, voiceOrder } from './tts.js';
import { VoiceSession } from './voice-session.js';
import { eyesLink, startEyes } from './eyes.js';

const missing = missingSecrets();
if (missing.length) {
  console.error(`Missing ${missing.join(' and ')}. Copy .env.example to .env and fill it in.`);
  process.exit(1);
}
if (!voiceInstalled()) {
  console.error(`The ${config.ttsEngine} voice is not set up. Run: npm run voices (or use TTS_ENGINE=edge)`);
  process.exit(1);
}

const commands = [
  new SlashCommandBuilder()
    .setName('join')
    .setDescription(`Bring ${config.botName} into your voice channel`),
  new SlashCommandBuilder()
    .setName('leave')
    .setDescription(`Make ${config.botName} leave the voice channel`),
  new SlashCommandBuilder()
    .setName('tyst')
    .setDescription(`Make ${config.botName} stop talking right now`),
  new SlashCommandBuilder()
    .setName('ignore-me')
    .setDescription(`Stop (or start again) ${config.botName} listening to your voice`),
  ...(config.eyes
    ? [
        new SlashCommandBuilder()
          .setName('eyes')
          .setDescription(`Get the link that lets ${config.botName} watch a screen or stream`),
      ]
    : []),
].map((c) => c.toJSON());

// Guilds: see servers and channels. GuildVoiceStates: see who is in which voice channel.
// Neither is a "privileged" intent, so nothing needs switching on in the portal.
const client = new Client({
  intents: [GatewayIntentBits.Guilds, GatewayIntentBits.GuildVoiceStates],
});

const sessions = new Map(); // guild id -> VoiceSession

client.once(Events.ClientReady, async (c) => {
  if (voiceOrder().includes('kokoro')) warmUpKokoro(); // load the local voice now, not mid-call
  console.log(`Logged in as ${c.user.tag}`);
  startEyes();
  // Register /join and /leave on every server the bot is in.
  // Server-level commands show up instantly (global ones can take an hour).
  for (const guild of c.guilds.cache.values()) {
    await guild.commands.set(commands).catch((err) => {
      console.error(`Could not add commands in "${guild.name}": ${err.message}`);
    });
  }
  console.log(`Commands ready in ${c.guilds.cache.size} server(s). Type /join in Discord.`);
});

client.on(Events.GuildCreate, (guild) => guild.commands.set(commands).catch(() => {}));

client.on(Events.InteractionCreate, async (interaction) => {
  if (!interaction.isChatInputCommand() || !interaction.inGuild()) return;
  const guild = interaction.guild;

  if (interaction.commandName === 'join') {
    const member = await guild.members.fetch(interaction.user.id);
    const voiceChannel = member.voice.channel;
    if (!voiceChannel) {
      return interaction.reply({
        content: 'Join a voice channel first, then use /join.',
        flags: MessageFlags.Ephemeral,
      });
    }
    sessions.get(guild.id)?.stop();

    await interaction.deferReply();
    const session = new VoiceSession(voiceChannel, interaction.channel, () => {
      if (sessions.get(guild.id) === session) sessions.delete(guild.id);
    });
    sessions.set(guild.id, session);
    try {
      await session.start();
    } catch (err) {
      session.stop();
      return interaction.editReply(`Couldn't join the voice channel: ${err.message}`);
    }
    const how = config.wakeWord
      ? `Say **"${config.botName}"** in a sentence to talk to me.`
      : 'I answer everything that is said.';
    const transcript = config.transcript
      ? 'I will post a written transcript here.'
      : 'Nothing said is saved or written down.';
    return interaction.editReply(
      `Heads up: I'm now listening in **${voiceChannel.name}**. Speech is sent to Groq to be ` +
        `turned into text, then discarded. ${transcript} ${how} ` +
        `Use /ignore-me if you don't want me to hear you, or /leave to stop me.`,
    );
  }

  if (interaction.commandName === 'eyes') {
    return interaction.reply({
      content:
        `Open this link in your browser (Chrome or Edge), press **Start sharing** and pick the ` +
        `window I should watch, for example Discord while you watch someone's stream:\n${eyesLink()}\n` +
        `Keep the link to yourself: anyone with it can show me their screen. I only keep the ` +
        `latest snapshot, in memory, and only look at it when someone says my name.`,
      flags: MessageFlags.Ephemeral,
    });
  }

  if (interaction.commandName === 'tyst') {
    const session = sessions.get(guild.id);
    session?.hush();
    return interaction.reply({
      content: session ? 'Okej, okej. Jag håller tyst.' : "I'm not in a voice channel.",
      flags: MessageFlags.Ephemeral,
    });
  }

  if (interaction.commandName === 'ignore-me') {
    const session = sessions.get(guild.id);
    if (!session) {
      return interaction.reply({
        content: "I'm not listening anywhere right now.",
        flags: MessageFlags.Ephemeral,
      });
    }
    const ignored = session.toggleIgnore(interaction.user.id);
    return interaction.reply({
      content: ignored
        ? "Got it: I won't listen to your voice. Use /ignore-me again to undo."
        : "I'm listening to you again.",
      flags: MessageFlags.Ephemeral,
    });
  }

  if (interaction.commandName === 'leave') {
    const session = sessions.get(guild.id);
    if (!session) {
      return interaction.reply({
        content: "I'm not in a voice channel.",
        flags: MessageFlags.Ephemeral,
      });
    }
    session.stop();
    return interaction.reply('Bye! I stopped listening.');
  }
});

// Leave by ourselves when everyone else has gone.
client.on(Events.VoiceStateUpdate, (oldState) => {
  const session = sessions.get(oldState.guild.id);
  if (!session || oldState.channelId !== session.voiceChannel.id) return;
  const humans = session.voiceChannel.members.filter((m) => !m.user.bot);
  if (humans.size === 0) session.stop();
});

const shutdown = () => {
  for (const s of sessions.values()) s.stop();
  client.destroy().finally(() => process.exit(0));
};
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);

client.login(config.discordToken);
