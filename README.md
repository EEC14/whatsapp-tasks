# WhatsApp Tasks

Turns incoming WhatsApp messages into tasks, and drafts an answer when text alone can finish the job.

```
WhatsApp (via Beeper) → Jev: is this a task? → SQLite + TickTick → Claude: draft → you review in Telegram
```

- **Jev** (TypeSafe AI) decides whether each message is a task.
- **Claude Haiku** writes a draft if it can, for example a translation or a rewrite. Otherwise the task is yours.
- **You** approve or reject drafts in Telegram. Nothing is ever sent to WhatsApp.

## Privacy: read this first

Your messages leave your computer:

| Service | What it receives |
| --- | --- |
| TypeSafe (Jev) | Every incoming WhatsApp text message, the sender name, the chat type, and up to 6 earlier incoming messages from that chat (last 6 hours) |
| Anthropic (Claude) | Messages accepted as tasks, plus those earlier messages |
| TickTick (optional) | Tasks, plus those earlier messages |
| Telegram | Task titles (the message text, cut to 120 characters) and drafts |

Messages are also stored unencrypted in `tasks.db`. Your own messages are not read. Check that the people you chat with, and your local rules, allow this. Jev and Claude calls may cost money.

`.env` and `tasks.db` are git-ignored. Never commit them.

## Quick start

