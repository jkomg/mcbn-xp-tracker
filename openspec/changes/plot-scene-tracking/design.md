## Context

See `proposal.md` for motivation. Constraints that shape the approach:

- `apps/web` owns persistence; the bot reaches it only through `/api` with the
  service token (`AGENTS.md`). The existing scene request feature is the model:
  `SceneRequest` in `app/db.py`, endpoints in `app/blueprints/api.py`, adapter
  methods in `apps/bot/src/services/adapter.ts`, command in
  `apps/bot/src/commands/scene.ts`.
- Web runs on Cloud Run and scales to zero. Anything that calls it per Discord
  message keeps an instance warm.
- Discord permissions attach to a top-level command, not a subcommand, and
  `/scene request` must stay open to players.
- The wiki already exists (`WikiPage`, `apps/web/app/blueprints/wiki.py`) with
  `draft` as a staff-only status and `sync_locked` to protect staff edits.
- A slash command invocation is not a message and has no message ID.

## Goals / Non-Goals

**Goals:**

- No bot state between `/scene start` and `/scene end`: every fact lives in web.
- Zero web calls per message.
- One open scene per channel enforced by the database, not by the bot.

**Non-Goals:**

- Opening scenes from role pings, or any `messageCreate` listener.
- Storing message text. Text is read from Discord at export.
- Attachments, embeds and images in the export. Text only.
- Linking `scene_requests` rows to plot scenes.
- A web UI for plots or scenes beyond the exported wiki page.
- Auto-closing scenes that staff forgot to end.

## Decisions

### Tables

Four new tables, named to stay clear of `scene_requests`:

- `plots`: `id`, `role_id` (unique), `name`, `wiki_slug` (nullable), `created_at`.
- `plot_scenes`: `id`, `guild_id`, `channel_id`, `start_message_id`,
  `end_message_id` (nullable), `status` (`open` | `closed`),
  `opened_by_discord_id`, `opened_at`, `closed_by_discord_id`, `closed_at`,
  `participants_truncated`.
- `plot_scene_plots`: `scene_id`, `plot_id`, composite primary key.
- `plot_scene_participants`: `scene_id`, `discord_id`, `display_name`,
  `message_count`, composite primary key on the first two.

`channel_id` holds a thread's ID when the scene is in a thread; Discord treats
both as channels and one jump-URL format covers both.

Jump URLs are not stored. They are
`https://discord.com/channels/{guild_id}/{channel_id}/{message_id}`, fully
derived from stored IDs, so a stored copy could only disagree with them.

*Alternative considered:* a `plot_id` column on `plot_scenes`. Rejected because a
scene can belong to several plots.

### No Sheets mirror, guarded migration

The new tables are not mirrored to Google Sheets, matching `scene_requests` and
`rumors`: they hold Discord IDs that point at content living in Discord, which
a spreadsheet copy would not make recoverable.

`db.create_all()` runs before Alembic on every boot, so autogenerate produces an
empty migration against a database that already booted the new code. The
migration is written by hand with a `_table_exists` guard per table, as
`docs/ARCHITECTURE_WEB.md` describes.

### One open scene per channel is a partial unique index

`CREATE UNIQUE INDEX ... ON plot_scenes (channel_id) WHERE status = 'open'`.
The start endpoint inserts; on a uniqueness failure it re-reads the open scene
and adds the plots to it. Two simultaneous starts therefore converge on one
scene carrying both plot sets. SQLite and libsql both support partial indexes,
and the repo already relies on one for background blanks.

*Alternative considered:* check-then-insert in the endpoint. Rejected: it is the
race the index exists to close.

### Plots are upserted at start, not synced

`/scene start` sends each plot's `role_id` and current role name. Web upserts on
`role_id` and refreshes `name`. A renamed role keeps its scenes because the role
ID is the identity. A deleted role leaves its `plots` row and scenes in place.

`/plot list` is built in the bot: guild roles matching the prefix, joined to
scene counts from `GET /api/plots`. That is how a plot with no scenes still
shows. Plots in web whose role no longer exists are listed separately as
"role deleted".

