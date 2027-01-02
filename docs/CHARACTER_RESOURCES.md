# Current character resources

Open a character's living sheet, then **Current resources**. Confirm the current
Hunger, superficial and aggravated Willpower damage, Stains and Humanity before
using saved rolls. Unknown tracks are blank; setup does not assume zero. Players
may edit their own Hunger, Willpower damage and Stains. Humanity is read-only
for players: buy increases through XP spends; staff corrections and automatic
Remorse loss still apply. Every change is audited.
Humanity changes from edits or Remorse also appear in the sheet changelog, using
readable player/staff names when available. Receipt ownership remains keyed by ID.
Rouse and Remorse buttons use the saved values; save any edits before rolling.

In Discord, supply the roster `character` to `/roll`, `/rouse` or `/remorse`.
Ownership/staff access is verified by web. Hunger, Humanity and Stains come from
saved state. `blood-potency` requests a surge using the approved sheet's rating.
Rouse failure increases Hunger; at Hunger 5 a Rouse check is refused. A Willpower
reroll requires an unmarked box and marks one superficial damage. Remorse clears
Stains and failure lowers Humanity by one, floored at zero. Rouse reroll selection
remains manual pending an eligibility ruling. Anonymous commands save nothing.
The first-use refusal explains how to save Current resources on the website and
how to roll without saving by leaving character blank; it also explains that
character rolls use saved Hunger instead of the typed hunger option.

Web and Discord read the same database state. A concurrent edit yields a reload
message; it never silently overwrites a newer track. A repeated operation key
returns its recorded result without rolling or charging again. Changing the
payload under the same key is refused. A lost Discord reply may still represent
a committed operation: inspect Current resources before starting a new roll.

## Bot API

`GET /api/characters/{name}/resources` requires read scope and
`requesterDiscordId` in the query. Returns `initialized`, `revision`, `hunger`,
`superficial`, `aggravated`, `stains`, `humanity`, `willpower`. Unknown transient
values are null until setup. Missing/invalid approved sheet returns 409.

`POST /api/characters/{name}/resources` requires write scope, replay headers,
`requesterDiscordId`, `operationId` (1–100 characters), `revision` and `kind`.
The server verifies owner or staff access; unauthorised requests return 403.

- `edit`: requires integer hunger (0–5), superficial and aggravated damage
  (nonnegative, sum no greater than Willpower total), stains (0–10), humanity
  (0–10), plus `previousHumanity` from the displayed state to detect a stale
  sheet edit. A different Humanity value requires verified staff access (403 for
  players); echo the displayed value when saving other tracks. All four transient tracks must be explicitly confirmed for setup.
- `rouse`: optional boolean `reroll`, using the existing manual eligibility choice.
- `remorse`: requires saved Stains greater than zero.
- `roll`: pool (1–30), optional difficulty (1–15), specialty flag, surge flag,
  optional rouse (`standard` or `reroll`). At Hunger 4 or higher, make surge and
  optional Rouse as separate operations; this is refused before any dice roll.
  Server generates the original dice.
- `reroll`: rollId and one to three distinct regular-die indices. operationId must
  be `{rollId}:reroll`. Parent actor/character and original roll type are checked.

Success returns `{resources, outcome}`. Invalid values return 400; stale revision,
key reuse with another payload, or concurrent operation returns 409. Missing or
inaccessible parent roll returns 404. Retry a concurrent request with the same key;
for a stale edit reload state and submit a new operation key.

## Storage and rollout

The guarded additive migration creates `character_resources` and
`character_resource_operations`. Humanity, Willpower total and Blood Potency
remain in approved sheet JSON. Resource rows and receipts use roster foreign keys
so renames retain them. Roster deletion, including deletion from a creator draft,
removes play state and receipts before deleting the character. Imports preserve current Humanity once tracking starts.
Existing XP sheet patches use conditional writes so a stale snapshot cannot
replace a resource update. Roll effects, receipts and audit entries commit together.

Transient resources and receipts are database-only. The existing Sheets mirror
has no approved-sheet JSON or current-track representation, so Humanity updates
also remain in the existing database sheet. They are not new Sheets columns.
There is no receipt cleanup job: deleting receipts would remove replay protection.

Deploy additive web support before the consuming bot. Bot rollout and command
registration require their normal separate approvals and dev-guild testing.
Rollback application images while retaining tables and the migration revision;
do not downgrade a live database or delete play data to roll back code.

The standalone creator/local-sheet roller is unchanged; this integration uses
the Flask roster's living sheet. Combat/conflict automation (#396), automatic
recovery, external sheet synchronization and BP reroll automation are not included.
