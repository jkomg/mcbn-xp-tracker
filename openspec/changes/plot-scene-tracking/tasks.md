## Ownership

Annotated per `docs/CODEX_TASK_BRIEF.md`. Group 1 carries the schema and the
migration and stays with the session holding the context; `AGENTS.md` names
migrations as not-delegated. Groups 3 to 5 are bounded bot work and are
delegable once group 2 has landed.

Groups are ordered 1 → 2 → 3 → 4 → 5 → 6.

## 1. Schema

*Seam: `apps/web` Python. Owner: primary session.*

- [x] 1.1 Add `Plot`, `PlotScene`, `PlotScenePlot` and `PlotSceneParticipant`
      to `apps/web/app/db.py` with the columns in `design.md` (Tables),
      including the partial unique index on `plot_scenes (channel_id) WHERE
      status = 'open'`. Verify: a test inserting two open scenes for one channel
      raises `IntegrityError`, and an open plus a closed scene does not.
- [x] 1.2 Write the migration by hand with a `_table_exists` guard per table and
      a `downgrade()` that drops all four. Verify: `flask db upgrade` succeeds
      on a database built by `db.create_all()` and on one that predates the
      models, and `flask db downgrade` then `upgrade` round-trips.
- [x] 1.3 Confirm `flask db migrate` proposes nothing further after 1.2.
      Verify: the generated revision is empty, then delete it.

## 2. Web API and setting

*Seam: `apps/web` Python. Owner: primary session.*

- [x] 2.1 `POST /api/plot-scenes/start`: upsert plots by `role_id`, refreshing
      `name`; insert the scene; on the unique-index failure re-read the open
      scene and add the plots. Verify with tests in
      `apps/web/tests/test_plot_scenes_api.py`: new scene returns 201; a second
      start with a new plot returns 200 and adds it without changing
      `start_message_id`; a second start with the same plot changes nothing; a
      renamed role keeps its scenes.
- [x] 2.2 `POST /api/plot-scenes/end`: close the channel's open scene, store
      `end_message_id`, participants and `participants_truncated`. Verify with
      tests: closes and stores participants; 404 when none is open; a closed
      scene's channel can be started again.
- [x] 2.3 `GET /api/plots` and `GET /api/plots/<role_id>/scenes`. Verify with
      tests: counts are right for a scene under two plots; scenes come back
      oldest first with participants; an unknown role returns an empty list, not
      a 404.
- [x] 2.4 `POST /api/plots/<role_id>/export`: create the draft `WikiPage`
      (`category='plotlines'`, `source='plot-export'`) and store `plots.wiki_slug`;
      on update replace title and body and leave `status`; 423 when
      `sync_locked`. Verify with tests: first export creates a draft; a page
      staff set to `active` stays `active` after re-export; a locked page is
      unchanged and returns 423; a renamed plot updates the same page.
- [x] 2.5 Give every new write endpoint `require_bot_scope('write')`,
      `require_replay_protection` and a rate limit, and every read
      `require_bot_scope('read')`. Verify: a test per endpoint that a request
      without the service token is refused.
- [x] 2.6 Add `BOT_PLOT_ROLE_PREFIX` to `app_settings.py`, the Settings page
      (`blueprints/settings.py`, with its "used by" text), and the bot config
      payload map in `blueprints/api.py` as `plotRolePrefix`. Verify: a test
      that the config payload carries the default `Plot:` and an overridden
      value, and the setting appears and saves on the Settings page locally.
- [x] 2.7 Confirm the wiki renders a `plotlines` category and that a draft page is
      hidden from a non-staff session. Verify: load `/wiki/category/plotlines` and
      the draft page as staff and as a player on a local instance.
- [x] 2.8 Document the six endpoints in `docs/API_ENDPOINTS.md`. Verify: each
      has method, path, body, responses and error codes matching the tests.
- [x] 2.9 Run `cd apps/web && pytest -q && ruff check app tests`. Verify: both
      pass.

## 3. Bot: `/scene start` and `/scene end`

*Seam: `apps/bot` TypeScript. Owner: delegable after group 2.*

- [x] 3.1 Add `plotRolePrefix` to `config.ts` (env `PLOT_ROLE_PREFIX`, default
      `Plot:`), `liveConfig.ts` and `configSyncWorker.ts`. Verify: a unit test
      that a synced value replaces the default and an absent one falls back.
