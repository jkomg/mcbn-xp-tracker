# Release: Coterie System — 2026-06-18

## Summary

Full coterie lifecycle: player-proposed formation with creation-phase dot allocation, staff sign-off, background donation with pending/approve/deny flow, XP spend donation tracking, domain ratings (Chasse/Lien/Portillon), and a `/coterie status` Discord command.

Also includes CC schema v7: Backgrounds are now a separate top-level field, split from Merits, and synced into `DbCharacterBackground` on draft approval so coterie donation dropdowns are populated automatically.

---

## Player-Facing Features

### Coterie Proposal Flow

Players can propose a new coterie at `/coteries/propose`. The proposer names the coterie, writes a description, and invites other active characters from a dropdown. All invited characters (and the proposer) start with 2 free creation dots each.

**Formation phase** (`creation_state = 'forming'`):
- Members allocate dots to domain ratings (Chasse / Lien / Portillon, max 3 each at creation) or named Backgrounds / Merits via the formation panel on the coterie view page.
- While forming, a member can take a dot back out of a domain rating with the **− Take back** button under it (one dot per click; it returns to the pool). Each take-back is audited. Domain dots are not recorded per rating, so the return is bounded by what the pool says was spent beyond the dots of every non-flaw advantage row (whoever added it: the row's `added_by` is never trusted, since a member's character can be named `staff`, so an advantage staff add also reduces what members can take back, never the reverse): the pool can never be refilled past what the members were given, but the dots returned are bounded by what the pool says was spent, not by what went into that rating (if staff delete a pool advantage, which refunds nothing, or set ratings with `/domain`, a member can recover those spent dots from a rating). Named Backgrounds and Merits are undone with the × on their row, as before (#653).
- Members can take coterie Flaws (up to 4 dots total) — each flaw dot grants +1 bonus creation dot to the pool.
- Flaw removal is blocked if the bonus dots from that flaw have already been spent.
- Any member can submit the coterie for staff sign-off once the group is satisfied.

**After sign-off** (`creation_state = 'submitted'`), staff review on the manage page. Staff can approve (sets `creation_state = 'active'`, `status = 'active'`) or send back with notes.

Once submitted or active, creation-tagged traits appear in the normal pool alongside any advantages added later.

### Background Donation

Members can donate backgrounds to the coterie pool from the coterie view page. Donations go through a pending → approved/denied flow:

1. Player submits a donation request — background shows as "Pending" with a cancel button.
2. Staff approve or deny from the manage page (optional flaw notes on approval).
   The notes box is pre-filled with the flaws the character's sheet links to that
   background (#264); the player's pending request shows them as "Comes with".
   Sheets without links (older drafts, Realm of Darkness imports) start empty.
   Each decision is audited (`coterie_donation_approved` or
   `coterie_donation_denied`, naming the character and the background) in the same
   commit as the decision (#395).
3. On approval: `donated_coterie_id` is set on the character's background row. The
   dots stay available — donating hands the background to the coterie as an asset
   its members spend over time via the coterie sheet's Blank control.
4. On un-donate or member removal: the coterie's outstanding blanks are cancelled
   (since 2026-09-16, by deleting its outstanding rows in
   `character_background_blanks`; before that, by resetting `dots_blanked` to 0),
   returning the background to its owner whole. Both are audited every time,
   as `coterie_background_undonated` and `coterie_member_removed`, with any
   cancelled blanks named in the details.

> **Corrected 2026-09-12.** Approval originally set `dots_blanked = dots_total`,
> described here as "fully blanked while donated". That drove `dots_available` to
> 0, which hid the coterie's Blank control (gated on `dots_available > 0`) and
> made blanking refuse with "only 0 available" — so the donated-blanking mechanic
> was unreachable. The assignment was removed; this page described the mechanism,
> not the intent.

### XP Spend Donation

Players can flag an XP spend request as a coterie donation. The spend form shows a "Donate to Coterie" option when the character is in an active coterie. The coterie's view page shows approved and pending XP donations with a running total.

Security: the server validates that the submitting character is an active member of the submitted coterie ID — tampered form fields are silently dropped.

---

## Staff Features

### Coterie Management

- **Create** (`/coteries/new`): staff create coteries directly (status `pending`, no formation phase).
- **Manage** (`/coteries/<slug>/manage`): add/remove members, edit description, update domain ratings, approve/deny pending background donations, approve/send-back formation submissions.
- **Delete** (`/coteries/<slug>/delete`): permanently deletes draft or pending coteries. Active coteries cannot be deleted.
- **Activate** (`/coteries/<slug>/activate`): manually activate a coterie created via the staff route.

### Domain Ratings

Staff can set Chasse, Lien, and Portillon (0–5) from the manage page. These are displayed on the coterie view page and in the `/coterie status` Discord embed.

---

## Bot: `/coterie status`

New slash command. Shows the player's coterie in a Discord embed:

- Domain ratings displayed as dot strings (`●●●○○`)
- Member list with clan and Discord handle
- Link to the web view page
- Optional `character` parameter for players with multiple characters — passes the name to the API so the correct character is looked up (multi-character players are fully supported)

**Subcommand:** `/coterie status [character]`

---

## Character Creator: Schema v7 — Backgrounds Field

The CC character schema now has a top-level `backgrounds` array, split from `merits`. Items in the known Background categories (Haven, Resources, Fame, Influence, Kindred, Mortals) are now stored separately.

**Migration:** existing characters are migrated automatically via `patchV6ToV7Compatibility()` — backgrounds are moved from `merits[]` to `backgrounds[]` on load.

**Impact:**
- Character sheet, sidebar, and Me page show a Backgrounds column distinct from Merits.
- PDF, Foundry JSON, and Inconnue JSON exports include backgrounds.
- On draft approval, backgrounds in `character_data` are synced into `DbCharacterBackground` rows automatically — no manual staff entry needed for coterie donation dropdowns.

---

## New Web Routes

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/coteries/` | public | Coterie index (active + pending) |
| `GET` | `/coteries/<slug>` | public | Coterie view page |
| `GET` | `/coteries/propose` | player | Propose a new coterie |
| `POST` | `/coteries/propose` | player | Submit coterie proposal |
| `GET` | `/coteries/new` | staff | Staff: create coterie form |
| `POST` | `/coteries/new` | staff | Staff: create coterie |
| `GET` | `/coteries/<slug>/manage` | staff | Manage coterie |
| `POST` | `/coteries/<slug>/members` | staff | Add member |
| `POST` | `/coteries/<slug>/members/<id>/remove` | staff | Remove member |
| `POST` | `/coteries/<slug>/activate` | staff | Activate coterie |
| `POST` | `/coteries/<slug>/edit` | staff | Edit description/channel |
| `POST` | `/coteries/<slug>/domain` | staff | Update domain ratings |
| `POST` | `/coteries/<slug>/advantages` | member/staff | Add pool advantage |
| `POST` | `/coteries/<slug>/advantages/<id>/remove` | staff | Remove pool advantage |
| `POST` | `/coteries/<slug>/donate/<bg_id>` | member | Submit background donation |
| `POST` | `/coteries/<slug>/donate/<bg_id>/cancel` | member | Cancel pending donation |
| `POST` | `/coteries/<slug>/donate/<bg_id>/approve` | staff | Approve donation |
| `POST` | `/coteries/<slug>/donate/<bg_id>/deny` | staff | Deny donation |
| `POST` | `/coteries/<slug>/undonate/<bg_id>` | member | Un-donate background |
| `POST` | `/coteries/<slug>/blank/<bg_id>` | member | Blank donated background |
| `POST` | `/coteries/<slug>/creation/allocate` | member | Allocate creation dots |
| `POST` | `/coteries/<slug>/creation/flaw` | member | Take creation flaw |
| `POST` | `/coteries/<slug>/creation/remove/<id>` | member | Remove creation allocation |
| `POST` | `/coteries/<slug>/creation/take-back/<rating>` | member | Take one creation dot back out of `chasse`, `lien` or `portillon` (#653) |
| `POST` | `/coteries/<slug>/submit-for-review` | member | Submit for staff sign-off |
| `POST` | `/coteries/<slug>/approve-formation` | staff | Approve formation |
| `POST` | `/coteries/<slug>/sendback-formation` | staff | Send back with notes |
| `POST` | `/coteries/<slug>/delete` | staff | Delete draft/pending coterie |

---

## New API Endpoints (Bot-Facing)

| Method | Path | Scope | Description |
|--------|------|-------|-------------|
| `GET` | `/api/coteries` | read | List all active coteries with members |
| `POST` | `/api/coteries/activate` | write | Bind a signed-off coterie to its Discord channel (409 until staff approve formation; see below) |
| `GET` | `/api/coteries/by-character/<discord_id>` | read | Get coterie for a player's active character |

`GET /api/coteries/by-character/<discord_id>` accepts optional `?character_name=` query param for players with multiple characters.

---

## DB Migrations

| Migration ID | Description |
|-------------|-------------|
| `3e7f1a2b9c5d` | `coterie_id` FK on `spend_requests` |
| `4f2a1b8e6c9d` | `donation_pending_coterie_id` FK on `character_backgrounds` |
| `5a9b2c7e1d3f` | `chasse`, `lien`, `portillon` columns on `coteries` |
| `6b3c8d2f1a4e` | `creation_state`, `creation_notes` columns on `coteries` |

---

## Update (#395): sign-off and re-enabling the commands

`/api/coteries/activate` (the bot's staff-only `/lasombra coterie-create`) used
to set any non-active coterie to `active`, even one still `forming` or
`submitted`. That skipped staff sign-off, left `creation_state` stale and left
the sheet's allocation routes open. It now answers **409** with
`error_code: "not_signed_off"` for those two states and changes nothing. The
bot shows the server's message to staff.

The flow is: players form and submit the coterie, staff **Approve Formation**
on the site (this already sets `status` to `active`), then staff run
`/lasombra coterie-create name:<coterie>` in the coterie's channel to bind that
channel and post the sheet link. Legacy coteries (no `creation_state`) with no
channel work as before. A coterie that already has a channel, legacy or
approved, gets 409 `channel_already_bound`, including when the command is run
again in the same channel; staff use the manage page's Activate button for a
legacy coterie that is only pending, and to rebind enter the new channel ID on
the manage page (the edit form overwrites the stored ID; it cannot clear it).
A name that matches two coteries differing only by case gets 409
`ambiguous_name`: use the exact name shown on the site. The staff Activate
route applies the same sign-off rule, and both paths write a
`coterie_activated` audit entry in the same commit as the activation, so a
failure (API: 500 `activation_failed`) changes nothing and a retry works.

The rest of the formation lifecycle is audited the same way (#395; before this,
Approve Formation wrote no audit entry). Each row is committed with the change it
records. If the audit write fails nothing is changed and the staff member is told
to try again; if Turso may have applied the commit but the answer was lost, the
page says it could not confirm and to check the audit log before retrying. The
actions are `coterie_proposed` and `coterie_formation_submitted` (player, shown as
`player:<character>`), `coterie_formation_approved`, `coterie_formation_sent_back`,
`coterie_created` and `coterie_deleted` (staff), and `coterie_donation_approved` /
`coterie_donation_denied` (staff, naming the character). The audit row names the
coterie and the outcome only, never free text: a send-back records that notes were
given, not what they said (the notes stay on the coterie for the players).

These routes make no immediate Sheets mirror call, but the nightly reconcile
(`SheetsSyncWorker._reconcile_audit`) copies every audit row to the sheet like any
other action.

Two staff acting at once: each of these routes (approve, send back, submit,
delete, donation approve and deny) starts with a conditional `UPDATE ... WHERE` the
state is still the one it checked, which takes the write lock. Of a simultaneous
Approve Formation and Send Back exactly one wins; the other is refused ("no longer
awaiting sign-off") and writes neither a change nor an audit row. Before, both
could succeed and leave a signed-off coterie `forming` and open to player edits.

The creation edits are serialised against submission and sign-off the same way.
Submission takes the write lock and flips `creation_state` to `submitted` before it
validates (no invitation pending, every dot spent), re-reading the pool under the
lock, and rolls the flip back if validation fails. `creation_allocate`,
`creation_flaw`, `creation_remove`, `creation_take_back` and `accept_invitation` start with a conditional
`UPDATE ... WHERE creation_state = 'forming'` and read the pool only after it;
`add_advantage` takes the lock before a member's spend reads the pool. A request
that checked "forming" and then lost the race to a submission or an approval is
refused with a plain message for its route ("not in the formation phase", "Cannot
edit allocations after sign-off", "no longer in the formation phase", or the
empty-pool message for a spend) and changes nothing, so a sign-off can no
longer be followed by an unreviewed allocation or flaw, and a submission can no
longer be followed by a removal that leaves unspent dots. Staff-only corrections
(adding or removing a member, domain and advantage edits) are deliberately not
locked: a staff edit is itself the review.

Accepting an invitation re-checks eligibility after the lock (the character is not
already in a coterie, the player does not already act in this one, the character is
active, the invitation is still pending), so two answers at the same moment cannot
both join; declining or withdrawing is a conditional update on "still pending". The
acting member is re-read under the lock. The marker `__creation__` is reserved:
the formation routes alone write it, and the name or notes of a pool advantage and
a donation's flaw notes are refused if they contain it.

The player routes that take the write lock also re-check, under it, that the acting
character is still active and still belongs to the acting player (a character
retired or handed over a moment earlier gets a plain refusal and changes nothing).
Proposing a coterie re-checks the proposer's character after its first write
(still active, still theirs, in no coterie), so two proposals from one character, or a proposal
racing an acceptance elsewhere, cannot leave it in two coteries; the loser changes
nothing and writes no audit row. Dots on a creation allocation, a creation flaw
and a pool advantage must be whole numbers (a flaw 1 to 4, a pool advantage 1 to 5,
a creation allocation at least 1); zero, negative, fractional and absurdly large
values (including a number of more than 4300 digits, which used to raise) are refused instead of persisting and subtracting from the pool. Answering an
invitation to a coterie staff deleted a moment earlier, or spending from the pool
after staff removed you, now gets a plain refusal instead of an error page.

**Staff removing a creation row while the coterie is forming (#656).** A flaw, merit
or background made through the formation routes carries the marker. The staff
route `POST /coteries/<slug>/advantages/<id>/remove` used to delete the row and leave
the pool alone, so a removed flaw kept its bonus dots (the coterie could spend them and
submit with no flaw) and a removed merit or background lost the dots spent on it. For a
marked row on a **forming** coterie it now follows the member's own undo
(`creation_remove`), under the same write lock, reading the row, the coterie's state and
the pool after taking it: a flaw's bonus dots are taken back from the pool (the member
who took it first), judged on the pool total, or the removal is refused with "its bonus
dot(s) have already been spent" and nothing changes; a merit or background returns its
dots to the member who spent them (`_refundable_creation_dots`), and only (1) while that
member is still a single, **active** member of the coterie, and (2) up to what is
unaccounted for: the budget (2 per current member plus flaw bonus), less the free dots,
less every other non-flaw row, less the Chasse/Lien/Portillon ratings (allocating to a
rating writes no row, so the ratings are the only record of that spend; a rating staff
raised by hand only makes the refund smaller). **Departed-owner rule:** if the owner was
removed from the coterie, retired, renamed, or the name is ambiguous, nothing is
refunded and the dots stay spent, as before this change. A member who leaves takes their
own 2 dots out of the budget but whatever they spent stays on the sheet, so refunding
the rest of the coterie would let it spend those dots twice. A shortfall is reported in
the flash and the audit row ("N dot(s) returned, M not returned: ..."). The refund only
ever moves dots from a row back to the free pool, so it can never be larger than what
the budget leaves unaccounted for. The flaw path only ever takes dots *out* of the pool,
so it cannot mint either (when the flaw's owner has left, the other members' free dots
pay it back, or the removal is refused). The change and one
`coterie_creation_advantage_removed` audit row (staff; the coterie as target; kind, dots,
owner and outcome, never the name a member typed) are one commit; a refusal, a lost race
or a failed audit write leaves both unwritten. Two staff removing the same row take its
dots back once. A marked row on a **submitted** coterie (awaiting sign-off) cannot be
removed: staff get "Send it back to formation first, then remove it", decided under the
same lock (so a removal racing a submission is refused too) and changing nothing, with no
audit row. Send it back, remove the flaw (its bonus dots are taken back, or refused
while spent), and the member resubmits. Rows without the marker (a staff or member pool
advantage) and active coteries behave as before: the row is deleted and the pool is
untouched. The deletion is now audited, though: it used to commit with no audit row, so a
staff deletion from an approved sheet could not be traced. Each such deletion commits one
audit row with it, atomically (a failed audit write keeps the row): an unmarked row, in
any state, writes `coterie_advantage_removed` ("Removed a merit (1 dot(s)) added by
Fiora: pool unchanged."), and a marked row on an active coterie writes
`coterie_creation_advantage_removed` ("Removed a creation merit (1 dot(s)) added by
Fiora: pool unchanged."); staff actor, the coterie as target, never the name or notes a
person typed. Refusals still write none.

Every removal takes the write lock first (unmarked rows too), re-reads the row under it
and deletes with a conditional `DELETE` whose row count must be exactly one before the
audit row is staged. Two staff removing the same row therefore act once: the second
reports "already removed" and writes no audit row, no success message and no second
refund.

**A member removing a creation row (#658).** `creation_remove` used to credit a merit's or
background's dots to whoever clicked when the member who spent them had left the coterie,
so the pool could exceed what its members were given. It now shares the staff removal's
rule (`_refundable_creation_dots`, through `_return_creation_dots`), including the
departed-owner rule and its limits above, deletes with the same conditional `DELETE`, and
commits one `coterie_creation_advantage_removed` audit row (actor `player:<character>`)
with the change, for flaws as well. A refusal writes none.

**Owner check for rows stored before the marker was reserved.** Before this change a
player could add a pool advantage whose notes were `__creation__`, which the budget
counts as a creation flaw. A coterie still forming (or sent back to forming) whose
creation flaws sum above 4 dots, or with marker rows a player added, has an inflated
creation budget. Nothing here repairs such rows. The owner can run these read-only
queries against the production database (agents must not run them):

```sql
SELECT c.slug, c.creation_state, a.id, a.advantage_type, a.dots, a.added_by, a.created_at FROM coterie_advantages AS a JOIN coteries AS c ON c.id = a.coterie_id WHERE a.notes = '__creation__' ORDER BY c.id, a.id;
SELECT c.slug, c.creation_state, SUM(a.dots) AS flaw_dots FROM coterie_advantages AS a JOIN coteries AS c ON c.id = a.coterie_id WHERE a.notes = '__creation__' AND a.advantage_type = 'flaw' GROUP BY c.id HAVING SUM(a.dots) > 4;
```

The first lists every marker row, so legitimate formation rows are included and
provenance (`added_by`, `created_at`) needs a manual look. The second lists coteries
whose marker flaws sum above 4 dots.

Still unaudited: members added by staff, invitations (`accept_invitation`, decline,
revoke), donation requests and cancellations, allocation of creation dots and taking a
creation flaw (`creation_allocate`, `creation_flaw`; guarded against races as above, but
they write no audit row), the manage page's description, channel and domain edits, and
adding a pool advantage. Among the creation routes, `creation_remove` (#658, above) and
`creation_take_back` (#653) are audited: the latter writes a
`coterie_creation_dot_taken_back` audit row (actor `player:<character>`, the rating's
before and after, the pool left) in the same transaction as the change, and none when
it refuses.

The coterie page also links to the Atlas (`/atlas/`). Placing a coterie on the
map waits on #546.

### Before switching `coterie` and `lasombra.coterie-create` back on

The commands stay disabled in Settings until the owner re-enables them in prod
config. Staff should check first:

1. The deployed web app includes this change (`/api/coteries/activate` returns
   409 `not_signed_off` for a forming coterie; try it on dev).
2. Every coterie that is `forming` or `submitted` is either signed off or
   intended to stay out of Discord for now.
3. Legacy coteries you expect to bind have no channel set; if one is already
   bound to the wrong channel, enter the right ID on the manage page.
4. The deployed bot image includes the command change, and
   `BOT_TESTER_IDS` lists exactly the staff who may run it.
5. Re-enable `coterie` (players' `/coterie status`) and
   `lasombra.coterie-create` separately; try `coterie-create` on dev first.
