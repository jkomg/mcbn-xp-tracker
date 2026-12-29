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
never earlier). The roster clear (go-live step 2) runs first and deletes every
background and blank along with the characters, so none is left for the archive
step to refuse on. Without that clear, the archive step removes such blanks only
for characters who are no longer active: for an **active** character it
refuses, printing `NOT deleting`, deleting nothing with `--apply` and exiting 1.
Those blanks would then return about a year late unless the owner acts:
re-stamp them to release on Night 7, release them by hand, or accept the late
return.

## Go-live runbook

All after merging PR #509. Step 5 (the bot) before **12 PM CT on Sunday,
December 27**, when the old bot makes its first old-cadence post; the rest
before **Monday, January 4 at 12 PM CT**.

1. **Check the backup.** Last night's Turso dump exists
   ([RUN_LOCAL_FROM_BACKUP.md](RUN_LOCAL_FROM_BACKUP.md)).
2. **Clear the roster (#623).** The owner runs it, with the production env,
   from `apps/web/`, **before** archiving the nights (step 3) and before anyone
   is approved for the new game (an approval made first would be counted as one
   of the characters to clear). Don't retire anyone first: retiring queues
   Discord channel moves, and this script never touches Discord.
   1. Check last night's Turso dump exists (step 1). With the zip, it is the
      only copy.
   2. Run it **after the web deploy that carries it has applied its migrations**:
      the script never creates or migrates a schema. If the database is behind
      (or a table or column is missing) it prints `REFUSED: the database schema is
      not the one this script expects ...` and changes nothing; deploy, then run
      it again.
   3. Dry run. It opens the database read-only (SQLite) or issues only reads
      (Turso), writes no file and changes nothing, so the first run on
      production is safe and can be repeated:
      ```bash
      python scripts/clear_roster.py --out ~/mcbn-archive
      ```
      Read all of it. The first line names the database: make sure it is
      production. The list holds **every** character, retired ones too, with a
      flag on any that look like an SPC (`SPC`, or `SPC? (no player linked)`) or
      new (`NEW`, added in the last 14 days). Everything on the list is deleted.
      Then it counts the rows deleted per table, split into a character's own,
      AMBIGUOUS (the name fits several characters that differ only by capitals,
      so by the app's rule it is nobody's) and ORPHANED (the name matches no
      character: left behind by one deleted earlier). All three are deleted. It
      also shows what is kept and what is on neither list. Write down the
      character count.
   4. **Drafts linked to a character: a choice.** The owner's rule is to keep
      every unapproved draft (`draft`, `submitted`, `revision_requested`,
      `sheet_review`). One that is linked to a roster character (for example a
      sheet import awaiting review) points at the character by foreign key, so
      it cannot stay as it is. If there are any, the dry run prints `DECISION
      NEEDED`, lists them and gives the two choices, and `--apply` **refuses,
      writing nothing**, until one is given. Ask the owner (the answer is
      being asked on #528) and add it to the apply command:
      - `--linked-drafts delete`: delete those drafts with the roster.
      - `--linked-drafts detach`: keep them and clear their link to the
        character. The zip also holds them as they were. Detach keeps a
        draft's **content, not its place**. Approving a detached **sheet
        import** only marks it approved, so it creates no character and links to
        none (tested through the real staff approve route), and staff should
        have the player import again once the new character exists. Approving a
        detached **creator draft** makes (or finds) a roster character by name
        (read from the code, `cc_admin.py` at `fcf98242`; not tested).
      With none linked, the option is not needed. Approved drafts, and denied or
      superseded ones linked to a character, are deleted either way.
   5. Apply, typing the count from the dry run in place of `N`. Run **only
      one** of these. The dry run's last lines print the right ones with the
      count filled in.

      No keep-list draft is linked (the dry run showed no `DECISION NEEDED`):
      ```bash
      python scripts/clear_roster.py --out ~/mcbn-archive --apply --expect-characters N
      ```
      Linked drafts, owner chose to delete them:
      ```bash
      python scripts/clear_roster.py --out ~/mcbn-archive --apply --expect-characters N --linked-drafts delete
      ```
      Linked drafts, owner chose to keep them detached:
      ```bash
      python scripts/clear_roster.py --out ~/mcbn-archive --apply --expect-characters N --linked-drafts detach
      ```
      It creates the `~/mcbn-archive` directory if it is missing (the dry run
      writes nothing, not even that), and writes `clear-roster-<time>.zip`
      (never over an earlier one: a clash gets `-2`, `-3`), reads it back and checks it, takes
      the database's write lock, checks the rows still match the zip exactly,
      then deletes everything in one transaction. If the count is wrong, a row
      (or a draft's link) changed in between (someone added a character or a claim), or the zip
      does not check out, it prints `REFUSED` and deletes nothing: run the dry
      run again. If anything fails part-way, everything is rolled back. If it
      says the final commit's result is `UNKNOWN`, run the dry run: it shows
      what is left.
   6. Run the dry run once more: it should say `CHARACTERS TO DELETE: 0`.
      `--apply --expect-characters 0` again is safe and deletes nothing.
   7. **Keep the zip** outside the repository (staff drive), with the dump.
      Each `<table>.json` is every deleted row, whole; `manifest.json` has the
      counts deleted and a count for every table left untouched. There is no
      restore script. If it was a mistake, restore from the dump
      ([RUN_LOCAL_FROM_BACKUP.md](RUN_LOCAL_FROM_BACKUP.md)), or put the rows
      back by hand (parents first: characters, coteries,
      character_backgrounds).

   What it deletes: characters in any status and, with them, claims, spends,
   ledger entries, backgrounds and blanks, wish list, coteries with their
   members, invitations and advantages, boons, contact threads and messages,
   scene requests, and the approved drafts (plus any denied or superseded one
   linked to a roster character). What it keeps by the owner's ruling: play
   periods, settings, creation restrictions, the audit log, wiki pages, plots
   and scenes, Discord stats, and every unapproved draft (`draft`, `submitted`,
   `revision_requested`, `sheet_review`; those linked to a character are
   deleted or detached as chosen in sub-step 4 above) and any unlinked denied or
   superseded one. Anything else (rumors, retirement jobs,
   sync and log tables) is left alone and counted in the dry run.

   **Tested** (against a scratch SQLite file and the fake Turso server in
   `tests/fake_turso.py`, with foreign keys enforced): every table deleted and
   every other table untouched; the zip's contents; the count, zip and
   concurrent-edit refusals; rollback on a failure part-way; the write lock;
   a second run; a new character with a deleted name starting clean; a pending
   retirement job and a rumor surviving unchanged; a dry run leaving the
   database file byte-for-byte identical and refusing a behind schema; the
   linked-draft choice (refusal without it, delete, detach, rollback, and the
   choice checked again under the lock); a detached sheet import, approved
   through the real staff route (SQLite only), being marked approved with no
   character created or linked; the zip never overwriting an earlier one; the
   output directory being created.
   The real libsql server's `BEGIN IMMEDIATE` is **not** tested: only the fake
   server's version of it, which is SQLite underneath. Treat the first dry run
   on production as the check that it can reach and read the database.

   **Read from the code, not tested** (code as of `fcf98242`; re-check if it has
   changed since):
   - **Discord is untouched.** Old cubby channels and forum threads stay. The
     bot's cubby sync only reads the roster and never writes one from
     Discord, so an empty roster gives it nothing to check. Commands that need a
     character answer that none is found, and the wiki sync skips its PC tracker
     step. Wiki pages stay.
   - **Nothing refills the roster.** The Sheets mirror is written from the
     database and never read back (the nightly reconcile only appends database
     rows missing from Sheets), and nothing imports at startup. A character
     appears only by an approved draft, the staff add-character form or API, or
     `migrate_sheets_to_db.py` run by hand.
   - **Pending retirement jobs keep working.** The bot works from the job's own
     name and cubby channel, not the roster, so clearing breaks none of them
     (the unchanged-row test shows the script leaves them alone; that the bot
     still finishes them is read from the code). Finish or resolve any the dry
     run counts before go-live: a new character given the name of a retired
     one would pick up that name's unfinished job.
   - **Rumors** keep the requester's name as plain text; a pending one would
     still post if approved.
   - The old Sheets rows stay in the mirror (append-only).
3. **Archive the old nights** with the production env, from `apps/web/`:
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
   - Clearing the roster (step 2) comes first on purpose: it deletes every
     background and blank with the characters, so none can belong to an active
     character and the archive has nothing to refuse. If the dry run still
     prints `NOT deleting`, a character was added or approved after step 2, or
     step 2 was skipped. `--apply` deletes nothing then. Run step 2 again, and
     **ask the owner** if it persists. Don't retire the character or release
     the blank to get past it: retiring moves their Discord channels, and
     releasing gives the dots back.
   - Keep the zip outside the repository (staff drive). It and the dump are
     the only copies; there is no restore script.
   - Don't use the Periods page's import from the Sheets mirror afterwards: the
     mirror still lists the old periods and would bring them back.
   - On dev, do the same if dev should look right.
4. **Night 1's play period (Jan 4 – Jan 18).** With automatic period creation
   on (Settings: Auto-Create Periods, and the bot's `AUTO_PERIOD_CREATOR_ENABLED`),
   it is created on Jan 3 from the calendar; check the Periods page on Jan 3.
   With it off, create it by hand with those dates.
5. **Deploy the bot.** It takes several automated steps after the merge, each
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