- [x] 3.2 Move `isStoryteller` from `commands/scene.ts` to
      `services/roleGate.ts` and use it from both places. Verify: existing
      `scene.test.ts` still passes.
- [x] 3.3 Add adapter methods for the six endpoints in `services/adapter.ts`,
      with result types. Verify: unit tests for the 201, 200, 404 and 423
      mappings.
- [x] 3.4 Add a shared plot autocomplete: cached guild roles whose names start
      with the prefix, value = role ID. Verify: a unit test that roles without
      the prefix are never offered.
- [x] 3.5 Add `/scene start` with `plot`, `plot2`, `plot3`: staff check;
      re-check the prefix on each resolved role; public marker reply with no
      mentions; in a thread fetch the oldest message as the start; call start;
      edit the reply to the outcome. Verify with tests: a non-staff member is
      refused; a non-plot role is refused; a thread uses the oldest message ID
      and a channel uses the reply ID; a web failure edits the reply to say
      nothing was recorded.
- [x] 3.6 Add `/scene end`: staff check; post the marker; page history from the
      start to the marker counting messages per non-bot author, stopping at
      5,000; call end; report participant count and any truncation. Verify with
      tests: bots are excluded; counts are per author; the cap sets the
      truncated flag; no open scene gives the "nothing open here" reply.
- [x] 3.7 Update the `/scene` description, since it no longer only requests a
      scene with an SPC. Verify: `/scene request` tests are unchanged and pass.

## 4. Bot: `/plot list` and `/plot timeline`

*Seam: `apps/bot` TypeScript. Owner: delegable after group 2.*

- [x] 4.1 Add `commands/plot.ts` with the staff check on every subcommand and
      register it where commands are loaded. Verify: a non-staff member is
      refused on each subcommand.
- [x] 4.2 `/plot list`: guild plot roles joined to counts from `GET /api/plots`,
      with plots whose role is gone listed separately. Verify with tests: a
      role with no scenes shows a count of 0; a plot with a deleted role is
      shown as such.
- [x] 4.3 `/plot timeline`: scenes oldest first with jump link, status, dates
      and participants, paginated to stay inside embed limits. Verify with
      tests: ordering; an open scene is marked open; a plot with no scenes gets
      the empty message; a long timeline splits without exceeding 4,096
      characters per embed.

## 5. Bot: `/plot export`

*Seam: `apps/bot` TypeScript. Owner: delegable after group 4.*

- [x] 5.1 Read each scene's messages from start to end (to latest for an open
      scene) and render the page described in `design.md`. Verify with tests on
      fixture messages: sections are oldest first; an open scene is headed
      ongoing; an unreadable channel yields "text unavailable" with metadata
      kept; bot messages are omitted.
- [x] 5.2 Post to the export endpoint and reply with the wiki link, the locked
      message on 423, and progress edits during a long read. Verify with tests:
      the created and updated replies carry the link; 423 gives the unlock
      message.
- [x] 5.3 Confirm `scripts/discord-wiki-sync.ts` does not delete or overwrite
      pages with `source='plot-export'`. Verify: read its stale-page step and
      the tombstone path, and note the result in the release note.
- [x] 5.4 Run `cd apps/bot && npm run check`. Verify: it passes.

## 6. Integration and release

- [ ] 6.1 On the dev guild against dev web (`docs/RUN_BOT_DEV.md`), run the
      whole flow: create a `Plot: Test` role, start in a channel and in a
      thread, add a second plot, end, list, timeline, export, publish the page,
      re-export, lock and re-export. Verify: each step matches its spec
      scenario.
- [ ] 6.2 Restart the dev bot between a start and an end. Verify: the scene
      closes with participants from its whole span.
- [ ] 6.3 Check which scope the dev and prod command registrations use before
      registering, since the PUT replaces the whole scope. Verify: after
      registering, `/scene request` and every existing command are still
      present.
- [x] 6.4 Write `docs/RELEASE_<date>_PLOT_SCENES.md`, add the `CHANGELOG.md`
      entry, and point the "latest release notes" line in `CLAUDE.md` at it.
      Verify: the release note states deploy order and rollback from
      `design.md`.

## Workflow follow-up

- After web is live on prod, bump the bot image pin in `home-automation`
  (`compose/bots/compose.yaml`) to the SHA `build-bot-image.yml` published; its
  `scripts/reconcile.sh` applies it.
- Archive this change once the bot is running the new image.