*Alternative considered:* a periodic role sync into `plots`. Rejected: it adds a
worker to keep a copy of what Discord already answers instantly.

### Plot options are autocompleted strings, not role options

`/scene start` takes `plot` (required) and `plot2`, `plot3` (optional) as string
options with autocomplete over cached guild roles matching the prefix; the value
is the role ID. `/plot timeline` and `/plot export` use the same autocomplete.
The handler re-checks the prefix on the resolved role, since autocomplete values
can be typed by hand.

*Alternative considered:* Discord's native role option. Rejected: its picker
lists every role in the server.

### Staff gating is a role check in the handler

Both new `/scene` subcommands and every `/plot` subcommand call the same check
the Claim/Reject buttons use (`isStoryteller` in `commands/scene.ts`), moved to
`services/roleGate.ts` so both command files share it. `/plot` could use
`setDefaultMemberPermissions`, but that is editable per server in Discord's UI
and would give the two commands different rules.

Web re-checks staff status on all three write endpoints (start, end, export):
`_plot_staff_requester` requires `requesterDiscordId` itself to be staff, so the
write token alone is not enough and test mode cannot stand in for a non-staff
actor. Reads need only the service token.

### The bot's own public message is the start and end marker

`/scene start` replies publicly ("Scene opened — Plot: Drowned-Court"). That
reply is a real message with an ID, and in a plain channel it becomes
`start_message_id`. Markers mention no one (`allowedMentions: { parse: [] }`),
so naming a plot role does not ping it.

In a thread, `start_message_id` is the thread's oldest message, fetched with
`messages.fetch({ after: '0', limit: 1 })`. The marker is still posted so
players see the scene is being recorded. If the oldest message cannot be read,
nothing is recorded: falling back to the marker would silently drop everything
before it.

Order at start: reply publicly, call web with the reply's ID, then edit the
reply to the outcome (opened, plot added, already open, or the error). If web
fails the reply is edited to say nothing was recorded.

Order at end: defer privately, which meets Discord's 3-second acknowledgment;
read the open scene from web; then post the public marker as a follow-up, whose
ID becomes `end_message_id`. The close call carries that `sceneId`, so a scene
that closes or is replaced after the lookup is never the wrong one closed. Web
also refuses (400) an `end_message_id` older than the scene's start.

*Alternative considered:* a public reply or public defer first, then the lookup.
Rejected: the marker's ID is fixed when it is created, so a scene opened between
the marker and the lookup would be closed at a point before it started.

### History needs Read Message History

Without that permission Discord answers a history request with an empty success,
which looks exactly like a scene nobody posted in. The bot therefore checks its
effective permission before reading and again after each page, and treats a
missing or unresolvable permission as a failed read: `/scene end` leaves the
scene open, `/plot export` marks the scene's text unavailable, and `/scene start`
in a thread records nothing.

### Participants are collected once, at end

At `/scene end` the bot pages channel history from `start_message_id` to the end
marker, 100 messages per request, counting messages per non-bot author, and
sends the result with the close call. The read stops at 5,000 messages and sets
`participants_truncated`; the scene still closes.

`display_name` is the member's server display name at close, stored so the
timeline and export do not need a member lookup per participant.

*Alternative considered:* a `messageCreate` listener that reports each poster.
Rejected: a web call per message, plus in-memory open-scene state that would
have to be rebuilt after every restart.

### Export goes through a dedicated endpoint, not `/api/wiki/page`

The bot reads each scene's messages, renders Markdown, and posts it to
`POST /api/plots/<role_id>/export`. That endpoint:

- creates a `WikiPage` with `status='draft'`, `category='plotlines'` (an
  existing wiki category), `source='plot-export'`, and stores its slug in
  `plots.wiki_slug`;
- on a later export, replaces `title` and `body_markdown` and leaves `status`
  alone;
- returns 423 without writing when the page is `sync_locked`.

`/api/wiki/page` is not reused because its `published` flag would flip a page
staff had published back to draft on every re-export, and omitting the flag
creates new pages as `active`, visible to players before staff have read them.

