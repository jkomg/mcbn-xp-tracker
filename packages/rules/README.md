# Rules Package

Shared rule artifacts used by both `apps/web` and `apps/bot`.

## Files

- `xp_costs.json`: canonical XP spend formula definitions.
  `Ingrained Discipline power` (#530) costs its level × 5, levels 1-3.
- `clan_disciplines.json`: in-clan Disciplines by clan, for pricing Starting XP purchases.
- `background_nicknames.json`: the main advantages that need a nickname, and who can
  provide backgrounds. Read by the creator (`backgroundOwners.ts`) and by
  `apps/web/app/background_owners.py`.
- `background_stories.json`: which backgrounds and flaws need a write-up in the
  character creator, and the questions to ask (#494). Read by the creator and by
  `apps/web/app/cc_background_stories.py`, which refuses a submission with any missing.
- `merit_flaw_details.json`: the merits and flaws that need a short player-written
  detail (Folkloric Bane, Grief Phobia, ...), each with the question the creator
  asks, plus the length limit and the characters stripped from a detail wherever
  it is shown (#482). Read by the creator (`MeritFlawDetail.ts`) and by
  `apps/web/app/cc_merit_detail.py`, which refuses a submission with one missing.
  Four of its items are a choice from a list, not free text (Inherited Bane,
  Baneful Blood, Clan Curse: a clan; Discipline Affinity: a Discipline). The
  creator offers a picker for each (#538); the server only checks that the
  detail is present and cleans it, so older free text keeps working.
  An item may carry `background: true` when the creator keeps it under the sheet's
  backgrounds rather than merits (a Starting XP purchase of it is rebuilt there).
- `merit_restrictions.json`: the default ban/cap/flag restrictions on merits and
  flaws at character creation (#485): Object of Power capped at 2 dots, every
  item in the catalogue's Cult category flagged for staff. Read by the creator
  (`meritRestrictions.ts`) and by `apps/web/app/cc_merit_restrictions.py`. Staff
  override or lift a default in CC Admin; no database row is needed for it to apply.
  Its `cult_loresheets` are the loresheets, by catalogue id, that staff are asked to check
  like a flagged merit (`apps/web/app/restriction_check.py`).
- `influence_spheres.json`: the influence spheres for Allies, Contacts and Influence,
  each with what one to five dots can do.
- `server_calendar.json`: Server Time (#501).
  - A session (one IC night) runs from Monday noon Central to the second Sunday noon,
    then daytime until the next Monday noon.
  - Six sessions make a story. A downtime week follows, Monday noon to Monday noon.
    Four stories make a chronicle.
  - Read only by `apps/web/app/game_calendar.py`. The bot asks `GET /api/calendar/state`
    and keeps no schedule of its own.
  - `cutover` is Monday 2027-01-04, a restart at Night 1, session 1, story 1
    (`{"start": "2027-01-04", "first_night": 1, "session_in_story": 1, "story_in_chronicle": 1, "restart": true}`).
    Change it in a PR. `start` must be a Monday.
  - `restart: true` starts a new game: the hand-written calendar in
    `game_calendar.py` (Nights 1–77) is set aside, and numbering starts at
    `first_night`. Old play periods must be archived and removed first
    (`apps/web/scripts/archive_previous_nights.py`).
  - Without `restart`, the hand-written calendar applies up to the cutover and
    numbering continues: `first_night` must come after the last hand-written
    night that begins before it, and a hand-written night still running at the
    cutover is cut short there. With `cutover` null, the hand-written calendar
    is all there is, and it ends at Night 77 (2027-01-10).
  - From the cutover on, the bot posts the web schedule's transitions instead of its
    `PASSAGE_*` env cadence.

## Usage

- Web: loaded by `apps/web/app/xp_rules.py`
- Bot: loaded by `apps/bot/src/xpRules.ts`
