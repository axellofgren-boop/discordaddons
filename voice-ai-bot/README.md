# AI voice-chat bot

A Discord bot that sits in your voice channel, listens, and talks back with an AI voice. Say its name ("Nova, tell us a joke!") and it answers out loud.

It costs nothing to run and installs nothing on your computer: it runs in GitHub Codespaces (a free cloud computer in your browser), uses Groq's free tier to understand speech and think, and speaks with free Microsoft Edge neural voices (with Piper, a local voice, as backup).

## Before game night: one-time setup (about 15 minutes)

### 1. Create the bot in Discord

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications) and click **New Application**. The name you give it becomes the bot's display name.
2. Open the **Bot** tab, click **Reset Token**, and copy the token. It is the bot's password: keep it private.
3. Open **OAuth2 > URL Generator**. Tick the scopes **bot** and **applications.commands**, then the bot permissions **View Channels**, **Send Messages**, **Connect**, **Speak** and **Use Voice Activity**.
4. Open the generated URL, pick your server and click **Authorize**.

No "privileged intents" need switching on.

### 2. Get a free Groq key

Sign up at [console.groq.com](https://console.groq.com), open **API Keys**, and create a key. No card is needed.

For extra privacy, open **Settings > Data Controls** and turn on **Zero Data Retention** (see Privacy below).

### 3. Open the Codespace

1. On the repo page on GitHub, click **Code > Codespaces > Create codespace**.
2. Wait a few minutes while it installs everything and downloads the voice. If the bot later says a package is missing, run `sh scripts/setup.sh` inside `voice-ai-bot` to install everything again.
3. In the file `voice-ai-bot/.env`, paste your Discord token after `DISCORD_TOKEN=` and your Groq key after `GROQ_API_KEY=`.

Tip: instead of the `.env` file you can save the two secrets once under GitHub **Settings > Codespaces > Secrets**, and every new Codespace gets them automatically.

## On game night

In the Codespace terminal:

```sh
cd voice-ai-bot
npm run doctor   # checks everything is set up; fix anything marked FIX
npm start        # starts the bot
```

Then in Discord: join a voice channel and type `/join`. Talk to it by saying its name in a sentence. When you're done, type `/leave`, press **Ctrl+C** in the terminal, and stop the Codespace (**Codespaces** menu > **Stop current codespace**) so it doesn't use up your free hours.

| Command | What it does |
| --- | --- |
| `/join` | The bot joins the voice channel you're in and starts listening |
| `/leave` | The bot leaves and forgets the conversation |
| `/tyst` | The bot stops talking right now (and skips a reply on its way) |
| `/ignore-me` | The bot stops listening to your voice (use it again to undo) |

## Settings

All in `.env`; restart the bot after changing them.

| Setting | Default | What it does |
| --- | --- | --- |
| `BOT_NAME` | `Nova` | The name it answers to |
| `WAKE_WORD` | `on` | `on`: answers only when you say its name. `off`: answers everything |
| `FOLLOW_UP_SECONDS` | `0` | Seconds after an answer during which that person can reply without the name. `0`: the name is always needed |
| `PERSONA` | cheerful, loves puns | Its personality, in plain words |
| `LANGUAGE` | `en` | Language you speak, such as `sv` for Swedish |
| `REPLY_LANGUAGE` | same as `LANGUAGE` | Language the bot answers in. `LANGUAGE=sv` + `REPLY_LANGUAGE=en`: understands Swedish, answers in English |
| `BOT_ALIASES` | empty | Extra spellings of the name to accept, comma-separated. Names of 5+ letters already accept one wrong letter |
| `TTS_ENGINE` | `edge` | `groq`: Orpheus, most human-sounding, English only, ~100 replies a day free, then the backups take over (Edge, Kokoro, Piper). `kokoro`: local natural English voice, no limits. `edge`: natural Microsoft voices. `piper`: local, more robotic |
| `KOKORO_VOICE` | `am_michael` | Local English voice, first backup after `TTS_ENGINE`: `am_michael`, `am_adam`, `am_fenrir`, `am_puck`, `af_heart`, `af_bella` |
| `KOKORO_SPEED` | `1.0` | Kokoro speaking speed |
| `KOKORO_MODEL` | `fp32` | Kokoro model size: `fp32`, `fp16` or `int8`. Run `npm run voices` after changing |
| `GROQ_VOICE` | `troy` | Orpheus voice: `troy`, `austin`, `daniel`, `autumn`, `diana`, `hannah` |
| `EDGE_VOICE` | from `LANGUAGE` | Swedish: `sv-SE-MattiasNeural` or `sv-SE-SofieNeural` |
| `EDGE_RATE` | `+0%` | Speaking speed, like `+10%` |
| `PIPER_VOICE` | `en_US-ryan-high` | Last backup voice, made inside the Codespace. Men: `en_US-ryan-high`, `en_US-joe-medium`. Women: `en_US-lessac-medium`. Swedish: `sv_SE-nst-medium`. Run `npm run voices` after changing |
| `HISTORY_LINES` | `30` | How many recent lines the bot sees word for word |
| `MEMORY` | `on` | `on`: older lines become short notes, so he remembers the whole call for callbacks. Forgotten on `/leave` |
| `FRIENDS` | empty | Fun facts about your friends that Bosse knows, on one line in quotes. Restart after changing |
| `SING_DETECT` | `on` | Notices when someone sings or hums, so the bot can react to it |
| `TRANSCRIPT` | `off` | `on`: posts what everyone says in the text channel. `off`: nothing is written down |
| `GROQ_CHAT_MODEL` | `openai/gpt-oss-20b` | Which free Groq model writes the replies (`npm run doctor` lists the ones your key can use) |
| `GROQ_BACKUP_CHAT_MODEL` | `openai/gpt-oss-20b` | Thinks with this model while the main one is out of free quota. `off` to turn off |
| `EYES` | `on` | `/eyes` gives a link that lets the bot watch a screen you pick (see below) |
| `EYES_EVERY_SECONDS` | `10` | How often the eyes page sends a snapshot |
| `GROQ_VISION_MODEL` | `qwen/qwen3.8-27b` | Free Groq model that looks at the snapshots |
| `CHAT_REASONING` | `medium` | How long he thinks first: `low` is fastest, `high` slowest and most careful |
| `CHAT_TEMPERATURE` | `0.6` | How wild his wording is (0 to 1). Lower if he talks nonsense, higher if he gets boring |
| `WEB_SEARCH` | `on` | Lets Bosse look up current things (news, weather) online. Turns itself off if your Groq key can't use it |

## Let the bot watch a stream (/eyes)

Discord doesn't let bots watch Go Live streams, so the bot has its own little page instead:

1. Start the bot, then type `/eyes` in Discord. Only you see the reply, with a link.
2. Open the link in Chrome or Edge, type your name and press **Start sharing**.
3. Pick the window to watch. To watch a friend's stream, open their stream in Discord and pick your Discord window.
4. Ask the bot about it, e.g. "John, what do you think of this play?"

The page sends a small snapshot every 10 seconds. The bot keeps only the latest one, in memory, and only sends it to Groq's image model when someone says its name. Press **Stop sharing** or close the tab to stop.

In Codespaces the link only works for you (you're signed in to GitHub). To let a friend use it, open the **Ports** tab, right-click port 8787 and choose **Port Visibility > Public**; anyone with the link can then show the bot their screen.

## A cloned voice (TTS_ENGINE=clone)

Only clone a voice with that person's permission. The bot can speak with a voice cloned from a short recording. That needs a graphics card, so this part runs on your own Windows PC (an NVIDIA GTX 1080 or newer), while the bot itself stays in the Codespace.

**On your PC, once:**

1. Download [Chatterbox TTS Server](https://github.com/devnen/Chatterbox-TTS-Server) (green **Code** button, **Download ZIP**) and unzip it.
2. Double-click `start.bat`. Pick **Portable Mode** and the **NVIDIA (CUDA 12.1)** option when asked. The first start downloads a few GB.
3. A page opens at `http://localhost:8004`. Upload the recording (WAV or MP3, 10 to 30 seconds of clear talking, no music) as reference audio and try it there.

**Each time you play:**

1. Start the server with `start.bat`.
2. Download [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/) once (`cloudflared-windows-amd64.exe`), then in a terminal run:
   `cloudflared-windows-amd64.exe tunnel --url http://localhost:8004`
   It prints an address like `https://some-words.trycloudflare.com`. That's how the Codespace reaches your PC. No account is needed.
3. In `.env` in the Codespace:
   ```
   TTS_ENGINE=clone
   CLONE_URL=https://some-words.trycloudflare.com
   CLONE_VOICE=myrecording.wav
   ```
4. `npm run doctor` checks it, then `npm start`.

If your PC or the tunnel is off, the bot falls back to Edge. Anyone who learns the tunnel address could use your voice server while it runs, so don't share it, and close the tunnel when you're done.

## How it works

Every reply goes round the same loop. The code for each step is in `src/`:

1. **Listen** (`voice-session.js`): when someone starts talking, Discord tells the bot who it is. The bot subscribes to that person's audio, which arrives as small compressed Opus packets. Discord voice is end-to-end encrypted, and the `@discordjs/voice` library decrypts it. When the person has been quiet for 0.9 seconds, that's the end of their sentence.
2. **Prepare the audio** (`audio.js`): the Opus packets are decoded to raw sound, then shrunk from Discord's 48,000 samples per second in stereo to 16,000 in mono, which is all speech recognition needs. Very short or silent clips are skipped.
3. **Transcribe** (`groq.js`): the clip is sent to Whisper on Groq, which sends back the words as text.
4. **Decide** (`conversation.js`): if the sentence contains the bot's name, it replies. The last 16 lines of conversation are kept in memory, labeled with who said them, so replies make sense.
5. **Think** (`groq.js`): the conversation and a short "you are Nova, keep it brief" instruction go to a Groq chat model, which writes a one-to-three-sentence reply.
6. **Speak** (`tts.js`): a Microsoft Edge neural voice (or Piper, if that fails) turns the reply into audio, and FFmpeg converts it to Opus so the bot can play it in the channel.

`index.js` ties it together: it logs in, adds the slash commands to your server, and starts or stops a voice session.

## Privacy

- **No recordings are saved.** Audio stays in memory only long enough to be sent to Groq for transcription, then is discarded. Nothing is written to disk.
- **What goes to Groq:** each sentence spoken while the bot is in the channel, even ones that don't contain its name (it has to transcribe them to hear its name). Groq says it [doesn't keep inference data by default](https://console.groq.com/docs/your-data), except possibly up to 30 days for abuse and reliability checks. Turning on **Zero Data Retention** in Groq's Data Controls switches that off too.
- **Voice:** with `TTS_ENGINE=groq` the bot's reply text goes to Groq, with `edge` to Microsoft, to be spoken. Nobody's voice goes there. Use `TTS_ENGINE=piper` to keep that local too.
- **Memory:** the bot remembers the last 30 lines as text plus short notes about the rest of the call, in memory only (never on disk), and forgets all of it on `/leave`. With `TRANSCRIPT=off` (the default), nothing is posted or logged.
- **Consent:** the bot announces itself when it joins. Tell your friends before using it, and anyone can use `/ignore-me` or ask you to `/leave`.

## Free limits

Groq's free tier allows roughly 8 hours of transcribed speech and 1,000 replies a day, with a cap on tokens that in practice means about 100 to 200 replies. If it runs out, the bot says so in the text channel and keeps going once the limit resets. Codespaces gives about 60 free hours a month.

## Troubleshooting

- Run `npm run doctor` first; it checks Node, FFmpeg, the voice and your Groq key.
- **The bot joins but never answers:** make sure you say its name, or set `WAKE_WORD=off` and `TRANSCRIPT=on` to see what it hears.
- **`/join` doesn't show up:** restart the bot; it adds the commands when it starts.