You need Python 3.10+ and [Beeper Desktop](https://www.beeper.com/download) with WhatsApp connected.

```bash
git clone https://github.com/EEC14/whatsapp-tasks.git
cd whatsapp-tasks
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && chmod 600 .env
```

Fill in `.env` using the next section, then run:

```bash
python3 main.py run
```

The first run reads the last 24 hours of messages.

To try it without connecting WhatsApp, use the [demo](#demo). It needs only the TypeSafe and Anthropic keys.

## Get your tokens

| Service | Variables | Needed for | Where |
| --- | --- | --- | --- |
| [Beeper](#1-beeper) | `BEEPER_TOKEN` | Reading WhatsApp | Beeper Desktop settings |
| [TypeSafe](#2-typesafe-jev) | `TYPESAFE_API_KEY` | Deciding what is a task | [console.typesafe.ai/keys](https://console.typesafe.ai/keys) |
| [Anthropic](#3-anthropic-claude) | `ANTHROPIC_API_KEY` | Drafts | [platform.claude.com/settings/keys](https://platform.claude.com/settings/keys) |
| [Telegram](#4-telegram) | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Notifications and review | [@BotFather](https://t.me/BotFather) |
| [TickTick](#5-ticktick-optional) | `TICKTICK_ACCESS_TOKEN`, `TICKTICK_PROJECT_ID` | Optional task sync | [developer.ticktick.com/manage](https://developer.ticktick.com/manage) |

Treat all of these like passwords. Menu names can change, so follow the linked official docs if a step looks different.

### 1. Beeper

1. Install Beeper Desktop, sign in and connect WhatsApp.
2. In **Settings → Developers**, enable the **Desktop API**.
3. In **Settings → Integrations**, click **+** next to **Approved connections** and create a token. In some versions this is on the Developers page.
4. Put it in `BEEPER_TOKEN`.

Beeper Desktop must be open whenever the app runs. Docs: [Beeper authentication](https://developers.beeper.com/desktop-api/auth/).

### 2. TypeSafe (Jev)

1. Sign in to the [TypeSafe console](https://console.typesafe.ai/keys) and create a key.
2. Put it in `TYPESAFE_API_KEY`.

Docs: [TypeSafe quick start](https://docs.typesafe.ai/introduction/quickstart). Without Jev, set `EXTRACTOR_ADAPTER=` (empty) to use basic English keyword matching instead.

### 3. Anthropic (Claude)

1. Sign in to the [Claude Console](https://platform.claude.com/settings/keys) and click **Create key**. Your organization needs API billing or credits.
2. If asked for a scope, choose a single workspace.
3. Copy the key, which is shown only once, into `ANTHROPIC_API_KEY`.

Docs: [Get your Claude API key](https://platform.claude.com/docs/en/get-api-key). Without Claude, leave `WORKER_ADAPTER` and `VERIFIER_ADAPTER` empty; every task then goes to you.

### 4. Telegram

1. Open [@BotFather](https://t.me/BotFather), send `/newbot` and follow the prompts.
2. Put the token in `TELEGRAM_BOT_TOKEN`.
3. Open a private chat with your new bot and send it any message. A bot cannot message you first.
4. Print your chat ID and put it in `TELEGRAM_CHAT_ID`:

```bash
python3 -c "import config; from telegram import TelegramClient; config.load_env(); s = config.load_settings(); print({u['message']['chat']['id'] for u in TelegramClient(s.telegram_token, '').get_updates(poll_seconds=0) if 'message' in u})"
```

If it prints `set()`, send the bot another message and retry. Do this before starting `main.py bot`, which consumes the updates. Only this chat can use the bot. Use your private chat, not a group: everyone in a group could see and control your tasks.

### 5. TickTick (optional)

TickTick uses OAuth, so you create an app and authorize it once.

1. Open the [TickTick developer center](https://developer.ticktick.com/manage), sign in and click **New App**.
2. Set its **OAuth redirect URL** to exactly `http://localhost:8080`.
3. Put the client ID and secret in `TICKTICK_CLIENT_ID` and `TICKTICK_CLIENT_SECRET`.
4. Run the helper. It opens the authorization page, then asks for the address your browser lands on. That page failing to load is expected.

```bash
python3 ticktick_auth.py
```

5. The helper saves `TICKTICK_ACCESS_TOKEN` in `.env` and lists your TickTick lists with their IDs. Put the ID you want in `TICKTICK_PROJECT_ID`. If you have no list yet, create one in TickTick and run `python3 ticktick_auth.py --lists`.

Access tokens expire. If syncing starts failing with 401, run the helper again.

## Run it

| Command | What it does |
| --- | --- |
| `python3 main.py run` | Process new messages once |
| `python3 main.py bot` | Listen for Telegram commands (keep it running) |
| `python3 main.py list` | Print all tasks |

`.env` is loaded automatically; variables already set in the environment win.

### Telegram commands

| Command | What it does |
| --- | --- |
| `/tasks` | Open tasks and drafts awaiting review |
| `/all` | All tasks with statuses |
| `/task <id>` | One task, its draft and its TickTick state |
| `/approve <id>` | Accept a draft and complete the task |
| `/reject <id>` | Discard a draft; the task becomes yours |
| `/done <id>` | Complete a task |

Approving does not send the draft to anyone. Copy it yourself.

### Run in the background on macOS

Run this from the project folder, with your virtual environment active. It processes messages every 15 minutes and keeps the bot running. Keep the project outside Desktop, Documents and Downloads, where macOS blocks background jobs.

```bash
mkdir -p ~/Library/LaunchAgents
for job in ingest bot; do
  sed -e "s|__PYTHON__|$(which python3)|" -e "s|__DIR__|$PWD|" -e "s|__HOME__|$HOME|" \
    launchd/com.whatsapp-tasks.$job.plist > ~/Library/LaunchAgents/com.whatsapp-tasks.$job.plist
  launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.whatsapp-tasks.$job.plist
done
```

Logs: `~/Library/Logs/whatsapp-tasks.log` and `whatsapp-tasks-bot.log`. To stop:

```bash
launchctl bootout gui/$(id -u)/com.whatsapp-tasks.ingest
launchctl bootout gui/$(id -u)/com.whatsapp-tasks.bot
```

On other systems, run `main.py run` from cron and `main.py bot` under systemd or tmux. Beeper Desktop must be on the same machine.

## Demo

Runs 12 made-up messages through the real Jev and Claude APIs. It never reads Beeper or `tasks.db`.

```bash
python3 demo.py --no-ticktick
```

| Option | Effect |
| --- | --- |
| `--no-ticktick` | Skip TickTick. Otherwise tasks go to a separate "WhatsApp Demo" list, where each run completes the tasks left open |
| `--telegram` | Send the notifications to your bot, marked `[DEMO]` |
| `--shell` | Try `/tasks`, `/approve` and so on in the terminal afterwards |

Use the demo commands in that terminal shell. The Telegram bot only knows your real tasks.

## Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `JEV_TASK_THRESHOLD` | `0.5` | Raise it for fewer tasks |
| `JEV_MODEL` | `jev-latest` | Jev model |
| `CLAUDE_MODEL` | `claude-haiku-5-5` | Draft model |
| `AGENT_CONFIDENCE_THRESHOLD` | `0.8` | Only matters with a custom verifier |
| `DB_PATH` | `tasks.db` | SQLite file |
| `BEEPER_BASE_URL` | `http://localhost:23373` | Beeper Desktop API address |

## How it behaves

- **Retries:** runs resume from a checkpoint with a 10-minute overlap, and message IDs prevent duplicates. If Jev is unavailable, messages wait for the next run. If Claude fails, the task goes to you.
- **Task status:** `new`, `open`, `draft_ready`, `done` (final).
- **TickTick state:** `pending`, `syncing`, `synced`, `unknown`, `failed`, `not_configured`. An interrupted sync becomes `unknown` and is not retried, to avoid duplicates.
- **State model:** SQLite constraints enforce these states. `formal/TaskState.lean` describes them in Lean (not compiler-checked).

## Limitations

- Media-only messages and your own replies are not read.
- Sync to TickTick is one-way: completing a task there does not complete it here. Use `/done`.
- A message first seen as a "Decrypting message…" placeholder may be missed.
- Jev can accept plain questions or miss requests.
- Drafts are not checked by a second model. Review them.

## Tests

```bash
python3 -m unittest
```

No keys or network needed.
