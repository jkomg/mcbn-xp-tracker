## Why

Storytellers run plot scenes in character in Discord, and nothing records which
channel or thread held which scene of which plot. Reconstructing a plot's
history for the wiki means scrolling Discord and remembering where things
happened. The bot's only scene feature today is the player-facing
`/scene request` queue, which stops at "an ST claimed it" and knows nothing
about the scene that follows.

## What Changes

- A plot is a Discord role whose name starts with a configurable prefix
  (default `Plot:`), e.g. `Plot: Drowned-Court`. New plot = new role; there is
  no hardcoded list.
- New staff-only `/scene start` opens a scene in the current channel or thread
  under one or more plots. New staff-only `/scene end` closes it. Both are
  subcommands of the existing `/scene` command, beside the player-facing
  `/scene request`, which is unchanged.
- A scene is bounded by a start and an end message. Nothing is tagged per post,
  and the bot does nothing between start and end.
- At `/scene end` the bot reads the channel history once and records the
  distinct participants.
- New staff-only `/plot` command: `list` (plots and scene counts), `timeline`
  (a plot's scenes in order with jump links, participants and status), and
  `export` (writes the plot's scenes, with message text, to a draft wiki page).
- The web app is the system of record: new tables for plots, plot scenes and
  participants, with an Alembic migration, and new bot-facing API endpoints.
- New setting for the plot role prefix, editable from Settings like other bot
  settings.

Not in this change: opening scenes by pinging a plot role, linking a claimed
`/scene request` to the scene it led to, a web page for browsing plot scenes,
and closing forgotten scenes automatically.

## Capabilities

### New Capabilities

- `plot-scenes`: staff record in-character scenes against plots, see a plot's
  scenes in order, and export a plot to a draft wiki page.

### Modified Capabilities

None. `openspec/specs/` has no main specs yet, and `/scene request` behaviour
does not change.

## Impact

- **`apps/web`**: new models in `app/db.py` and a migration (additive, no
  existing table touched); new endpoints in `app/blueprints/api.py`; a new
  setting in `app/app_settings.py` and `app/blueprints/settings.py`, carried in
  the bot config payload; draft pages written to the existing `wiki_pages`
  table.
- **`apps/bot`**: `/scene` gains two subcommands; new `/plot` command; new
  adapter methods; the prefix joins `liveConfig`. No new gateway intents:
  `GuildMessages` and `MessageContent` are already on.
- **Docs**: `docs/API_ENDPOINTS.md`, a release note, `CHANGELOG.md`.
- **Deploy**: web ships through the normal CI chain. The bot needs its image
  pin bumped in `home-automation` after the web change is live, and the new
  slash commands registered.
