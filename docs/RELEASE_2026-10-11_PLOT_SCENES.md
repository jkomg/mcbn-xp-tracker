# Release: Plot Scene Tracking — 2026-10-11

## Summary

Storytellers can record which in-character Discord scenes belong to which plot, see a plot's scenes in order, and export a plot to a draft wiki page. A plot is a Discord role named with a prefix (`Plot: Drowned-Court`); a scene is everything posted in one channel or thread between `/scene start` and `/scene end`.

Everything here is staff-only. The player-facing `/scene request` is unchanged.

---

## Staff Features

### Plots are roles

Create a role whose name starts with `Plot:` and it is a plot. There is nothing else to register. Renaming the role keeps its scenes, because the role ID is the identity. Deleting the role keeps them too; `/plot list` shows such plots under **Role deleted**.

The role is only a name. Pinging it does nothing, and the bot never pings it.

### `/scene start`

Options: `plot` (required), `plot2`, `plot3`, each an autocomplete over the plot roles.

- Opens a scene in the current channel or thread and posts a visible **Scene opened** marker.
- In a plain channel the scene starts at that marker. In a thread it starts at the thread's first message, wherever the command was run. If the bot cannot read that message, nothing is recorded.
- A channel or thread holds one open scene. Running `/scene start` again with a different plot adds that plot to the open scene; with the same plot it changes nothing.

### `/scene end`

Acknowledges privately, looks up the open scene, then posts a public marker and reads its history. On success that marker becomes **Scene closed**, and everyone who posted is recorded (bots excluded) with their message counts. If another scene replaces the one already looked up, the replacement stays open. A replacement that happened before the lookup is the scene the command binds.

The bot needs **Read Message History** in the channel. If the permission is missing before reading, the scene stays open and only the invoker is told. If history access fails after the public marker was posted, the scene stays open and that marker reports the failure.

The read stops at 5,000 messages. A longer scene still closes; the participant list is flagged as possibly incomplete.

The bot does nothing between start and end, so a restart or redeploy mid-scene loses nothing.

### `/plot list`, `/plot timeline`, `/plot export`

- **`list`**: every plot role with its scene count, including plots with none yet.
- **`timeline <plot>`**: the plot's scenes oldest first, each with its date, channel, open/closed status, a jump link, and participants.
- **`export <plot>`**: reads each scene's messages from Discord and writes them to a wiki page, one section per scene. Text only; attachments and embeds are left out.

### The exported wiki page

- The first export creates a **draft** page (staff-only) in the **Plotlines** category. Publish it from the wiki when it is ready.
- Exporting again replaces the page body with the current scenes and leaves its draft or published status alone.
- **Lock the page** to protect hand edits: a locked page is not changed, and the bot says to unlock it.
- A scene that is still open is exported up to its latest message and headed "ongoing". A scene whose channel has been deleted, or whose history the bot may not read, keeps its date and participants, marked "text unavailable". That applies to a re-export too: it replaces text exported earlier, so check the bot's permissions first.

### Settings

New setting **Plot Scenes: plot role prefix** (`BOT_PLOT_ROLE_PREFIX` / env `PLOT_ROLE_PREFIX`, default `Plot:`) under Settings → Bot → Channel IDs. It takes effect at the bot's next config sync, with no restart. Trailing spaces are ignored, so `Plot:` matches `Plot: Drowned-Court`.

`/scene start`, `/scene end` and each `/plot` subcommand have kill switches on the Settings page like every other command.

---

## Known limitations

- **A forgotten scene stays open.** Nothing closes it automatically. `/plot timeline` marks open scenes, and an archived thread must be unarchived before `/scene end` can run in it.
- **A scene's messages are not stored.** Text is read from Discord at export, so messages deleted before an export are simply absent.
- **Re-export overwrites the page body.** Lock the page first if it has been edited by hand.
- A thread without **Read Message History** cannot add plots to an already open scene, because the start command checks history before opening or merging.
- Claimed `/scene request` entries are not linked to the scene they led to.

---

## API

Six new endpoints, documented in `docs/API_ENDPOINTS.md`:

- `POST /api/plot-scenes/start` — open a scene, or add plots to the open one
- `GET /api/plot-scenes/open` — the channel's open scene, if any
- `POST /api/plot-scenes/end` — close it and record participants
- `GET /api/plots` — plots with scene counts
- `GET /api/plots/{role_id}/scenes` — a plot's scenes, oldest first
- `POST /api/plots/{role_id}/export` — create or update the plot's wiki page

`GET /api/bot-config` gains `plotRolePrefix`.

## Database

Four new tables (`apps/web/app/db.py`): `plots`, `plot_scenes`, `plot_scene_plots`, `plot_scene_participants`. Migration `5d7e9a1c3b42` only creates tables and skips any that already exist. A partial unique index on `plot_scenes (channel_id) WHERE status = 'open'` is what enforces one open scene per channel.

These tables are not mirrored to Google Sheets, matching `scene_requests` and `rumors`.

## Wiki sync

The Discord-to-wiki sync does not touch exported pages. It writes plotline pages as `plot-<name>` and deletes only `lore-<PC name>` slugs; exports use `plot-scenes-<name>` so the two cannot collide.

## Deploy

1. Merge to `main`. CI deploys web to dev, then prod. The migration is additive, so the revision already serving is unaffected.
2. Bump the bot image pin in `home-automation` (`compose/bots/compose.yaml`) to the SHA `build-bot-image.yml` published, and let that repo's `scripts/reconcile.sh` apply it. Web must be live first, or the new commands report an API error.
3. Check that `/scene start`, `/scene end` and `/plot` appear in Discord, and that `/scene request` and the other commands are still there. Command registration replaces the whole scope.
4. Create the plot roles.

## Rollback

Revert the bot image pin. Web needs no rollback: the tables and endpoints are inert when unused. Keep the four tables and migration `5d7e9a1c3b42` on `main`. Reverting web in a way that removes the revision stops other branches booting on shared dev, and `flask db downgrade` deletes recorded scenes.
