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

### Blanks taken before go-live (#431)

The restart reuses night numbers 1–77, so a blank taken on the old game's
Night 76 or 77 (before Jan 4 at noon) cannot be told from the new game's Night
76 or 77 by number alone, and the generated schedule would have put its return
in 2028. Before the cutover, `next_night_after_downtime` therefore ignores the
old number and answers the new game's first release night: **Night 7** (Apr 5),
the first night after the first downtime. From the cutover on, new-game numbers
count as themselves (Night 1–6 → 7, 7–12 → 13).

The release night is worked out from the calendar at the moment of blanking
(`release_night_at`), never from the open play period's number: a period opened
a day early, or an old one left open, cannot move it. The night in effect is the
one containing that moment, or the latest to have started when it falls in
daytime or a downtime week; the dots return with the first night after the next
downtime after it. So a blank taken during a downtime week returns with the
night that ends that downtime (Apr 4 → Night 7). `blanked_at_night_number`
still records the period's number, and when it disagrees with the calendar's
night the server logs `background_blank_night_mismatch`. This applies to every
caller of `blank_character_background` (player, bot, staff, coterie). Blanks stored *before* this change keep
their old release number (read as a new-game night, so they return later,
never earlier). The archive step below removes such blanks only for
characters who are no longer active. For an **active** character it refuses:
it prints `NOT deleting`, deletes nothing with `--apply` and exits 1. Those
blanks stay and return about a year late unless the owner acts: re-stamp them
to release on Night 7, release them by hand, or accept the late return.

## Go-live runbook

All after merging PR #509. Step 4 (the bot) before **12 PM CT on Sunday,
December 27**, when the old bot makes its first old-cadence post; the rest
before **Monday, January 4 at 12 PM CT**.

1. **Check the backup.** Last night's Turso dump exists
   ([RUN_LOCAL_FROM_BACKUP.md](RUN_LOCAL_FROM_BACKUP.md)).
2. **Archive the old nights** with the production env, from `apps/web/`:
   ```bash
   python scripts/archive_previous_nights.py --out ~/mcbn-archive            # dry run
   python scripts/archive_previous_nights.py --out ~/mcbn-archive --apply
   ```
   - It zips `play_periods` and `character_background_blanks`, then deletes
     every play period and the outstanding blanks of characters not active.
     Each row is deleted only if it still matches the zip exactly (one
     statement per row), so an edit that lands while it runs keeps that row;
     the script names it and exits 1. Run it again to archive it. If the
     tables change before the deletes start, it deletes nothing.
   - If the dry run prints `NOT deleting`, a character meant to be off the
     roster is still active, and `--apply` deletes nothing. **Stop and ask the
     owner.** Don't retire the character or release the blank to get past it:
     retiring moves their Discord channels, and releasing gives the dots back.
   - Keep the zip outside the repository (staff drive). It and the dump are
     the only copies; there is no restore script.
   - Don't use the Periods page's import from the Sheets mirror afterwards: the
     mirror still lists the old periods and would bring them back.
   - On dev, do the same if dev should look right.