The slug is `plot-scenes-<name>`, derived once and then read from
`plots.wiki_slug`, so renaming the role does not orphan the page. It is not
`plot-<name>` because the Discord-to-wiki sync writes plotline pages under that
slug and upserts by slug alone: sharing it would let the sync replace the
exported body and publish the page.

Page layout: plot name as title; one section per scene, oldest first, with its
date, channel, participants and jump link, then the messages as
`**Display Name**: text`. Open scenes are read to the latest message and headed
"ongoing". A scene whose channel cannot be fetched keeps its heading and
metadata with "text unavailable", as does one whose history the bot may not
read.

A re-export replaces the body. Staff who edit the page by hand lock it; that is
what `sync_locked` already means for the Discord-to-wiki sync.

### The prefix is a live setting

`BOT_PLOT_ROLE_PREFIX` in `app_settings.py`, env fallback `PLOT_ROLE_PREFIX`,
default `Plot:`, delivered through the bot config payload into
`liveConfig.plotRolePrefix`, following
`BOT_CORRESPONDENCE_SCENE_REQUEST_CHANNEL_ID`. Changing an env var on the bot
means a commit to `home-automation`; a live setting does not.

Settings values are stored and served stripped, so a trailing space cannot
survive. The prefix is therefore matched without trailing whitespace (`Plot:`),
and a plot's display name is the rest of the role name, trimmed.

### API surface

All under the existing bot blueprint, with `require_bot_scope` and, for writes,
`require_replay_protection`:

| Method and path | Purpose |
|---|---|
| `POST /api/plot-scenes/start` | Open a scene or add plots to the open one. 201 created, 200 merged or unchanged. |
| `POST /api/plot-scenes/end` | Close the channel's open scene with participants. 404 when none is open, 409 when `sceneId` is not the open scene, 400 when the end is older than the start. |
| `GET /api/plot-scenes/open?channelId=` | The channel's open scene, or null. `/scene end` needs its start. |
| `GET /api/plots` | Plots with scene counts. |
| `GET /api/plots/<role_id>/scenes` | A plot's scenes, oldest first, with participants. |
| `POST /api/plots/<role_id>/export` | Create or update the plot's wiki page. 423 when locked. |

## Risks / Trade-offs

- [Staff forget `/scene end`, and an archived thread cannot take commands] →
  `/plot timeline` marks open scenes, export reads them to the latest message,
  and unarchiving the thread lets `/scene end` run. Auto-close is left out until
  it is clear how often this happens.
- [A long plot makes a very large wiki page] → `body_markdown` is `Text`, so it
  stores; the page may be slow to render. If it bites, split into a page per
  scene in a follow-up.
- [Out-of-character chatter and deleted messages] → the export is a draft for
  staff to edit. Deleted messages are simply absent, since text is read at
  export.
- [The Discord-to-wiki sync touches exported pages] → it deletes only
  `lore-<PC name>` slugs and writes plotlines as `plot-<name>`; the export's
  `plot-scenes-` prefix keeps the two apart.
- [Export of a large plot is slow] → the interaction is deferred, which allows
  15 minutes; the bot reports progress by editing its reply.
- [Proxied posts (Tupperbox-style webhooks) are bot messages] → participants
  and export skip bot messages, so a proxied IC post would be dropped. The
  server uses no proxy bot today; any proxying feature must first attribute
  webhook messages to the player who sent them.
- [The bot ships before web] → adapter calls fail with 404 and the commands
  report an error. Deploy order below prevents it.

## Migration Plan

1. Merge to `main`. CI deploys dev, then prod; the migration only creates
   tables, so the revision already serving is unaffected.
2. Set the prefix in Settings if `Plot:` is not wanted, and create plot roles.
3. Once web is live, bump the bot image pin in `home-automation`
   (`compose/bots/compose.yaml`) to the SHA `build-bot-image.yml` published; that
   repo's `scripts/reconcile.sh` applies it. Register the slash commands.
4. Rollback: revert the bot pin. Web needs no rollback; unused tables and
   endpoints are inert. Keep the tables and the migration revision on `main`:
   removing the revision stops other branches booting on shared dev, and
   downgrading deletes recorded scenes.
