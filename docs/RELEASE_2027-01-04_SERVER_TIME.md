# Release 2027-01-04: Server Time, a new game at Night 1 (#501, PR #509)

From Monday, January 4, 2027 at 12 PM Central, the game runs on one schedule
owned by the web app, and a new game starts at Night 1. The old hand-written
calendar (Nights 1–77) is set aside.

## The schedule

- A session (one IC night) runs Monday 12 PM CT to the second Sunday 12 PM CT,
  then daytime until the next Monday noon.
- Six sessions make a story; a downtime week follows (Monday noon to Monday
  noon). Four stories make a chronicle. No end date.
- Configured in `packages/rules/server_calendar.json` (see
  `packages/rules/README.md`): cutover `2027-01-04`, `first_night` 1,
  `restart: true`.

| | Starts (12 PM CT) | Ends / daytime until |
|---|---|---|
| Night 1 | Mon Jan 4 | Sun Jan 17 / Mon Jan 18 |
| Night 2 | Mon Jan 18 | Sun Jan 31 / Mon Feb 1 |
| Night 6 | Mon Mar 15 | Sun Mar 28 / Mon Mar 29 |
| Downtime | Mon Mar 29 | Mon Apr 5 |
| Night 7 (story 2) | Mon Apr 5 | Sun Apr 18 / Mon Apr 19 |

A background blanked on a night returns at noon on the first night of the next
story (Nights 1–6 → Night 7).

## Go-live runbook

All after merging PR #509 and before **Monday, January 4 at 12 PM CT**.

1. **Check the backup.** Last night's Turso dump exists
   ([RUN_LOCAL_FROM_BACKUP.md](RUN_LOCAL_FROM_BACKUP.md)).
2. **Archive the old nights** with the production env, from `apps/web/`:
   ```bash
   python scripts/archive_previous_nights.py --out ~/mcbn-archive            # dry run
   python scripts/archive_previous_nights.py --out ~/mcbn-archive --apply
   ```
   - It zips `play_periods` and `character_background_blanks`, then deletes
     every play period and the outstanding blanks of characters not active.
     It deletes only what it zipped, and nothing if those tables change while
     it runs.
   - If the dry run prints `NOT deleting`, those characters are still active:
     retire them (or release the blanks) and run it again.
   - Keep the zip outside the repository (staff drive). It and the dump are
     the only copies; there is no restore script.
   - Don't use the Periods page's import from the Sheets mirror afterwards: the
     mirror still lists the old periods and would bring them back.
   - On dev, do the same if dev should look right.
3. **Create the Night 1 period by hand:** start Jan 4, end Jan 18.
4. **Deploy the bot.** Merging builds `ghcr.io/jkomg/lasombra-bot:<sha7>`
   (`build-bot-image.yml`). Bump the tag in home-automation
   `compose/bots/compose.yaml`; the reconciler applies it. Check
   `docker logs bots-lasombra-bot-1`, and that
   `data/passage-of-time-state.json` gains `cutoverAt` after the first tick.

### Bot posts before January 4

Until January 4 the bot, old or new, follows its `PASSAGE_*` env cadence. With
the production env it posts a sunrise and a downtime on **Sun Dec 27** and a
sunset ("This night shall end in two weeks!") with location broadcasts on
**Tue Dec 29**: a night the new game doesn't have. To keep it quiet, switch
passage of time off in Settings, and **switch it back on before Jan 4 at 12 PM
CT**: while it is off the bot lets transitions pass unannounced, so if it is
still off at noon the Night 1 announcement is skipped.

### Play periods after go-live

Automatic period creation repeats the last period's length and gap. Within a
story that matches (14 days), but not across a downtime:

- It would create Night 7 as Mar 29 – Apr 12. Create Night 7 by hand
  (Apr 5 – Apr 19) before Mar 28, when auto-creation would fire.
- After a corrected Night 7 it repeats the 7-day gap, so check Night 8 is
  Apr 19 – May 3.
- The same applies at every story boundary.

## What changes as soon as PR #509 ships

- The player calendar shows nothing current, with Night 1 ahead.
- A night opens at noon Central on its start date, for blank release too (it
  used to open at the server's UTC midnight, about 18 hours earlier).
- Before the archive runs, old outstanding blanks show release dates in
  2029–2030 (their old night numbers, read as new-game nights). Later, never
  earlier. The archive removes them.

## Bot behaviour from the cutover

See [BOT.md](BOT.md#passageoftimeservice): new night on Monday noon (with
sunrise for the previous night; none for Night 1), session end and daytime on
Sunday noon, downtime after the sixth session. The night key for `/weather`
and ephemeral rumors follows the schedule; while it is unknown (just after a
restart, or past the next night's start until a successful fetch), rumor
expiry waits and new ephemeral rumors are refused with "try again in a
minute".

## Not in this release

- Scene and hunting rules are announced, not enforced. The owner chose not to
  file the enforcement follow-up for now.
- Play periods, deadlines and their automatic creation and closing are
  unchanged staff controls (see above).
- `/xp test-passage` previews only the old cadence text.

## Rollback

- **Bot:** set the previous image tag in home-automation.
- **Web:** revert PR #509 (or set `cutover` to `null`), which brings back the
  hand-written calendar. If the archive has already run, the old periods are
  gone: re-insert them from the zip or the dump if they are needed.
