# Discord Bot

## Overview

The bot (`apps/bot`) is a Discord.js / TypeScript application intended to run as a locally hosted process (launchd, systemd, or Docker on a local machine). It is always on, unlike the Cloud Run web app which scales to zero.

The bot calls the web app's REST API (`/api/*`) using a bearer token. It never writes directly to the database or Google Sheets.

**Runtime entry point:** `src/index.ts`

## Slash Commands

| Command | Who Can Use | Description |
|---------|-------------|-------------|
| `/ping` | Everyone | Basic liveness check |
| `/weather` | Everyone | Current weather in Nashville (via Open-Meteo) |
| `/xp submit` | Players | Redirect to the web player portal claim flow |
| `/xp claim` | Players | Redirect to the web player portal claim flow |
| `/xp spend` | Players | Redirect to the web player portal spend flow |
| `/xp spend-cost` | Everyone | Calculate the XP cost of a potential spend without submitting |
| `/xp summary` | Players | Show a character's XP totals (earned, spent, available) |
| `/xp history` | Players | Show recent approved claims and spends |
| `/xp health` | Everyone | Check bot and web app connectivity status |
| `/xp help` | Everyone | Show player help and links |
| `/xp test-reminder` | Staff only | Trigger a claim reminder post in a cubby channel for testing |
| `/xp test-passage` | Staff only | Trigger a passage-of-time announcement for testing |
| `/xp sync-cubby-access` | Staff only | Resync channel access for character cubbies |
| `/lasombra broadcast` | Staff only | Send a message to announcements, all cubbies, a single cubby, or any channel in the cubby categories. Supports optional role and player @mentions. See [Staff Broadcast](#staff-broadcast-lasombra-broadcast) below. |
| `/combat start` | Players / Staff | Combat setup wizard (initiates multi-step modal flow) |
| `/roll` | Everyone | V5 dice pool with Hunger, optional Difficulty, Blood Surge, specialty, Rouse check and a Willpower reroll. **Off unless `DICE_COMMANDS_ENABLED=true`.** See [V5 dice commands](#v5-dice-commands-roll-rouse-remorse). |
| `/rouse` | Everyone | A Rouse check, optionally rolling two dice and keeping the best. Off unless `DICE_COMMANDS_ENABLED=true`. |
| `/remorse` | Everyone | A Remorse roll from Humanity and marked Stains. Off unless `DICE_COMMANDS_ENABLED=true`. |

Staff-only commands are restricted to Discord IDs in `BOT_TESTER_IDS`.

## Staff Broadcast (`/lasombra broadcast`)

Sends a freeform staff message to one or more destinations. The command accepts options first, then presents a modal for the message body.

### Options

| Option | Required | Description |
|--------|----------|-------------|
| `target` | Yes | Where to send. Autocomplete offers static targets and dynamic character/channel choices (see below). |
| `mention-kindred` | No | Prepend `@Kindred` to the message. |
| `mention-ghouls` | No | Prepend `@Ghouls` to the message. |
| `mention-mortals` | No | Prepend `@Mortals` to the message. |
| `mention-character` | No | Prepend a ping to a specific character's player. Autocomplete shows active characters that have a Discord ID on file. |

### Target autocomplete

| What you see | What it does |
|---|---|
| `All cubbies` | Posts to every active character's cubby channel |
| `Announcements channel` | Posts to the configured `ANNOUNCEMENTS_CHANNEL_ID` |
| `Cubbies + announcements` | Posts to all cubbies and announcements |
| `Cubby: <CharacterName>` | Posts to a single character's cubby only |
| `#<channel-name>` | Posts to a specific channel inside one of the four cubby categories |

The four cubby categories searched for individual channel targets are:
- Ancilla Character Cubbies
- Neonate Character Cubbies
- Fledgeling Character Cubbies
- Mortal Character Cubbies

### Mention behaviour

All selected mentions are prepended to the message body, separated by spaces, followed by a blank line:

```
@Kindred @Ghouls <@PlayerDiscordId>

Your message here...
```

Role IDs are read from `PASSAGE_OF_TIME_KINDRED_ROLE_ID`, `PASSAGE_OF_TIME_GHOUL_ROLE_ID`, and `PASSAGE_OF_TIME_MORTAL_ROLE_ID`.

## V5 dice commands (`/roll`, `/rouse`, `/remorse`)

Ported from Saulot, the DC by Night bot's V5 roller (#430, #528 Q20-21), so the table can stop rolling with The Eldest. Nothing is saved: the bot never writes Hunger, Willpower or Humanity anywhere (saving them on the server is #528 Q18, after go-live), so players keep those on their sheet. The scoring is plain functions in `apps/bot/src/dice/`, tested with fixed dice.

**Off by default.** Command files are loaded at startup, and these three are left out, neither registered with Discord nor added to the bot's command table, unless `DICE_COMMANDS_ENABLED=true`. A restart is needed to change it. Turn it on for the dev bot and dev guild first ([RUN_BOT_DEV.md](RUN_BOT_DEV.md)). This is separate from the staff kill switches in Settings, which hide a command that is registered.

Rules as the owner set them on #528:

| Rule | What the bot does |
|------|-------------------|
| Successes | 6-10 each. A pair of 10s is four successes (a lone 10 is one). Hunger dice replace regular dice, up to the pool. |
| Difficulty | Optional, 1-15. With none, the roll fails only on zero successes. With one, it fails below it, and the result shows the margin. |
| Messy Critical | A pair of 10s in which at least one 10 is a Hunger die. A lone Hunger 10 is only a success. Hunger 10s are paired first, so with three 10s (two regular, one Hunger) the roll is messy whatever order the dice came up in. |
| Bestial Failure | A failed roll on which a Hunger die shows 1. A roll that succeeds is never bestial, and a regular 1 is never bestial. |
| Total Failure | Zero successes with no Hunger 1. |
| Failed | Some successes but fewer than the difficulty. A pair of 10s (four successes) that still misses its difficulty is Failed, not a Critical. |
| Willpower reroll | After a roll, a menu lists the regular dice. The roller picks 1-3 to reroll, including dice that already succeeded. One reroll per roll. Hunger dice cannot be picked. The embed reminds the player to mark 1 superficial Willpower on their sheet; the bot does not track it. With more than 25 regular dice the menu lists failed dice first and stops at 25. |
| Blood Surge | Give `blood-potency` and the pool gains the surge dice (BP 0: 1; 1-2: 2; 3-4: 3; 5-6: 4; 7-8: 5; 9-10: 6; the same numbers as the character app's Blood Potency table) and the roll adds a Rouse die. |
| Specialty | Naming one adds a die. |
| Rouse check | 6+ passes. `reroll` rolls two dice and keeps the best. The player chooses whether to reroll; see the open question below. |
| Remorse | Dice = unmarked Humanity boxes: 10 - Humanity - marked Stains, at least 1. Any success passes. A failure costs 1 Humanity (not below 0). Stains clear either way. With 0 Stains marked the bot makes no roll, as the sheet's button is disabled then. |

Open owner questions (not decided in code):

1. **Rouse reroll and Blood Potency.** The Rouse reroll was to follow Blood Potency as in the book table only if Saulot's code and this repo's rules text agree. They do not: Saulot's reroll is a manual choice with no Blood Potency link, and the repo's only table (`discRouse` in the character app's `BloodPotency.ts`, such as "Lvl 2 and below") applies to Discipline power levels, which a `/roll` does not know. So the reroll stays a manual option. Options: (a) keep it manual; (b) add an optional power-level input and allow the reroll when the table's level covers it.
2. **Remorse inputs.** The ruling was "ask for marked stains, not dots". The command asks for Humanity (filled dots) and marked Stains, since the pool needs both. Confirm that is meant, or say if Humanity should not be asked for.
3. **"Total Failure".** Saulot names a zero-success roll "Total Failure"; the character app says "Failed". The bot keeps Saulot's name.

## Background Services

### reviewNotifier

Polls `GET /api/review-events` on a configurable interval (default 120 s). When a claim or spend is approved or denied, it posts a notification to the character's "cubby" channel or thread (a channel/thread whose name matches the character name). State is persisted to `data/review-notifier-cursor.json` so the bot does not re-post after a restart.

Requires: `REVIEW_NOTIFIER_ENABLED=true`, `REVIEW_NOTIFIER_GUILD_ID`.

### submissionNotifier

Polls `GET /api/submission-events` on a configurable interval (default 120 s). When new XP claims or spend requests arrive, it posts a summary to a designated staff channel so staff do not need to poll the dashboard. State is persisted to `data/submission-notifier-cursor.json`.

Requires: `SUBMISSION_NOTIFIER_ENABLED=true`, `SUBMISSION_NOTIFIER_CHANNEL_ID`.

### claimReminderService

Sends reminder posts in each character's cubby channel for players who have not yet submitted an XP claim for the current open play period. Runs on a configurable schedule (commonly Sunday 12:00 America/Chicago in project templates; code fallback default is Sunday 08:00 if env vars are omitted). Players can open the player portal, snooze reminders, or opt out via buttons on the reminder post. Opt-out/snooze state is persisted via the web API (`/api/reminder-prefs`) in the web database.

Requires: `CLAIM_REMINDER_ENABLED=true`, `CLAIM_REMINDER_GUILD_ID`.

### passageOfTimeService

Posts in-world passage-of-time announcements to a designated channel. Each tick it asks the web app for Server Time (`GET /api/calendar/state`, #501).

- **From the cutover** (Monday 2027-01-04, 12 PM Central: a new game starting at Night 1, set in `packages/rules/server_calendar.json`) it posts the web schedule's transitions: a new night on Monday noon (with sunrise for the previous night's open scenes), the session's end and daytime on the second Sunday noon, and downtime on the Monday after a story's sixth session. The `PASSAGE_*` sunrise/sunset/downtime cadence is ignored. If the web app can't be reached after the bot has seen the cutover, it posts nothing until it can.
- **Before a restart cutover** (`restart: true` from the web app, as shipped) it posts nothing: the old cadence's nights don't exist in the new game. It remembers this in its state file, so a web outage doesn't revive the old cadence.
- **Before a continuing cutover** (or with no cutover set) it posts the env cadence: sunrise and sunset every two weeks, downtime every eight, from configurable anchor dates in a local timezone.
- The `/weather` and ephemeral-rumor night key follows the same source. Right after a restart, until the first fetch answers, the night is unknown: rumor expiry waits and ephemeral rumors are refused for that moment.
- After an outage it replays missed transitions, up to the last seven days.
- Without `PASSAGE_OF_TIME_GUILD_ID` it posts nothing but still polls the web app, so the night key stays known.

Dedupe keys, the calendar cursor and the last-seen cutover are persisted to `data/passage-of-time-state.json`, so nothing is reposted after a restart. `/xp test-passage` still posts the old env-cadence text variants; it does not preview Server Time messages.

Requires: `PASSAGE_OF_TIME_ENABLED=true`, `PASSAGE_OF_TIME_CHANNEL_ID`, `PASSAGE_OF_TIME_GUILD_ID`. Set `PASSAGE_OF_TIME_TEST_MODE=false` to go live.

### autoPeriodCreator

Periodically calls `POST /api/periods/auto-create` (default every 60 min). The web app decides whether a new period is due based on its settings; the bot simply triggers the check. No action is taken if creation is disabled server-side or not yet due.

Requires: `AUTO_PERIOD_CREATOR_ENABLED=true` (bot side) and `AUTO_CREATE_PERIODS_ENABLED=true` (web side).

### autoPeriodCloser

Periodically calls `POST /api/periods/auto-close` (default every 60 min). When the web app closes a period, it returns the list of players who had not submitted a claim; the bot posts close notifications in those characters' cubby channels.

Requires: `AUTO_PERIOD_CLOSER_ENABLED=true` (bot side) and the Auto-Close Periods toggle on in Settings (web side). That toggle is stored in the database; there is no environment variable for it.

### huntConsequenceMonitor

Monitors designated hunt channels for consequence trigger messages posted by the Eldest bot (a separate dice-rolling bot). When a messy critical or bestial failure trigger is detected, the monitor rolls a d10, determines the consequence from the V5 charts, and posts the result with an action button for staff to confirm. Runs only when the monitored channels are configured.

Requires: `HUNT_CONSEQUENCE_ENABLED=true`, `HUNT_CONSEQUENCE_CHANNEL_IDS`, `HUNT_CONSEQUENCE_STAFF_CHANNEL_ID`.

### configSyncWorker

Polls `GET /api/bot-config` periodically (default every 120 seconds, configurable via `CONFIG_SYNC_INTERVAL_MS`) to pick up feature flag changes made on the web app Settings page. This allows toggling bot services at runtime without restarting the bot process.

Also handles **manual Wiki sync requests** from Settings (`BOT_WIKI_SYNC_REQUESTED=true`) and reports lifecycle updates to `POST /api/wiki-sync-ack`.

### wikiSyncScheduler

Runs a nightly scheduled wiki sync at configured local time (`WIKI_SYNC_*` env vars).
Scheduled runs perform a **wiki-only refresh** and report status through `POST /api/wiki-sync-ack` with `source=scheduled`.

### retirementAutomationWorker

Polls the web app retirement queue (`GET /api/retirement-automation/pending`) on a short interval and completes Discord-side retirement work immediately after a character is marked `retired`.

Current behavior:
- moves the character's cubby channel into the `Retired Characters` category
- finds the matching profile thread in `Children of the Night`
- clones that thread into the Retired forum, then archives/locks the original
- reports completion through `POST /api/retirement-automation/{id}/discord-complete`
- if any later step fails, attempts rollback in reverse order and records the failure through `POST /api/retirement-automation/{id}/discord-failed`
- failed jobs are retried via the queue endpoint on capped exponential backoff rather than every poll cycle

Wiki updates are deferred. The web app keeps the retirement job pending for wiki until the next successful wiki sync batch. When the normal wiki scheduler is disabled, the worker can request one daily wiki batch through `POST /api/retirement-automation/wiki-batch-request`.

If staff complete the Discord and wiki cleanup manually, they can mark a retirement job resolved from the Reports page to stop further retries.

Important constraint: Discord does not support moving a thread from one forum to another by changing parent ID, so the forum post is cloned rather than literally moved.

### Wiki sync lock semantics

Manual and scheduled sync triggers share an in-process lock (`wikiSyncLock`):
- Manual trigger owner: `manual`
- Scheduler owner: `scheduled`

Only one owner can run at a time. If a run is active, the other trigger logs a
`*_lock_busy` event and skips. This prevents overlapping sync writes across the web/wiki surface.

### botHeartbeatService

POSTs to `POST /api/bot-heartbeat` on a configurable interval (default 120 seconds, `BOT_HEARTBEAT_INTERVAL_MS`). The web app records the timestamp, which is displayed on the Settings page so staff can verify the bot is alive.

### cubbyChannelMonitor

Monitors new channels/threads in cubby categories. On channel creation it grants the bot required send/read permissions; on thread creation it joins the thread so review/reminder posts work without manual intervention.

## Persistent State Files

All state files are written relative to the bot's working directory (`apps/bot/`). The `data/` directory is created automatically.

| File | Used By | Contents |
|------|---------|----------|
| `data/review-notifier-cursor.json` | reviewNotifier | Last processed review event epoch and event key |
| `data/submission-notifier-cursor.json` | submissionNotifier | Last processed submission event epoch and event key |
| `data/passage-of-time-state.json` | passageOfTimeService | Dedupe keys for posted messages, the Server Time cursor (`calendarCursor`), the last-seen `cutoverAt` and `restart` |

Claim reminder preferences are stored in the web app DB (via `/api/reminder-prefs`), not a bot-local file.

## Docker Ops

```bash
npm run ops:docker:up          # start bot container (detached)
npm run ops:docker:down        # stop and remove bot container
npm run ops:docker:logs        # tail container logs
npm run ops:docker:usage-30d   # export 30-day JSON usage audit to stdout
```

Log retention is controlled by `BOT_LOG_MAX_SIZE` (default `25m`) and `BOT_LOG_MAX_FILE` (default `120` files). Full Docker runbook: [RUN_BOT_DOCKER.md](RUN_BOT_DOCKER.md).

## Local Dev

```bash
npm install
npm run dev         # tsx watch mode
npm run build       # compile to dist/
npm start           # run compiled output
npm run check       # type-check
npm test            # run vitest
npm run ops:check-adapter   # connectivity preflight against web app
```
