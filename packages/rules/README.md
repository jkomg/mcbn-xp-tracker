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

## Usage

- Web: loaded by `apps/web/app/xp_rules.py`
- Bot: loaded by `apps/bot/src/xpRules.ts`
