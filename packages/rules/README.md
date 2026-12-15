# Rules Package

Shared rule artifacts used by both `apps/web` and `apps/bot`.

## Files

- `xp_costs.json`: canonical XP spend formula definitions.
- `clan_disciplines.json`: in-clan Disciplines by clan, for pricing Starting XP purchases.
- `background_stories.json`: which backgrounds and flaws need a write-up in the
  character creator, and the questions to ask (#494). Read by the creator and by
  `apps/web/app/cc_background_stories.py`, which refuses a submission with any missing.
- `influence_spheres.json`: the influence spheres for Allies, Contacts and Influence,
  each with what one to five dots can do.
- `server_calendar.json`: Server Time (#501).
  - A session (one IC night) runs from Monday noon Central to the second Sunday noon,
    then daytime until the next Monday noon.
  - Six sessions make a story. A downtime week follows, Monday noon to Monday noon.
    Four stories make a chronicle.
  - Read only by `apps/web/app/game_calendar.py`. The bot asks `GET /api/calendar/state`
    and keeps no schedule of its own.
  - `cutover` is Monday 2027-01-04: Night 78, session 1, story 1
    (`{"start": "2027-01-04", "first_night": 78, "session_in_story": 1, "story_in_chronicle": 1}`).
    Before it, the hand-written calendar in `game_calendar.py` applies. Set to
    `null`, that calendar is all there is, and it ends at Night 77 (2027-01-10).
    Change it in a PR.
    `start` must be a Monday. `first_night` must come after the last hand-written
    night that begins before it. A hand-written night still running at the cutover
    is cut short there.
  - From the cutover on, the bot posts the web schedule's transitions instead of its
    `PASSAGE_*` env cadence.

## Usage

- Web: loaded by `apps/web/app/xp_rules.py`
- Bot: loaded by `apps/bot/src/xpRules.ts`