3. **Night 1's play period (Jan 4 – Jan 18).** With automatic period creation
   on (Settings: Auto-Create Periods, and the bot's `AUTO_PERIOD_CREATOR_ENABLED`),
   it is created on Jan 3 from the calendar; check the Periods page on Jan 3.
   With it off, create it by hand with those dates.
4. **Deploy the bot.** It takes several automated steps after the merge, each
   of which has to finish; check each rather than assuming how long it takes:
   1. CI on `main` passes, then the dev and production web deploys run.
   2. Confirm production web is on the merge commit and that
      `GET /api/calendar/state` reports `"restart": true`. The bot learns the
      restart from it, so bump the bot only after this.
   3. `build-bot-image.yml` publishes `ghcr.io/jkomg/lasombra-bot:<sha7>`.
   4. Bump the tag in home-automation `compose/bots/compose.yaml`; the
      reconciler applies it.
   5. Check `docker logs bots-lasombra-bot-1`, and that
      `data/passage-of-time-state.json` has `cutoverAt` and `"restart": true`
      after the first tick.

   If the state file doesn't show `"restart": true` by the morning of Dec 27,
   use the Settings fallback below.

### Bot posts before January 4

The bot running today follows its `PASSAGE_*` env cadence. With the production
env it posts a sunrise and a downtime on **Sun Dec 27** and a sunset ("This
night shall end in two weeks!") with location broadcasts on **Tue Dec 29**: a
night the new game doesn't have.

The owner chose to keep it quiet until January 4. The new bot does that
itself: `GET /api/calendar/state` reports `restart: true`, and the bot posts
nothing on the env cadence before the cutover (it remembers this across web
outages), then announces Night 1 at noon on January 4. (Only a bot whose very first
fetch fails falls back to the env cadence until a fetch succeeds.) Passage of time stays
**on** in Settings throughout.

If the new bot can't be deployed by Dec 27, switch passage of time off in
Settings as a stopgap, and **switch it back on before Jan 4 at 12 PM CT**:
while it is off the bot lets transitions pass unannounced, so if it is still
off at noon the Night 1 announcement is skipped.

### Play periods after go-live

Since the follow-up to PR #509, automatic period creation takes each night's
dates from the calendar while a cutover is set: a period runs from its night's
start date to the date the next entry begins. Nothing needs correcting by hand
at a downtime:

- Night 6: Mar 15 – Mar 29 (the downtime starts Mar 29).
- Night 7: Apr 5 – Apr 19, created Apr 4, the downtime's last day (the day
  before it opens, with the default one-day lead).
- Night 8: Apr 19 – May 3.

"The day before" is a Central date, whatever the server's clock zone. The
Settings default length and gap no longer apply while a cutover is set; the
lead days count back from the next night's start.

Automatic closing, while a cutover is set, looks only at the new game's
periods (those starting on or after Jan 4) and closes the oldest one whose end
date has passed, one per run, on the Central date: Night 1 closes on Jan 19
even though Night 2 opened on Jan 18. (It used to close only the
highest-numbered open period, which left each earlier night open.) The old
game's periods are never closed or reminded about by it, archived or not.

**The archive is still required before Jan 4.** Periods that start before the
cutover are skipped when choosing the next night, but they still count
elsewhere: the current night, claim reminders and the next night number go by
the highest night number, so an old Night 77 would win over the new Night 1.
And if an old period has the same label as a new one (labels carry no year),
creation stops with `label_taken_run_archive` until the archive runs.

Also:
- Check that automatic creation and closing are on in production: the Settings
  toggles (Auto-Create Periods, Auto-Close Periods) and the bot
  (`AUTO_PERIOD_CREATOR_ENABLED`, `AUTO_PERIOD_CLOSER_ENABLED`). The two Settings
  toggles are stored in the database. Only Auto-Create also has an environment
  default (`AUTO_CREATE_PERIODS_ENABLED`, which a Settings value overrides);
  `AUTO_CLOSE_PERIODS_ENABLED` set as an environment variable does nothing, so
  check the toggle itself. If they're off, staff create and close every period
  by hand, with the calendar's dates.
- The old game's Night 78 is never created automatically once this ships.
- A period staff create starting before Jan 4 counts as the old game's, even
  if it is numbered Night 1; give new-game periods their calendar start dates.

## What changes as soon as PR #509 ships

- The player calendar shows nothing current, with Night 1 ahead.
- A night opens at noon Central on its start date, for blank release too (it
  used to open at the server's UTC midnight, about 18 hours earlier).
- Before the archive runs, old outstanding blanks show release dates in
  2029–2030 (their old night numbers, read as new-game nights). Later, never
  earlier. The archive removes them for inactive characters only; active
  characters' blanks need the owner's decision (see above).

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
- Play periods and deadlines are unchanged staff controls. Automatic creation
  follows the calendar, and automatic closing takes the oldest expired period
  first (see above).
- `/xp test-passage` previews only the old cadence text.

## Rollback

- **Bot:** set the previous image tag in home-automation.
- **Web:** revert PR #509 (or set `cutover` to `null`), which brings back the
  hand-written calendar. If the archive has already run, the old periods are
  gone: re-insert them from the zip or the dump if they are needed.
