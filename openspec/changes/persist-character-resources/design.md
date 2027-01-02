## Context

Issue: https://github.com/jkomg/mcbn-xp-tracker/issues/636

Reviewed current main `/rouse`: character is display text and reroll is a
manual boolean. Reviewed origin/main `/roll` and `/remorse`: supplied values
drive rolls; neither persists resource effects. Implementation uses the host-created feat/636-character-resources worktree
from origin/main. The parent checkout and its unrelated uncommitted work are preserved.

Approved sheet JSON already holds Humanity, Blood Potency and Willpower total.
`character_sheet._load_approved_sheet_data` and `character_vital_rating` read
that JSON, including Humanity for XP validation. A second Humanity authority
would therefore change spend behavior unless every reader were reconciled.

## Goals / Non-Goals

Goals: one authority per value; owner and staff editing; audited atomic changes;
web/bot consistency; retry-safe roll effects. Preserve existing dice rulings.
Non-goals: combat, automatic nightly recovery, new costs or eligibility rules.

## Decisions

### Approved storage

Implementation authorization: the owner subsequently instructed implementation
after this two-table approach was presented, approving the proposed approach.
The owner clarified the active scope is the listed Rouse, Willpower reroll and
Remorse resource updates, excluding automatic combat/conflict resolution (#396).

Add `character_resources`, keyed by roster character integer FK, with Hunger,
Willpower superficial damage, Willpower aggravated damage, Stains, a revision
counter and updated timestamp. Keep Humanity, Blood Potency and Willpower total
in approved sheet JSON. Resource APIs return a composed view. Staff-authorized
Humanity corrections and Remorse update that existing sheet value in the same database
transaction as resource changes and audit entries; they do not create a second
Humanity column. These edits must preserve unrelated JSON and synchronize with
XP approvals, imports and staff sheet edits.

Add durable `character_resource_operations`, keyed by an operation UUID (Discord
interaction ID may be used as the external key), holding character FK, actor,
canonical request fingerprint (including kind), resulting resources/revision and result JSON.
An operation replay returns the recorded outcome; reuse with different actor,
character or payload is rejected. Roll-result and resource effects commit together.
Use stable FKs rather than character names so renames retain state and receipts.

Both tables require hand-written table-existence guards. No existing columns are
removed. Test old-schema upgrade and create_all-before-upgrade. Keep the revision
available on main after deployment; reverting application code must not remove it.

Alternative rejected: a second Humanity column creates competing authorities.
Alternative rejected: saving all transient state in the draft JSON couples every
roll to whole-document updates and sheet replacement.

### Authorization, writes and concurrency

The web service verifies requester identity, ownership or current staff status
for every operation. A bot service token alone is insufficient actor authorization.
Do not accept a display name as authorization. Web forms retain CSRF protection;
bot APIs retain existing scopes, replay protections and rate limits.

Writes require the expected revision and an operation key. Stale edits fail with
fresh state rather than overwriting another session. Synchronization must include
sheet writers, not only the new resource row: tests must demonstrate that an XP
approval or sheet edit racing a resource operation cannot lose either change.
Generate dice in the authoritative operation and store the result, so retrying a
request cannot obtain a fresh result. Delivering a Discord reply is separate from
committing the operation; a failed reply must not charge a second time on retry.

Audit actor, character, source, reason, before/after and operation key in the same
transaction. Transient state, receipts and approved-sheet Humanity stay database-only:
the current Sheets mirror has no approved-sheet JSON/current-resource representation.
No Sheets fields or synchronization calls were added.

### Initialization and established roll semantics

Do not silently initialize unknown Hunger or spent Willpower to zero. Require
explicit first-use confirmation by the player, drawing rated values from the
approved sheet. Missing/malformed sheet data needs an actionable setup response.
Sheet replacement must preserve transient resources, with invalid totals surfaced
for correction rather than silently discarded.

Preserve Remorse pool `max(1, 10 - Humanity - Stains)`, difficulty cap 15 and
existing scoring rulings. Persist clearing Stains and Humanity loss on failed
Remorse. Rouse failure increases Hunger subject to the approved cap. A Willpower
reroll charges once, regardless of network retries.

Current-main evidence resolves several questions: character-app
`diceRollModal/diceRollLogic.ts` defines available Willpower as total minus both
damage types, permits rerolls only above zero, charges one superficial damage,
blocks Rouse at Hunger 5, caps failed Rouse increases at 5, and floors failed
Remorse Humanity at zero while clearing Stains. Reuse these existing rules.
First-use setup explicitly confirms current values instead of inventing them.

Blood Potency automation still needs an owner ruling on applicable purposes and
Discipline levels. The existing `discRouse` table cannot establish generic Rouse
eligibility. Preserve manual reroll selection for this implementation; do not
claim that the separate Blood Potency automation part of #636 is complete.

## Risks / Trade-offs

Updating Humanity directly touches XP validation and sheet replacement; cover all
writers before shipping. Existing behavior does not justify assuming resource
defaults or recovery rules. Durable roll receipts require an explicit retention
decision before cleanup; deleting them can permit replayed effects.

## Migration Plan

The owner authorized implementation of the two proposed tables. Build and
test against current main, deploy additive web support before the consuming bot,
then verify in the dev guild with separate authorization for Discord changes.
Bot deployment requires its Compose image pin in home-automation; a merge here
alone does not ship the bot. Rollback disables new operations and restores the
previous application images while retaining additive tables and committed data.

## Open Questions

The owner asked this coordinator to review directly because Claude is unavailable.
Instruction/code/process reviews here are self-reviews, not independent sessions.
BP eligibility remains an owner question. Live dev-guild verification is pending. OpenSpec CLI
is unavailable in this environment, so schema validation has not been executed.

## Implementation details and accepted limits

Resource edits submit previousHumanity so a staff/XP Humanity change since the
form was loaded is detected even when transient-track revision is unchanged.
Approved-sheet CAS protects the commit; XP apply and reverse paths now use CAS too.
Import approval preserves the current Humanity for an initialized character.
Resource and receipt foreign keys follow renames; both hard-delete paths and
clear-roster tooling remove child rows before the character.

Anonymous Discord commands retain the existing standalone dice behavior. Selecting
`character` opts into roster-backed persistence. The standalone creator's local
roller remains unchanged; the integrated web surface is the Flask living sheet.

The original pool and reroll dice are generated by web. Reroll keys are derived
from the original roll ID to enforce one charge; use a UUID or Discord interaction
ID for pool keys so the :reroll suffix stays within 100 characters. At Hunger 4+
a combined surge plus optional Rouse request is refused before generating dice;
perform them separately so a failed first check cannot be inferred and retried
without its Hunger cost. No receipt pruning is implemented.

This change does not add combat, recovery or external sheet synchronization. Web
verification uses route tests and isolated Jinja rendering, not browser coverage.

## Owner ruling after independent review

The owner confirmed that players buy Humanity increases through XP and cannot
edit Humanity directly. Staff corrections and automatic Remorse losses remain
allowed. The resource form renders Humanity read-only for players; both web and
bot API routes pass server-verified staff capability to the operation service.
The default service capability is false and no request field can grant it.
Unchanged Humanity is accepted when a player saves other tracks. Attempts to
change it directly are refused before any resource, receipt or audit write.
