# Changelog

## Unreleased

- **Edit Sheet shows the specialties chosen at character creation.** It said "No specialties
  on file" for a sheet made in the creator, and adding one there hid the player's own. Adding
  or removing one now keeps them, and one for Animal Ken shows on the sheet. A sheet where this already happened still holds them in
  `skillSpecialties` in its JSON.
- **Small fixes from staff testing.** The roster page has View Sheet beside Edit Sheet. The
  spend form says in red that nothing was sent when a nickname or sphere is missing. A provided
  background typed as "Resources 2" is Resources at 2 dots.
- **A loresheet dot can't be paid for twice in the creator.** One bought with Freebies could be
  bought again with Starting XP, or the other way round, and the second payment gave nothing.
  Each step now says the dot is already held. A sheet that has both shows the dot once. The
  spend form and the bot refuse a request for a loresheet dot the sheet already has, as
  approval does.
- **XP turns Beautiful into Stunning.** Stunning takes Beautiful's place and its 2 dots count, so
  the upgrade is 6 XP, with Starting XP in the creator and with an XP request afterwards, a
  Siren's Beautiful included. Reversing it gives Beautiful back. Before, the creator refused it
  and an approved request left both on the sheet. Beautiful is only ever 2 dots and Stunning 4,
  and a request for anything else, or from the wrong Current Dots, is refused with the reason.
- **Deleting a character who is in a coterie says why it can't.** It gave a server error and kept
  the character. Staff are now told to remove them from the coterie first, and that what they
  donated leaves with them; old invitations go with the character. The roster page, CC Admin and
  `/lasombra delete` all do this. An active character's roster page
  says how to get to Delete Character, and Delete Sheet says the character stays.
- **The spend form fills in New Dots.** When it reads Current Dots off the sheet, or the
  player types them, New Dots becomes one more, unless the player already asked for more. The
  "This is an In-Clan Discipline" tick is gone from the spend and wish list forms: the
  category already says so, and it never changed the price.
- **Reverse a purchase from the sheet.** Edit Sheet lists the character's approved XP
  purchases, each with the same Reverse as Spend History, which stays. The roster page has a
  button to the list, and XP Audit has Reverse on each approved spend. Staff return to the page
  they started from. Dots from character creation, Starting XP included, have no Reverse:
  there is no approved request to reverse.
- **Every character has a sheet changelog.** An expandable panel on the staff roster
  page, the player's character page and the full sheet lists what happened to the sheet:
  staff edits with old and new values, approved imports, spends, reversals, refunds, XP
  adjustments, background changes and storyteller notes. The panel says who can read it:
  the character's player and all staff. Staff can add a note; nothing edits or deletes an
  entry. A note can be hidden from the player, who then sees that a hidden note was
  added, by whom and when, but not its text. Its text is shown on the roster side only: the
  player's pages show a storyteller what the player sees, on any character. The panel is the
  last bar on each page. *Where it comes from:* the existing `audit_log`, through an allowlist
  (`CHANGELOG_ACTIONS` in `app/changelog.py`), so there is no schema or migration change,
  and an action type nobody listed stays staff-only. *What is recorded that was not:* the
  staff sheet editor, sheet deletion and import approval now list every changed value
  (they said only that something changed), a roster edit records old and new values of
  clan, age category, sect, PvP consent and creation XP, and deleting a ledger entry records what it was. Entries made
  before this release keep their old wording. A staff deletion of a coterie is recorded for each donor whose background returns.
  *What players could not read before:* staff names on these entries, creation XP
  changes, and existing entries of the listed types, including reasons typed when
  reversing a spend. That form, and the note fields on spend and claim reviews (which
  players already received), now say the player can read them in the changelog. A note typed when blanking a
  background before this release was on a form that did not say so and stays hidden from
  the changelog; that form now says the player can read it. *Not in the changelog:*
  requests still waiting for review, denied claims, and changes to staff-only roster
  fields (notes, enemy, channel, player link). *Also changed:* a ledger entry can only
  be deleted from the character it belongs to; an approved import commits
  together with its entry. A roster
  edit writes a second audit entry, with the values.
  An approved spend that changed nothing on the sheet says so.
  *Names:* the changelog follows a rename, except that a character renamed to a deleted
  one's name loses its entries from before that deletion, and
  a new character does not inherit the entries of a deleted one with the same name.
  `reverse_spend` entries now follow a rename too; they were left under the old name.

- **Main advantages have nicknames, and what belongs to them says so.** Each Haven, Mask,
  Fame, Mawla, Retainer, Ally, Resources, Contacts and Herd is given a nickname ("Haven (The
  Loft)"), and each Influence is named by its sphere, from the standard list (one a loresheet gives
  too). A character can have several of each, though the Backgrounds tracker still keeps one
  row per background name. Additions
  and flaws (Library, Creepy, Zeroed, Cobbler, Known Corpse, Known Blankbody, ...) are linked
  to the one they are part of, or marked "Disassociated" when they outlive it.
  - **An Ally is one thing**, made of its Effectiveness and its Reliability. Either may be 0.
  - **What an Ally, Retainer or Mawla provides is not the character's own.** It is listed
    under them, marked contingent, costs no XP, and is never raised, donated or counted as
    the character's. Staff can record the same for what any other advantage or a loresheet
    grants.
  - **Related advantages are listed together**, not in the order they were added: additions and
    flaws under their Haven, Mask or Ally, what a loresheet gives under that loresheet, and the
    coterie's domain, advantages and flaws in a section of their own (`sheet_groups.py`).
  - *Players:* the creator asks for the nickname beside each pick and offers it for each
    addition; a sheet cannot be submitted without them (one a
    loresheet gives is named for it, except an Influence). No two of a kind can share a
    nickname, so no two Influences a sphere. The spend form asks which one a
    purchase raises or belongs to, or for a new one's nickname. A "Coterie assets" list, in the
    creator and on the sheet page, records what was donated to or purchased for the coterie
    (a record only, for a later coterie asset list; audited as `player_coterie_assets`). It is
    not on the spend form (the sheet page lists merits too, since that is where a bought
    background is kept), and what a predator type or loresheet gave can't be marked.
  - *Staff:* Edit Sheet's "What Belongs to What" card sets nicknames and links, adds what
    someone provides, and has "remove from the sheet" for each: it takes the advantage and
    everything linked off, less what staff keep as Disassociated. No XP comes back: reversing
    the purchase is what returns XP. Staff tick which additions with no recorded owner go too. The wiki's stats follow; the Backgrounds
    tracker and coterie donations do not. Audited as `staff_sheet_belongs_to`.
  - *Existing sheets* keep working without nicknames. With one Haven a link is worked out;
    with several it reads "not recorded" until staff set it. Two without nicknames show as
    "#1" and "#2".
  - *Reversals* find an advantage whatever its capitals and spacing, with no extra prompt, and use the record: what belonged to the removed one goes with it, or stays as
    Disassociated if staff leave it. If a purchase's item can't be told (the sheet was
    imported again), staff pick the entry or refund alone.
  - The sheet pages now also list backgrounds that were left out of "Merits &
    Backgrounds". The spend form no longer keeps the last trait's Current Dots.
  - Kept in the sheet's JSON and the spend's existing `power_name`; no schema change. A
    wish list item that needs a nickname or an owner opens the spend form filled in, and leaves
    the list once submitted. A re-imported sheet keeps nicknames, links and Mystic of the
    Void's powers where it is certain which entry is which, and the import's review page lists
    the rest (`sheet_import_links.py`). The
    creator still holds one of each; more are bought after approval. An addition can't be
    requested for a main advantage whose own request is still waiting. Side Hustler, Check
    the Trunk, City Secrets and Untouchable are specific already: they are not linked. A
    purchase of one made without a nickname (before this, or by the bot) is never taken to be
    one bought with a nickname when it is reversed: staff pick, or refund alone.

- **Mystic of the Void bought with XP follows the creation rules** (`mystic_spend.py`). The spend
  form asks for the Oblivion powers: one at one dot, three at two dots, which is for Hecata and
  Lasombra only and replaces one dot. Known powers and those above the character's Oblivion
  dots are refused, when asked for and again at approval. The powers go on the sheet and into
  the audit entry, and reversing two dots puts the earlier power back. A request already waiting
  without powers has to be denied and asked for again.

- **Approving a cult item asks the storyteller to tick that they checked its restrictions**
  (`restriction_check.py`). It covers merits and flaws flagged in Merit & Flaw Restrictions and the
  cult loresheets listed in `packages/rules/merit_restrictions.json`, on an XP purchase, a new
  character and a sheet import. The tick is in the audit entry, which the player can read. Nothing
  is refused for a missing faction. Bulk approval skips these requests.

- **Reversing an approved spend is one commit (Refs #589, #600).** The sheet undo was
  saved first, the refund second and the audit entry third, so a failure in between could
  take the dot off the sheet and leave its XP spent. Now all three are saved together or
  not at all, and the checks run under the write lock, so two staff reversing the same
  spend at once cannot both succeed.
  - **Staff see what a reversal affects, and agree to it, before anything changes.** A new
    page lists everything that would be left without what it needs: later dots in the same
    trait, powers above the dots left, amalgams in other Disciplines, rituals, formulae,
    Ceremonies, specialties, spends filed as depending on it, a background donated to a
    coterie. Staff tick a box taking responsibility; the reversal then goes ahead. Later
    dots used to block it outright. Only the dots this spend bought come off, and only the
    XP it charged comes back.
  - **Not found on the sheet?** Nothing happens until staff choose. They can refund it
    anyway, or pick the entry it was renamed to from the sheet's custom ones. Before, the
    XP came back by itself, also while the sheet still showed the purchase (#600).
  - **"The dot is still there"** lowers a trait below where the purchase started. That is
    right after an out-of-order reversal, but otherwise can take a character-creation dot,
    so staff are told so at the choice, must tick the box, and the log keeps it. Past
    reversals of the trait are listed for staff to judge.
  - A background a loresheet dot gave is also looked for on the Backgrounds tracker, where
    staff may have added it (#648), and named if it is there or donated to a coterie.
  - **Haven, Mask, Fame and loresheets.** Staff choose whether the merits and flaws that
    came with a Haven, Mask or Fame go too, or only the item itself. Where the sheet cannot
    say (another Haven stays, or an entry has the name of something a loresheet dot gives)
    staff tick the ones that go, and nothing is ticked for them.
  - **Mawla.** Losing one is a heads-up, not a broken rule: the page lists the Disciplines
    and purchases that may have used it, with the reason the player gave.
  - The log keeps the lists shown, the box ticked, the choices and the sheet change. An
    entry of several lines opens in full on the Audit Log page, on a phone too.
  - Still refused, with advice: an entry at another level or spelling than was bought, a
    trait listed more than once above where this spend started with none at the rating it
    left, and a damaged part of the sheet.
  - No schema change. Tested on SQLite and `tests/fake_turso.py`, not on real Turso.

- **Staff removing a creation flaw, merit or background while a coterie is forming now
  settles the creation dots (Fixes #656).** Found by the review of #655, not caused by
  it. While forming, a member's flaw gives bonus dots and a merit or background spends
  dots, and the member's own undo (`creation_remove`) settles the pool. The staff
  route (`remove_advantage`) just deleted the row: a removed flaw kept its bonus dots, so
  with one member (2 dots), a 1-dot flaw, staff deleting it, then Chasse 2 and Chasse 1,
  the coterie submitted with Chasse 3 and no flaw; and a removed merit or background lost
  the dots spent on it. *What changed:* for a row carrying the creation marker on a
  forming coterie, staff removal takes the formation write lock and reads the row, state
  and pool under it. A flaw's bonus dots are taken back from the pool (its owner's first;
  judged on the pool total like the member route), or the removal is refused, changing
  nothing and writing no audit row, while those dots are spent; a merit or background
  returns its dots to the member who spent them, **only while that member is still an
  active member of the coterie**, and only up to what the pool leaves unaccounted for
  (the budget, less the free dots, the other rows and the Chasse/Lien/Portillon
  ratings). A row whose owner has left the coterie, retired, been renamed or cannot be
  told apart from another member refunds **nothing**: the dots stay spent, as they did
  before, because a departed member's own 2 dots left the budget with them while what
  they spent stayed on the sheet, so refunding it would let the remaining members spend
  those dots twice. The audit row and the flash say how many dots were not returned and
  why. One `coterie_creation_advantage_removed` audit row is committed with the change. Two
  staff removing the same row take or return its dots once. A coterie **awaiting
  sign-off (submitted)** refuses the removal with "Send it back to formation first, then
  remove it" (owner ruling): the check is made under the same lock, so a removal that
  raced a submission is refused too, and a refusal changes nothing and writes no audit
  row. Rows without the marker, and active coteries, are deleted as before, the pool
  untouched, but **every such deletion now writes an audit row in the same commit**
  (`coterie_advantage_removed` for an unmarked row, `coterie_creation_advantage_removed`
  with outcome "pool unchanged" for a marked row on an active coterie; staff actor, the
  coterie as target, the kind, dots and who added it, never the typed name): the staff
  route committed these deletions with no audit entry at all, so staff deletions from
  approved sheets were untraceable (review P1). A failed audit write keeps the row. The
  lock is taken first on every removal, unmarked rows included, and the row is re-read
  under it; the delete is a conditional `DELETE` whose row count must be exactly one
  before the audit row is staged, so two staff removing the same row (of any kind, in any
  state) act once: the second is told it was already removed and writes no audit row, no
  success message and no second refund. No
  migration.
- **While a coterie is forming, a member can take a creation dot back out of Chasse,
  Lien or Portillon (Fixes #653).** A dot put into a domain rating at formation could not
  be undone: `creation_allocate` adds it straight onto the rating and takes it from the
  pool, writing no `CoterieAdvantage` row, so `creation_remove` (which only deletes
  rows) had nothing to remove, and staff lowering the rating with `/domain` does not
  return the dot to the pool. *What changed:* each rating in the Domain card now has a
  **− Take back** button for members while the coterie is forming (`POST
  /coteries/<slug>/creation/take-back/<rating>`, one dot per click). It takes the same
  formation lock and member checks as `creation_remove`, so it is refused once the coterie
  is submitted or approved, for a non-member or retired character, and a second click for
  the same dot finds the rating already lowered and is refused. *The floor:* nothing
  records how many dots creation put into each rating, and staff can rewrite a rating at
  any time, so the undo is bounded by the pool instead: the dots the pool says were
  spent (`used`) less the dots of every non-flaw advantage row, whoever wrote it
  (`added_by` is never trusted: `add_advantage` stores a member's character name there,
  so a character named `staff` is indistinguishable from the staff marker). The cost is
  one-sided and deliberate: an advantage staff add, or a donated background, now also
  reduces what members can take back, never the reverse. A take-back is refused when that is 0 or the rating
  is 0, so the pool can never be refilled past what the members were given (the dots
  returned are bounded by what the pool says was spent, not by what went into that
  rating: if staff delete a pool advantage, which refunds nothing, or set ratings by
  hand, a member can recover those spent dots from a rating). It cannot tell *which* rating a
  spent dot went into, so if staff moved dots between ratings the member may take them
  from where they now sit. No migration, no schema change. *Audit:* each successful
  take-back writes one `coterie_creation_dot_taken_back` audit row (actor
  `player:<character>`, the coterie, the rating's before and after, the pool left),
  staged on the session and committed in the same transaction as the rating and pool
  change by `_commit_audited`; a refused take-back (and a lost race) writes none. The
  older allocation routes (`creation_allocate`, `creation_flaw`, `creation_remove`)
  remain unaudited; this one is not made an exception to the audit rule because they are.

- **Staff are told what a Loresheet dot bought with XP gives, and that they must add it
  by hand (step 1 of #648; step 2 is #649).** Reported by Brittney. At creation approval
  a loresheet dot's backgrounds go on the Backgrounds tracker, so Theo Bell dot 4 puts
  Mawla 5 there. A dot bought with XP after creation does not: the spend patch stores
  `{loresheet_id: "Theo Bell", dot: 4}` with the name as typed, `held_dots()` matches
  catalogue ids only (`theo-bell`), approval never applies a dot's grants, and nothing
  asks the player for a split, pick or unnamed specialty (122 of the 532 non-banned dots
  in the catalogue give a background, merit, flaw or specialty, and 50 of those need a
  choice). Nobody was told, so the character simply lacked it. *What changed (display
  only):* when staff review a Loresheet spend, the page now lists what that dot gives
  (backgrounds with ratings, merits, flaws, specialties, a Discipline price, and any
  choice nobody has made: the dots to split, the option to pick, the specialty to name),
  and says plainly that **the site does not add it: approving only charges the XP and
  records the dot, so add it by hand**. It is shown on the pending list (an "add by
  hand" tag on the row and the detail when opened), on the review page, and again after
  approving, on **one results page**: a bulk approval answers with it (each approved
  Loresheet row with its character, dot and what it gives, in full, nested choices
  included) because a message per row did not fit the session cookie (50 real dots came
  to 5,366 bytes, over the 4,093 a browser keeps, so reminders after XP was charged could
  be lost), and approving a **single** Loresheet spend answers with the same page
  (`spends/bulk_results.html` and the `_loresheet_gives.html` partial) with one dot, the
  success and "sheet not updated" messages above it. An earlier version flashed a
  one-line summary after a single approval and each review found another rule it left
  out (the last: the rules inside a pick's options, such as Pure Ventrue Lineage dot 4,
  Mithras, "-2 dice to resist Dominate from older vampires of Mithras' line"), so the
  summary is gone (`DotGives.summary()` and `Choice.flat()` removed) and there is one full
  rendering everywhere. A refresh of that page re-posts the approval and is refused as
  already approved: nothing is charged or logged twice. A non-Loresheet approval still
  redirects to the pending list. Each row's reminder is read the
  moment that row is approved, so a once-per-loresheet grant (the Ducheski Retainer) is
  shown with the first dot approved and not repeated or lost; refreshing the page
  re-posts rows that are already Approved and approves nothing twice. A pick shows every
  option with what it gives and, indented under it, the choices inside it (Descendant of
  Count Jocalo dot 2: the ten skill sets, each skill's specialty or first dot), not only
  "choose tools of the trade". The name is identified by the repeat-purchase guard's own
  matcher (`_identify_loresheet`, #590), so `Theo Bell`, `theo-bell`, `THEO  BELL`,
  `theo_bell` and a dropped "The" all find the dot; once-per-sheet effects are not shown
  again when the sheet already holds another dot of the loresheet. *Not knowing is not
  nothing:* with no readable catalogue, a name it does not know, a dot or an effect kind
  it cannot read, two catalogue copies that disagree, or a lookup error, the page says the
  dot's grants **could not be looked up** and to check them, never that it gives nothing;
  only a dot with play notes alone (or no effects) says there is nothing to add, and a
  banned dot says so. *Nothing is written:* no sheet entry, no Backgrounds-tracker row,
  no migration, no Sheets change, and a lookup failure never blocks an approval.
  *Deliberately not widened:* `held_dots()` and `loresheet_grants()` are unchanged. Their
  callers are `roster_backgrounds()` (what approval puts on the tracker), the submit-time
  background write-ups and overflow, loresheet bans, Discipline prices and Mawla
  (`cc_xp`), flaw links, merit restrictions, required powers and staff power notes, the
  draft review page and the approval refusals (`effects_unavailable`); recognising typed
  names there would add backgrounds to the tracker when a character is approved again,
  make Disciplines cheaper, and start flagging or refusing characters who already hold a
  typed-name dot, so the wider matching lives only in the new
  `app/cc_loresheet_spend_gives.py` (the same choice `cc_xp` made with `loose`, #582). A
  test holds a character with typed-name dots against each of those callers and shows
  they answer as before. The bot approves nothing (it submits spends and posts the
  player's review result), so no bot output changes. Step 2 (#649, after go-live) asks the
  player for the choices at purchase and applies the grants on approval. *Every field is
  shown:* each effect is rendered from its own catalogue fields (ratings, per-option limits
  and "exactly" or "up to", optional splits such as the Nictuku haven security, notes and
  scoped markers, "no teacher needed", specialties outside the one-per-dot limit, amalgam
  substitutions in the right direction, required powers and staff checks), and a field the
  page does not know says it could not be looked up instead of being left out. *Who may
  take the dot:* the loresheet's and the dot's clan restriction, the bloodline requirement
  (with a warning when the sheet already holds another bloodline loresheet, found through
  the ruling checker, typed names, ids, Freebies merits and the legacy merit names),
  restricted and pending statuses, and whether the character's clan matches when the sheet
  states it, appear above what the dot gives with a "check eligibility" tag on the pending
  row. The site does not enforce any of this on XP purchases, so it says to check, never
  that approval is refused. Tests: `tests/test_loresheet_spend_gives_648.py`,
  `tests/test_loresheet_spend_gives_fields_648.py` (a walk over every effect of all 153
  loresheets), `tests/test_loresheet_spend_gives_eligibility_648.py` and
  `tests/test_loresheet_spend_gives_single_648.py` (the page after a single approval,
  Pure Ventrue Lineage dot 4, refresh, non-Loresheet redirect), through the real player, pending, review,
  approve and bulk-approve routes (fixed grant under four spellings, a split, a pick, nested
  picks, an unnamed specialty, play notes only, an unknown name, a dot the catalogue lacks,
  a missing catalogue, a failing lookup, bulk attribution in either order, fifty dots in
  one bulk approval, refresh, escaping of every printed string).

- **Deny is refused unless the spend is pending (Fixes #650).** Staff could press Deny on
  an already **approved** spend: it became Denied with a cost of 0, so its XP came back
  (XP is derived from approved spend rows), but the dot stayed on the character's sheet,
  because only Reverse takes the dot off. `DBService.deny_spend` is now one status-checked
  `UPDATE ... WHERE status = 'pending'`, like the approval writes, so an approval landing
  between the route's read and the write cannot be denied either. A refused Deny changes
  nothing (no status, cost, audit row, Sheets-mirror call or success message) and tells the
  staff member why; for an approved spend the message points to Reverse on the Spend
  History page. A spend's own page (`/spends/<id>`) now shows Approve and Deny only while
  it is pending, a Reverse form when it is approved, and a plain status card otherwise (the
  pending queue already listed only pending spends, and Spend History already offered
  Reverse on approved ones). Nothing repairs a spend that was already denied this way:
  it reads `status = 'Denied'` and `verified_cost = 0` while its dot is on the sheet (the
  audit log has an `approve_spend` entry and then a `deny_spend` entry for the same
  character and trait). No schema or migration change. Tests:
  `tests/test_deny_pending_only_650.py`.

- **Staff sheet editor: creating a sheet by hand works, and Save no longer overwrites
  newer changes (Fixes #643, #644).** *#643:* Save on a character with no living sheet
  raised an `IntegrityError` (the new draft was built with `player_discord_id=None` on a
  NOT NULL column). It now records the linked player's Discord id, or `''` for a character
  with no linked player (the convention `characters.player_discord` and the API already
  use); the new sheet is not a pending draft for anyone. *#644:* the POST looked the
  approved draft up again and the forms carried nothing to say which sheet they were drawn
  from, so a dot added (or a newly approved import) while the editor was open was lost on
  Save, Delete could remove a freshly approved import, and a create could replace a sheet
  made meanwhile. Every form on `/roster/<name>/edit-sheet` (save, delete, add and remove
  specialty, record and clear the Trade Among Equals pick) now posts the draft id and a
  fingerprint of the stored sheet (the `review_fingerprint` helper the approval pages use;
  "no sheet" has its own marker). A POST for any other sheet, or without the fields, is
  refused with a **409** and a plain message, and nothing is written. The write itself also
  names the sheet that was read (a conditional UPDATE or DELETE, like the approval routes),
  and a create takes the character's write lock and looks again, so a change landing
  between the check and the write is refused too. A refused Save shows the staff member's
  text back, with the sheet as stored now beside it, and stays tied to the sheet it came
  from, so Save is refused again until the editor is reloaded; a refused specialty add
  keeps the skill and specialty typed. The specialty route also gained the conditional
  write it lacked (a save landing mid-request was overwritten); the Trade Among Equals
  route already had one, but it now also checks the page it was drawn from, and its
  refusal when the sheet changed mid-request is now a **409** page instead of a 302 with a
  flash message. No schema or migration change. Tests:
  `tests/test_staff_sheet_editor_races.py` and additions to
  `tests/test_staff_trade_among_equals_pick.py`.
- **Deleting a coterie hands its donated backgrounds back whole (Fixes #645).**
  Staff **Delete Coterie** cleared each donated background's `donated_coterie_id`
  but did not cancel the coterie's outstanding blanks, unlike a player withdrawing
  a donation (`undonate_background`) or staff removing a member (`remove_member`).
  A background the coterie had blanked went back to its owner with those dots still
  blanked (a Haven at 3 dots showed 2 blanked, 1 available) until their release
  night, with no coterie left to spend them. `delete` now calls
  `discard_outstanding_blanks` on every donated background, whoever owns it, in the
  same transaction as the delete and its audit row, so a failure anywhere leaves
  the coterie, its donations and their blanks exactly as they were. Released lots
  are history and stay; other coteries are untouched. The `coterie_deleted` audit
  entry now lists the donations returned and the dots cancelled
  (`... Donations returned: Haven of Fiora (2 blanked dot(s) cancelled), Contacts of
  Fiora. 2 blanked dot(s) cancelled in all.`); a coterie with no donations keeps the
  entry it had. No migration: blank state still lives only in
  `character_background_blanks`. Coteries deleted before this change are not
  repaired: a background left blanked by an earlier delete still returns on its
  normal release night.
- **Atlas domain borders follow real streets, rivers and the county line (Refs #497,
  #639).** The nine domain outlines were rough hand-drawn polygons that put real
  places in the wrong domain (Crieve Hall showed as Midtown, Glencliff as Antioch,
  Wedgewood-Houston as South Nashville). They are replaced by the owner-approved
  redrawn borders, drawn along interstates, main roads, the Cumberland and Stones
  rivers and the Davidson County boundary. *Source and licence:* the lines are
  derived from **OpenStreetMap data, © OpenStreetMap contributors, ODbL 1.0**
  (<https://www.openstreetmap.org/copyright>). The licence line is recorded in the
  GeoJSON provenance, in `docs/reference/maps/README.md` and `docs/ATLAS.md`, and
  shown under the atlas list; the map's always-visible attribution still credits
  OpenStreetMap. *How it is built:* the reference KML is untouched (a test pins its
  SHA-256). The borders are a separate checked-in file,
  `docs/reference/maps/mcbn-domain-borders.geojson` (full detail, one polygon per
  domain), and `apps/web/scripts/build_atlas_geojson.py` replaces ONLY the geometry
  of the nine domain features with them, matched by name; names, ids, descriptions,
  styles, merits and sewers are unchanged, and a rebuild cannot bring the old lines
  back. *Simplified as one shared topology:* the script splits the nine rings into
  arcs shared between neighbours, simplifies each arc once (Douglas-Peucker, 12 m)
  with its junctions fixed, and rebuilds the rings, so neighbouring domains keep an
  identical common edge (simplifying nine polygons separately opened about 18,000
  m² of gaps and 23,500 m² of overlap in the same data). 3,294 source vertices
  become 1,461; the served GeoJSON grows from 37 KB to 67 KB. *One agreed change to
  the approved draft:* the jagged Midtown / West Nashville line near Belle Meade
  (I-440 down to Harding Place and the hook at the Belle Meade place node) is a
  smooth curve; about 0.8 km² moves from Midtown to West Nashville. Belle Meade, its
  country club and Saint Thomas West stay in West Nashville (Saint Thomas West now
  has about 840 m of room, it had 230 m), Green Hills and Forest Hills stay in
  Midtown, and two tiny kinks on North Nashville's north-west wedge were removed.
  Nothing reads the polygons except the map and its label placement: there is no
  "which domain is this point in" lookup anywhere yet (the open haven-pins PR #638
  only takes the extent of the file, which is unchanged to 0.002°). No schema or
  migration change. Tests: `tests/test_atlas_borders.py` (nine valid single
  polygons; shared edges exact in opposite directions and one outer loop; a
  scan-line overlap check; all 44 merits in their listed domain; Crieve Hall,
  Glencliff and Chestnut Hill in South Nashville, Wedgewood-Houston in Downtown, the
  airport in Donelson, Neelys Bend in Madison, Bells Bend in North Nashville,
  Cockrill Bend, Belle Meade, its country club and Saint Thomas West in West
  Nashville, Green Hills and Forest Hills in Midtown; the smoothed line; every
  dropped vertex within the tolerance) and new cases in `tests/test_atlas.py`. The
  place checks fail on the old KML polygons (exactly the three places above).

- **Characters link to their Chronicle Wiki page, and the roster's portrait flag reads
  only character pages (Refs #497).** From the wiki-use audit. The staff roster list
  (the portrait column's icon is now the link), the roster character page (a "Wiki
  Page" button), My Characters (a book button beside the sheet button) and the player's
  character page (a "Wiki page" line under the clan line) now link to the page of the
  character, opened in the same tab. The page is the one in the `characters` wiki
  category whose title is the character's name, matched with the app's name key
  (Unicode-folded and case-folded, never SQL `lower()`, #602), so `Éva` finds a page
  titled `éva` or typed with a decomposed accent. A name that matches no page, or more
  than one page, shows no link: ambiguous means none. If two roster characters share a
  key (`Éva` and `éva`) only a page spelt exactly like the character's name is theirs.
  A player is only linked to a page they can open (`active` or `upcoming`; a draft or
  archived page would 404), and a duplicate they cannot see does not make the name
  ambiguous for them; staff are linked to any status, so for staff a draft duplicate
  does. The roster rows are no longer one big `<a>`: the name is a link stretched over
  the row (Bootstrap `stretched-link`), so the row still opens the character page and
  the wiki link can sit inside it without nesting anchors. *Portrait flag fix:* the
  roster's portrait column and its "Missing Portrait Only" filter built their page map
  from every wiki page by lower-cased title, so a coterie or location with a
  character's name (and its cover image) gave that character a portrait. They now read
  the `characters` category only, with the same name key; yes (page with a cover image),
  no (page without) and none are unchanged for a correct input. Both read the wiki
  once per request, not once per character (`app/wiki_links.py`). No schema change.
  Tests: `tests/test_wiki_character_links.py` (the flag tests fail on the old code) and
  three local e2e specs plus a 390 px check in `phone-width`.

- **Cleanups batch 5: local e2e runner docs and name cap (Refs #601).** Wording, docs
  and test changes only; nothing under `apps/web/app` or `apps/character-app/src`
  changed. `docs/LOCAL_E2E_RUNNER.md` now lists the long-draft-name test (#630) in
  both its `phone-width` bullet and its coverage table, and its test count is now
  48. `uniqueName` in `apps/character-app/e2e-local/support.ts` no longer caps names at 32 characters
  (the cap worked around #630, now fixed); it keeps a 64-character sanity limit, and
  its comment and the one in `phone-width.spec.ts` say so. Two over-long lines
  were wrapped (the runner doc's 7.7 paragraph, one line of the e2e-local entry
  above). The batch 4 review nits about `DotenvOrderTest` hooking the `app` import and
  about a vendored or version-less python-dotenv were already done in slice 3 (#631).

- **A Standard Ancilla now starts at Blood Potency 2 and Humanity 6, as its card
  says (Refs #626).** The Creation Path card reads "−1 Humanity … Blood Potency 2",
  but the creator recomputed both after the pick from the generation and predator
  type alone, so a Standard Ancilla was saved (draft and roster living sheet) with
  Blood Potency 1 and Humanity 7. Both are now derived with the Ancilla base: Blood
  Potency 2 and Humanity 6 (7 − 1), with the predator type's changes added on top
  (a Blood Leech Ancilla is 3 and 5). Only the Standard path changes: other age
  categories, mortals, ghouls and In Memoriam keep their values, and the web app
  does not recompute either number. *Drafts already saved:* the creator's draft
  schema goes from version 10 to 11 (`packages/api-contract/cc_schema.json`, an
  added history line only). A Standard Ancilla draft saved below version 11 has
  its Blood Potency and Humanity worked out again when it is loaded, with the same
  calculation the creator uses on every later step (so the predator type stays on
  top, and whatever figures the old creator saved, 1 and 7 or the picker's 2, give
  the same answer), and is then stamped version 11. This runs wherever a stored
  draft is loaded, including resuming from the browser (which used to skip the
  upgrade for a draft that already read as valid) and the server drafts. No other
  character is touched and a draft already at version 11 is not recalculated. The
  web app flags every draft older than version 11 as written before this change on
  the staff review page, as it does for any schema bump. Nothing already stored is
  rewritten: a roster sheet saved before this fix keeps its old numbers until it is
  opened and saved in the creator, or staff correct it. Two neighbouring slips are
  fixed with it: changing the age category now recalculates Blood Potency and
  Humanity (a Standard Ancilla who switched to Neonate kept Humanity 6), and
  confirming a predator type now works them out from the new predator, where it used
  the one being replaced (a Sandman changed to Consensualist saved Humanity 6, not 7).
- **My Characters no longer scrolls sideways for a very long unbroken name (Refs #630).**
  A draft or character named with one unbroken word of about 35 or more characters made
  the row's name column as wide as the word, pushing the Edit and Delete buttons off a
  390 px screen (60 characters overflowed by about 210 px). The name columns on the
  My Characters page now carry a `list-row-name` class (`min-width: 0`,
  `overflow-wrap: anywhere`) so a long name wraps, and the button groups keep their
  size. Rows with ordinary names look the same. CSS and template only: no stored data,
  route or behaviour changed. Held by a markup and stylesheet test in the web suite and
  a new `phone-width` spec in the local e2e runner (a 60-character draft name at 390 px:
  no sideways scroll, Edit and Delete on screen).

- **A Starting XP loresheet dot is named on the player's sheet pages (Refs #625).**
  The creator stores a Starting XP loresheet purchase as `{loresheet_id, dot}` with no
  name, and the sheet page (`/player/<name>/sheet`) and the inline sheet on the
  character page printed `ls.get('name', '?')`, so the LORESHEETS row read `?`. It now
  reads `"<Loresheet>: <Dot>"` from the loresheet catalogue (for example "Relics of the
  Veil: The Nails of Dismus"), as a Freebies merit of the same dot is named. An entry
  that carries a name (a sheet import) keeps it; when the catalogue cannot name the dot
  the row shows the loresheet's name, then the stored id, then `?`. Display only: no
  stored data, pricing, approval or XP behaviour changed.

- **The local e2e runner covers more of the manual plan, and its launcher checks
  are tighter (Refs #432, slice 3; Refs #601).** Nothing on the web app changed:
  no pricing, approval, XP, audit or database behaviour, and `packages/` and
  `.github/` are untouched. `npm run e2e:local` now runs five more spec files
  against the real Flask app on a throwaway SQLite database, with no Discord,
  `.env` or shared environment. `review-xp-figures` reads the staff review page's
  Creation XP card as text for five honest neonates (15, 6, 5 and 3 XP unspent, and
  one overspent): the budget, spent and banks-into-play figures, the forfeit
  warning's wording at 15 and 6 and its absence at 5 and 3, and that the roster's
  `creation_xp` equals the banked figure (plan 3.2, 3.3, 3.4, 3.7). `damaged-sheet`
  gives a submitted draft each of the five wrong-typed fields plan 7.15 names:
  staff see the damaged notice and no Approve button, a hand-built approval
  carrying the right fingerprint is refused as damaged (not as stale), Request
  Revision works, and a control with a text `touchstones` approves. `review-page`
  covers 7.7 (a draft at schema version 3, 8 or none lists exactly what it missed
  and still approves), 7.8 and 3.10 (Helena's dots on a Brujah are listed and
  badged *Not open to clan* and approve; an unknown loresheet id is listed as *could
  not be checked* and its approval is refused) and 3.6 (a Brujah who chose Camarilla
  or Hecata is filed under it, not under the Anarch the clan maps to).
  `unencodable-text` covers the request half of 7.10 (a lone surrogate in four
  places is refused with `400` on save and on create, and nothing is stored or
  audited). `roster-name-match` covers 3.8 and 3.8a (a same-player draft links
  and leaves the roster character's XP alone; another player's, and a character
  staff added with no player, are refused). *Launcher:* a python-dotenv that can be
  imported but whose version cannot be read (a vendored copy, or metadata with no
  `Version`) is now refused, where "no metadata" used to read as "not installed";
  the order test now notices the import of `app` itself, not just the call to
  `create_app()`, and no longer needs an installed `werkzeug` (so `-I` hiding a user
  site-packages cannot break it); a `SIGTERM` or `SIGHUP` during the launcher's
  cleanup no longer skips the steps after it, with tests for both. The launcher
  also switches off the app's 120-requests-a-minute per-address limit on the scratch
  app (every test shares 127.0.0.1, so `--repeat-each` was refused with `429`),
  with a test that the app refuses without it. Generated names are repeat-aware
  and at most 32 characters (a long unbroken draft name overflows My Characters on
  a phone: #630). Not done: a
  second Ctrl-C still `SIGKILL`s the launcher before it can run its leftover-process
  sweep (it needs a separate sweep command). *Docs:* `docs/LOCAL_E2E_RUNNER.md`,
  the manual test plan and `docs/TESTING_CHARACTER_CREATION.md` list which steps
  each spec covers and which stay manual, plan 7.8 now says an unknown loresheet id
  blocks approval, and the tables in the runner doc that could not be wrapped are
  lists.

- **Atlas: a new map front end, MapLibre GL over OpenFreeMap (Refs #497, #627).**
  Owner decision on #627: build the new Atlas with OpenFreeMap and keep today's
  borders. The map now draws OpenFreeMap vector tiles (no key) in a dark style
  with MapLibre GL JS 5.24.1, replacing Leaflet and the CARTO raster tiles. Each
  domain has its own colour and name; merit pins take their domain's colour, are
  small dots zoomed out and carry the merit type's icon zoomed in; the sewers are
  dashed lines. New search (names first), one-at-a-time merit-type chips and a
  detail card. Kept: the login requirement, `401` on `/atlas/data.json`, the
  server-side field allowlist (the data output is unchanged), the coteries list
  with wiki links, layer toggles, the keyboard-usable list and text-only
  rendering. Fixed against the mock-up: a domain's name is drawn on top of the
  pins at the point farthest from them; the selected domain's border is drawn
  above every other border; the detail card leaves the attribution clear on a
  phone. If the tiles fail, the domains, sewers, merits and their labels still
  draw with a notice above the map; with no WebGL the map is replaced by a notice
  and the list, search and chips keep working. MapLibre, 19 Bootstrap Icons
  (1.13.2, MIT) and the Noto Sans label glyphs (OFL) are vendored with their
  licences, and Leaflet is removed. **Removed:** the `CARTO_BASEMAP_KEY`
  setting and env var (nothing else read it, and no workflow in `.github/`
  mentions it, so none was touched). The app sets no Content-Security-Policy, so none was
  changed; `docs/ATLAS.md` lists what MapLibre would need if one is added. No
  boundary geometry, database, `packages/` or workflow change. Review repairs:
  focus moves to the detail card after a list or search pick and returns to the
  list item, search box or map on close; a search pick hidden by the merit chip
  now resets the chip; a missing TileJSON (or any non-empty-tile failure) raises
  the street-map notice, while a 404 on a single tile does not; attribution links
  carry `rel="noopener noreferrer"`; closing a card opened by clicking the map
  returns focus to the map canvas (not its unfocusable container); DOM tests
  (jsdom) cover these.

- **A tool to clear the roster before go-live (#623).** `apps/web/scripts/clear_roster.py`
  deletes every character in any status, with their claims, spends, ledger entries,
  backgrounds and blanks, wish list, coteries (members, invitations, advantages), boons,
  contact threads and messages, scene requests, and the approved drafts. Name-keyed rows left behind by characters deleted
  earlier go too; the dry run lists them apart as orphans, and lists names that fit
  several characters differing only by capitals as ambiguous (nobody's by the app's
  rule; deleted as well). Play periods, settings, creation restrictions, the audit log,
  wiki pages, plots and scenes, Discord stats and every unapproved draft stay, and every table
  on neither list is left alone and counted in the dry run and the zip's manifest.
  **A choice for the owner:** a keep-list draft (`draft`, `submitted`,
  `revision_requested`, `sheet_review`) that is linked to a roster character cannot stay
  as it is, because the link is a foreign key to a character being deleted. The dry run
  lists these and `--apply` refuses, writing nothing, until `--linked-drafts delete`
  (delete them with the roster) or `--linked-drafts detach` (keep them, clear the link;
  the zip holds their rows as they were) is given; the choice is checked again under the
  write lock. Detach keeps a draft's content, not its place: approving a detached sheet
  import only marks it approved (no character is created or linked; tested through the
  real staff approve route), while approving a detached creator draft makes or finds a
  roster character by name (read from the code, not tested). Approved
  drafts, and denied or superseded drafts linked to a roster character (not on the keep
  list), are deleted under either choice and do not need one. The default is a dry run that
  changes and writes nothing; `--apply` needs `--expect-characters N`, writes a zip of
  every row to delete, reads it back, takes the write lock first, requires the live rows
  to equal the zip, and deletes in one transaction (any mismatch or failure deletes
  nothing; the zip is never overwritten and `--apply` creates its output directory; if the COMMIT's result is lost it says UNKNOWN, even if the clean-up
  rollback also fails). It opens only the database (read-only for SQLite, never creating
  a file): it does not run the app factory, so no `create_all`, no migrations and no
  Sheets client, and it refuses a schema that is not current rather than fixing it. It
  never retires anyone or touches Discord. In the runbook the roster is cleared **before**
  the nights are archived (the archive refuses while an active character holds an
  outstanding blank). Run steps, and which statements are tested and which only read from
  the code, are in `docs/RELEASE_2027-01-04_SERVER_TIME.md`. The app is unchanged. Tests
  on SQLite and the fake Turso (now able to enforce foreign keys) go through the script's
  real database entry point and cover every table, kept tables, drafts, name reuse,
  refusals, a concurrent edit, rollback, a second run, a byte-identical dry run and the
  archive order.

- **Bot `/roll`: a roll with no successes now reads "Failed" (Refs #430).** The
  owner settled the open dice questions on #528: a zero-success roll reads
  "Failed" rather than "Total Failure" (a Hunger 1 still makes it a Bestial
  Failure); the Rouse reroll stays manual; Remorse is 10 - Humanity - Stains, at
  least 1; a pair of 10s that misses its difficulty reads "Failed". Only the label
  and colour changed, and the commands stay off unless `DICE_COMMANDS_ENABLED=true`.
  Nothing on the web app changed.

- **Cleanups, batch 4: local e2e runner order, a `/roll` fallback test and doc
  wording (Refs #601).** Nothing on the web app, no pricing, approval, XP, audit
  or database behaviour changed, and `packages/` and `.github/` are untouched.
  *Local e2e runner (#432):* the launcher now checks the installed python-dotenv
  in `main()` before it imports the app (it used to check after `create_app()` had
  already read `.env`, which is too late to keep `.env` out); a new test starts the
  launcher with a stand-in app and shows an old python-dotenv stops it before
  `create_app()` is reached, and a new enough one does not. *Bot `/roll` (#430):*
  new tests pin the `withResponse` fallback: with no message resource on the
  reply, the menu still works through `fetchReply`, and when `fetchReply` fails
  too the menu is dropped, the roll stays shown as rolled and the reason is
  logged. *Docs:* `docs/LOCAL_E2E_RUNNER.md`, the manual test plan and the
  launcher's header say that 3.2's figures are asserted only in 7.1 and 7.3, that
  3.3 is covered only on those edited sheets (and 7.4's cap of 5), that a player
  is turned away from the staff pages (a redirect or a 403) while a forged approve
  goes to login, and that the python-dotenv check is the launcher's, before the
  app is imported; the runner doc's dead link to its Sessions section (the heading
  now says three players) is fixed; the over-long lines are wrapped. The coterie entry for #395
  now labels its round 4 and round 5 text (rounds checked against the PR's
  commits) and puts the base text before them.

- **The local e2e runner covers more of the manual plan (Refs #432, slice 2).**
  `npm run e2e:local` now runs five more spec files against the real Flask app on a
  throwaway SQLite database, with no Discord, `.env` or shared environment: the
  revision cycle (Set 4, steps 4.1 to 4.5, with the audit row), submit refusals (no
  background stories through the wizard, and `422`s for no stories, an overspent
  Starting XP budget and a flaw missing its detail), tampered sheets and the
  ownership and role checks around them (Set 7: 7.1 to 7.5, and 7.9's
  `backgrounds = 7` variant only), name and
  category normalisation at approval (Set 6: 6.1 to 6.5 and 6.7), and the player's
  pages and a full creator walk at 390 px wide. The launcher now signs three made-up
  player sessions besides the staff one (per-run secret, scratch database only): two on
  the creator's pilot list, so that a second player the creator is open to meets the
  ownership check itself (and not the rollout gate) on someone else's draft, and one on
  no list, which meets the gate. The guard pins the app's effective creation mode and
  pilot list. There is still no login route, flag or setting
  in the web app, and nothing under `apps/web/app`, `packages/` or `.github/` changed.
  `docs/LOCAL_E2E_RUNNER.md` has a table of which plan steps each spec covers, and
  `docs/MANUAL_TEST_PLAN_CHARACTER_CREATION.md` points to it from each set it touches,
  saying which steps stay manual (among them 2.13, the other 7.9 variants, and 3.2 on an ordinary draft; the review
  page's budget, spent and banks figures are asserted only for the tampered sheets in 7.1 and 7.3).
  The plan's 2.15 and 7.5 wording now matches what the app does: a submitted draft
  leaves a player's Pending Drafts list on purpose, and an unknown age reads Neonate but
  banks 0 creation XP.

- **Cleanups, batch 3: the local e2e runner and the `/roll` command (Refs
  #601).** Hardening, wording and tests only; nothing on the web app, no
  pricing, approval, XP, audit or database behaviour changed, and `packages/`
  and `.github/` are untouched. *Local e2e runner (#432):* the launcher now
  refuses to serve under python-dotenv older than 1.2, which ignores
  `PYTHON_DOTENV_DISABLED` (the lock file pins 1.2.2); it ignores `SIGINT`, so
  Ctrl-C no longer lets its sweep `SIGKILL` Playwright before the runner's
  `SIGTERM` lets it save its trace; and the runner refuses a Node whose binary
  is not named exactly `node` (the sweep matches only that) as well as one
  whose path has whitespace, a check that now has a test. The over-long lines in
  `docs/LOCAL_E2E_RUNNER.md` are wrapped. *Bot `/roll` (#430):* a click on the
  reroll menu by anyone but the roller now gets a private "Only the roller can
  reroll this." instead of "This interaction failed", and a test pins that the
  roller check stays; if updating the message fails after a reroll, the message
  is edited to show the current result and the menu is removed; the reply is
  requested with `withResponse` (the `fetchReply` option is deprecated in
  discord.js 14.25); one success reads "1 success", not "1 successes"; and
  the Failed embed colour is no longer `0x000000`, which Discord draws as no
  colour. `docs/BOT.md` loses the "The brief was to" wording and its rules table
  now states two scoring choices the code already made (Hunger 10s are paired
  first; a pair that misses its difficulty is Failed). The `rouse.ts` header and
  the dice-commands entry below now say what `docs/BOT.md` says about Blood
  Potency. Not done here, and still on #601: the other nits listed there.

- **Staff can record a character's Trade Among Equals pick after approval
  (#582, item 1).** A character who buys Low Clan dot 4 with XP after approval
  has no pick on their sheet, so a spend of the Discipline they meant was priced
  out-of-clan (#480). On the staff **Edit Living Sheet** page
  (`/roster/<name>/edit-sheet`) a **Trade Among Equals** card, shown only for a
  sheet that holds Low Clan dot 4, says what is priced in-clan now and lets staff
  **Record pick** (a Low Clan Discipline that is not the clan's own and that no
  loresheet dot already prices in-clan; the same test pricing uses, so a recorded
  pick is never stale on arrival) or **Clear pick**. Clearing deletes the saved
  entry, which puts the sheet back on the first-bought rule (#480): the first
  eligible Discipline bought with Starting XP, if any. It is not a "no discount"
  setting. The pick is saved where the creator saves it
  (`loresheet_choices["low-clan:4:<n>"]`), so the player's spend form, the wish
  list and staff approval read the same value. One commit writes the sheet and one
  `staff_trade_among_equals_pick` audit row (staff name, character, the
  Discipline and what the pick was before; log-only, as the Sheets mirror carries
  no sheet JSON); the write names the sheet it checked, so a save landing
  meanwhile is not overwritten. No XP is charged. A bad request (no sheet,
  unreadable sheet or saved choices, no Low Clan dot 4, a Thin-blood, a
  Discipline that cannot be priced, an over-long value) is refused with a plain
  message and saves nothing; staff only (a Thin-blood's saved pick can still be
  cleared). A Low Clan dot 4 bought after approval is stored as typed ("Low
  Clan"); the card and a **recorded** pick recognise it the way every other
  loresheet comparison does (#590). **No existing sheet's price changes**
  without a recorded pick: creation pricing, the staff creation review and the
  open-choice check still match the catalogue's id exactly, and a sheet that
  holds the dot only as typed never gets the first-bought fallback. Known and
  not new: a staff save in the raw JSON editor, or a spend approval, rewrites
  the whole sheet from what it read earlier, so it can overwrite a pick
  recorded in between; this change guards only its own write. Not changed: the
  Sheets mirror's price for such a spend (#582 item 2) and the bot's `/xp
  spend-cost` preview (item 3), which wait until after go-live.
- **V5 dice commands for the Lasombra bot: `/roll`, `/rouse` and `/remorse`,
  ported from Saulot and off by default (#430, refs only).** The owner's answer
  on #528 was that Saulot's roller moves into Lasombra so the table can stop
  rolling with The Eldest. The three commands are new and are **not registered
  unless `DICE_COMMANDS_ENABLED=true`** (default `false`, read once at startup),
  so shipping a bot image with this change adds nothing to the guild. Scoring
  follows the owner's rulings: a messy critical is a pair of 10s with at least one
  Hunger 10; a bestial failure is a failed roll with a Hunger 1; Difficulty is
  optional (1-15) and, left blank, a roll fails only on zero successes; a pair of
  10s is four successes. `/roll` takes Hunger, Blood Potency (Blood Surge dice and
  a Rouse check), a specialty (+1 die) and an optional Rouse check, and offers a
  menu to reroll up to 3 regular dice with Willpower, including ones that already
  succeeded. `/remorse` rolls the unmarked Humanity boxes (10 - Humanity - marked
  Stains, at least 1), refuses when no Stains are marked, and says whether Humanity
  falls. Nothing is saved anywhere: the bot writes no Hunger, Willpower or
  Humanity (#528 Q18 is after go-live), and the hunt consequence monitor stays off
  and untouched. `/frenzy`, `/resonance`, `/compulsion` and `/wake` are not ported:
  no rules are recorded for them. Command files can now carry an `enabled` flag
  that the registry reads, which is how this is gated. `packages/` is unchanged.
  The owner settled the open questions on 29 Dec (see the entry above), so
  `docs/BOT.md` now records them: the Rouse reroll stays a manual choice because Saulot's reroll has no Blood Potency link
  and the repo's only table (`discRouse`) is about Discipline power levels, which
  `/roll` and `/rouse` do not know. Tests: 81 new in `apps/bot`, including a check of
  each rule that fails when the rule is broken.
- **Mystic of the Void reads its Oblivion powers from the generated catalogue
  instead of a second hand-written table (Refs #545, item 4).** An internal
  refactor with no change a player or staff member can see. `OBLIVION_POWERS` in
  `app/cc_mystic_of_the_void.py` was a copy of the Oblivion block of
  `Disciplines.ts`, kept equal by a creator test that parsed the Python source.
  It now reads the Oblivion entries of `discipline-power-catalog.json` (the file
  `npm run catalog` already writes for Ingrained Discipline powers), so there is
  one place to add a power. The 22 names and levels are unchanged and in the same
  order, checked by diffing a dump of the table before and after; nothing under
  `packages/` changed. Where the catalogue is missing or unreadable (a checkout
  that has not run `npm run catalog`; CI builds it and requires it) a power chosen
  for the merit is refused at submit as unverifiable, with one message saying the
  catalogue is missing, rather than as "not an Oblivion power", and counts as known
  for no Ceremony; a merit that names no power is unaffected. The creator's parity
  test now compares the catalogue's Oblivion entries to `Disciplines.ts`.
- **Two phone-width fixes (#601).** On a 375 px screen the creator's top bar was
  wider than the screen once the logo had loaded, so the *Open side bar* button sat
  13 px off its right edge (28 px wide, x 360 to 388). Below 480 px wide, *My XP* and
  *Wiki* now show their icon only, as *Sign out* and *About* already did; their names
  stay as the link's label and tooltip. The button now ends 16 px inside the edge at
  375 and 360 px, and about 13 px inside at 320 px. And the staff **Activate Coterie** button on a coterie's
  manage page was 30 px tall on a phone: it is now 44 px tall below 768 px wide
  (unchanged on a larger screen). The other small (`.btn-sm`) buttons on that page are still 30 px.
- **Coterie formation sign-off and the rest of its lifecycle now write audit
  entries, and two staff acting at once can no longer both win (#395, refs
  only).** Local testing found that staff **Approve Formation** committed with no
  audit row, although activation (#549) already wrote `coterie_activated`.
  Approving, sending back, deleting and creating a coterie, a player proposing
  one or submitting it for sign-off, and staff approving or denying a background
  donation now each write one, in the same commit as the change. New actions:
  `coterie_formation_approved`, `coterie_formation_sent_back`,
  `coterie_formation_submitted`, `coterie_proposed`, `coterie_created`,
  `coterie_deleted`, `coterie_donation_approved`, `coterie_donation_denied`.
  Rows carry names and the outcome only, never the text of a note, flaw or
  description (a send-back says notes were given, not what they said). The two
  donation actions name the character and follow a character rename; the others
  name the coterie and do not. If the audit write fails the route changes
  nothing and says so; if Turso may have applied the commit but the answer was
  lost, it says it could not confirm and to check the audit log before
  retrying (it no longer claims "nothing was changed").
  **Races fixed (also present before this change):** each state check ran on an
  unlocked read, so a simultaneous Approve Formation and Send Back both
  returned success and could leave a signed-off coterie `forming` and active
  (players could edit it again), and two approvals wrote two rows. Each route's
  first write is now a conditional `UPDATE ... WHERE` the state is still the one
  it checked (the pattern spend approval uses); the loser is refused ("no longer
  awaiting sign-off", "no longer pending", "not in the formation phase") and
  writes nothing, including no audit row. This covers approve, send back,
  submit, delete, and donation approve and deny.
  **The creation edits are serialised against submission and sign-off too.**
  Submission used to validate the pool (every dot spent, no invitation pending)
  and only then flip the state, and the routes that change the pool checked
  "forming" on an unlocked read, so a paused allocation, flaw, removal,
  invitation answer or member pool advantage could land after sign-off (an
  unreviewed background on a spent pool, a flaw's bonus dot on an approved
  coterie), and a removal between validation and submission produced an approved
  coterie with no allocations and two unspent dots. Now `creation_allocate`,
  `creation_flaw`, `creation_remove` and `accept_invitation` take the write lock
  first with a conditional `UPDATE ... WHERE creation_state = 'forming'` and
  re-read the pool under it; `add_advantage` (a member spending the pool) takes
  the lock before it reads the pool; and `submit_for_review` takes the lock and
  flips the state before it validates, rolling the flip back if validation fails.
  The loser is refused with a plain message for its route ("not in the formation
  phase", "Cannot edit allocations after sign-off", "no longer in the formation
  phase", or the empty-pool message for a spend) and changes nothing.
  Staff-only corrections (adding or removing a member, domain and advantage
  edits) are deliberately not locked: a staff edit is itself the review.
  Sheets: these routes make no immediate Sheets mirror call, but the nightly
  reconcile (`_reconcile_audit`) copies audit rows to the sheet like any other
  action. The audit page now links a target to the roster only when it is an
  existing character (a coterie name linked to a 404). No schema change.
  **Round 3:** accepting an invitation now re-checks eligibility (character
  already in a coterie, player already acting here, character inactive,
  invitation still pending) after the lock, so two of one player's characters, or
  one character invited to two coteries, can no longer both join by answering at
  the same moment (the second answer is refused; before, the pool could hold six
  dots instead of four, or a character sat in two coteries). Declining or
  withdrawing an invitation is a conditional update, so it can no longer relabel an
  invitation that was just accepted. The acting member is re-read under the lock,
  so a member removed by staff mid-request is refused, not an error. The internal
  creation marker (`__creation__`) is reserved: it is refused in the name or notes
  of a pool advantage and in a donation's flaw notes, so a five-dot "creation
  flaw" can no longer be forged through `/advantages` (before, with that note it
  passed the four-dot formation limit, and could be added after approval). Rows
  already stored with a forged marker are not repaired by this.
  **Round 4:** proposing re-checks the proposer's character after its first
  write, so one character cannot end up in two coteries; creation allocations,
  flaws and pool advantages refuse zero, negative and fractional dots, and huge
  ones; and two refusals that raised (accepting an invitation to a coterie staff
  just deleted, spending after staff removed you) are plain messages.
  **Round 5:** every route that takes the write lock (propose, accepting or
  declining an invitation, withdrawing one, allocating, flaws, removals,
  submitting, a pool advantage) re-checks under it that the acting character is
  still active and still the player's, refusing plainly otherwise; and a number
  of more than 4300 digits used to raise an unhandled error and is now refused
  like any other bad rating.
  **Owner check:** a coterie still forming (or sent back to forming) with
  creation flaws summing above 4 dots, or marker rows a player added, has an
  inflated creation budget from before the marker was reserved. The owner can
  run, read-only (agents must not): `SELECT c.slug, c.creation_state, a.id, a.advantage_type, a.dots, a.added_by, a.created_at FROM coterie_advantages AS a JOIN coteries AS c ON c.id = a.coterie_id WHERE a.notes = '__creation__' ORDER BY c.id, a.id;` (legitimate
  rows are included, so provenance needs a manual look) and `SELECT c.slug, c.creation_state, SUM(a.dots) AS flaw_dots FROM coterie_advantages AS a JOIN coteries AS c ON c.id = a.coterie_id WHERE a.notes = '__creation__' AND a.advantage_type = 'flaw' GROUP BY c.id HAVING SUM(a.dots) > 4;`
  Still unaudited (listed in the release
  note): staff adding a member, invitations (`accept_invitation`, decline,
  revoke), donation requests and cancellations, creation allocation, flaw and
  removal (`creation_allocate`, `creation_flaw`, `creation_remove`: guarded
  against races as above, but they write no audit row), and the manage page's
  description, channel, domain and pool-advantage edits. The coterie work on
  #395 is not finished by this.
- **The web test suite runs in parallel and fits CI's time limit again.** The
  serial run of 4,528 tests had grown to 14 minutes and more on the runner, past
  the job's 15-minute limit, so every pull request that touched the web app was
  cancelled. `apps/web/pytest.ini` now sets `-n auto` (pytest-xdist, added to
  `requirements.txt` and `requirements-lock.txt`); pass `-n 0` for one process.
  Tests share one compiled-template cache, which halved the cost of tests that
  build their own app, and an autouse fixture restores the `app.*` module
  globals tests assign (`db_service`, `sheets_sync`), so a test can no longer
  pass only because an earlier one left a service behind. Four tests that did
  (`test_wiki`, `test_retirement_automation_api`, `test_character_view_boons`,
  one in `test_cc_merit_detail`) now set up their own. No app code or test
  assertions changed. See CONTRIBUTING.md.
- **Local full-stack e2e runner (#432).** `npm run e2e:local` in
  `apps/character-app` starts the real Flask app on a throwaway SQLite database
  and runs a Playwright smoke test through the real creator, staff approval and
  roster, with no `.env`, credentials, Discord login or shared environment. The
  login is a session cookie signed by the run's own secret; no login route or flag
  was added to the app. Not part of CI. It does not cover the bot, Google Sheets,
  Turso, Discord sign-in, or Sets 3 to 19 of the manual test plan (the one
  approval in the smoke test is the only part of Set 3 it touches). See
  `docs/LOCAL_E2E_RUNNER.md`.

- **The sheet's dice roller names messy criticals and bestial failures, and
  takes an optional difficulty (#430, slice 1).** From the owner's answers on
  #528 (Q15, Q16, Q17): a pair of 10s with at least one Hunger 10 is a
  **Messy Critical**; a **Bestial Failure** is a *failed* roll with a Hunger 1
  (before, any Hunger 1 was flagged, even on a roll that succeeded); the roll
  modal has an optional **Difficulty** field, and a roll fails when it has
  fewer successes than the difficulty, or, left blank, only on zero successes.
  The result box now leads with "Total Successes: N · label" (for example
  "Total Successes: 1 · Failed") and the margin ("Difficulty 3: missing 2"),
  above the icons, and only the icon grid scrolls, so the outcome is never cut
  off. The roll modal's body scrolls (by keyboard too) instead of clipping on a
  short window, and on desktop the result box sits above the dice area, so on a
  short window you scroll to see the dice.
  On a phone the Willpower reroll now rerolls the three lowest failed non-Hunger
  dice, not all of them (the desktop cap was already 3). Unchanged: a lone 10
  still shows its critical icon and counts one success, Hunger and Willpower on
  `/sheet` are still kept in the browser (#528 Q18, after go-live), and the
  shared-roll chat payload has the same shape. Nothing on the server or the bot
  changed; the Saulot dice commands for Lasombra are not part of this slice.

- **The GCS image-key hash is marked as not a security use (#493, first item).**
  `_stable_image_key` in `gcs.py` names mirrored Discord images by a SHA-1 of the URL
  path. It now calls `hashlib.sha1(..., usedforsecurity=False)`, which says what it is
  (a dedup key) and keeps it working on FIPS-restricted OpenSSL builds. **The hash and
  every key are unchanged**, so already-mirrored images keep resolving and nothing is
  re-uploaded; new tests pin three key values computed outside the code and check the
  rotating signature query is still ignored. **Not done (owner decision, after
  go-live):** session cookies are still signed with Flask's default HMAC-SHA1
  (`apps/web/config.py`). Moving them to SHA-256 logs every user out once, so it waits
  until after the 4 January go-live.

- **The Sheets mirror can authenticate with application default credentials (#492,
  first item).** `SheetsClient` now picks credentials the way `gcs.py` and
  `cloud_spend.py` already do: `GOOGLE_CREDENTIALS_JSON` if set, else an existing key
  file, else application default credentials (the Cloud Run service's attached service
  account). Before, no JSON and no key file crashed at startup with `FileNotFoundError`.
  A deployment that sets the JSON or has the key file behaves exactly as before. Only a
  key file that is genuinely missing selects application default credentials: one that
  is present but unusable (unreadable, an untraversable parent directory, a path
  component that is a regular file, a directory) still raises, as before. Tests are
  mocked or use temporary paths; no Google call is made. **Not done (owner only):** the rest of #492 is
  IAM, Secret Manager and workflow work: granting the Cloud Run service account access
  to the sheet, removing `GOOGLE_CREDENTIALS_JSON` from the deploy workflows and
  Secret Manager, moving GitHub Actions to Workload Identity Federation, and deleting
  the old keys. Until the owner does that, the exported key stays in use.

- **The hunt consequence monitor refuses to start in test mode with no test channel
  (#394).** `HUNT_CONSEQUENCE_TEST_MODE=true` sends the watched channel and the staff
  post to `HUNT_CONSEQUENCE_TEST_CHANNEL_ID`. With that empty (or whitespace) the bot
  now logs a `hunt_consequence_monitor_disabled` warning at startup, names the variable,
  and does not start the monitor; it never falls back to the live roll channels or the
  live staff channel. Behaviour with test mode off, or on with a channel set, is
  unchanged. `docs/hunt-consequence-monitor.md` no longer says test mode is "currently
  active" and `apps/bot/.env.example` and `docs/ENV_AND_SECRETS.md` now describe the
  variables. **Not done (owner only):** the dead channel ID sits in the deployed bot's
  env files in `home-automation`, outside this repository; delete it there or point it
  at a dev-guild channel. Test mode itself is kept.

- **Character names with a non-ASCII capital (Éva, Ångström, Ünal) are found by every
  lookup (#602).** The database's `lower()` folds ASCII letters only, so `lower('Éva')`
  is still `Éva` while Python's is `éva`, and each query written
  `lower(name) == name.lower()` or `ilike(name)` missed any character whose stored
  name has such a capital: **XP totals read 0** for them (so an approval was refused
  for "not enough XP", or the dashboard showed no XP), the sheet patch found no
  approved draft or wiki page, a rename left the ledger, spends and backgrounds under
  the old name, and the Ingrained Discipline limit did not count levels filed under
  another capital. **One helper, `app/name_match.py`, now makes every one of these
  matches**: it reads the column's candidate values (for a plain-ASCII name, the
  ones whose database `lower(trim())` equals its key, plus every value holding a
  character outside printable ASCII, which the database cannot judge), keeps those
  whose `name_key` (NFKC, casefold, strip) equals the wanted name's, and queries
  those exact values, so no capital or Unicode form can hide a row (no schema
  change). An exact spelling, byte for byte, always wins over the tolerant match
  (`Eva` and `Eva` followed by a tab are two characters). Changed: the
  XP totals and dashboard, the claim, spend, ledger, wish-list and background
  readers, rename, update and delete, spend approval and reversal checks, the sheet
  patch and its wiki page, the player and roster routes that used `ilike` (which also
  read `%` and `_` in a name as wildcards), the retirement queue, the API's name
  lookups and the coterie name check, the wiki character list and XP snapshot, draft
  approval's roster match, and the blankable-backgrounds list. **Two characters whose
  names differ only by capitals (`Éva` and `éva`, which the roster's unique index
  allows) are never merged or guessed between**: the exact spelling of one finds that
  one and only the rows spelt exactly that way, and any other spelling (`ÉVA`) finds
  neither, so a rename, delete, approval or patch refuses ("not found") instead of
  acting on the wrong character, a log line names both, and **every way of creating or
  renaming a character (roster add and CSV import, the bot's create call, draft
  approval, rename) counts such a name as taken** instead of adding a third character.
  A rename resolves the rows it moves after taking the write lock, as before, so an
  entry written under another capital while it runs is moved too. The Ingrained Discipline limit
  check in an approval takes the write lock first and then reads the character's current
  name, so a rename (and a new character taking the old name) between the page load and
  the approval cannot make it count another character's powers.
  A rename that changes only capitals (`éva` to `Éva`) is no longer reported as a
  clash with itself. **Not changed**: ordering by `lower(name)` (sort order only),
  play-period labels, the wiki's free-text search, and the Google Sheets mirror's
  Python-side `lower()` comparisons (both sides are Python). Before go-live, a
  current character with a non-ASCII capital in the name will now count its XP.

- **The staff draft review page no longer 500s on a draft with wrong-typed fields
  (#598).** A draft whose saved data has an `attributes`, `disciplines`, `merits`,
  `flaws`, `skillSpecialties`, `touchstones` (or `rituals`, `ceremonies`,
  `loresheet_purchases`...) of the wrong kind, such as text where a list belongs, gave
  a 500: the draft save route stores `character_data` without a structural check, so
  a player or a bad client could reach it. The page now says *"This draft's saved data
  is damaged"* and offers only **Request Revision** and **Delete Draft**. **The rule is
  #592's: a draft is damaged if and only if building its review page raises a
  data-shaped error**, the page's own build rather than a checker that mirrors it. **Approve** makes
  the same attempt (the page's sheet and the Archaic Specialties fields of its form,
  without the site around them, so judging a draft takes no flashed messages) and
  refuses a damaged draft before anything is written: the draft stays as it was, no roster
  character is made, nothing is audited. **An outage is never reported as damage**: the
  database failing under a warning check, or a template that cannot be loaded, is an
  ordinary error, as is a bug in the page itself (a data-shaped error only counts if the
  page then builds from an empty draft). The damage is logged with its traceback.
  Unchanged: text that is not JSON and JSON that is not an object still read as an
  empty draft (they never 500ed), and a draft the page could draw is still drawn
  and approved. The page template moved into partials so Approve can judge the data-dependent
  parts; what it draws is unchanged. **Not done:** the draft save route still stores
  such data without a structural check (the issue's second option), so a player is
  still not told at save time; the character creator's own draft pages are not covered.

- **A player's sheet import now refuses wrong-typed values instead of storing them
  (#599).** A Realm of Darkness upload with a rating sent as text (`"rating": "two"`), a
  null or a list, or an attribute or skill that is not a number, was accepted and stored
  as sent, and staff then saw the import as damaged (#592) while the player was never
  told. The form now comes back with *"This sheet could not be imported, and nothing was
  saved"* and the values named (`merits[0] "Linguistics": rating is text ("two"), not a
  number`; up to five, then a count). Nothing is stored: no pending import, an import
  already waiting is left alone, no audit entry. Checked: the nine attributes' values,
  skill values, merit, background, flaw and loresheet ratings, humanity and blood
  potency, and the containers (a list where an object belongs and back; an empty or null merit,
  flaw, background, loresheet or discipline section still reads as none, as before).
  **Narrower than before, on purpose:** a rating that main stored and the review page drew
  (text such as `"2"`, `true`, a fraction such as `2.5`, null) is now refused, since each
  is a value of the wrong type; a null `skills` is still refused, now with a reason instead
  of "could not parse". **Not checked,
  so still accepted as sent:** extra keys an export carries, `generation`, willpower
  and health totals, free text. A rating must be a whole number (`2` or `2.0`; not text,
  not `true`, not null); a missing one still reads as 0. A skill empty or `null` still
  reads as unrated, and a skill given as ASCII digit text (`"2"`) is now stored as the number
  2 for both forms of the skill (it was only the plain form before). Other digit-like
  text (`"²"`, `"①"`, fullwidth or Arabic-Indic digits, `"-1"`, a few thousand digits) is
  refused with the usual message; `int()` used to take some of those on the plain form. **Behind that
  readable check sits staff's own rule**: an upload is also refused (with a generic
  message) when the review page could not be built from it, the same attempt
  `sheet_import_review` makes, so anything staff would see as damaged is refused here
  and what the page draws is accepted. A database or template failure under that check
  is an ordinary error, not a refusal.
  **With #596:** a loresheet rating that is text, null, a fraction or `true` is
  refused here before the import reads it, so the one-dot fallback for a non-numeric
  rating no longer applies to an upload; a whole number (`3`, `3.0`) still becomes dots 1 to 3.

- **A Realm of Darkness import records a loresheet's whole rating, not one dot (#596).**
  A rating-3 loresheet used to be saved as the single dot 3, so the repeat-purchase
  check (#590) did not know dots 1 and 2 were held and a player could ask for, and be
  charged for, a dot the sheet already had. The import now records dots 1 to the rating,
  one row per dot, as creation and approved spends do (above five is five). **A change
  from before: a zero or negative rating now becomes one dot** (it used to be saved as
  that number; a rating that is text, null, a fraction or `true` is refused outright
  since #599, above, so it is never read as one dot on an upload); staff may prefer zero
  to mean no dots, which is a one-line change in `_loresheet_rating`. Each row now names the loresheet by its catalogue id when
  the catalogue identifies it (the same identification the repeat-purchase check uses), so
  the staff-ban warning fires on an import: "The Week of Nightmares" at rating 4 holds the
  banned dot 3 and the import review warns, which it would not for the printed name. The
  warning never blocks approval. The staff import review now lists the loresheet, one row
  per dot (it did not list loresheets at all). **Imports approved before this fix are not
  repaired**: such a sheet still holds only dot N, under the printed name, until it is
  re-imported or staff correct it.

- **Spend approval finds a multi-word skill under whichever key the sheet uses, and
  skips a malformed loresheet catalogue entry (#591, #595).** The creator stores
  "animal ken" and other sheets store `animal_ken`; the stale-rating guard looked the
  skill up as typed, so on an `animal_ken` sheet it missed the real rating and the patch
  wrote a stray `animal ken` key beside the real one. One resolver (`_skill_key` in
  `character_sheet.py`) now finds the key the sheet already has (names compare by case,
  whitespace and underscores; a skill the sheet lacks is added as `animal_ken`), and the
  guard, the patch, the reverse patch and `character_skill_rating` all use it.
  **Sheets that already got a stray key are not repaired by this change**: staff can spot
  one as a second, space-spelled skill key on an approved sheet. A loresheet catalogue
  entry whose `dots` is not a list used to raise out of `held_dots()`, which blocked every
  approval that reads the catalogue; one reader (`entry_dots` in `cc_loresheet_effects.py`)
  now treats such an entry as having no dots, everywhere the catalogue's dots are read
  (effects, clan and ruling checks, staff bans, the repeat-purchase check).

- **The sheet-import review page no longer 500s on an import whose saved data is
  damaged (#592).** The page now tells staff *"This import's saved review data is
  damaged"* and offers only **Deny**, so they can send it back with a note and ask
  the player for a re-import. **The rule: an import is damaged if and only if
  drawing its stored sheet raises a data-shaped error.** The page draws the
  sheet exactly as it did before (the stored values, nothing judged or rewritten),
  inside that attempt, and the **Approve** route makes the same attempt through the
  same function, so the page and approval cannot disagree: anything the page
  draws can be approved, and an import it cannot draw is refused approval
  (approving it used to replace the character's living sheet with it) and stays
  pending. The damage is logged on the server with its traceback. **An outage is
  never reported as damage**: the template and the current approved sheet are read
  before the attempt, and inside it only data-shaped errors (a wrong type, a
  missing key or attribute, a bad index, value or number, Jinja failing on a value)
  count. A database error (including one from a warning check), a template that
  cannot be loaded, a filesystem error or running out of memory propagates as an
  ordinary error, so staff are never told to deny a good import and its approval
  is not refused; the same import approves once the fault clears. The only change to what is drawn is that Disciplines
  are ordered by a sort that cannot raise: a Discipline with no `level` beside one
  with a level used to crash the page, and now draws (a missing level first, still
  shown as `L?`). Shapes the page already drew still draw and approve: keys it does
  not read, unrated skills (`null`, empty), specialties it never reads, a Discipline
  level that is words or null (it is printed as a label), a null list, a float
  level. Shapes it crashed on are the damaged ones (a rating that is not a number
  on an attribute, merit, flaw or background, a section of the wrong kind, an entry
  that is not an object). **Two things main drew that are now called damaged**,
  because there is no sheet to show: stored text that is not a JSON object (text
  that is not JSON, empty, a bare number, `null`, `true`), which drew an empty
  "No sheet data" card beside an Approve form, and a `skillSpecialties` (or a
  predator type's `pickedSpecialties`) that is a number or `true`, where the page
  swallowed the error and drew the same empty card for a sheet that has data. If
  the character's *current* approved sheet is the damaged one, that card says so and
  the import beside it still shows, instead of claiming a first-time import (a
  current row whose text is empty or `{}` still says first-time, as it did). The page
  writes nothing. **This was not only a database edit**: the player's import route
  copies the export's attribute values and merit/background ratings across as they
  are, so a player's upload with `"rating": "two"` was stored and 500'd the review
  page. That route now refuses such an upload (#599, below), and the draft review page
  has the same notice for wrong-typed fields (#598, below). The `cc_admin` blueprint now
  carries `template_folder='../templates'`, so the sheet-summary partial both the review
  and Approve draw is found by any app that registers the blueprint, not only one
  configured with the real templates.

- **Staff are also warned when a held Discipline power's amalgam prerequisite is
  not met (#571, second step).** The same yellow box on the draft review page and
  the sheet-import review page now adds a line such as *Protean: Vicissitude needs
  Dominate 2 (the sheet holds 0) for its amalgam prerequisite.* The prerequisite
  is read from the server's own Discipline catalogue by Discipline and name, never
  from the sheet; the sheet's rating in the other Discipline is its powers held in
  it, counted as for the dots warning. A held Descendant of Baron Vollgirre 2 dot's
  substitution (Presence for Dominate or Blood Sorcery in Protean) is honoured as
  the creator honours it, and the check is skipped when the loresheet catalogue
  cannot say what the sheet's dots grant. Ingrained powers are checked for their
  own prerequisites on an import (the flaw does not waive them) but never count
  toward a rating. **A warning only**: nothing is refused and nothing the server
  accepts changes. Custom powers not in the catalogue are skipped. The box's
  heading is chosen from what is present: *above the dots*, *amalgam prerequisite
  is not met*, or *Discipline power problems* for both. The amalgam
  lines follow the level lines under the same cap of 25 lines and "and N more.".
  **The power-count check was not added:** a Discipline's dots *are* the powers
  held in it (no separate dots field exists), so the count cannot differ from the
  dots, and what a character is entitled to per Discipline is not stated in the
  repo; no entitlement was guessed.

- **Staff are warned when a draft holds a Discipline power above its Discipline's
  dots (#571).** The draft review page (while the draft awaits a decision) and the
  sheet-import review page now show a yellow warning for a held power whose level
  is greater than the dots in that Discipline, such as
  `disciplines=[{discipline:"oblivion",name:"Necrotic Plague",level:4}]` with
  nothing under it: *Oblivion: Necrotic Plague is a level 4 power, but the sheet
  holds only 1 Oblivion power (1 dot).* A sheet has no separate dots field; as
  the creator counts it, a Discipline's dots are the powers held in it.
  **Nothing is refused and nothing the server accepts changes**: submit, save and
  approval behave as before, including the Ceremony prerequisite check (#545),
  which still accepts that power. On a sheet import, powers bought through
  Ingrained Discipline are neither counted nor judged: the server re-marks them
  from its own approved spends. A draft's own `source: "ingrained"` marker is
  ignored, as in the loresheet required-power check, so a player cannot hide the
  warning with it, and duplicate entries of one power count once. A power is
  judged at the higher of the level the sheet claims and the level in the
  server's own Discipline catalogue, so writing the wrong level, a string or none
  does not hide it (a custom power not in the catalogue uses its claimed level);
  unnamed powers each count as a dot; and the import page checks the Ingrained
  marks as approval would store them, from the spends approved now. Our importer
  (`player.py`, `_map_rod_to_cc`) reads an export's powers as one per level per
  Discipline, so an import cannot hold two powers at one level and a real sheet
  with two can warn falsely; this is how our importer reads exports, not a claim
  about all of them. Every entry is examined and the dot counts are exact; at most 25
  warning lines are listed, largest gap first, then "and N more.", so padding a
  sheet with harmless entries cannot hide a power. The routes through loresheet dots and In Memoriam era XP are **not covered by tests**; from the code they add ordinary powers that count as dots, but if one does not, the warning could show falsely and staff should judge it. Mystic of the
  Void picks live on the merit, so they never warn. Not done: comparing the *number* of
  powers with the dots (a Discipline's dots are the powers held, so they cannot
  differ; amalgam prerequisites are now warned about, see the entry above); no
  book text in the repo says how many powers each dot gives, and loresheets, merits and rulings can add
  powers outside the count, so the owner's rule is to flag for staff rather than
  block ("Unclear cases follow the owner's past choices", `.paddock/RULES.md`).

- **Approving a spend is now all-or-nothing (#577). Tested on SQLite and a fake
  Turso only, not on real Turso: the adapter's transaction behaviour (#587) was
  tested on dev Turso, but this change's all-or-nothing approval has not been.**
  The status change to Approved, the character-sheet patch, a coterie background
  transfer and the audit entry are one commit; Google Sheets mirror calls run only
  after it. Before, the status was committed first, so a crash or timeout before
  the patch left the request Approved (its XP counted, XP being derived from
  approved spends) with the sheet never patched. Applies to every spend type, to
  single and bulk approval. The approval relies on #533/#587's transaction on
  Turso, which is live. What to know:
  - **Staff see different messages.** The text of a refusal reaches staff only when
    the approval refused it on purpose (`ApprovalRefused`: no longer pending, XP
    gone, coterie purchase unavailable or re-rated, out of date, a precondition no
    longer holding) or when `approve_spend` refused (an Ingrained Discipline limit).
    Any other exception while patching, claiming or logging aborts the approval
    with the generic "Not approved — something went wrong" message and is logged.
    Before, such an error was logged and the approval stood unpatched. A patch that
    merely finds nothing to change still approves and warns, as before. The
    Ingrained Discipline race protection (#530) is unchanged.
  - **The first write is a status-checked `UPDATE ... WHERE status = 'Pending'`**,
    so everything after it runs under the write lock. The session is then expired
    and the spend re-read, XP is re-read, and every approval precondition (corrected
    name's sheet level, dependency order, out-of-date rating, cost validity and bulk
    price, XP, duplicate Skill Specialty, a coterie purchase's availability and
    price, Ingrained Discipline limits) runs again, as one function that also runs
    before the write for an early message. So a request someone else has just
    decided, XP another approval used, a character renamed meanwhile, a twin
    specialty, or a background re-rated after the check are all refused, instead of
    being approved on a read that had gone stale.
  - **Correcting a typo in an Advantage's name** now looks up the entry the way the
    patch does (with its subcategory), so it can no longer lower `Status (Tremere)`
    from 3 to 2 while charging for it.
  - **An out-of-date request is refused when the sheet holds the trait at any other
    rating than the one the request was made from, above or below** (Attributes,
    Skills, Advantages, Humanity, Blood Potency). That includes a sheet staff
    changed by hand: one lowered by hand, or one raised or re-imported so that it
    already shows the new dot, blocks approval. The refusal says "Deny it and ask
    the player to submit a new one"; that is wrong when the sheet already shows the
    new dot, because a new request would charge for the next dot. In that case staff
    should deny the request and settle the XP by hand. The patch itself also no
    longer lowers or rewrites a rating the sheet holds at or above the new one.
  - **A malformed Advantage entry on a sheet** (one with no name, or one that is not
    an object) now aborts that character's Advantage approvals until the sheet is
    fixed, instead of being swallowed. With two Advantages of the same name, the
    first is used; a request against the second is refused as out of date.
  - **If the COMMIT's reply is lost** the approval may be saved: staff are told to
    reload and check, the error reaches the usual alerting, and the Sheets mirror is
    not run. In bulk approval this stops the loop: the items before it are already
    committed (and mirrored), the items after it are left Pending.
  - **Not fixed here:** reversing a spend still commits separately (#589); two
    pending requests for the same Discipline power, ritual or loresheet could both
    be approved and charged (#590, fixed in the next entry); multi-word skill names
    can be keyed differently by the sheet and the patch (#591).

- **A repeat purchase of a Discipline power, ritual, formula or loresheet dot is
  refused at approval (#590, the owner's ruling on #528 Q23).** Two pending
  requests for the same item both passed submit, and approving both either
  re-levelled the power or skipped the entry on the sheet while the XP was charged
  each time. Now approval (single and bulk, early and again under the write lock
  from #577) refuses a request when the sheet already holds the item, with a
  reason naming it, for example: *Cannot approve — Iron Ivan already has the
  Dominate power "Mesmerize" (level 2) on the sheet. Buying it again would charge
  XP for something already held, so deny this request instead.* The request stays
  Pending, nothing is charged and nothing is logged; staff deny it. In a bulk batch
  it is listed under "Skipped" as "repeat purchase". It is checked before the XP
  check, so a player short of XP is told to deny it, not to wait. What counts as
  held:
  - **A Discipline power** (In-Clan, Out-of-Clan, Caitiff and Ghoul): a power of that
    name on the sheet, whatever its level, found by name alone, as the patch finds
    it (so a mistyped Discipline cannot get a held power re-levelled). That
    includes a power the sheet holds because it was bought through the Ingrained
    Discipline flaw: an ordinary purchase of it is now refused too (before, the patch
    re-levelled the Ingrained entry and charged XP, but the Discipline's rating did not
    go up because Ingrained powers are not counted in it). Buying an Ingrained power
    again through the flaw already had its own refusal ("already has") and is unchanged.
  - **A ritual or Thin-Blood formula**: one of that name on the sheet, at any level.
  - **A loresheet dot**: the same loresheet and dot number, found among the
    sheet's `loresheet_purchases` and, when the loresheet catalogue identifies the
    loresheet, among Freebies and Starting XP dots as well. A spend stores the
    loresheet as typed, so one loresheet is on sheets under many spellings. One
    comparison key is used everywhere (the guard, the sheet patch's own same-dot
    test, and the catalogue lookups): Unicode is folded (full-width letters become
    ordinary ones; an accent is split off its letter and dropped, so a pasted
    "Cafe\u0301" and "Caf\u00e9" agree), case-insensitive, apostrophe-like letters such
    as U+02BC are deleted, other punctuation (hyphens, underscores, apostrophes, full
    stops) becomes a space, a leading "the" is dropped, and then all spaces are
    removed. So "The Circulatory System", "Circulatory
    System" and `circulatory-system` are one loresheet, as are "Devil's" and "Devils",
    "Blacksite 24" and "Blacksite24", "St. Paul" and "St.Paul"; a dot bought as one
    is refused when asked for as another. A "The" typed without its space
    ("TheBahari") cannot be told from a name like "Theodore" by the key alone, so the
    catalogue decides: if the name is not identified, it is tried once without the
    leading "the" and counts only if that identifies a catalogue loresheet. "Theo
    Bell" and "Theatre" are never shortened. The key folds spelling only: a name with
    a word added or dropped, "&" for "and", or a number written as a word is a
    different name. A loresheet is identified by its printed name, so the
    catalogue's two "The Book of Nod" entries (`the-book-of-nod`, `book-of-nod`) are
    one, and a dot held under either counts. The patch's own same-dot test used to
    check only whether a stored id starts with the typed text; it now uses this
    key too. A name the catalogue cannot identify keeps that older loose test
    (a stored loresheet id whose key starts with the key of what was typed) and the
    refusal names the stored purchase, not the text typed; it is never applied to an
    identified loresheet.
    Different loresheets with similar names stay different: a stored "Bahari
    Loresheet" (a name the catalogue lacks) does not make a request for "Bahari" a
    repeat. A test over the built catalogue checks that no key names two different
    loresheets and no loresheet's key is a string prefix of another's (the keys with
    "the" glued on included), so a future entry that breaks this fails loudly. Without a readable catalogue only the purchases on
    the sheet are matched.
  - **Not duplicates, still approved:** a different power, ritual or formula at
    the same level, another dot of a loresheet the sheet holds, the same dot of
    another loresheet, and everything repeatable (Skills, Attributes, Advantages,
    Humanity, Blood Potency, which have their own out-of-date check).
  - **Old data:** a request approved twice before this change stays approved; it is
    not reversed or flagged. A character with no approved sheet is not refused (there
    is nothing to check against), as with the other sheet checks.
  - Prices and submission rules are unchanged: a repeat can still be submitted and
    is refused only when staff come to approve it. The sheet patch changed in one
    place only: its same-loresheet-dot test, described above.

- **Loresheet bans now cover sheet imports and the catalogue's own bans (#568).**
  Two gaps left by #540. A Realm of Darkness import awaiting review
  (`sheet_review`) now shows the same red staff warning as the draft review page
  when it holds a banned loresheet; the character was already approved or
  imported, so it never blocks approval. And a loresheet the catalogue itself
  bans (`status: banned`, the whole sheet or a single dot, which the creator
  already refuses to pick) is now refused at a player's submit and at a player's
  save to a submitted or revision-requested draft, with the same `422`
  `loresheet_banned` as a staff ban; a loresheet that is both is listed once with
  the staff reason. Staff saves and approval stay exempt and the staff review
  page keeps its warning. A single-dot catalogue ban is found the same ways a
  staff ban is: by id, by qualified or former name, by legacy bare name, as a
  Freebies merit, a Starting XP purchase or a player-supplied predator-type grant.

- **A route that fails partway should no longer leave half its writes saved on
  Turso (#533). Not yet tested against real Turso: a dev-database test is
  pending, and the fix has only run against a fake that models Turso's
  transaction rules on SQLite.** The Turso adapter committed every statement as
  it ran, so a failure after a route's first write, such as draft approval's
  roster row before its backgrounds, kept the earlier writes. Now the first
  `INSERT`/`UPDATE`/`DELETE`/`REPLACE` opens a transaction (`BEGIN IMMEDIATE`,
  sent with that write in one conditioned batch) that lasts until the request
  commits or rolls back. Plain `SELECT`s before it, DDL and `PRAGMA` are
  unchanged. What to know:
  - **`BEGIN IMMEDIATE` holds the database's write lock for the rest of the
    request**, so concurrent writers wait for each other until it commits
    (before, each write held it for one statement).
  - **A transaction that sits idle for about 10 seconds is dropped by Turso.** A
    route that writes and then waits longer than that (for example on a Google
    Sheets call) before committing now fails at the next statement or the commit
    with `TursoTransactionLostError` and saves nothing, instead of half-saving.
    It is an ordinary unhandled error: it is logged, and Discord is alerted only
    from the fifth occurrence of the same error on the same route.
  - **Every `WITH ...` statement opens a transaction, even a read**, costing one
    extra round trip at commit. Telling a CTE read from a CTE write would mean
    parsing SQL, and a wrong guess could retry a write.
  - **Only an exact `COMMIT`, `END` or `ROLLBACK`** (optionally followed by
    `TRANSACTION` and a `;`) ends a transaction. `ROLLBACK TO ...` and statements
    written with comments or odd spacing run inside it. A plain `ROLLBACK`
    written with comments is therefore not recognised and fails at the next
    commit; it never loses data silently. SQLAlchemy and Alembic are unaffected.
  - **A `SAVEPOINT` that is the first statement of a request** (nothing written
    yet) is not inside a transaction, so a later `ROLLBACK TO` or `RELEASE`
    fails with "no such savepoint". No application code uses savepoints today.
  - **The unhandled-exception handler (`app/__init__.py`) now rolls the failed
    request's session back before logging the error.** It used to log on the same
    session and commit, which also committed the request's partial writes. If
    the rollback itself fails, no error-log row is written for that failure.
  Requesting a revision now checks the draft's status in the `UPDATE` itself, so
  it can no longer turn an approved draft back into `revision_requested`.
  Left for a cleanup: comments in `app/db.py:455`, `app/db_service.py:911` and
  `:1745` and `scripts/archive_previous_nights.py:59` still say Turso commits
  each statement on its own.
- **The In-Memoriam era-XP picker shows which Ceremonies you cannot take
  yet (#572).** It offered every Ceremony up to your Oblivion level, and the
  server then refused the draft at submit (`ceremony_prerequisite_missing`). A
  Ceremony whose prerequisite power you lack is now greyed out with "needs X or
  Y", as in the free-Ceremony step. An Oblivion power bought with era XP in the
  same session counts, and Confirm stays off while a picked Ceremony has lost
  its prerequisite. Names are matched exactly, like the other Ceremony pickers,
  so a hand-edited save with odd spelling is left to the server's refusal at
  submit.
- **Only `main` queues a production deploy.** Every successful dev deploy,
  feature branches included, used to queue one, and each new one replaced the
  run already queued: 82 of the 85 production runs from 23 to 27 December were
  cancelled. Production now goes by the dev run's title, `Dev deploy of main`.
  Other runs skip and stay out of the queue. The owner's approval is unchanged.
- **Fleet rules updated from the owner's December decisions**
  (`.paddock/RULES.md`). Agents may run up to five repair rounds per PR, defer a
  finding only if it was already on `main` and a reviewer agrees, and make
  additive `packages/` edits the owner has ruled on. They must not stop work to
  wait for an answer, and must check their mode, checkout and disk space before
  starting. `.claude/settings.json` blocks forced worktree removal.

- **Cleanup of wording, docs and test nits (#601).** The "Next Up" calendar card says
  **Today** instead of "0 days away" on a night's start day before it opens (it counts
  by date). **`AUTO_CLOSE_PERIODS_ENABLED` is not an environment variable**: `config.py`
  never read one, so setting it did nothing, and only the Auto-Close Periods toggle in
  Settings (stored in the database) works. `.env.example`, `ENV_AND_SECRETS.md`,
  `BOT.md`, `API_ENDPOINTS.md`, `RUN_LOCAL_FROM_BACKUP.md` and the Server Time release
  notes now say so (Auto-Create does read an environment default, which a Settings value
  overrides). Comments that said Turso commits each statement on its own were
  corrected, as was the loresheet-ban module's description of how dots are found, and
  the Discipline-power warning's tie order is documented. New tests pin the
  25-line cap and the tie order, a dot's former name under a loresheet ban, and an
  import padded with thousands of Disciplines; two sheet-import approval tests no longer
  need another test module to have run first. No behaviour changed apart from the card's
  wording.

## [2026-12-26] Agent Fleet Release

Release notes:
[docs/RELEASE_2026-12-26_AGENT_FLEET.md](docs/RELEASE_2026-12-26_AGENT_FLEET.md).

- **Descendant of Baron Vollgirre 2 must take Vicissitude; Presence stands in
  for Dominate and Blood Sorcery in Protean; review notes follow the price
  charged (#478, step 2).** The loresheet text says that on learning the
  second dot of Protean the character must select Vicissitude, and that
  Presence may be used in lieu of Dominate or Blood Sorcery for Protean
  amalgams. Both are now loresheet effects (`requiresPower` and
  `amalgamSubstitute` in `loresheetEffects.ts`), so the creator and the
  server read one rule from the catalogue. The Review step blocks Submit
  while a character with two Protean powers lacks Vicissitude, and the server
  refuses the submit, and a player's save to a submitted or revision draft,
  with 422 `loresheet_required_power_missing` (staff saves and approval are
  exempt; the staff review page warns). Starting XP lets Presence meet a
  Dominate or Blood Sorcery amalgam of a Protean power while the dot is held;
  Fortitude and Oblivion amalgams are unchanged. The 422 refusals are checks
  only: they add no database write, audit entry or Sheets mirror. The one
  changed write path is submit's status change, described below (a
  conditional UPDATE and a 409); a successful submit already wrote its
  `cc_draft_submitted` audit row, and drafts are not mirrored. Not enforced,
  because the repo's Discipline data cannot say: Descendant of the Ankou 2's
  "first Oblivion power must relate
  to perception or gaining information" (two by the third dot, three by the
  fifth) and Vollgirre 2's fourth-dot "power with Vicissitude as a
  prerequisite". The data has no tag for either, and no power names
  Vicissitude as an amalgam prerequisite. They are `staffPowerCheck` effects:
  the staff review page prints the rule beside the powers the sheet holds,
  and nothing blocks (owner ruling: both stay staff notes). Tegyrius the Vizier
  4 and Descendant of Kerwiya 1 require no power. Owner rulings on the rest:
  the looser rule stands (Vicissitude need only be among the known Protean
  powers once two are known), a Vicissitude gained through Ingrained Discipline
  satisfies it, and it applies at creation only, never to an approved
  character. The Protean count ignores the `source: "ingrained"` marker: a
  creation draft never legitimately carries it (the creator never writes it;
  only approving a post-approval spend and importing a sheet do), so honouring
  a client-authored one let a player tag a power and slip under two. Submit
  now also binds its status change to the exact sheet it validated: a save
  landing between the checks and the commit (for instance one dropping
  Vicissitude) matches no row, writes no audit entry and returns 409
  `draft_changed_during_submit`; a clean submit still stages its
  `cc_draft_submitted` audit row in the same commit. Starting XP now says
  "Charged the Caitiff price, allowed by ..." for a Caitiff's loresheet-opened
  Discipline, as the review page does.

  Also fixes the P3 from step 1: the staff review labelled
  every flagged Starting XP Discipline "Out-of-clan, allowed by ...", even
  Tegyrius 4, Vollgirre 2 and Trade Among Equals picks, which are charged the
  in-clan price. The note now follows the rate used for the cost (a new `price`
  on each purchase row: in-clan, Caitiff or out-of-clan), and Starting XP
  says "Opened by" for them too. No migration, no `packages/` change.
- **Trade Among Equals prices the chosen Discipline in-clan when bought with
  XP after approval, and an integral float pick is accepted (#480).** The
  creator already priced the Low Clan Discipline the player named for Low Clan
  dot 4 at the in-clan rate. A spend request now does too: if the approved
  sheet holds that dot and its pick (read from `loresheet_choices` by the same
  code as the creator), a `Discipline (Out-of-Clan)` or `Caitiff Discipline`
  request for that Discipline is quoted and stored at the in-clan price. A
  sheet with no recorded pick keeps the creation rule, the first eligible
  Discipline in its saved Starting XP purchases. The quote covers the player
  form, the bot API submit, the wish list and a converted wish-list item (one
  choke point in `db_service`). The staff review page and bulk approval
  re-price a request filed before this change; single approval charges the
  `verified_cost` staff enter, which the review page prefills with the pick
  price. The pending list loads the approved sheet only for Out-of-Clan and
  Caitiff Discipline rows. The row keeps the category the player filed, so
  the audit entries and the Sheets mirror carry it unchanged; the audit text
  already states the price charged. The Sheets mirror still recomputes its own
  cost from the filed category (a best-effort backup, never read), so it can
  show the out-of-clan figure for that row. The player's cost preview matches.
  The bot's `/xp spend-cost` preview (`apps/bot/src/commands/xp.ts`) still
  computes locally and does not know the pick, so it can quote the out-of-clan
  price; the submit it leads to is priced correctly by the server. A malformed
  or out-of-range pick, a clan change that makes the pick the clan's own, a
  sheet with neither a pick nor a purchase, or a Thin-blood gets no discount.
  Also, a pick the draft stores as `1.0` was treated as malformed by the
  server while the browser reads it as `1`; the server now reads an integral
  float as that index (`pick_index`), and 1.5, negatives, booleans and strings
  are still refused. No migration, no `packages/` change.
- **Staff set merit and flaw details on a Realm of Darkness import (#532).**
  The RoD export has no field for a merit or flaw's detail: the importer
  reads only `name`, `rating`, `description` and `notes`, so an imported
  Ingrained Discipline, Folkloric Bane or Linguistics arrived with none, and
  the review's consent label read "Ingrained Discipline" with no Discipline
  in brackets. The sheet import review page now has a "Merit and flaw
  details" card, shown when the import holds an entry that takes one. Staff
  pick the Discipline (from `packages/rules/discipline_names.json`) or type
  the text (cleaned and capped like every other detail), then press Save.
  A blank field leaves its entry alone, and one refused value saves
  nothing. Saving is staff-only, works on a pending import only, and writes
  a `sheet_import_detail_set` audit entry, one line per changed entry (for
  example `flaws[0] Ingrained Discipline (rating 0): none -> Auspex`, so two
  entries of one name, such as two Linguistics, are told apart and a swap of
  their details is saved), in the same commit. The write is one conditional
  UPDATE on the import still being pending with the sheet that was loaded, so
  an approval landing in between is not overwritten and leaves no audit
  entry. The detail form carries the review fingerprint, like the Approve
  form: a save from a page opened before another save is refused with
  nothing written, so it cannot silently overwrite that save, and a save
  after the import was decided returns not-found. Saving changes the
  import's stored sheet, so a review page opened earlier can no longer
  approve it. The consent label, the review summary and the approved sheet
  then read "Ingrained Discipline (Auspex)". No migration, no `packages/`
  change.
- **Ingrained Discipline powers can be bought with XP (#530).** A character
  with the flaw can request up to three levels of extra powers in its chosen
  Discipline: three level 1 powers, a 1 and a 2, or one level 3. Each costs
  its level x 5 XP, the cost of a new level bought for the first time. The
  spend is a new category, `Ingrained Discipline power` (added to
  `packages/api-contract/spend_categories.json` and
  `packages/rules/xp_costs.json`, so the bot's `/xp spend-cost` prices it
  too). The player's spend form lists it only while the approved sheet holds
  exactly one Ingrained Discipline flaw naming a Discipline, and fills in that
  Discipline. The server enforces it for the form, the bot API and a
  converted wish-list item alike, and checks again at approval and bulk
  approval before any XP is charged: the power must exist in that Discipline
  at the stated level (from a new `discipline-power-catalog.json`, written by
  `npm run catalog` and the SPA build beside the loresheet catalogue), the
  character must not already hold it, and the levels must total 3 or less.
  At submit that total counts pending plus approved levels. At approval it
  counts approved levels only, and the status change is a single conditional
  UPDATE that also re-counts them, so two approvals cannot both land past 3.
  Two submits made at the same moment can still both be accepted and leave
  surplus pending requests; approval refuses whichever would exceed 3, with
  no XP charged. On approval the power is added to the sheet's
  `disciplines` marked `source: "ingrained"`; the Discipline's rating does not
  change, because every place that counts powers as the rating (the next dot's
  cost, dice pools, ceremony and ritual gates, the Foundry and Inconnu exports,
  the PDF, the server's flaw checks) now skips marked powers. Reversing the
  spend removes only that marked power. If the flaw is later removed or names
  another Discipline the powers stay and the review page, the player's sheet
  and the staff sheet show a warning. Audit entries for submit, approve and
  reverse already existed; approve and reverse now name the power. The
  creator's Starting XP purchases are unchanged.
  - *Repair round 1.* Amalgam prerequisites are enforced (a power that
    needs Obfuscate 2 needs two ordinary Obfuscate powers). A Realm of
    Darkness import keeps the `ingrained` mark on powers an approved spend
    bought, and the import review warns when it omits one. Bulk approval
    goes oldest request first, so the one that fits is approved and the
    surplus is the one refused. The creator's PDF,
    dice pools, Mystic of the Void and Ingrained Discipline eligibility no
    longer count ingrained powers; the PDF folds rows past the template into
    the last one. Audit text for approve, deny, reverse and bulk approve
    names the power in the Sheets mirror too, matching the database entry.
  - *Repair round 2.* Approval of an Ingrained power is one conditional
    UPDATE, so concurrent approvals cannot exceed 3 levels; a Realm of
    Darkness import approval also removes a mark that no unreversed spend
    backs (a purchase reversed after the import was made); the PDF sets the
    folded overflow row small enough to fit its field, and rethrows any
    error other than a missing field; Era XP no longer counts ingrained
    powers in a Discipline's level.
  - *Repair round 3.* The same conditional UPDATE counts a character's other
    approved Ingrained levels under the request's own current character name,
    read by the database, so a rename landing between loading the request and
    approving it cannot make the limit count under a name no spend row carries.
  - *Repair round 4.* The same conditional UPDATE also refuses a duplicate
    power, so two racing requests for one power cannot both be approved.
- **The staff draft editor can set a merit or flaw's detail (#531).** On
  `/st/draft/<id>` each merit, flaw and background that carries a detail now
  has the player's own control under it: Ingrained Discipline offers every
  known Discipline, not only the eligible ones, so a Storyteller can waive the
  clan-Discipline limit before approval; the required-detail merits and flaws
  use the same text box or clan/Discipline list as the creator. The server
  already let staff save what a player's save is refused (no change there),
  and the review page's warning and consent box still show for a waived
  choice. A staff save that changes a detail records it in its `cc_draft_save`
  audit entry (`detail changes: Ingrained Discipline: Auspex -> Potence`); the
  sheet itself is never logged. That audit row is now staged in the save's own
  commit for every draft save, so a failing audit rolls the save back instead
  of leaving it committed behind a 500, and text with a legacy lone surrogate
  is scrubbed so it cannot fail the insert. A detail edit changes only the
  detail fields: on a merit bought with Starting XP the purchase's detail
  follows (clearing included) and nothing else is rebuilt, so a rating staff
  set by hand stays. The controls show only when the session is staff; a
  player who opens their own draft at `/st/draft/<id>` gets none.
- **Merit and flaw detail gaps from #482 closed (#538).** Five follow-ups:
  - *Background rows show their detail.* A `backgrounds` entry such as
    `Banned From... (Prague)` now reads that way on the CC Admin review page,
    the sheet import review, and the character app's playable sheet and Me
    page, not `Banned From... (•1)`. (The Flask player pages did not list
    these rows and are unchanged.) The text is cleaned and HTML-escaped as
    before, and lone surrogates in a sheet stored before they were refused
    become U+FFFD (`scrub_unencodable_text`) instead of failing the page. Odd
    shapes (a detail that is a list, a nameless row, a row that is not an
    object) are skipped or shown by name only.
  - *Clan and Discipline pickers, and four required details.* Inherited Bane,
    Baneful Blood, Clan Curse and Discipline Affinity are picked from a list
    instead of typed. Baneful Blood offers only the clans its catalogue text
    allows, read from that text (Lasombra, Malkavian, Ministry, Nosferatu,
    Ravnos, Salubri, Toreador); if the text is ever misread the merit falls
    back to free text. Inherited Bane and Clan Curse offer the 14 clans with a
    clan bane: the clan list without Caitiff and Thin-blood. Discipline
    Affinity offers every Discipline but Thin-Blood Alchemy. A saved value that
    is not on a list (older free text, or Caitiff or Thin-blood) still loads,
    shows and stays selectable, and the server accepts it. Clan Curse and
    Discipline Affinity are now on `packages/rules/merit_flaw_details.json`
    (owner-approved), so both are **required** like the other detail items:
    Confirm and Review & Submit wait for one, and the server refuses a submit
    with `422` `missing_merit_detail`. A draft that already holds either with
    no detail loads, reviews (staff see the missing-detail warning) and
    approves as before, but its player cannot submit it, or save it while it is
    in review, until the detail is added; that matches the other required-detail
    merits. Discipline Affinity feeding Ingrained Discipline eligibility is not
    part of this.
  - *Merits and flaws added after approval ask for a detail.* The sheet's
    add-a-merit-or-flaw window shows the same box or list as Freebies, and
    **Add** waits until a required one is given. An item with a single rating
    that asks for a detail goes through that step, which shows the fixed
    rating (not a pip to click) and saves it. Ingrained Discipline asks for one
    of the Disciplines it allows. A Custom name that matches such an item in
    any case (`linguistics`) asks for the detail too and is stored under the
    catalogue's name.
  - *The wiki stats block lists predator-type entries.* What the predator type
    grants (`predator_type_grants`) and what the player picked there
    (`pickedMeritsAndFlaws`, with its detail) are added to the Merits and
    Flaws lines. An entry the sheet also holds is listed once, at the higher
    rating.
  - *Trade Among Equals pick (no behaviour change).* `savedPickIndex` is a
    shared helper that states, in one place, that the creator reads a saved
    `pick` only when it is a whole, non-negative number, as the server does.
    Every value it rejects was already rejected, so nothing a player sees
    changes. The gap the issue names is still open: a JSON `1.0` becomes `1`
    when the browser parses the draft, so the creator cannot see it and still
    accepts it, while the server refuses it and fails safe.

- **The server now checks Ceremony prerequisites (#545, item 2).** The creator
  and the sheet's Ceremony picker checked them; a hand-edited draft could
  still submit a Ceremony nobody qualified for. Submit now refuses a draft
  holding a Ceremony none of whose prerequisite powers is known, with `422`,
  the code `ceremony_prerequisite_missing`, and one line per Ceremony in
  `problems` ("Knowing Stone needs Ashes to Ashes or The Binding Fetter.").
  A list of several powers means any one is enough; an empty list means no
  prerequisite. A power is known when the draft holds it as an Oblivion power
  or Mystic of the Void names it (the same picks the creator counts). Names
  match trimmed and case-insensitively. All three places a draft stores a
  Ceremony are checked: the sheet's `ceremonies`, Starting XP purchases of
  kind `ceremony` and In Memoriam era XP spends. A player's save to a
  submitted or revision-requested draft is refused the same way before
  anything is written, and a save that holds an unqualified Ceremony is bound
  to the status it was checked against, so a submit landing first conflicts.
  Staff saves and approval are exempt, and whoever submits is held to it. The
  staff review page shows a red warning that never blocks approval. Approved
  characters are untouched; nothing runs on the roster. The prerequisite table
  is a copy of `Ceremonies.ts` in `app/cc_ceremonies.py`, held equal by a test
  in each app. Ceremonies are judged by name from that table, so a custom
  Ceremony (its prerequisite is free text) is not checked, and calling a core
  Ceremony custom does not skip the check. Ceremonies bought with In Memoriam
  era XP need their prerequisite power too (the creator's era XP picker does
  not yet enforce it, so a player can pick one that submit then refuses).
  Two creator data fixes ride with it: Death Rattle named *Fatal Precognition*,
  which is not an Oblivion power, so it could never be taken (it now names
  *Fatal Prediction*), and an empty prerequisite list counted as unmet, so the
  pickers never offered Maw of Ahriman (an empty list now means no
  prerequisite, as the rule says).
  A successful submit or resubmit now writes a `cc_draft_submitted` audit row
  (actor, draft id, from and to status) in the same commit as the status change;
  a refused submit writes none. Log-only: drafts have no Sheets mirror.

- **The Oblivion powers chosen for Mystic of the Void now show on the sheets,
  the PDF and the wiki (#545).** Only the staff review page listed them. The
  player's character page and `/sheet`, and the staff pending sheet-import
  review, now show *Mystic of the Void powers:* under the merits, each with its
  level. The creator's PDF writes them in brackets on the merit's row (*Mystic
  of the Void (Ashes to Ashes): ...*), and the Chronicle Wiki stats block gets
  a *Mystic of the Void:* line after Merits & Backgrounds. Names are cleaned
  like other free text (markup, mentions and control characters removed, lone
  surrogates replaced; the staff draft review page scrubs them too, and so does
  the PDF, #570), and a `powers` field of any shape (a string, a number, an
  object, non-string entries) never raises an error: the sheets, the wiki and
  the review pages show a non-string entry as *(not a power name)*, while the
  PDF leaves it out. Nothing is stored or changed, so no audit entry or Sheets
  mirror applies. The server's Ceremony prerequisite check followed in the
  entry above (#545 item 2).

- **The server now enforces loresheet bans and audits ban changes (#540).** A
  staff ban at CC Admin → Loresheets only hid the loresheet in the creator, so
  a hand-edited draft could still submit a banned dot. Submit now refuses a
  draft holding a dot of a banned loresheet, found as a Freebies merit or a
  Starting XP purchase, with `422` and the code `loresheet_banned`, the staff
  reason and the lines in `problems`. A player's save to a submitted or
  revision-requested draft is refused the same way before anything is written,
  and a save that holds a banned loresheet is bound to the status it was
  checked against, as for merit bans (#485), so a submit landing first
  conflicts. The ban is on the whole loresheet, not a dot. Whoever submits is
  held to it, a staff member's own character included; staff saves in the
  draft editor and staff approval are exempt, and the draft review page shows
  a red warning listing a banned loresheet the draft holds, without blocking
  approval. A draft that picked a loresheet before it was banned can neither
  submit nor take a player's save until the dot is taken off, which the
  player's save may do, exactly as for a merit banned after it was picked. A
  pick saved under the dot's bare older name (`Peacock` for High Clan) and an
  id spelled with odd case or spacing count as the loresheet too, and so does
  a dot in the sheet's `predator_type_grants`, which the browser writes and
  the server stores as sent (`loresheet_grants` is ignored by the server and
  not scanned). A name is held whatever id comes with it: an empty or
  conflicting `loresheet_id` on a grant or Freebies merit does not hide it.
  The exception is a valid id whose own dot has that name, which is trusted
  alone, so the two Book of Nod sheets that share dot names are told apart;
  the ban is checked before the catalogue check, so a banned id never gets the
  catalogue error. Banning and unbanning are now audit-logged, in the same
  commit as the change, as `cc_loresheet_restriction_set` (every ban save, a
  repeat included, with the reason) and `cc_loresheet_restriction_removed`
  (nothing is logged for an unban of a loresheet that was not banned).
  Log-only: no Sheets-mirror row, as for the merit restriction audit. No
  migration and no creator change; the creator still hides banned loresheets,
  and the server's message reaches the player through its generic API error
  handling, as the merit refusals do.

- **Follow-ups from #562 and #563 (#564, #565).**
  - A non-object element inside a list no longer raises a 500.
    `POST /api/discord-activity/record` and
    `POST /api/discord-member-events/record` skip it like any other invalid
    element and keep the rest of the batch. `POST /api/staff/sync` answers
    `400 Invalid operation`. It now validates every operation before applying
    any, so a refusal writes nothing, and a non-string `action` or `role` is a
    400 instead of a 500. `plots` and `participants` lists already refused such elements.
  - `PUT /api/character/{name}/status` returns 400 for a non-string `status`
    (including `null`) or a `requesterDiscordName` that is neither `null` nor a string (`false`, `0`, `[]` and `{}` included), before any write. `null`, absent and blank still mean `bot`.
  - `POST /api/wiki/page` now treats `null` for `body_markdown`, `category`,
    `cover_image_url` and `source` as `''` (the column default) on create and on
    update, before comparing. A repeat of such a request used to store NULL and
    write a second audit entry (`changed: body`); it is now a no-op. On update a
    null still clears the field, now to `''` rather than NULL. A null
    `updated_by` is treated as absent. Pages already holding NULL in those
    columns get one normalising update on their next null-carrying sync.
  - `POST /api/wiki/page` returns 400 `invalid_field` for a non-string `slug`
    (it was a 500).
  - The contact-thread reply route is added to the non-object body test matrix.

- **Follow-ups from #560 (#562).**
  - These bot routes now refuse a lone surrogate with a 400 and the code
    `unencodable_text`, checked before anything is written (on the replay-protected routes among
    them a refused request still uses up its nonce): the scene-request `queue-message`,
    `claim-action` and `reject-action`; the rumor `cubby-message`,
    `approve-action`, `reject-action`, `posted-message` and `expire-action`;
    `POST /api/backgrounds/blank`; `PUT /api/character/{name}/status`;
    `POST /api/retirement-automation/{id}/discord-complete`;
    `POST /api/coteries/activate`; and `DELETE /api/roster/character/{name}`.
  - Six routes scrub instead: a lone surrogate becomes U+FFFD and the call
    succeeds, because the call is a record that refusing would lose.
    `POST /api/bot-log`, `POST /api/wiki-sync-ack` and
    `POST /api/retirement-automation/{id}/discord-failed` keep the failure they
    report. The display names on `POST /api/discord-activity/record`,
    `POST /api/discord-member-events/record` and `POST /api/staff/sync` are
    scrubbed so the counts or the role sync are not refused over a cosmetic
    field; an id or date with a lone surrogate there is skipped (a 400 on
    `staff/sync`).
  - `POST /api/boons/{id}/repay-action` was checked and needs no guard: it
    stores nothing from the body.
  - Every route in `api.py` that reads a JSON object body, except
    `POST /api/bot-log` (which takes an array and is unchanged), now answers a
    body that is not an object with `400 {"code": "invalid_body"}`. `[1]`, `7`,
    `true` and `"x"` used to raise a 500 (on `POST /api/wiki/page` and the
    rest). Behaviour change: `[]`, `0` and `false` used to be read as an empty
    body and are now refused too. A missing, empty or `null` body behaves as
    before. On `POST /api/bot-heartbeat` and `DELETE /api/roster/character/{name}`
    the check runs before any write, and `DELETE` still answers 404 and 409 first.
  - Audit log: `PUT /api/character/{name}/status` now records who changed a
    character's status and the transition (`active -> retired`), with a note when
    a retirement job was queued or donated backgrounds were orphaned or
    reclaimed, in the same commit as the change. A repeat of the current status
    that moves nothing writes no entry. Also newly audited, log-only: staff
    sync (`POST /api/staff/sync`, one summary entry, and none when nothing
    changed), `POST /api/wiki/page` (one entry per page created or whose content
    changed, naming the slug, source, changed fields and previous owner but
    never the body; a repeat upsert now writes nothing at all, so it no longer
    overwrites a person's `updated_by` or `updated_at`), boon create and repay,
    scene-request create, claim and reject, rumor create, approve and reject,
    and `#kindred-contact` thread create and reply (metadata only, never the
    message text). Entries about a character target that character (scene
    request decisions the requester's character, with the SPC in the details),
    and follow a character rename. Not audited, on purpose: bot-log, heartbeat,
    wiki-sync-ack and the activity and member-event counters (telemetry); the
    retirement discord-complete and discord-failed calls and the queue, cubby and
    posted message records (bookkeeping); reminder preferences; and rumor
    expiry. No Sheets mirror for any of these.
  - `POST /api/wiki/page` now refuses a non-text `title`, `body_markdown`,
    `category`, `cover_image_url`, `source` or `updated_by` (a number, boolean,
    list or object) with `400` and the code `invalid_field`; `null` or absent is
    still fine. Main used to store such values as text, which made a repeat
    indistinguishable from a change. The bot's wiki sync sends strings only.
  - `docs/API_ENDPOINTS.md` now documents `POST /api/rumors` in full (body,
    201 example, the `discovery` and `kind` values) and the other rumor routes,
    the three batch routes above, and each new 400 or scrub.
  No database change.

- **Follow-ups from #557 (#560).**
  - Approving a spend now warns staff when the character sheet was not updated
    (no approved sheet, nothing the patch handles, or the patch failed). The
    approval and XP charge stand as before and nothing different is written;
    the yellow warning, like the one on reversal, asks staff to check the sheet
    by hand. Bulk approve lists the affected spends in one warning.
  - The bot's `POST /api/wiki/page`, the plot export and plot-scene routes, and
    the bot routes that create claims, boons, scene requests, rumors and
    `#kindred-contact` threads and replies, plus the roster create, update and
    rename routes, now refuse a lone surrogate the same way
    `POST /api/spends` does: a 400 with the code `unencodable_text`, checked
    before anything is written. `docs/API_ENDPOINTS.md` lists it per route and
    now documents `POST /api/rumors`. The reject-action reasons and the
    retirement Discord-failure note are not guarded yet.
  - Adding or removing a skill specialty no longer fails on a hand-edited sheet
    whose list holds a non-text entry such as `7` or `null`; such entries are
    skipped and left in place.
  - Documentation only: a missing full stop in the `POST /api/spends` 400 line,
    and manual test rows 7.11 to 7.14.
  The replay nonce on `POST /api/spends` is still used up by a refused request,
  on purpose: giving it back would make a nonce reusable. No database change.

- **Follow-ups from the lone-surrogate fix (#557).**
  - Staff's specialty Remove button now removes the entry you named. With both
    `Jump` and `jump` on a skill, removing `jump` used to delete `Jump`. An
    exact match wins; a different-case spelling is used only when it matches
    exactly one entry; if several differ only in case, the removal is refused
    with a message and nothing changes. Adding a specialty that differs only in
    case from an existing one was already refused.
  - The stats section regenerated on a character's wiki page after a spend now
    shows a stored lone surrogate as a replacement mark instead of copying it
    into the page. The sheet itself is not rewritten.
  - The bot's spend API (`POST /api/spends`) refuses a lone surrogate in any
    field with a 400 and the code `unencodable_text`, and stores nothing. Web
    spend forms cannot deliver one (form decoding replaces invalid bytes), and
    approving a spend whose trait or power name holds one skips the sheet patch
    instead of writing it.
  No database change.

- **A lone surrogate in a draft no longer breaks staff review (#555).** A
  draft saved through the creator API could hold a string such as
  `"Allies\ud800"` (an unpaired UTF-16 surrogate, often from a bad paste).
  Python accepts it, but the page that renders it could not encode it, so the
  staff review page returned a 500. Saving a draft (create and every later
  save, including a staff edit) now refuses such text with a 400 and the code
  `unencodable_text`, naming where it is, and stores nothing. A refused save
  writes no audit row. This covers the character name and every string and
  field name anywhere in the sheet. The same check guards the Realm of Darkness
  sheet import and staff's manual sheet edit. Text already stored this way no
  longer crashes the review page, the staff drafts list, the
  sheet-import review page, the player's character page or the living sheet:
  they show the bad character as a replacement mark, and the draft can still
  be sent back. Approving a draft or a sheet import that holds it refuses with
  a message and leaves everything untouched. Staff's sheet editor shows the
  stored text as it is, with the bad character as a literal `\ud800`, so
  saving without removing it is refused; a specialty holding such text has
  no Remove button and is fixed in the JSON box. Nothing is silently
  rewritten.
  No database change.

- **A hand-edited draft with malformed `backgrounds` no longer breaks staff
  review or approval (#552).** `backgrounds: 7` (or `"x"`, `{}`) and entries
  such as `[7]` or `[null]` crashed the review page, and an infinite `level`
  (`1e309`) did too. A non-numeric `level` (`"abc"`) made approve return a
  500. The review page now opens, shows a warning, and keeps the Send back
  button. Approve refuses with a clear message before writing anything, so
  the draft and roster stay as they were: a damaged list is never approved
  with backgrounds dropped. That includes an entry with dots but a null,
  blank or non-text name, a non-finite or absurd (over 100) level, and a
  fractional level (`0.5`, `2.5`), which used to lose its dots. Floats of any
  kind are refused; whole-number strings such as `"3"` still work. Entries
  with no dots are ignored, as before. Separately, the same background typed
  twice in different case or spacing (`Allies` 3 and `allies` 1) used to
  approve at the second entry's rating; duplicates now combine by the key the
  roster stores them under and keep the higher rating, on the review
  page's overflow warning too. Sending a draft back is now recorded in the
  audit log (`cc_draft_request_revision`). No database change.

- **A hand-edited draft with an odd `age_category` no longer breaks staff
  review (#542).** `age_category: 7` (or `true`) crashed the review page and
  anything else that prices the draft, which also hid the Send back button.
  Pricing now reads the age through a shared normaliser
  (`app/cc_normalize.py`) that treats non-strings as blank, so a blank or
  unrecognised age still earns no creation budget. A non-string background
  name (review page, roster backgrounds) and a non-string, non-object
  predator type (review page) are fixed the same way, as is a non-object
  `in_memoriam` (7, a list, a string) on the review page and the drafts list,
  and malformed Era XP spend entries. No database change.
- **Blanking tests no longer have the clock moved under them (#550).** The
  autouse fixture that moved the calendar clock to the blanked night is now the
  opt-in `blank_clock_follows_period`, and the `real_clock` marker is gone. A
  test that pins its own clock gets exactly that clock. Adds route tests for the
  bot and coterie blanking routes (Night 7 opened early on April 4 2027 returns
  with Night 7). Tests and docs only; no app change.

- **Staff can blank a background from the Blanks dashboard (#431).** A form on
  Roster → Blanked Backgrounds (`/roster/blanks`) takes a character's
  background, a number of dots (no more than are free), a reason (messy
  critical, bestial failure or other) and an optional note (200 characters).
  It makes the same per-blank lot as the player and bot routes, which returns
  at the next downtime (the first night after it). The reason and note are
  written to the audit log (`staff_background_blank`, log-only for the Sheets
  mirror) and the page lists the latest ones; there is no column for them on
  the blank. Staff only; donated backgrounds still go through the coterie page.
  No database change.
  Release timing now comes from the calendar at the moment of blanking, for
  every blanking route, not from whichever play period is open: a period
  opened early or left open no longer moves the return, and a blank taken in
  a downtime week returns with the night that ends it. A mismatch is logged.
  Also: before the January 4 2027 cutover, a blank taken on any old night
  (up to Night 77) now returns with Night 7 (April 5). The restart reuses
  numbers 1-77, and the generated schedule had read Night 77 as the new game's,
  which put the return in 2028. Blanks already stored keep their old release
  number; the archive script refuses active characters' blanks, so the owner
  must decide on those (see `docs/RELEASE_2027-01-04_SERVER_TIME.md`).

- **Bot coterie activation no longer skips staff sign-off (#395).**
  `/api/coteries/activate`, behind `/lasombra coterie-create`, used to mark
  any non-active coterie active, even one still forming or awaiting sign-off.
  It now answers 409 (`error_code: not_signed_off`) for those and changes
  nothing; the bot shows the message to staff. Approve the formation on the
  site, then run the command to bind the channel and post the link. Legacy
  coteries with no channel work as before; one that already has a channel
  (also on a re-run in the same channel) gets 409 `channel_already_bound`
  (rebind by entering the new ID on the manage page). A name matching two
  coteries that differ only by case gets 409 `ambiguous_name`; an exact match
  wins. Both activation paths now write an audit entry.
  The staff Activate button's route refuses the same states. The coterie page
  gains an "Atlas" link (map placement waits on #546). The `coterie` and
  `lasombra.coterie-create` commands stay disabled in Settings; the checklist
  for re-enabling them is in `docs/RELEASE_2026-06-18_COTERIE_SYSTEM.md`.
  No database change.

- **Optional coterie pick at character creation (#395, #429).** Review &
  Submit gains a *Coterie (optional)* section: a player may name a coterie
  they plan to join, say they plan to form a new one (with a proposed name and
  a short note), or skip. It is stored in the draft as `coterie_plan` and shown
  on the staff review page; it never blocks a submit. It is a note only:
  nothing is linked, so there is no coterie membership, no dots and no
  background donation, and staff add the membership themselves. The list of
  coteries to join comes from the new login-gated `GET /api/cc/coteries`,
  names only, using the atlas rule (active, with a public wiki page); a player
  may also type a name. The server keeps only `mode`, `name` (80 characters)
  and `note` (300), strips control characters, drops a malformed pick instead
  of refusing the save, and ignores any client-sent coterie id. The review
  page escapes it. Both the first autosave (create) and later saves are
  cleaned; the other writers of a draft's data are staff or import paths that
  take no pick from a player, and the review page normalises on read.
  No schema version bump, migration or contract change: the field is optional
  and absent on every earlier draft.
  Creating a draft now writes a `cc_draft_create` audit entry (metadata
  only, log-only), as later saves already did.

- **Atlas: a read-only map of domains, sewers and merits (#497).** New
  `/atlas/` page for logged-in players (logged-out visitors are sent to
  login, and `/atlas/data.json` answers 401). Layers toggle independently:
  Domains, The Sewers, Domain Merits and Coteries, with a legend, search, a
  list alternative to the map and a detail panel; it works at phone width.
  Geometry and text come from the reference KML, converted to a checked-in
  GeoJSON by `apps/web/scripts/build_atlas_geojson.py`; a test keeps the two
  in step. Coteries appear in the list only, linked to their wiki page, and
  only when active with a public page. No coterie has a location, because no
  record holds one, so none is drawn. Basemap: CARTO dark tiles,
  "(c) OpenStreetMap contributors (c) CARTO", keyed by the new
  `CARTO_BASEMAP_KEY` env var (owner binds it in the deploy workflows).
  Unset, there is no street map and the page says so. Leaflet 1.9.4 is
  vendored. No database change. See `docs/ATLAS.md` and `docs/design/ATLAS.md`.

- **Mystic of the Void now names its Oblivion powers (#481).** The merit
  said it counts chosen powers as known for Ceremony prerequisites, but there
  was no way to choose any, so it did nothing, and anyone could take either
  rating. Taking it now opens a power picker (on Freebies, and in the Starting
  XP bought list for one bought there). At one dot it takes exactly one
  Oblivion power; at two dots, for **Hecata and Lasombra only**, exactly three
  (owner-supplied book text). Each must be an Oblivion power the character does
  not know, of a level at or under their dots in Oblivion, and distinct. The
  picker offers only those. The two-dot button is disabled for other clans
  with the reason. **With no Oblivion dots the merit may still be taken**
  (owner ruling): no power qualifies, so it holds an empty list, the picker
  says so, submit is not refused and staff see a flag; the count rule applies
  once there is a dot, and a power held with none is still refused. Powers with
  amalgam prerequisites (Arms of Ahriman, Fatal Prediction, Passion Feast) are
  allowed with no prerequisite check, by owner decision: the merit only counts
  toward Ceremony prerequisites. **Umbrous Clutch** (Sabbat-restricted) is
  allowed too, and staff see a flag. The chosen powers count as known
  for Ceremony prerequisites and nothing else: the creator's ceremony checks
  (Starting XP, and the Ceremonies step when revisited) and the sheet's
  Ceremony picker use them. A power the character
  learns later (or loses reach of, by a clan or Oblivion change) makes the
  pick invalid; it is kept, shown with the reason, counts for nothing and has
  to be chosen again, so Review & Submit blocks. Replacing a power after
  approval is a Storyteller sheet edit; no player flow was built. Storage is a
  `powers` list of power names on the merit entry (optional, so older sheets
  load unchanged and the schema version stays), and a Starting XP purchase of
  the merit carries a copy, as it does a `detail`, because the creator rebuilds
  the entry from it. The server refuses a submission, and a non-staff save to a
  submitted or revision-requested draft, with `422`: `mystic_wrong_count`,
  `mystic_clan_limit`, `mystic_unknown_power`,
  `mystic_known_power`, `mystic_duplicate_power`, `mystic_power_too_high`,
  `mystic_bad_level`, `mystic_multiple` or `mystic_purchase_mismatch`, with
  every problem listed. A save that would fail is bound to its loaded status,
  as for Ingrained Discipline. Staff saves and approval are exempt; submit
  applies to everyone. The staff review page lists the powers and flags any
  that no longer qualify. (The server later gained a Ceremony prerequisite
  check that counts them, #545 item 2.) The web app keeps a table of Oblivion
  powers in `app/cc_mystic_of_the_void.py`, which a creator test holds equal
  to `Disciplines.ts`. A draft already in review that holds the merit with no
  powers chosen is refused on its player's next save until they are chosen.
  A Starting XP purchase of the merit is judged on its own: one with no merit
  entry on the sheet (or an entry in another list, or recorded under another
  kind) is refused with `mystic_purchase_mismatch`, in the player's submit and
  save, since replay would bring the merit back. When a pick is replaced, a
  Ceremony bought on the old one is kept if the character still qualifies for
  it (through a power bought later in the list) and dropped if not.
  Reopening Freebies after Starting XP raised a one-dot merit to two judges and
  picks it at two dots, so its three powers are not reported as a wrong count
  and survive an unrelated Freebies edit and the replay.
  No migration.

- **Players choose their sect at character creation (#483).** The creator
  never asked for one: approval worked it out from the clan, and that
  disagreed with the creator's own clan headings (Brujah, Gangrel and
  Nosferatu sat under Camarilla and were filed Anarch; Lasombra sat under
  Anarch and was filed Camarilla; Ravnos, Salubri and Tzimisce were filed
  Autarkis, and Hecata as the Hecata sect). The Clan step now has a required
  sect choice from the roster's own list (Camarilla, Anarch, Hecata, Autarkis,
  None), kept in `character.sect`, and approval saves it. The clan headings
  now read "Usually found in the Camarilla", "Usually found among the Anarchs"
  and "Usually independent / Thin-Blood"; the groupings themselves are
  unchanged, since the repo holds no rule text to correct them from.
  **Autarkis** may be chosen but needs staff approval: the player is told,
  submit is not blocked, and the staff review page flags it. **None (NA)**,
  labelled as in the bot's wizard, may be chosen too and is flagged on review
  as "Unaligned — check with staff". Review & Submit blocks while the sect is
  missing, and the server refuses a submission with none (`422 sect_missing`)
  or one outside the roster list (`422 sect_invalid`). A non-staff save to a
  submitted or revision-requested draft may not clear or corrupt a sect it
  has, and a save that skips the check is bound to the status it was checked
  against, as for Ingrained Discipline. Staff saves and approval are exempt,
  and mortals are not asked. A draft with no sect (made before this, or edited
  by hand) is not stranded: approval falls back to the old clan-derived value,
  the review page says "derived from clan", and the audit entry records
  `(derived)`; its player can keep saving, though a resubmission needs a sect.
  That leniency is for a draft that was never asked: one stored as a Mortal,
  or one that goes through Mortal, must carry a sect to become non-mortal
  again, so a sect cannot be dropped by a round trip. The clan and age
  normalisers also accept any JSON value, so a draft with a non-string clan no
  longer breaks the review page. Approval still only fills the sect of a new
  roster row, and a sheet import never touches it. No cult or faction field:
  cult merits and loresheets are already flagged for staff (#485). No
  migration: `sect` is an existing roster column, and the creator's field
  already existed, so the schema version is unchanged.

- **Staff can ban, cap or flag a merit or flaw at character creation (#485).**
  Loresheets could be banned but merits and flaws could not. CC Admin has a
  new Merit & Flaw Restrictions page next to the loresheet one with three
  kinds. A *ban* hides the item in the creator (with staff's reason) and the
  server refuses a submission holding it (`422 merit_banned`). A *cap* limits
  the dots a player may choose (`422 merit_over_cap`). A *flag* allows it but
  highlights it for staff on the draft review page. *Allow* lifts a default.
  An item has one restriction, with an optional reason shown to players, and a
  cap must be a whole number from 1 to the item's own top rating. Changes are
  audit-logged. Defaults apply with nothing stored, from
  `packages/rules/merit_restrictions.json`: **Object of Power is capped at 2
  dots** (Cursed Object stays as printed) and **every item in the Cult
  category is flagged**, its 15 merits and 7 flaws; staff override or lift
  any of them. False Love and Soothed Beast stay allowed, with the player
  naming the Storyteller character (#482). A ban or cap bounds what the
  player chooses: Freebies, Starting XP purchases and predator-type picks. What
  a predator type or loresheet dot grants outright is exempt, and the review
  page still flags it. The creator limits ratings and hides picks on Freebies,
  Starting XP and the predator-type modal, and Review & Submit blocks what is
  left. A player's later save to a submitted or revision-requested draft is
  checked the same way, and a save that breaks a rule is bound to the status
  it was checked against, as for Ingrained Discipline. Whoever submits is held
  to it, a staff member's own character included, like the other submit checks;
  staff saves in the staff draft editor and staff approval are exempt, and the
  review page never blocks. It lists what a submit would be refused for, for
  older drafts. Loresheet grants are worked out by the server, never read from
  the draft. A submitted draft already holding Object of Power at 3 dots must be
  lowered before its player's next save; staff can still approve it. No
  migration: the rules are rows in `cc_restrictions`, the kind in
  `component_type` (`merit_ban`, `merit_flag`, `merit_allow`, `merit_cap:2`).
  The staff form reads a new `merit-flaw-catalog.json` that the creator's
  build writes beside the loresheet catalogue (`npm run catalog`).

- **Background flaws are linked to the background they modify (#264).** A flaw
  like Creepy or Haunted belongs to a Haven, but the sheet only listed flaws in
  one flat list, so a donated background could not bring its flaws along and
  players typed them into the staff notes by hand. The creator now stamps a
  `background` on each such flaw whenever a draft is saved: the flaws in the
  catalogue's Haven, Mask and Fame categories link to that background while the
  sheet holds it. Holding counts a Haven, Mask or Fame wherever it comes from:
  bought (a Mask is saved with the merits), granted by a predator type, or
  granted by a loresheet dot, scoped or placed by hand included (Bankers of
  Dunsirn's Mask). Other loresheet grants such as Status never count. A Mask
  still reaches the roster only when staff place it by hand, so it can be
  donated only after that. The link is dropped if the background goes. That
  covers flaws picked at the predator type too, such as a Trapdoor's Creepy,
  whose other fields are kept. Flaws that exclude
  their category's background (No Haven, Destitute, Disliked and Despised) and
  flaws in broader categories (Enemy, Adversary) never link. Only the catalogue
  links a flaw: a link added any other way is removed on the next save (a
  hand-set link on a flaw the catalogue has no parent for is not kept). The
  playable sheet and both Flask sheet pages show a linked flaw as "on Haven",
  predator picks included. On the coterie page a pending donation says what it
  "comes with", and the staff Flaw Notes box on the manage page is pre-filled
  with those flaws (still editable, and left empty for older sheets and Realm of
  Darkness imports, which carry no links). The server trusts the link only while
  it is text naming a background the sheet holds, cleaned like other free text;
  a pick the sheet also holds is listed once, whatever its case or spacing;
  malformed flaw entries are skipped, never an error. Donating still does not
  move a flaw off the character's sheet. No migration.

- **Merits and flaws that need a detail now ask for one (#482).** Folkloric
  Bane, Folkloric Block, Grief Phobia, Remarkable Feature, Object of Power and
  Cursed Object meant nothing without a subject and the creator had nowhere to
  put one. Each now shows a short text box (up to 120 characters) with its own
  question, such as "What is the bane?", once taken on Freebies, and so do the
  other merits and flaws whose book text names a subject the player must choose:
  Prey Exclusion (and the Scene Queen's "another scene" version), Outdated
  Preference, Addiction, Hopeless Addiction, High-functioning addict, Knowledge
  Hungry, Soothed Beast, False Love, Custodian of History, Bull-Slayer,
  Linguistics, Banned From..., Inherited Bane and Baneful Blood. The Folkloric
  Bane and Block and the "another scene" Prey Exclusion a predator type lets the
  player pick ask on the Predator Type step; the Prey Exclusion a predator type
  grants outright (Roadside Killer, Consensualist, Grim Reaper and Blood Leech)
  already says who. The list and the questions are one file,
  `packages/rules/merit_flaw_details.json`, read by the creator and the web app.
  Freebies Confirm and Review & Submit block while a detail is empty, and the
  server refuses a submit with `422` `missing_merit_detail` (the entries are
  listed in `missing`) when one is missing, blank, not text or over 120
  characters. A player's save to a draft that is submitted or awaiting revision
  is refused the same way, so a detail can't be blanked in review; staff saves
  and autosaves of a plain draft are not held to it, but a save carrying one is
  bound to the status it was loaded with, so a submit landing first is a `409`.
  The detail shows as "Folkloric Bane (Silver)" on the staff review page (which
  also lists what was picked at the predator type, and warns on an older draft
  with a detail missing), both Flask sheet pages, the character app's sheet,
  sidebar and PDF, and the wiki stats block. It is player text, so wherever it
  is shown or exported the markup, mention and bracket characters listed as
  `strip_characters` in that file are dropped and whitespace collapsed
  (markdown, Discord mentions and the wiki section markers need one of them),
  and templates escape it as HTML on top. The Flask sheet header used to print
  the predator type as a raw dict once the sheet came from the creator; it now
  shows the name. Drafts already submitted without a detail keep working until
  the player next saves them, which asks for it. Discipline Affinity and Clan
  Curse ("pick a ...") were left for a picker, and Inherited Bane and Baneful
  Blood were free text until there was a clan picker (all four are pickers
  now, and required: #538). A merit bought with Starting
  XP (Linguistics, say) asks on that step and keeps its answer through the
  replay of purchases. The playable sheet now lists what was picked at the
  predator type, with its answer. Length is counted in code points on both
  sides, so an emoji is one character.
  The server also checks the detail a Starting XP purchase carries, since the
  creator rebuilds the sheet's entry from it: every purchase of one of these,
  whatever its `from`, must be recorded under the kind that matches its list
  (Banned From... is a background, the rest are merits; `background: true` in the
  rules file), have an entry in that list, and carry a valid detail equal to the
  entry's once cleaned, or the submit is a `422` `missing_merit_detail`. The same
  applies to a player's save of a draft in review, and a save carrying such a
  purchase is bound to its loaded status. Players see no difference: a purchase
  that raises an item already held gets a copy of its detail, and editing the
  detail changes the sheet and every purchase of that item together. The sheet no
  longer lists a predator pick twice when it holds it as a background.
  The Foundry and Inconnu JSON exports carry the detail too: Foundry as the
  feature's name ("Folkloric Bane (Silver)"), Inconnu as the trait's subtrait
  (letters and underscores only, as Inconnu allows, and shortened to its
  trait-length limit).
- **Trade Among Equals now asks which Discipline it applies to (#480).** The Low
  Clan 4-dot loresheet used to price the first eligible Low Clan Discipline bought
  with Starting XP in-clan without saying so, and recorded nothing if none was
  bought. The dot now asks for the Discipline (any Low Clan Discipline that is not
  the character's own clan's and that no other loresheet dot already prices
  in-clan; the rest are greyed out) and the player can change it until submission.
  It is a `pick` loresheet choice, so an unmade pick blocks submission like any
  open choice. `ccPurchases.ts` and `cc_xp.py` price by the chosen Discipline; the
  web app reads the choice from the stored draft. A saved pick that stops
  qualifying (a clan change, or another loresheet dot now pricing it in-clan), or
  whose entry is malformed or out of range, counts as an open choice again: the
  creator marks it, Final and the server (`missing_loresheet_choices`) block
  submission, and until a valid Discipline is picked no Discipline gets the
  discount (it does not fall back to the first one bought). A player's save to a
  draft that is already submitted or awaiting revision is refused with the same
  code while a loresheet choice is open, so the pick can't be broken after
  submitting; staff saves and ordinary autosaves of a plain draft are not held to
  it, but an autosave carrying an open choice is bound to the status it was
  loaded with, so a submit landing first turns it into a `409` conflict. Only a
  draft with no entry for the choice at all, such as an already-submitted older
  one, keeps the old first-bought rule for pricing, so nothing already saved
  changes price; it still counts as an open choice, so the player must pick
  before submitting it or saving it again. The staff review page shows the chosen
  Discipline, and the choice stays in the sheet's `loresheet_choices` for later.
  Pricing of purchases after approval does not read the pick yet.
- **Loresheet dots that open a Discipline now work in Starting XP (#478).** Five
  dots let a character learn a Discipline, and the creator only kept the text:
  Descendant of the Ankou 2 (Oblivion), Descendant of Baron Vollgirre 2 (Protean),
  Tegyrius the Vizier 4 (Auspex) and Machinations of Saulot 5 (Blood Sorcery or
  Fortitude) are bought at the in-clan price; Descendant of Kerwiya 1 (Obfuscate)
  keeps the out-of-clan price and only drops the teacher. None asks for a Mawla;
  the staff review page flags the purchase for Storyteller review and names the
  loresheet that allowed it, even for a Caitiff or the predator type's Discipline,
  and except for a Discipline natively in the character's own clan. A new `discipline` loresheet effect carries this
  through the catalogue; `ccPurchases.ts` and `cc_xp.py` price and flag it alike,
  and a loresheet that already prices a Discipline in-clan no longer uses up Trade
  Among Equals' one pick. Which powers must be taken was left to staff here;
  step 2 (the "Descendant of Baron Vollgirre 2 must take Vicissitude" entry
  under Unreleased) now enforces Vollgirre's Vicissitude, while Ankou's
  information powers and Vollgirre's fourth-dot power remain staff checks.
- **Ingrained Discipline can be taken in the character creator (#475).** The flaw
  costs 0 dots, and the Merits & Flaws step disabled its button because "not
  picked" is also level 0. A 0-dot entry can now be picked and removed, and the
  saved sheet accepts level 0. Per the book text, the player must choose a
  Discipline, and the list offers only clan Disciplines (the clan data in
  `packages/rules/clan_disciplines.json`; any for a Caitiff) in which they hold 3
  or more dots, counting dots bought with Starting XP. A Thin-blood qualifies only
  with the Discipline Affinity merit, in any Discipline but Thin-Blood Alchemy that
  they hold at 3+ (the sheet does not record which Discipline the merit opens).
  With none, the flaw is disabled with the reason. Freebies Confirm and Review &
  Submit are blocked until a qualifying Discipline is chosen; if later changes
  make the choice stop qualifying it is flagged, not silently cleared. Only one
  can be held. The choice shows as "Ingrained Discipline (Auspex)" in the picker,
  the playable sheet, the sidebar, the PDF, the staff draft review, the Flask
  player sheet pages and the wiki stats block; the web app shows a `detail` only
  when it is a known Discipline (`packages/rules/discipline_names.json`).
- **Ingrained Discipline is enforced on the server, and staff approval needs a
  consent tick.** A player's submit is refused, each with its own message and code,
  when no Discipline is chosen, it has under 3 dots, it is not a clan Discipline
  (Caitiff exempt), a Thin-blood lacks Discipline Affinity or names Thin-Blood
  Alchemy, or the flaw is held twice. The same check applies when a player saves a
  draft that is already in review (submitted or revision requested): the save is
  refused with the same code and message, and the creator shows the reason instead
  of failing silently. Staff saves in the staff draft editor are not held to it.
- **Staff approve what they reviewed, and consent is explicit.** Each review page
  (draft and imported sheet) carries a fingerprint, a hash of the stored name and
  character data it was rendered from. Both approve routes check it first, before
  writing anything, and refuse with "review it again" if it is missing or no longer
  matches, whether or not the draft has Ingrained Discipline: a change made
  between opening the review and pressing Approve is caught. A change landing in
  the moment between that check and the end of the approval is not caught; the
  consent box and the review warnings below are the cover for that. The approval
  itself writes in the same order, with the same single final commit, as before.
  When the sheet holds Ingrained Discipline, the approver must also tick
  "Storyteller consents to Ingrained Discipline (<Discipline>)" (only the box's own
  value counts), and the audit entry records the consent and lists every Ingrained
  Discipline on the sheet. Drafts and imports without the flaw approve without
  needing consent once the fingerprint matches. Every sheet-import approval now
  writes a `sheet_import_approve` audit entry (log-only, like the draft
  approval's), which follows a character rename; imports wrote no audit entry
  before this change. Edit sheet does not ask for consent. The draft
  review page also warns (without blocking), for every status it offers Approve
  for, when the Discipline has under 3 dots, is not a clan Discipline, or is
  missing, which covers drafts submitted before the check and drafts changed in the
  staff draft editor. The import review page has no warnings section. Real Realm of
  Darkness imports do not carry the Discipline, so their consent label shows none.
- **Saving a draft can now return a 409 on a status change.** Every save is now
  written only while the draft is still editable, so a save that lands just after
  an approval is refused instead of overwriting the approved draft. A save that
  carries Ingrained Discipline also only lands if the draft is still in the status
  the server checked it against, so a submit that lands first cannot be followed
  by an unchecked save; other autosaves still land across a move between draft,
  submitted and revision requested, as before. A refused save says "This draft
  changed status since it was loaded, so your save was not applied; reload it."
  (this replaces the older wording, which blamed a submission, for every 409).
  The other order is not guarded: a save landing between the submit check and the
  submit's own status change can leave a submitted draft that fails the check.
  Staff then see the review warning and still need the consent tick.
- **Waiving the clan limit** has no draft-time route yet. Because a player's submit
  refuses a non-clan Discipline, staff approve the character without the flaw and
  then add it, with the Discipline, by editing the approved character's sheet JSON
  (Edit sheet). Edit sheet records only the generic sheet-edit audit entry, with no
  consent record. The owner accepted this until the staff draft editor can set a
  flaw's Discipline (#531).
- **Not built yet:** buying the extra powers Ingrained Discipline opens, and
  offering it in the playable sheet's "add a flaw" window (only essential flaws are
  listed there). The FoundryVTT and Inconnu exports do not carry the Discipline.
  Other merits that need a detail are #482.
- **Production deploys now wait for the owner's approval.** The prod deploy job
  uses the `production` GitHub Environment, so a run queued by a successful dev
  deploy (or a manual dispatch) sits waiting until the owner approves it in the
  Actions UI. Dev deploys are unchanged. Agents act with the owner's GitHub
  identity, so the gate stops them only because their rules forbid approving.
- **Agents may work through issues on their own, within limits.**
  `.paddock/RULES.md` gains a standing authorization for the agent fleet to
  branch, open PRs and merge each other's reviewed PRs, with hard stops for
  databases, secrets, deploys, settings and Discord outside the dev guild, and
  owner questions batched into one `needs-owner` issue. `.claude/settings.json`
  allows routine git, `gh pr`, npm check and test commands (and the character
  app's local dev server) and denies deploys, ops scripts, admin merges,
  `gh api` writes, secret files, workflow dispatch, force and mirror pushes,
  workflow edits and settings changes. Other `gh api` reads are not
  pre-approved; GraphQL stays denied because a query and a mutation look
  alike. Fleet Claude sessions run in auto mode, where unlisted commands go to
  Claude Code's safety check (which decides; it does not ask the owner); in
  bypass mode only the deny list would apply.
  These are Claude Code permission rules for matched commands only, not a
  sandbox, and they do not bind Codex; the hard stops in `RULES.md` bind both.
  The key deny rules were checked in a live headless Claude Code session
  against stub commands, with every Bash command pre-allowed so each block had
  to come from a deny rule. The catch-all rules use a `:**` form; re-run that
  check after Claude Code upgrades. Agents leave `needs-staff-testing` to the
  owner and hold back PRs that carry migrations or `db.py` model changes until
  the owner approves.
- Limits of the production gate: repository admins can bypass it. Separately,
  a manual dispatch from an older branch runs that branch's ungated workflow
  and can still deploy, because the dev and prod workflows share one
  repository deploy key; a prod-only key held as a `production` environment
  secret would close that.

- **Thin-blood Alchemy pools count the Discipline.** 16 of the 17 Alchemy
  formulas named it "Alchemy" in their dice pool, which the sheet's tooltip
  and the Foundry export didn't recognise, so they counted it as 0. Those
  pools now say "Thin-blood Alchemy", matching the sheet. Toxic Personality's
  "Strength or Dexterity" is now written "Strength / Dexterity", so the
  higher of the two counts. Alchemy formulas added when staff approve an XP
  spend now get "Intelligence + Thin-blood Alchemy" too, instead of
  "Intelligence + Alchemy". A power or formula already saved on a character
  keeps the pool it was saved with, because characters store their own copy.
  On an approved character, staff fix one with **Edit Sheet** on the roster
  page, changing "Alchemy" to "Thin-blood Alchemy" in its `dicePool`; the
  creator can't save an approved sheet.
- **The custom power and ritual editors check only the character's side of
  an opposed pool.** "Intelligence + Auspex vs Composure + Resolve" no
  longer shows a Dice Pool Warning; a typo on the character's side still
  does. The warning never blocked saving.

- **The loresheet dots waiting on an ST ruling are ruled.** The owner went
  through all of them on 22 December 2026, so no dot shows *Under ST review*
  any more.
  - Banned: The Red Lady (the whole sheet, as it's tied to Prague), Descendant
    of Kerwiya 4 (The Boon Economy) and The Promise of 1528 2 (Scrap of
    Information). Kerwiya's other dots and Promise's dots 1, 3 and 4 can still
    be taken. A draft already holding a banned dot is flagged in staff review,
    and the player drops it before approval.
  - Caps, which staff check: one Succubus Club Franchise (Descendant of Helena
    5) on the server, and separately one Succubus Club Copycat; at most three
    holders of the Nail of Dismus (Relics of the Veil 4).
  - Changed: Veins of the Earth 3 can be blocked by warding. The Eternal Arena
    1 had Beckett's dot 1 copied into it; it's now the book's Champion's Aura.
  - Everything else is allowed as printed. Anarch Revolt 4's Status, Herd and
    Resources are placed by staff, because a misstep loses them. Helena 5
    asks for its four dots among Resources, Fame and Status, with a note that
    staff raise the coterie Domain's Chasse by 2 while the club stays open.
    Relics of the Veil's notes now follow the book: the Torn Shroud (1) wears
    out with constant use, the Burning Effigy (2) returns after a story, the
    Nail (4) deals Aggravated Willpower damage each dawn to a Kindred staked
    with it, and the Codex (5) names what it reveals and that the Hecata seek
    to reclaim it from others. Copycat 5 now reads as the book does: you can
    petition to host a gathering the city's leaders are already holding. The
    rest add notes. Occult Artifacts, Succubus Club Copycat and Relics of the
    Veil are included.
  - A draft that already took The Eternal Arena 1 keeps the dot, which now
    applies Champion's Aura, even if it was saved under the old name "Bloody
    Ancestry" (dots can now list former names for this).
  - Staff review lists each cap as a note on the dot, so whoever approves a
    character sees it.

- **Reveal the Invisible Leash is in the creator** as an Auspex 3 power
  (Courts of the Damned, p. 214): 1 Rouse Check, Intelligence + Auspex vs.
  Composure + Resolve. By touch, learn who in the room the target considers
  their most immediate superior; every 2 points of margin reveal the next one
  up the chain. The rules text is the ST review's summary; it was held back
  only because no source was recorded.
- **Opposed dice pools use only the character's side.** For a power whose
  pool is opposed ("Intelligence + Auspex vs. Composure + Resolve"), the
  sheet's pool tooltip and the Foundry export read the whole string as one
  pool: the Discipline counted as 0 in the tooltip and was missing from the
  export, and the defender's last trait was usually counted as the
  character's. Both now use only the acting side.
- **Descendant of Count Jocalo is in the creator.** It's a Ministry-only
  bloodline from Courts of the Damned (p. 218), and its dots grant what the
  book text prints; the STs haven't reviewed it. Dot 1 gives Status • with the
  Anarchs and the Camarilla, which staff place by hand. Dot 2 has the player
  choose three different Skills from Insight, Larceny, Persuasion, Streetwise
  and Subterfuge, each a specialty or, with no dots in it, its first dot
  (staff add the dot, and check the player had none). By owner ruling
  (2026-12-21), they don't count toward the usual limit. Dot 3 gives
  Enduring Bond. Dots 4 and 5 are notes. By the same ruling, Descendant of
  Dracula 3's free Persuasion specialty no longer counts toward it either.
- **Loresheet grants are checked against the rest of the sheet.** A merit a
  held loresheet gives (Enduring Bond, Zeroed, Side Hustler, Unbondable,
  Stunning) can't also be bought, and a dot that grants a merit the player
  already bought can't be taken until they remove theirs. The final step
  blocks submission when a loresheet specialty takes a Skill past one
  specialty per dot, when a specialty was chosen for a Skill with no dots on
  a sheet that offered its first dot instead (Descendant of Phaedyme, the
  Fallen Lord, Count Jocalo), or when an older draft holds a merit both
  bought and granted. The web app doesn't check these.

- **The 40 loresheets the ST review didn't cover now have rules.** Their dot
  text was in the creator, but taking one added nothing to the sheet.
  Nineteen are on the server's banned-content list and are now banned:
  Annabelle, Archons, Amanda Chastain, Ballard Industries, Blacksite 24, The
  Blue Velvet, Capone Gang, The Convention of Chicago, Court of Shadows,
  Goblin Roads, Hunt Club, Justicar Lucinde, Khalid al-Rashid, London Under
  London, Operation Antigen, Oskar Anasov, Sheriff Damien, Sheriff Qui and
  Temple of Boom Contract. The rest grant what their book text prints, not an
  ST ruling (for example Nashville Sewers 3 gives Side Hustler and Contacts •,
  Malkavian Family 5 a Mawla •••••). Once-per-story favours are notes; a
  standing dot usable only once per story or in one narrow field (Plagues of
  Gehenna 2's Herd, 4's Influence) is left for staff to place by hand.
  Succubus Club Copycat and Occult Artifacts waited on an ST ruling (now
  ruled; see above). Descendant of Phaedyme 1 and Descendant of the
  Fallen Lord 1 give specialties outside the usual limit, or the first dot of
  a Skill the character has none in (staff add the dot). Phaedyme 1 forbids
  Academics, Science and Medicine specialties: the dot can't be taken over
  one, the Skills step stops offering them, Starting XP won't buy one, and the
  final step won't submit a draft holding both (the web app doesn't check
  this). A draft already holding one of these sheets shows its new grants and
  choices the next time it's opened; one holding a newly banned sheet shows it
  as banned, and staff review flags it.

- **Courts of the Damned bloodlines.** Descendant of Meerlinda (Tremere,
  p. 220) and Descendant of Marconius (Lasombra, p. 219) are in the creator,
  each a bloodline (one per character). Their text is the ST review's summary,
  not the book's wording. Meerlinda 2 (Wealth of Boons) is banned; Meerlinda 3
  asks for its Etiquette and Politics specialties, and Meerlinda 4's Status is
  placed by hand; Marconius 2 gives an Occult (Ceremonies) specialty, 3 gives
  Stunning, and 5 (The Grandest Trick) waited on an ST ruling (now allowed as
  printed; see above). Both pickers' source
  badges and the staff loresheet page's groups now name Courts of the Damned,
  and the six Succubus Club sheets, whose source had no label, now show "Live
  From the Succubus Club" instead of "succubus-club".
- **Merits a loresheet grants now clash like bought ones.** Stunning from
  Descendant of Marconius 3 or Child of the Angel Michael 2 excludes Ugly and
  Repulsive, and Nosferatu can't have it. A dot whose granted merit or flaw
  clashes with the character's clan, merits, flaws, predator type or another
  loresheet's grant can't be taken in Freebies or Starting XP (it says why),
  and Freebies and Starting XP refuse an ordinary merit or flaw that clashes
  with a grant. A dot is checked only for grants with no choice to make (an
  ordinary merit is checked against every grant the sheet holds), the web app
  doesn't check clashes (as for bought merits), and a draft that already
  holds a clashing pair isn't changed (a Beautiful upgraded by Stunning stays
  bought). Freebies loresheet dots that can't be
  taken are now disabled buttons rather than only greyed out.
- **A granted Stunning upgrades Beautiful.** A character with Beautiful
  (bought, or a Siren's) can take a dot granting Stunning: what was paid for
  Beautiful counts toward Stunning (no refund), Beautiful stays in the saved
  merits so its cost still counts (a Beautiful bought with Starting XP keeps
  its purchase and XP when the dot is taken later), and the sidebar, PDF and
  playable character sheet show Stunning only. Dice rolls offer Stunning (+2), not Beautiful; merits
  and flaws granted by loresheets now count toward dice modifiers generally.
  The grant's note says so, which staff also see on review. Buying Beautiful
  first and then the dot costs Beautiful's points on top of the dot, for the
  same sheet as taking the dot alone.
  A new Beautiful can't be bought once Stunning is granted.
- **Loresheet follow-ups to #511 (review fixes, after #511 shipped).**
  #511 went out without these; they answer its three review threads.
  - **Draft format is now v10** (`loresheet_choices`). Older drafts upgrade
    when opened: a missing or malformed `loresheet_choices` becomes empty.
    Until a player reopens it, an older draft shows the usual "older
    character-creator format (v9 vs current v10)" note on staff review.
  - **On the playable character sheet.** Granted merits and flaws are listed
    read-only, with "Added by loresheet: …" on hover; granted backgrounds are
    listed read-only with a "From …" line naming the sheet and dot. Granted
    specialties show under their skill (looking like predator-type ones) and
    in the dice roller, marked "(Loresheet)" there. A specialty the player
    already has (in any case) isn't listed or offered twice, so it can't add
    a second die, and Starting XP won't sell a specialty a loresheet already
    grants. Granted specialties count toward the skill's limit of one per
    dot, as predator-type ones do, except those their sheet says don't
    (Descendant of Baron Vollgirre 1, Descendant of the Ankou 1); the same
    specialty from two sources takes one slot.
  - **Mawla from a loresheet** (Fiorenza Savona 3, Salvador Garcia 2, a split
    such as Cult of Mithras 4 when dots are placed on Mawla, and the other
    Mawla grants from part 2 of the review; the scoped ones count even though
    staff add them to the roster by hand) counts as a teacher for out-of-clan
    Disciplines, in the creator and on the server, which works the grant out
    from the catalogue rather than trusting the draft.
- **Loresheet review, part 2.** The rest of the ST team's full review is in
  `loresheetRules.ts`: about 66 more sheets now grant their backgrounds,
  merits, flaws and specialties, list their other effects as notes, and carry
  the review's bans, ST-approval dots and changed text. Sheets tied to another
  city are banned (Cultivar, Eletria, Juggler, Kevin Jackson, The Labyrinth,
  Descendant of Lodin, Lost Secrets of the Milwaukee Chantry, Mark Decker,
  Maxwell, The Milwaukee Null Zone, Modius, Nathaniel Bordruff, The Painted
  Lady, Talley, Wauneka, Fires and Floods), as is Vienna Zero. The ten Hecata
  families are bloodlines, one per character. The review bans the Book of
  Nod's dots 4–5; the creator lists the sheet twice (Book of Nod Apocrypha and
  Chicago by Night, with the same text in the creator), and we banned them on
  both, our reading rather than the review's words. Vollgirre 1 and Ankou 1 ask
  for their three specialties, which reach the sheet and PDF. Ankou is one
  choice, the specialty to leave out, so the three always differ; Vollgirre
  asks for a Skill and the name is typed in, so staff check it's one of the
  seven arts. A sheet can now give something once for any dot held, shown in
  the picker before purchase: Ducheski's revenant Retainer (•). Approval adds
  it to the roster like other loresheet backgrounds, and with dot 3's
  Retainer (••) the roster shows Retainer •••. Ankou 2's Folkloric Flaw is
  left as a note for staff, since it comes with the first Oblivion dot, not the
  loresheet dot.
  - **Splits respect a merit's lowest rating.** Blood Sommelier's three dots
    can't put one dot in Spare Plates or Business Establishment, which start at
    two; the creator and the server's check both refuse it.
  - **Thin-blood sheets.** Student of Kirin Taunk and The Ashfinders said
    "Thin-Blood", but the clan is "Thin-blood" and matching is exact, so no
    thin-blood could take them (#476). They now use the clan's spelling.
  - **Clans.** High Clan and Low Clan are open only to their clans (the Dark
    Ages lists), Descendant of Dracula only to Tzimisce, Descendant of
    Vasantasena only to Malkavians, and Child of the Angel Michael to
    everyone but Nosferatu. Older drafts that saved High or Low Clan dots by
    their bare names (Sway the Low) are held to the same clans when the clan
    changes. Staff review flags them too on a draft that already has the
    wrong clan, and flags bare-name dots that are banned, need ST approval, or
    are a second bloodline: the catalogue now carries every older-list sheet's
    bare dot names
    (`legacyMeritNames`, renamed sheets such as Flesh-Eaters and Nasyon san an
    included), so "Sway the Low" is checked like "High Clan: Sway the Low". The
    creator's clan change uses the same pairing, so both judge an older dot by
    the current sheet's limits: bare Carna dots, which the older list let any
    clan keep, now go with a change away from Tremere.
  - **Masks** granted by a loresheet are placed by hand, like Status and
    Domain: a Mask is a cover identity, not a rating the roster holds.
  - **Powers.** The Sabbat powers already in the creator (Scent of Prey,
    Unerring Pursuit, Transitive Bond, Reclamation of Vitae, Tabula Rasa,
    Mask of Isolation) now show their rules text, and Umbrous Clutch and
    Visceral Absorption are added. They and four Sabbat rituals (Beelzebeatit,
    Communal Vigor, Galvanic Ruination, Simulacrum Gate) are marked Sabbat
    restricted for staff to check; the creator doesn't enforce it.
  - **Not added yet:** Reveal the Invisible Leash (no book or page recorded)
    and the Paths of Enlightenment (the creator has no Paths). Meerlinda and
    Marconius were added later (see Courts of the Damned bloodlines), and
    Reveal the Invisible Leash later still (Courts of the Damned, p. 214).
- **Loresheet dots now apply their benefits and penalties.** Each dot can list
  what it grants (backgrounds, merits, flaws, bonuses and specialties) in
  `apps/character-app/src/data/loresheetRules.ts`, along with staff rulings:
  banned sheets or dots, dots that need ST approval, house-ruled text and
  bloodlines. Every "Descendant of …" sheet is a bloodline, one per character.
  The 23 sheets in the staff review's first part are covered (22 existing
  sheets plus St. Paul, which is new), and so is Descendant of Al-Ashrad
  (Status 5 with the Banu Haqim, placed by hand, Adversary 3 and a free Ritual
  at dot 5). Fiorenza Savona's Directorate gives its six dots whether the
  player accepts or turns double agent. Dots the ST team still has to discuss
  (Anarch Revolt 4–5, Descendant of Helena 5, Bahari 3, Carna 4, Sect War
  Veteran 3, Kirin Taunk 3, Veins of the Earth 1, 3 and 5, every dot of The
  Red Lady, Flesh-Eaters 3, Harbingers of Ashur 5, The Gorgons 5, Descendant
  of Kerwiya 4, Eternal Arena 1, Child of Michael 5, Promise of 1528 2,
  Amaranthan 5, One True Way 5, Starfall Ranch 5, Gehenna Cults 5 and Cult of
  Shalim 4, plus Relics of the Veil) can be taken as printed and show "Under
  ST review" with the question to settle. They add no backgrounds, merits or
  flaws; at most their effects are listed as notes (Anarch Revolt 4's Status,
  Herd and Resources among them) for staff to place by hand once ruled. Other
  sheets follow the book text, which staff read at review.
  - **In the creator.** Taking a dot shows what it gives. A dot that needs a
    choice (how to split Allies dots, which option, which specialty) must have
    it made before submitting. Each option of a split stays within that
    background's own top rating (Cell 1, Contacts 3). The final page lists
    everything a character's dots give. The sidebar lists granted backgrounds,
    merits and flaws under their full names with the sheet and dot they came
    from, and the PDF lists them and granted specialties. Power cards show the
    full rules text for the powers that carry it (the reviewed ones, Atavism
    included).
  - **Background write-ups** cover granted backgrounds and flaws, rated by the
    background's total with loresheet dots added, as on the roster.
  - **On the server.** The web app never trusts the grants the creator sends.
    It works them out again from the dots the draft holds, the player's
    choices and the effects the build writes into `loresheet-catalog.json`
    (`app/cc_loresheet_effects.py`). Submission is refused with
    `missing_loresheet_choices` while a choice is open. A draft holding
    loresheet dots can still be saved when the deploy's catalogue is missing,
    unreadable, predates effects or doesn't list one of its picks, but
    submission is refused with `503 loresheet_catalog_unavailable` and approval
    is refused too, with the review page saying why. The build fails if it
    can't write the catalogue. Freebies loresheet dots are now saved with their
    sheet id and dot (optional `loresheet_id` and `loresheet_dot` on a merit).
    Grants, the submit check, staff warnings and clan-change cleanup all go by
    them, so a renamed sheet keeps its effects and its warnings, and two
    sheets sharing a name (The Book of Nod) stay apart once tagged. Dots saved
    before this carry only their name and are tagged on the draft's next save
    when the name and text point to one sheet. Until they are tagged they are
    matched by name, so one whose sheet has since been renamed reads as an
    ordinary merit; a dot whose name and text fit more than one sheet (Book of
    Nod's Precis) is never tagged and stays matched by name. A malformed dot
    number is reported for staff to check by hand, and a tagged Low Clan:
    Trade Among Equals keeps its discount after a rename.
  - **On approval.** Background dots from loresheets are added to the roster,
    up to 5 per background. Status, Domain and backgrounds that only count in
    one place or faction are not: Cult of Mithras 4, Salvador Garcia 2 and 4,
    and on banned sheets St. Paul 5's Mask and The Ruby Throat 4's Atlantic
    City Herd. The review page marks them "place by hand". A write-up is rated
    at the higher of the background's roster total and its highest by-hand
    grant.
  - **Staff draft review** has a "From Loresheets" card listing grants, banned
    or approval-needed dots, more than one bloodline, open choices and any
    background that would go over 5.
  - **Pickers.** Banned sheets and dots can't be picked. The Freebies picker now
    also hides loresheets staff have banned in CC Admin, as the Starting XP
    picker already did. A sheet the character holds dots of but can no longer
    take (banned, or not open to their clan) stays listed and marked, so
    those dots can be dropped one by one.
  - **PDF.** Merit rows past the form's last row are left off instead of
    failing the export; loresheet items come last.
  - **Powers.** Obdurate and Magnum Opus, four thin-blood alchemy formulas, an
    updated Shape of the Sanguine Sacrament and Atavism's rules text are now
    in the creator's power lists.

- **Automatic play-period creation follows the Server Time calendar** (#501
  follow-up). While a cutover is set, each new period's night and dates come
  from the calendar: it runs from the night's start date to the date the next
  night or downtime begins, and is created `AUTO_CREATE_PERIODS_OPEN_LEAD_DAYS`
  before the night opens. Night 1 (January 4–18) is created on January 3, and
  the nights either side of a downtime are right without staff edits (Night 6
  March 15–29, Night 7 April 5–19, Night 8 April 19–May 3). "Before" is
  counted in Central dates, not the server's UTC. Periods that start before the
  cutover belong to the old game and are skipped when choosing the next night;
  if one has the same label as the new period, creation stops with
  `label_taken_run_archive`. The archive is still required. The default length
  and gap settings apply only with no cutover set.
- **Automatic closing closes each new-game night after it ends.** While a
  cutover is set, it looks only at periods starting on or after the cutover
  and closes the oldest expired one first, by Central date. It used to look only
  at the highest-numbered open period, and since the next period opens a day
  before the last one ends, earlier periods were never closed automatically.
  The old game's periods are left alone, so nobody is reminded about them.
  Without a cutover it behaves as before.

- **Server Time (#501): a new game starts at Night 1 on Monday, January 4, 2027
  at 12 PM Central.** The web app builds the calendar from rules in
  `packages/rules/server_calendar.json`:
  - Sessions run from Monday 12 PM Central to the second Sunday 12 PM. Daytime
    follows until the next Monday noon.
  - Six sessions make a story, then a downtime week (Monday noon to Monday
    noon). Four stories make a chronicle. The schedule has no end date.
  - Boundaries are exact Central-noon instants, unaffected by daylight saving.

  The cutover is a restart (`"restart": true`): Night 1 is session 1 of story 1,
  and the hand-written calendar (Nights 1–77) is set aside. Night 1 runs to
  Sunday, January 17 at noon, daytime to January 18; Night 6 opens March 15;
  downtime runs March 29 to April 5; Night 7 opens April 5. A background blanked
  on a night returns at noon on the first night of the next story.

  As soon as this ships, before January 4: the player calendar shows nothing
  current, with Night 1 ahead; old outstanding blanks show release dates in
  2029–2030 until the archive removes them; and a night opens at noon Central on its start
  date, for blank release too, not at the start of the server's UTC day (about
  18 hours earlier).

  **Go-live steps** (runbook with deadlines and rollback:
  `docs/RELEASE_2027-01-04_SERVER_TIME.md`):
  1. Run `apps/web/scripts/archive_previous_nights.py` against production (dry
     run first, then `--apply`). It saves the old play periods and background
     blanks to a zip, then deletes the periods and the outstanding blanks of
     characters no longer active. Each row is deleted only if it still matches
     the zip, so an edit made while it runs is kept and reported (exit 1; run it
     again). If an active character still has outstanding blanks, it lists them
     and deletes nothing: ask the owner. Old period night numbers would
     otherwise collide with the new ones. XP claims and spends keep their labels.
  2. Staff create the Night 1 period (January 4–18) by hand, unless automatic
     creation is on (see the entry above, which also makes Nights 7 and 8 right).
  3. Deploy the bot: its image is built from `main` after merge and shipped by
     bumping its tag in home-automation, after production web reports
     `restart: true`. Do it before **12 PM CT on Sunday, December 27**:
     the old bot posts the old cadence then (sunrise and downtime Dec 27,
     sunset Dec 29). The new bot reads `restart` from the web calendar and
     posts nothing before the cutover, then announces Night 1 at noon on
     January 4 with no switch to flip.

  From the cutover, the bot posts what the new `GET /api/calendar/state`
  reports instead of its `PASSAGE_*` cadence:
  - Monday noon: a new night, with sunrise for scenes still open from the last
    one (Storyteller plot scenes may continue at the Storyteller's discretion).
    Night 1 has no sunrise line.
  - Sunday noon: the session ends and daytime begins (no new scenes or hunts;
    scenes underway may continue).
  - Monday noon after the sixth session: downtime, with no new-night broadcast.

  Its night key for `/weather` and ephemeral rumors follows the schedule too.
  Until the bot's first calendar fetch after a restart, the night is unknown,
  not guessed from the old cadence: rumor expiry waits, and an ephemeral rumor
  submitted in that moment is refused with "try again in a minute". The same
  holds from the next night's start until the bot's next successful fetch
  (`nightKeyUntil`), so a rumor is never stamped with the night that just
  ended. Once the
  bot has seen the cutover, it posts nothing while the web app is unreachable
  rather than falling back to the old cadence. (A bot started for the first
  time after the cutover, with the web app already down, uses the old cadence
  until its first successful fetch.) After an outage of more than a week it
  replays the last week's transitions (the most the endpoint reports).
  `/xp test-passage` still previews only the old cadence text.

  Not changed here: XP submission periods, deadlines and the automatic period
  creation and closing, which stay staff submission controls (creation follows
  the calendar since the entry above). Nothing enforces
  the scene and hunting rules; they are announced, not enforced.

- `/lasombra approve` now asks four things, and grants the Discord roles itself:
  **Type** (Mortal, Ghoul, or Kindred with its age — also picks the cubby category),
  **Sect** (Camarilla, Anarch, Hecata → Family, Autarkis, or NA), **Clan** (Kindred
  only; mortals and ghouls have none), and **PvP consent level** (Level 1 or
  Level 2). The separate "roles to add" menu is gone. Roles are matched by name on
  the server; a role that is missing is reported in the result instead of silently
  skipped. Ghouls are now stored with the `Ghoul` age category and go to the mortal
  cubbies.
- Characters have a **PvP consent level**, Level 1 or Level 2
  (`packages/api-contract/consent_levels.json`). "No Consent Required" is the
  baseline every character is under: the staff character page explains it, but it
  is not a level to pick. The level is set at approval, shown on the staff
  character page with its rule text and the Level 2 exceptions, and can be changed
  from the roster **Edit** form, the **Add** form, or `/lasombra edit`. Existing
  characters show "Not recorded" until staff set it. Migration `a6c2e8f4b1d3` adds
  `characters.consent_level`.

- The character creator has a **Background Stories** step after Starting XP.
  Each background or flaw with a story prompt (Allies, Contacts, Fame, Influence,
  Haven, Herd, Mask, Mawla, Resources, Retainers, Status, and the flaws Enemies,
  Infamy, Dark Secret, Disliked, Despised, No Haven, Known Corpse, Known
  Blankbody, Adversary, Destitute, Stalkers, Suspect and Shunned) gets its
  questions and a write-up box. Allies, Contacts and Influence also pick an
  influence sphere, and the step shows what that sphere can do at the rating
  taken. Players cannot submit until every write-up (and sphere) is filled in;
  the server refuses it too (`422`, `missing_background_stories`). Staff see the
  write-ups in a **Background Stories** card on the draft review page, with
  anything missing flagged. Backgrounds from the predator type and bought with
  Starting XP count. Loresheets are not included yet. The prompts and spheres
  are in `packages/rules/background_stories.json` and `influence_spheres.json`.
  This applies to drafts already sent back for revision when they are
  resubmitted. On approval the write-ups (with picks and sphere) are kept on the
  roster entry and shown on the character page (`characters.background_stories`,
  migration `b7d3f9a2c5e1`).

- Backgrounds a predator type grants outright (Sandman's Resources •, and the
  like) now reach the roster. They were derived in the creator only, so the
  server never saw them: approval left them off the character, the draft review
  page didn't list them, and the sidebar didn't show them. Each draft save now
  sends them as `predator_type_grants`; approval adds the background ones (at the
  higher rating if the sheet also has one), the review page lists them marked
  "From predator type", and they need a background story. Drafts saved before
  this pick them up on their next save.

- Changing clan in the character creator removes loresheet dots the new clan
  cannot take, whether the whole loresheet or one dot is restricted, from both
  Freebies and Starting XP. A notice names what was removed and the Advantage
  Points or Starting XP it frees. Picking the clan you already have removes
  nothing. Loresheets open to every clan are kept.
- The staff draft review page warns about loresheet dots the draft's clan cannot
  take, from either Freebies or Starting XP, including drafts saved before this
  change. It is a warning only: approval is not blocked and the draft is not
  changed. If the loresheet catalogue is missing or out of date, the page says
  the picks could not be checked. The catalogue the creator's build writes now
  includes clan restrictions and dot names.
- Conditional draft saves reject an expected status that differs from the
  status loaded for validation, as well as changes during the database write.
  Predicting a future approval or submission cannot bypass draft-state checks.

- The character creator has an **About** button in its top bar on every step. It
  gives the contact address (jay@jkomg.us), links to the player portal,
  coteries, wiki and all campaigns (gaming.jkomg.us), the wiki's Dark Pack logo
  and notice, and credits. The Progeny credit moved there from Review & Submit.
  On phones it is an icon, and nothing is pinned over the steps.
- Removed what was left of the upstream Progeny template from the creator's own
  landing page and sheet: its name, the free cloud account, sharing and session
  chat it promised, and its disclaimer. Account links go to the player portal.
  Staff can reach these pages through the draft editor's sheet menu; they have
  no player-wizard entry or direct-load route. See `docs/CHARACTER_CREATOR_AUDIT.md`.
- The creator landing page's **Save and start new** saved nothing, said it had,
  and then let the next character autosave over the old draft. It now saves the
  draft first and starts a new one only after the save succeeds. A draft already
  submitted or approved is not overwritten, and on any error everything stays as
  it was. While saving, the dialog stays open; a late response after navigation
  or newer browser edits cannot reset that newer work.
- **Save and start new** no longer overwrites a draft that was submitted while the
  save was in flight. The page reads the stored draft, and its save now names the
  status it read (`expected_status`); the server applies the save only if the draft
  still has that status, as part of the single database `UPDATE`. If it does not,
  the server answers `409`, nothing is written, and the page says the draft was not
  overwritten while keeping the character, its draft id and the current page.
  Saves that name no status (the creator's autosave, and staff editing a draft under
  review) behave exactly as before. `expected_status` must be one of `draft`,
  `submitted`, `revision_requested` or `approved`, otherwise `400`.
- Every successful save through `PUT /api/cc/characters/<id>` now writes one
  `cc_draft_save` row to the audit log, in the save's own commit (this
  route logged nothing before). That includes every autosave, so a player editing in the creator
  adds a row each time the 1.5 s save fires, and each staff edit of a draft adds one.
  This can crowd the audit page's newest 500 entries and grows the Sheets audit tab:
  drafts have no Sheets mirror of their own, but Sheets reconciliation copies
  audit-log rows from the database. Rejected saves (`400`, `403`, `404`, `409`,
  `422`) write nothing. The row holds the draft id, its status and whether a
  condition was sent, never the character. The row is staged in the save's own
  commit: if it cannot be written, the save rolls back and the request errors
  with the draft unchanged.
- `docs/TESTING_CHARACTER_CREATION.md` explains how to let a tester create
  characters on dev (the pilot Discord ID list) and what permissions a tester
  role needs in Discord: none server-wide. Creator access does not check role membership.
- The Predator Type step shows each type's hunting pool, with the book and page,
  in the list and in the details window. Blood Leech and Roadside Killer have no
  fixed pool and say to settle it with your Storyteller. The step also says how
  to get back to Attributes and Skills. Nothing about the character, its exports
  or the sheet changes. On phones, a row with three Disciplines no longer pushes
  the list off the side of the screen.
- Attributes and Skills have a **Browse hunting pools** button, so you can plan
  before spending dots. Looking up a type there does not choose it, and dots you
  have part-picked stay as they are. Going back to a finished Attributes or
  Skills step still means making that set of picks again to change it.
- Fixed dev deploys failing verification after a good rollout. Dev now deploys the
  `linux/amd64` image digest from the run's own push and checks that exact digest.
- If a dev deploy goes through but the serving image or health check is not
  verified, Discord now asks the staff testing role to check the site. The run
  still fails and production is not promoted from it. See
  `docs/DEV_ENVIRONMENT.md`.
- Dev deploys now ask staff to test. After a verified rollout, Discord lists each
  issue labelled `needs-staff-testing` whose linked PR is in that build, with its
  `Staff test plan`, and mentions the staff testing role. Apart from the health
  check requests above, other deploy messages mention nobody. See
  `docs/DEV_ENVIRONMENT.md`.
- Dev deploys queue one at a time, and a commit that is no longer its branch head
  is not deployed. Runs superseded while waiting conclude with failure so they
  cannot trigger production, with an informational Discord message. This replaces the traffic update that failed when two deploys
  overlapped with a read-only check of the serving image. Failures on `main` ask
  for investigation instead of saying "do not merge".
- The Starting XP step has **Reset Starting XP**. After a confirmation it undoes
  every purchase made there, including Attribute and Skill raises and
  loresheets. Choices from earlier steps stay.
- Staff can use `/lasombra retired-prune` to preview up to ten retired cubbies, then archive their messages and attachments to a staff forum before deleting the channels. Set the forum in Settings → Channel IDs or via `CUBBY_ARCHIVE_FORUM_ID`. Attachments over 9 MiB are listed in the archive.

## [2026-10-11] Plot Scene Tracking

- Staff-only `/scene start` and `/scene end` record scenes in a channel or thread against plot roles. The role prefix defaults to `Plot:` and is configurable in Settings.
- Staff-only `/plot list`, `/plot timeline` and `/plot export` show recorded scenes and export their text to a draft wiki page. Re-exports preserve publication status and respect page locks.
- Participants are counted from channel history when a scene ends. Message text is read again only when exporting. Scene end binds the scene before posting its public marker; missing Read Message History leaves scenes open and exports mark their text unavailable. Thread starts abort when the original boundary cannot be read.
- Adds plot scene tables and API endpoints. Deploy web first, then bump the bot image pin in `home-automation`; see `docs/RELEASE_2026-10-11_PLOT_SCENES.md`.

## [2026-12-03] Character Creation: Going Back and Changing Clan

- The Disciplines step reopens with the saved powers, so one can be swapped
  without picking them all again.
- Merits, backgrounds and flaws are kept as they are picked. After Starting XP
  has been spent on Disciplines, merits or similar, changes still need Confirm.
- Changing clan removes loresheets the new clan cannot have and returns their XP
  or dots.

## [2026-12-02] Character Creation: Second Characters and Error Messages

- Opening the creator from a ticket link after submitting starts a new character.
  It used to reopen the submitted one and save the next character over it. An
  unfinished draft still resumes.
- Errors give jay@jkomg.us as the contact instead of the original Progeny
  author's accounts. When the server turns a request down, players see the
  reason without a stack trace.
- Downloads are named `mcbn_<name>` instead of `progeny_<name>`. Progeny is
  credited on the Review & Submit step.

## [2026-12-02] Character Creation: Mortals and Ghouls

- Mortals are no longer asked for a clan, sire, predator type or Disciplines, and
  join the roster under the clan **Mortal**.
- Ghouls are asked for their domitor and their domitor's clan. They choose one
  level 1 power from that clan, and have no predator type and Blood Potency 0.
- Switching a draft to Mortal, Ghoul or Fledgling undoes any Starting XP spending.
  It used to leave the draft over budget with no way to submit it.
- Starting XP lists a Discipline's highest available powers first and says what
  the next dot costs. The Disciplines step points there for buying more.

## [2026-12-02] Character Creation: In Memoriam Closed for Now

- The ancilla **Creation Path** step offers only Standard Ancilla. Mortal,
  Fledgling, Ghoul and Neonate are unchanged.
- The server refuses to submit a new In Memoriam draft, so one already in
  progress in a browser cannot slip through, and a player cannot switch a draft
  to In Memoriam once it is in review. In Memoriam drafts already in review can
  still be edited and resubmitted, and existing characters are unaffected.
- To reopen it, set `IN_MEMORIAM_OPEN` to true in both
  `apps/character-app/src/generator/creationPaths.ts` and
  `apps/web/app/cc_access.py`, and un-skip the In-Memoriam live e2e test.

## [2026-12-02] Dev: Separate Staff Allowlists

- The dev web service reads its staff and settings-admin allowlists from
  `mcbn-dev-discord-allowed-ids` and `mcbn-dev-settings-admin-ids` instead of the
  production secrets, so production staff can test as players. Production is
  unchanged.

## [2026-12-02] Character Creation: Spend Starting XP on Anything

- Neonates and ancillae can spend Starting XP on Disciplines, specialties,
  merits, backgrounds, rituals and ceremonies, as well as attributes, skills and
  loresheets. Prices are the ones used in play.
- Clan Disciplines and the predator type's Discipline are always open. Any other
  needs a Mawla background or the Low Clan loresheet dot *Trade Among Equals*,
  which makes one Low Clan Discipline cost the in-clan price. Low Clans follow
  the Dark Ages designation: Banu Haqim, Gangrel, Malkavian, Ministry, Nosferatu,
  Ravnos and Tremere.
  Thin-bloods can buy only Thin-Blood Alchemy.
- The staff review page lists what was bought and marks out-of-clan Disciplines
  for Storyteller review, with what allowed them. It also marks purchases that
  do not match the sheet.
- A draft that is over its Starting XP budget can no longer be submitted.
- Purchases survive a reload and going back to an earlier step. One that no
  longer fits is refunded. Re-picking attributes or skills after visiting
  Starting XP no longer charges XP for the new picks.
- Draft format is now v9 (`cc_xp_purchases`). Older drafts upgrade when opened.
- The age category step no longer says "Requiem".

## [2026-11-24] Maintenance: OpenSpec Requirements Synced and Changes Archived

Specification housekeeping only; no application, workflow or schema change and no
rule changed.

- New main specs `openspec/specs/background-blanking/` and
  `openspec/specs/skill-specialty-editing/` now hold the requirements that had
  only existed as change deltas: the calendar/dashboard, per-blank release and
  single-authority blank-state requirements, and the skill-specialty requirements
  restored from their earlier archive. Requirement and scenario text is carried
  over unchanged.
- The completed `background-blanking-timing-and-dashboard` and
  `per-blank-background-release` changes moved to `openspec/changes/archive/`
  with a `2026-11-24-` prefix.
- Migration `8a3e5c7d9b21` still has a docstring pointing at the old
  `openspec/changes/per-blank-background-release/design.md` path; it was left
  as is, and the design now lives under the archive path above.

## [2026-11-18] Docs: Deploy and Verification Claims Match the Workflows

Documentation only; no application, workflow or schema change.

- `CONTRIBUTING.md` said a pushed branch deploys to dev "with or without an open
  PR". It does not: CI runs on a PR, on `main`, or by manual dispatch, so a bare
  branch push runs no CI and deploys nothing. It also gains the blocking
  `compileall` step, the character-app commands, and the current CI path
  triggers, and no longer says the bot "redeploys".
- `docs/REGRESSION_HYGIENE_CHECKLIST.md` told people to run a bare `pytest -q`;
  it now lists the coverage-gated command, `ruff` and `compileall`.
- `docs/MANUAL_TEST_PLAN_CHARACTER_CREATION.md` describes when dev redeploys
  and how to find the deployed commit.
- `docs/GO_LIVE_CHECKLIST.md` is marked as the historical March 2026 migration
  record (its checkboxes are unchanged and are not open work) and now has current
  release-verification guidance, including the Compose-on-miniplex bot path.
- New `docs/PADDOCK.md` describes how Paddock is used in this repo.

## [2026-11-03] Character Approval Can't Overwrite Another Player's Character

**A draft could overwrite someone else's backgrounds.** Approving a draft whose
name matched a roster character linked to that character and overwrote its
background ratings, whoever owned it. `%` and `_` in a draft's name also matched
as wildcards, so `%` could hit any character. A draft now updates a roster
character only if it belongs to the same player. Otherwise approval stops and
tells staff what to do, including when the roster character has no linked player.

**Approved now means on the roster.** If creating the roster character failed, the
error was only logged and the draft still showed as approved. A failure after that
point, such as a malformed background level, left a half-finished approval and a
500. Approval now saves everything together or nothing: on failure the draft stays
as it was, staff see an error, and they can retry. A Turso outage still answers
503, and a lost commit answer, which may have applied, is still an alerting 500;
approving again after one is safe. A draft with no name is refused.

## [2026-11-03] Character Creation: Live Suite Reaches the Roster; Two Review Bugs Fixed

**Staff could not see the XP figures on most drafts.** The Creation XP budget /
Spent / Banks into play row sat inside the In-Memoriam era-spends card, so it
never rendered for any other draft. It now always shows. The "XP Budget" at the
top of the page showed the draft's own `cc_xp_budget` and `inherited_xp`, which
approval ignores; it now shows the server's figure.

**Edit on My Characters did not open the draft it was on.** It linked to the bare
creator, which resumes whatever that browser's localStorage holds. With nothing
stored, as on a new device, the player got a blank wizard and a new untitled
draft instead of the one sent back for revision. Edit now links to
`/player/new?draft=<id>`. Drafts saved under an older schema are upgraded on
open, and one that cannot be opened now says so instead of failing silently.

**Live e2e (`npm run e2e:live`).** Now runs from the wizard through submit, staff
review, approval and the roster row, plus the revision cycle, the In-Memoriam
banked-XP ordering, and tampered drafts. It no longer finds its draft by searching
the list for "Brujah", which could match, and rename, an older draft of yours.
Wizard steps moved to `e2e/wizard.ts`, shared with the hermetic spec.

**Cleanup.** `generate-test-data.py --cleanup` now also removes `ZZLive_` rows and
`character_drafts`. The e2e README said it already did; it did not.

## [2026-10-28] Wiki Sync Stops OOM-Killing Prod; Bot Network Blips Stop Paging

**Prod web OOM.** From at least 2026-10-22, prod Cloud Run exceeded its 512 MiB
limit and was killed every morning around 09:00 UTC, mid scheduled wiki sync
(~244 `POST /api/wiki/page` in 15 minutes). Each page re-downloaded and
re-uploaded every Discord image it contained, and built a new GCS client for
each one. The bot saw the restarts as aborted heartbeats and wiki timeouts.

- `app/gcs.py` keeps one storage client per process.
- Body images (already named by a stable hash of the attachment path) and covers
  (now `wiki-covers/<slug>-<hash>.<ext>`) check whether the object exists before
  downloading; an unchanged image is one metadata call instead of a download and
  upload. A changed cover gets a new object instead of overwriting the old one.
  If the exists check fails, the image is uploaded as before.
- Prod memory goes from 512Mi to 1Gi (`deploy-web.yml`) as headroom.

**Alerting on bot network failures.** A 2-minute LAN outage on the bot host and a
few Cloudflare 520s produced four "Recurring issue" pages on 2026-10-28, all for
things that had already recovered. `/api/bot-log` now recognises messages meaning
the bot could not get an answer from the web app (DNS, connect, its own request
timeout, `other side closed`, HTTP 502-504 and Cloudflare 520-526) and:

- groups them under `bot:<event>[:<subject>]:network`, apart from the same
  event's real failures, so a blip doesn't count toward a 500's threshold;
- pages only when one stretch of them (no gap over 10 minutes, measured on the
  bot's own timestamps, so a backlog sent after recovery is judged correctly)
  lasts 15 minutes, once per stretch, as a "Sustained failure" alert.

A plain 500 is not a network failure and keeps the 5-in-24h count rule.

---
## [2026-10-26] Deploys Retry a Revision That Fails Its Startup Probe

- The dev deploy of #452 failed because Turso's us-east-1 degradation outlasted
  the ~5 minutes Cloud Run spends restarting a revision whose startup migrations
  can't reach the database. Both web deploy workflows now run `gcloud run deploy`
  through [`scripts/cloud-run-deploy-retry.sh`](scripts/cloud-run-deploy-retry.sh),
  which retries up to 3 times, 2 minutes apart, so an outage of up to ~15 minutes
  no longer fails the deploy. Only the startup-probe failure is retried; any other
  deploy error fails immediately.
- Job `timeout-minutes` goes from 20 to 35 to fit the worst case.
- The retry helper comes from the workflow commit and is preserved before
  checking out the application, so dev workflow runs can deploy older feature
  branch commits even when their source predates the helper.

---

## [2026-10-26] Turso Outages Answer 503 and Retry Dropped Reads

On 2026-10-26 from 15:38 UTC, Turso's AWS us-east-1 region (where both the prod
and dev databases live) dropped or timed out about 15-20% of queries. Each one
surfaced as an unhandled 500 and a recurring
`web:unhandled_exception:OperationalError:<route>` alert, one per route.

- **503, not 500, when nothing was committed.** When Turso can't be reached (a
  timeout, a dropped connection, or a 502/503/504) and the failed request was a
  read, an uncommitted statement, or never reached Turso, the route answers 503
  with `Retry-After: 30`; API routes return
  `{"ok": false, "error": "db_unavailable"}`. These are logged as a warning in
  Cloud Logging and no longer written to Error Alerts or escalated to Discord.
- **Writes that may have landed still alert.** A write or `COMMIT` that reached
  Turso and lost its answer may have been applied, and a retrying caller can
  apply it twice (`/api/discord-activity/record` adds counts). Those stay an
  alerting 500, as do errors where Turso rejected the SQL.
- **One retry for dropped reads.** A `SELECT` outside a transaction that loses its
  connection ("Remote end closed connection without response") is sent once more.
  Writes are not retried, since Turso may have applied them before the
  connection dropped. Timeouts are not retried either: each already waited 30s.
- The bot treats every 5xx alike, so it needs no change.
- Tests: [`apps/web/tests/test_turso_unavailable.py`](apps/web/tests/test_turso_unavailable.py),
  through `create_app()` for the 503s.

---

## [2026-10-24] Clean Reconcile Runs No Longer Show as Sheets Sync Errors

### Error Alerts Page

- **Audit → Error Alerts** (`/audit/errors`) no longer lists a `reconcile — ok`
  row under **Sheets Sync Errors** for every night the reconcile ran cleanly.
  Runs that finish `completed with errors` still show.
- The nightly reconcile still writes its summary to `sheets_sync_errors` on every
  run, so the run record is kept. Existing `ok` rows are still in the table; they
  just drop off the page without being dismissed.
- Tests: [`apps/web/tests/test_sheets_sync_errors.py`](apps/web/tests/test_sheets_sync_errors.py),
  through the `/audit/errors` route as well as `DBService.get_recent_sync_errors`.

---

## [2026-10-01] Legacy Background Blank Columns Dropped (#446)

- Migration `2b3c4d5e6f7a` drops `dots_blanked`, `blanked_at_night_number`,
  `release_night_number` and `ix_character_backgrounds_release_night` from
  `character_backgrounds`. Each drop is skipped when the column or index is
  absent, so a fresh database built by `db.create_all()` upgrades cleanly.
- **Fixes a 500 approving creator drafts.** On dev, `dots_blanked` was still
  `NOT NULL` with no SQL default, and since `8a3e5c7d9b21` stopped mapping it,
  new background inserts omitted it and failed the constraint.
- `downgrade()` re-adds the columns with `dots_blanked` defaulting to `0`, so
  rolling back past this revision no longer has the same failure.
- `flask db migrate` no longer proposes dropping these columns; nothing needs
  stripping from generated migrations.

## [2026-09-16] Each Background Blank Returns on Its Own Night

### Deploy Note: Read Before Shipping

- **Deploy when nobody is mid-night.** Migration `8a3e5c7d9b21` copies every
  outstanding blank into the new `character_background_blanks` table once, then
  the new code reads only that table. A blank taken on the *previous* Cloud Run
  revision while the deploy is cutting over is written only to the old columns
  and **will not exist afterwards**. The player can simply blank again. This was
  accepted instead of a three-release dual-write; see
  `openspec/changes/archive/2026-11-24-per-blank-background-release/design.md`. If a player reports
  a blank that vanished around deploy time, this is why.
- Two migrations, `8a3e5c7d9b21` then `c4e1a9f27b58`. Rolling back needs
  `flask db downgrade 3f81c22ad5e7`, not only a code revert.
  The downgrade folds outstanding blanks back into the old columns.

### Per-Blank Release Tracking

- **Behaviour change.** A background used to hold one blank, so a second blank
  before the first returned had to share a single release night. #434 made the
  earlier night win, which stopped held dots being pushed out a whole downtime
  cycle but brought later blanks back too soon. Now every act of blanking is its
  own row with its own release night, and blanking again never moves one already
  out. The #434 interim rule is gone, and so is blanking's inline auto-release:
  release happens only in the two-minute release worker.
- `dots_blanked`, `release_night_number` (the next return) and
  `blanked_at_night_number` are now read-only properties derived from the
  outstanding blanks. The old columns stayed in the table, unmapped, until
  migration `2b3c4d5e6f7a` dropped them (#446; see
  `openspec/changes/archive/2026-10-09-drop-legacy-blank-columns/`).
- The rating bound is enforced inside the insert, so two coterie members blanking
  the last dot at once cannot both succeed. A write conflict is retried; if it
  persists the player is told to try again, not that no dots are available.
  Each blank carries a `request_key` (migration `c4e1a9f27b58`), because on
  Turso an insert can commit while its response is lost; the retry skips itself
  if the first attempt landed, rather than recording the blank twice.
- Lowering a rating (player edit or staff approval of a creator draft) trims
  outstanding blanks newest first, keeping the earliest promised return. Ending a
  donation discards the coterie's outstanding blanks.
- The player sheet, coterie sheet and `/roster/blanks` show each blank with its
  night. `GET /api/backgrounds/status` adds a `blanks` list. The bot is unchanged:
  its schema ignores the new field, and `release-due` keeps one entry per
  background.
- **Audit.** New entries: `coterie_background_blank`,
  `coterie_background_undonated`, `coterie_member_removed` and
  `cc_draft_approve`. Undonate and member removal log on every call, naming any
  blanks they cancelled; none of these routes wrote an audit entry before. All
  four follow a character rename.
  `player_background_set` now notes discarded blanked dots. All are log-only,
  like `player_background_blank`.

### Fixes Found Along the Way

- **Creator-draft approval with backgrounds failed.** `cc_admin.draft_approve`
  called a module-level helper as a `DBService` method. Since 2026-06-18, every
  draft carrying backgrounds raised after its roster entry was committed, so
  staff saw an error and the backgrounds were never created.
- **The migration race retry never retried.** `flask_migrate.upgrade` turns
  Alembic's `CommandError` into `sys.exit(1)`, which `_upgrade_with_race_retry`
  did not catch. An instance that lost the `alembic_version` race exited instead
  of retrying.
- **The race retry now makes up to four attempts, with backoff.** A deploy with
  two migrations let the losing instance lose again on the second one.
- **`db.create_all()` at boot is now retried the same way**, rather than a
  concurrent boot failing on a table the other instance just created.
- Tests: `test_background_blank_lots.py`, `test_background_lots_routes.py`,
  `test_per_blank_migration.py`, and additions to
  `test_coterie_donation_blanking.py` and `test_upgrade_race_retry.py`.

---

## [2026-09-16] Staff View of Blanked Backgrounds, Clearer Release Message (Issue #431)

### Blanked Backgrounds Page

- **New staff page** at **Roster → Blanked Backgrounds** (`/roster/blanks`) listing
  every background with dots blanked: character, background, dots blanked of the
  rating, the night the blank was taken, and the night that returns them with that
  night's calendar start date.
- Each row is marked **Not yet due**, **Due, not released** (the releasing night has
  started but the dots are still out — release runs every two minutes, so this means
  the bot or the night's period needs attention), or **Night not on calendar** (the
  release worker holds these until `app/game_calendar.py` is extended; it currently
  ends at Night 77). Due and off-calendar rows also raise a banner.
- Read-only by design. A manual release button would be a second release path with
  its own timing, which is the kind of bug this page exists to make visible.
- Tests: [`apps/web/tests/test_roster_blanks_view.py`](apps/web/tests/test_roster_blanks_view.py),
  with rows created through `blank_character_background` and the calendar date pinned.

### Release Notification Says the Dots Are Usable Now

- The cubby message now reads *"your **3 dots** of **Mawla** are back and can be used
  now."* It no longer appends `Current night: <period label>`: that label embeds the
  period's date range, and on 2026-09-04 it read as a future date for the release.
- Tests: [`apps/bot/src/__tests__/backgroundBlankReleaseService.test.ts`](apps/bot/src/__tests__/backgroundBlankReleaseService.test.ts).
  The bot ships separately (image tag bump in `home-automation`); the web change does
  not depend on it.

---

## [2026-09-12] Donated Backgrounds Are Spendable Again

### approve_donation Was Blanking Every Dot

- **Bug fix.** Approving a background donation set `dots_blanked = dots_total`,
  driving `dots_available` to 0. That hid the coterie's own Blank control, which
  is gated on `dots_available > 0`, and made `blank_character_background` refuse
  with "only 0 available" — so `blank_donated_background` was **unreachable** for
  a properly donated background, despite having a route, a UI control and a
  "blanked until Night N" badge.
- Donating hands the background to the coterie as an asset its members spend over
  time; it does not withhold the dots from everyone. `undonate_background` and
  `remove_member` still reset `dots_blanked` to 0, cancelling the coterie's
  outstanding blanks and returning the background to its owner whole.
- Tests: [`apps/web/tests/test_coterie_donation_blanking.py`](apps/web/tests/test_coterie_donation_blanking.py),
  exercising approve → blank → undonate through the real routes. The existing
  orphaned-background fixture built its rows with `dots_blanked = 0`, matching the
  intended behaviour rather than the shipped one, which is why this went unnoticed.

---

## [2026-09-12] Background Blank Release Timing (Issue #431)

### Dots Return When the Night Opens, Not When Its Period Does

- **Behaviour change.** Blanked background dots now return at the opening of the
  first night after the next downtime, per the rule
  `game_calendar.next_night_after_downtime` already documented. Previously they
  returned as soon as staff opened that night's play period for submissions,
  which is routinely days earlier — on 2026-09-04 a player was told 3 dots of
  Mawla had refreshed, citing Night 69, which opens 9/8.
- Release was comparing against `_current_open_night()`, resolved from
  `submissions_open`/`active` flags with no reference to `start_date`. Added
  `game_calendar.night_has_started()` / `night_start_date()` and gated release on
  the calendar instead. The period condition is kept as well as the new one, so
  the change can only ever make a release later, never earlier.
- Gated both release paths: the `POST /api/backgrounds/release-due` worker and
  `blank_character_background`'s auto-release of an older due blank, which had
  the same flag-based comparison.
- A releasing night the calendar does not list is now held rather than released —
  the recoverable direction. The calendar currently ends at Night 77 (2027-01-10).
- Blanks released early before this change are left released; dots a player may
  already have spent are not clawed back.
- Tests: [`apps/web/tests/test_game_calendar_night_start.py`](apps/web/tests/test_game_calendar_night_start.py)
  and new cases in [`apps/web/tests/test_background_blanking.py`](apps/web/tests/test_background_blanking.py).

---

## [2026-09-12] Coterie Activity Filters and Purchase Accounting (PR #428 follow-up)

### Review Findings on the Merged Coterie Work

- **Privacy.** `index()` duplicated the member and invitation lookups inline
  without the activity filter the helpers received, so a retired character's
  coterie stayed listed for that player — name, description, status, member
  count — even though the sheet itself was denied. Both now filter on
  `DbCharacter.active`.
- **Accounting.** A member buying an orphaned background carries `coterie_id`,
  the same column coterie XP donations use, so purchases appeared in the
  donations table and inflated its total. Both queries now exclude rows with
  `purchased_background_id`.
- **Pricing correction.** An orphaned background is now priced on its full
  rating (`dots_total`), not on unblanked dots. Blanked dots are not spent —
  they return at the next release — so charging on availability let a coterie
  blank a background and then buy it at a discount while still receiving a row
  that returned to full. The row now transfers intact, pending release included,
  so nothing is destroyed in the handover.
- **One character per player per coterie.** Two of a player's characters could
  each accept an invitation to the same coterie and each commit two creation
  dots, while `_get_acting_member` returns only one of them — leaving the other
  a member who can never act but whose dots are spent.

---

## [2026-04-20] Clickable Background Blanking (Issue #174)

### Per-Character Tracking + One-Night Blank/Release Cycle

- Added tracked character backgrounds in web DB (`character_backgrounds`) with per-background dot totals and blanked-dot state.
- Added player-facing Background Blanking UI on character pages:
  - set/update/remove tracked backgrounds
  - blank a chosen number of dots for the current night
  - live display of total/blanked/available dots and scheduled release night
- Added bot API endpoints for background workflows:
  - `GET /api/backgrounds/status`
  - `POST /api/backgrounds/blank`
  - `POST /api/backgrounds/release-due`
- Added `/lasombra blank` command with ownership enforcement for players and staff-targeting support.
- Added automated background release notifications to character cubbies via a new bot release monitor service.
- Added focused web tests in [`apps/web/tests/test_background_blanking.py`](apps/web/tests/test_background_blanking.py).

---

## [2026-04-20] Wiki Sync Modularization (Phase 10)

### Golden Assertions for Sync Payload and Body Output

- Strengthened [`runNotionSyncTargets.test.ts`](apps/bot/src/__tests__/runNotionSyncTargets.test.ts) with concrete output assertions for both-target sync runs.
- Added deterministic payload-builder spies for Notion create payloads and asserted key generated values:
  - location payload includes `locationName: Broadway`
  - hunting-site payload includes `siteName: Site One`
  - SPC payload includes `name: SPC Name`
  - session payload includes `#music-city-histories archive` and retired thread title entries
- Added concrete wiki upsert assertions for generated page shape/content:
  - location page slug/category/title
  - SPC character page slug/category/title/body
  - lore archive page slug/category/title
  - location body contains the expected `Hunting Sites` section and site heading
- Added release notes: [`docs/RELEASE_2026-04-20_WIKI_SYNC_MODULARIZATION_PHASE10.md`](docs/RELEASE_2026-04-20_WIKI_SYNC_MODULARIZATION_PHASE10.md).

---

## [2026-04-20] Wiki Sync Modularization (Phase 9)

### Full-Flow Orchestration Coverage: Both-Target Runtime

- Expanded [`runNotionSyncTargets.test.ts`](apps/bot/src/__tests__/runNotionSyncTargets.test.ts) with a richer seeded Discord fixture set (city/text/forum channels, profile threads, retired thread, pins, and lore messages).
- Added explicit both-target runtime coverage for `runNotionSync` (`syncToNotion=true`, `syncToWiki=true`) asserting:
  - Notion client/database/page write path executes.
  - Wiki upsert/delete/status write paths execute.
- Preserved existing assertions for target-separated runs:
  - notion-only: no wiki writes
  - wiki-only: no Notion writes
- Added release notes: [`docs/RELEASE_2026-04-20_WIKI_SYNC_MODULARIZATION_PHASE9.md`](docs/RELEASE_2026-04-20_WIKI_SYNC_MODULARIZATION_PHASE9.md).

---

## [2026-04-20] Wiki Sync Modularization (Phase 8)

### Runtime Efficiency: Skip Disabled Target Work

- Tightened target separation in [`discord-notion-sync.ts`](apps/bot/src/scripts/discord-notion-sync.ts) so Notion-only runs skip wiki-only execution paths instead of invoking wiki client no-op calls.
- Added explicit `WIKI_ENABLED` gating for:
  - location wiki upserts in hunting-site pass
  - SPC/PC/lore wiki writes
  - stale lore wiki cleanup
  - coteries/factions wiki generation
  - retired-character wiki/status updates
  - PC profile map fetch for children-of-the-night
- Corrected coterie/faction created-count logging to report actual writes performed.
- Expanded orchestration tests in [`runNotionSyncTargets.test.ts`](apps/bot/src/__tests__/runNotionSyncTargets.test.ts) with seeded channel/message fixtures:
  - notion-only runs now assert zero wiki write calls
  - wiki-only runs now assert zero Notion write calls while wiki writes continue
- Added release notes: [`docs/RELEASE_2026-04-20_WIKI_SYNC_MODULARIZATION_PHASE8.md`](docs/RELEASE_2026-04-20_WIKI_SYNC_MODULARIZATION_PHASE8.md).

---

## [2026-04-20] Wiki Sync Modularization (Phase 7)

### Bot Sync Orchestration Coverage: Targeted Runtime Gating

- Added direct orchestration tests for `runNotionSync` in [`runNotionSyncTargets.test.ts`](apps/bot/src/__tests__/runNotionSyncTargets.test.ts).
- Added fail-fast coverage when neither Notion nor Wiki target is enabled.
- Added execution coverage for:
  - Notion-only runs (`syncToNotion=true`, `syncToWiki=false`)
  - Wiki-only runs (`syncToNotion=false`, `syncToWiki=true`)
- Tests use mocked Discord/Notion/wiki clients to validate target gating behavior without external network dependencies.
- Added release notes: [`docs/RELEASE_2026-04-20_WIKI_SYNC_MODULARIZATION_PHASE7.md`](docs/RELEASE_2026-04-20_WIKI_SYNC_MODULARIZATION_PHASE7.md).

---

## [2026-04-20] Wiki Sync Modularization (Phase 6)

### Explicit Target Separation: Notion vs Wiki

- Added explicit target selection support in [`discord-notion-sync.ts`](apps/bot/src/scripts/discord-notion-sync.ts):
  - `--notion-only`
  - `--wiki-only`
- Added `syncToNotion` / `syncToWiki` options to `runNotionSync` so callers can run sinks independently.
- Extracted target gating logic into [`syncTargets.ts`](apps/bot/src/scripts/notionSync/syncTargets.ts).
- Sync now fails fast with a clear error when neither target is enabled (for example missing tokens with both targets requested).
- Added focused tests in [`syncTargets.test.ts`](apps/bot/src/__tests__/syncTargets.test.ts).
- Added release notes: [`docs/RELEASE_2026-04-20_WIKI_SYNC_MODULARIZATION_PHASE6.md`](docs/RELEASE_2026-04-20_WIKI_SYNC_MODULARIZATION_PHASE6.md).

---

## [2026-04-20] Wiki Sync Modularization (Phase 5)

### Bot Web Wiki Client Extraction

- Extracted wiki/status API write wrappers from [`discord-notion-sync.ts`](apps/bot/src/scripts/discord-notion-sync.ts) into [`webWikiClient.ts`](apps/bot/src/scripts/notionSync/webWikiClient.ts).
- Centralized Chronicle Wiki write endpoint handling for:
  - `POST /api/wiki/page` (upsert)
  - `DELETE /api/wiki/page/{slug}` (delete)
  - `PUT /api/character/{name}/status` (retired status updates)
- Updated `discord-notion-sync.ts` to use a `WebWikiClient` instance with no sync behavior change.
- Added focused tests in [`webWikiClient.test.ts`](apps/bot/src/__tests__/webWikiClient.test.ts) for dry-run, lock-skip, status handling, and error logging semantics.
- Added release notes: [`docs/RELEASE_2026-04-20_WIKI_SYNC_MODULARIZATION_PHASE5.md`](docs/RELEASE_2026-04-20_WIKI_SYNC_MODULARIZATION_PHASE5.md).

---

## [2026-04-18] Production Ops + Efficiency Hardening

### Deploy Guardrails and Cost Baseline Pinning

- Hardened both Cloud Run deploy paths (`apps/web/deploy.sh` and `.github/workflows/deploy-web.yml`) to explicitly set:
  - `cpu=1`, `memory=256Mi`
  - `min-instances=0`, `max-instances=2`
  - `concurrency=80`
  - `timeout=120`
  - `cpu-throttling=true`
  - `session-affinity=false`
- Added `scripts/check-cloudrun-efficiency.sh` to detect runtime drift from the expected lean baseline.
- Updated bot template defaults for control-plane polling to reduce idle API chatter:
  - `CONFIG_SYNC_INTERVAL_MS=120000`
  - `BOT_HEARTBEAT_INTERVAL_MS=120000`
- Added release notes: [`docs/RELEASE_2026-04-18_PROD_OPS_EFFICIENCY_HARDENING.md`](docs/RELEASE_2026-04-18_PROD_OPS_EFFICIENCY_HARDENING.md).

---

## [2026-04-18] Wiki Sync Modularization (Phase 4)

### Bot Notion Payload Builder Extraction

- Extracted Notion page payload construction from [`discord-notion-sync.ts`](apps/bot/src/scripts/discord-notion-sync.ts) into [`notionPayloadBuilders.ts`](apps/bot/src/scripts/notionSync/notionPayloadBuilders.ts).
- Centralized payload builders for:
  - location entries
  - hunting site entries
  - SPC entries
  - PC tracker entries
  - session/post log entries
- Updated `discord-notion-sync.ts` to call the shared payload builders with no behavior change.
- Added focused tests in [`notionPayloadBuilders.test.ts`](apps/bot/src/__tests__/notionPayloadBuilders.test.ts).
- Added release notes: [`docs/RELEASE_2026-04-18_WIKI_SYNC_MODULARIZATION_PHASE4.md`](docs/RELEASE_2026-04-18_WIKI_SYNC_MODULARIZATION_PHASE4.md).

---

## [2026-04-18] Wiki Per-Page Sync Lock

### Manual Guardrail for Discord→Wiki Sync

- Added a per-page `sync_locked` control on wiki pages to prevent bot sync from overwriting/deleting specific pages while staff apply manual fixes.
- Staff can now lock/unlock pages from the wiki page sidebar:
  - `POST /wiki/lock/<slug>`
  - `POST /wiki/unlock/<slug>`
- Bot-facing wiki endpoints now return `423 Locked` with `{ "status": "locked" }` when a page is sync-locked:
  - `POST /api/wiki/page`
  - `DELETE /api/wiki/page/{slug}`
- Bot sync now treats `423` responses as intentional skips (info logs) rather than warnings.
- Added migration: `c9b4e1d8f2a0_add_sync_lock_fields_to_wiki_pages.py`.

---

## [2026-04-18] Wiki Sync Modularization (Phase 3)

### Bot Notion Write Maintainability

- Extracted Notion write/retry helpers from [`discord-notion-sync.ts`](apps/bot/src/scripts/discord-notion-sync.ts) into [`notionWrites.ts`](apps/bot/src/scripts/notionSync/notionWrites.ts).
- Centralized Notion helper behavior for:
  - `notionCall` retry/backoff wrapper
  - `appendBodyBlocks` chunked block writes
  - `cleanupPreImportEntries` archive pass for non-sync rows
  - shared `SOURCE_TAG` and title extraction helper
- Added focused tests in [`notionWrites.test.ts`](apps/bot/src/__tests__/notionWrites.test.ts) for retry, chunking, and cleanup semantics.
- Added release notes: [`docs/RELEASE_2026-04-18_WIKI_SYNC_MODULARIZATION_PHASE3.md`](docs/RELEASE_2026-04-18_WIKI_SYNC_MODULARIZATION_PHASE3.md).

---

## [2026-04-18] Wiki Sync Modularization (Phase 2)

### Bot Discord Ingest Maintainability

- Extracted Discord REST ingest helpers from [`discord-notion-sync.ts`](apps/bot/src/scripts/discord-notion-sync.ts) into [`discordIngest.ts`](apps/bot/src/scripts/notionSync/discordIngest.ts).
- Centralized typed pagination/fetch behavior for:
  - `fetchAllMessages`
  - `fetchForumThreads`
  - `fetchPins`
  - `fetchGuildMember`
- Added targeted ingest tests in [`discordIngest.test.ts`](apps/bot/src/__tests__/discordIngest.test.ts) to lock pagination/filtering/error behavior before deeper refactors.
- Added release notes: [`docs/RELEASE_2026-04-18_WIKI_SYNC_MODULARIZATION_PHASE2.md`](docs/RELEASE_2026-04-18_WIKI_SYNC_MODULARIZATION_PHASE2.md).

---

## [2026-04-18] Wiki Sync Modularization (Phase 1)

### Bot Wiki Sync Maintainability

- Extracted wiki-focused sync helpers from `apps/bot/src/scripts/discord-notion-sync.ts` into `apps/bot/src/scripts/notionSync/wikiSyncHelpers.ts`.
- Centralized slug generation, markdown sanitization/rendering, SPC type inference, domain mapping, and coterie/faction taxonomy constants used by the sync pipeline.
- Added targeted helper tests in `apps/bot/src/__tests__/wikiSyncHelpers.test.ts`.
- Added release notes: `docs/RELEASE_2026-04-18_WIKI_SYNC_MODULARIZATION_PHASE1.md`.

---

## [2026-03-14] Bulk Approvals, Claim Amendment, and Spend Queue

### Bulk Claim Approval

Staff can now approve multiple pending XP claims in a single action. The pending claims list has a checkbox on every row and a select-all in the header. Checking any claim reveals a sticky bar at the bottom showing how many are selected and the total XP. Clicking "Approve Selected" opens a confirmation modal listing each claim (character, period, XP amount) with an optional shared notes field. All selected claims are approved at their requested XP in one submit — individual review is still available when an amount needs adjusting.

### Claim Amendment

Staff can re-open a denied claim for player correction instead of asking them to re-submit from scratch. On the denied claim's review page, a "Re-open for Amendment" card lets staff write an optional note explaining what to fix (e.g. "wrong link on the posted_once category"). The claim enters a new *Awaiting Amendment* state.

On the player's character page, a blue alert appears for each claim awaiting amendment, showing the staff's note inline with an "Edit & Resubmit" button. That button opens a pre-filled form with all the original evidence links — the player fixes what was wrong and resubmits. The original record is updated in place (no duplicate created), review fields are cleared, and the claim returns to the pending queue for re-review.

### Spend Queue Dependency Tracking

Players can now submit the full upgrade chain for a trait upfront without waiting for each step to be approved first. On the spend form, a "Queue after" dropdown appears when the character has pending spends — selecting one marks the new request as depending on that one.

On the staff spend review page, a dependency chain card shows which spend this one is waiting on (with its current approval status and a direct link) and which spends are queued behind it. Dependencies are informational — staff can approve in any order — but the chain gives full context at a glance and eliminates the back-and-forth of "approve this, now submit the next one."

---

## [2026-03-14] Turso DB Migration, Security Hardening, and Developer Practices

### Breaking Changes

- **Database**: Google Sheets is no longer the primary data store. Turso (libsql) is now the system of record. All reads and writes go through SQLAlchemy models. Sheets sync continues as a best-effort background mirror.
- **`DATABASE_URL` required in production**: Set `DATABASE_URL=libsql+https://...` and `TURSO_AUTH_TOKEN` in Cloud Run secrets. See `docs/ENV_AND_SECRETS.md`.

### Database Migration (Turso / libsql)

- Replaced Sheets-as-primary-DB with SQLAlchemy + Turso (libsql) for all claims, spends, characters, ledger, and audit log.
- Local dev defaults to SQLite when `DATABASE_URL` is unset.
- SQLite path is now resolved to absolute at config load time so containers and migrations agree on the file path.
- Added Flask-Migrate for schema change management. Baseline revision stamped; future changes use `flask db migrate` / `flask db upgrade`.
- Added `platforms: linux/amd64` to all Docker compose build targets to fix libsql-experimental ARM wheel absence.
- See release notes: `docs/RELEASE_2026-03-13_TURSO_DB_MIGRATION.md`.

### Security

- Fixed `require_character_owner` auth guard to use DB service instead of stale Sheets reference.
- Added input length caps on all free-text fields: `wildcard_reason` ≤500, `justification` ≤1000, staff notes ≤1000, roster reason ≤500.
- Added rate limits to player-facing claim and spend submit endpoints (10/min).

### Performance

- `GET /api/review-events` now filters claims and spends at the DB level (`review_date >= since_date_str`, `status IN ('approved', 'denied')`) instead of fetching all rows and filtering in Python.
- Added composite DB index on `(character_name, play_period)` for claim lookups.

### API Documentation

- Added `docs/API_ENDPOINTS.md` documenting all 8 bot-facing endpoints with auth model, replay protection headers, request/response schemas, error codes, and pagination pattern.

### Developer Practices

- Added `.pre-commit-config.yaml`: ruff lint+format for `apps/web/`, plus yaml/json/trailing-whitespace/merge-conflict/large-file hooks.
- Added `apps/web/requirements-lock.txt` (pip-compiled): all transitive Python dependencies pinned for reproducible CI and local installs.
- Added `apps/web/pyproject.toml`: pytest and coverage config (`--cov-fail-under=30`, missing-line reporting).
- CI (`web-test-and-lint`) now installs from `requirements-lock.txt`, runs pytest with 30% coverage gate, and runs mypy as an informational (non-failing) type check.
- Added Flask-Migrate skeleton: `apps/web/migrations/` with baseline revision and schema change workflow documented in `apps/web/migrations/README`.

## [2026-03-11] Containerized Local Profiles, Notification Tuning, and Review Stability

### Containerized Local Profiles

- Added root compose profiles:
  - `compose.web.yml` for web-only local runtime.
  - `compose.full.yml` for local web + bot runtime.
- Added one-command bootstrap script:
  - `./scripts/bootstrap-local.sh web-only`
  - `./scripts/bootstrap-local.sh web+bot`
- Added web Docker runbook: `docs/RUN_WEB_DOCKER.md`.

### Review Workflow Fixes

- Hardened claim/spend status normalization against case and trailing/leading whitespace from sheet values.
- Fixed claim review lock-state mismatch between local/prod when status formatting differs.
- Fixed roster edit crash when `Creation / Audit XP` is left blank.
- Made spend justification links clickable in staff review UI.

### Bot Notification Fixes

- Updated review notifier copy so approved **claim** notifications no longer request sheet upload.
- Kept approved **spend** notification sheet-upload guidance.

### Documentation and CI

- Added release note: `docs/RELEASE_2026-03-11_CONTAINERIZATION_AND_FIXES.md`.
- Added env/secrets standardization runbook: `docs/ENV_AND_SECRETS.md`.
- Added docs parity check script: `scripts/check-docs-parity.sh`.
- Extended CI with compose validation + web Docker smoke startup checks.

## [2026-03-10] Web UI Overhaul — Design, Mobile, and Player Features

### Visual Design

- Added Nashville neon cityscape (`music.png`) as login page background, sidebar logo banner, and player navbar background.
- Added blood-drop SVG favicon.
- Applied Cinzel (Google Fonts) to all headings for VtM gothic aesthetic.
- Introduced 18-clan color identity system: `--clan-color` CSS variable per clan, applied as left-border on roster rows, character list items, character hero, and clan badges. Clan CSS class derived from `char.clan | lower | replace(' ', '-')`.
- Added stat cards with color-coded top borders and Bootstrap Icons to the staff dashboard.
- Added amber action-strip alert banner to dashboard when claims or spends are pending.

### Player-Facing Features

- **Character hero**: Replaced plain header with a styled hero card showing character name (Cinzel), clan/sect/age metadata, XP breakdown (Total / Earned / Spent), a progress bar, and a large "Available XP" number. Hero border color follows clan identity.
- **Claim form UX**: Collapses by default; auto-expands when an unclaimed open period exists. Period pills in the header show claimed (green) vs. unclaimed (grey) status at a glance.
- **Approved spends view**: Replaced tabular list with a character-sheet-style grouped view using `groupby('spend_category')` and five dot pips showing progression per trait.
- **Mobile bottom nav**: Fixed bottom navigation bar on the character page (mobile only) with quick-access buttons for Claim XP, Spend XP, Wish List, and History.
- **Open period banner**: Player landing page now shows a pulsing green banner listing currently open play periods when submissions are active.
- **Chronicle Calendar**: Game calendar widget on the player landing page. Shows a hero block for the currently active night (with days-remaining countdown) or the next upcoming night (with days-until countdown). Displays the last few past entries (greyed), current entry highlighted, and upcoming entries with a "Show full calendar" toggle for the full season view. Calendar data lives in `apps/web/app/game_calendar.py`.
- **Wish List**: Per-character purchase planner on the character page, stored in `localStorage`. Players add planned trait purchases (category, trait name, from/to dots); XP cost is calculated live using the same V5 rules as the spend form. A running summary shows total XP planned vs. available, and whether they're short. Each wish list item has a one-tap "pre-fill spend form" shortcut.

### Staff-Facing Features

- **Dashboard**: Filter tabs (All / Active / No Claims), clickable rows (`data-href`), clan badges in Clan column, ⚠ badge on active characters with no submissions.
- **Claims / Spends pending**: Clickable rows, XP as colored badge, empty-state card with icon, History button in header.
- **Claims review**: Two-column layout — evidence cards with ✓/✗ icons and clickable Discord links (col-lg-7) and sticky approve/deny panel with character quick-link (col-lg-5). Locked state displayed for already-reviewed claims.
- **Spends review**: Two-column layout — trait card with dot pip progression, justification as quoted card, cost validation with Can Afford badge, sticky approve/deny panel.
- **Roster**: Clan badges on clan column, clickable rows, sortable columns, `has-clan-color` left-border on rows.

### Mobile Responsiveness (Staff)

Applied `d-none d-sm/md/lg-table-cell` across all staff tables to preserve usability on small screens:

| View | Always visible | Hidden until sm/md/lg |
|---|---|---|
| Dashboard | Character, Available XP | Clan (md), XP columns (lg), Last Submission (md) |
| Claims Pending | Character, XP, Actions | Period (md), Submitted (sm) |
| Spends Pending | Character, Trait, XP, Actions | Category (md), Dots (sm), Submitted (sm) |
| Roster | Name, Available XP | Clan (sm), Age/Sect (md), Active (sm) |
| Claims History | Character, Status | Period (sm), XP columns (md), Reviewer (lg) |
| Spends History | Character, Trait, Status | Category/Costs (md), Dots (sm), Reviewer (lg) |

### Bug Fixes

- Fixed `parents[4]` `IndexError` in `audit.py` and `local_status.py` when running inside Docker (container path depth is 4, not 5). Now uses `_parents[min(4, len(_parents) - 1)]`.

## [2026-03-03] Monorepo Migration Completion

### Ops and Reliability

- Standardized single canonical local workspace to `/Users/jasonkennedy/Projects/mcbn-xp-tracker`.
- Added go-live runbook checklist at `docs/GO_LIVE_CHECKLIST.md`.
- Added release note document for migration completion at `docs/RELEASE_2026-03-03_MONOREPO_MIGRATION.md`.

### Validation

- Bot quality gate passed (`lint`, `format:check`, `typecheck`, `test`, `build`).
- Backend pytest suite passed (`12 passed`).
- Bot startup validated with successful guild command registration.

### Configuration Fixes

- Corrected bot runtime configuration expectations:
  - `apps/bot/.env` is the authoritative bot env file.
  - `CLIENT_ID` must be numeric Discord application ID (snowflake).

### Documentation

- Added explicit installation paths:
  - `docs/INSTALL_LITE.md` (web-only)
  - `docs/INSTALL_REGULAR.md` (web + bot)
- Updated README to direct users to Lite vs Regular setup paths.
- Updated `docs/RUN_BOT_LOCAL.md` env variable guidance to match bot runtime (`BOT_TOKEN`, `CLIENT_ID`, `TEST_GUILD_ID`).

## [2026-02-26] Security, Performance, and XP Rule Update

### Security

- Added CSRF protection for session-authenticated form actions.
- Added secure session cookie defaults and session lifetime configuration.
- Hardened bot token auth with constant-time comparison.
- Added rate limits to bot-facing API endpoints.
- Added safe post-login redirect handling to prevent open redirect behavior.
- Added stronger server-side bounds validation for XP approval and spend inputs.

### Performance

- Reduced Google Sheets write overhead by caching next write row per tab.
- Replaced multiple per-cell writes with batch/range updates where appropriate.
- Optimized dashboard aggregation to precompute claim/spend/ledger totals.
- Removed duplicate audit-log reads in the audit view.
- Removed roster page N+1 XP total computations.

### Usability and Correctness

- Fixed roster filter query parameter mismatch (`clan`/`sect`).
- Fixed spend review template field bindings.
- Added keyboard-accessible table sorting states in roster view.
- Extended confirm-dialog handling for button-based confirmations.
- Updated dev startup script to prefer repo venv Python.
- Fixed Advantage (Merit/Background) XP cost model to `3 XP per dot purchased`
  (for example `0->2 = 6 XP`).

### Testing

- Added pytest configuration scoped to project tests.
- Added tests for:
  - safe auth redirect handling
  - bot token auth checks
  - dashboard aggregation behavior
  - Advantage XP cost behavior

### Open Source Readiness

- Added `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`,
  `SUPPORT.md`, and `NOTICE.md`.
- Added GitHub issue templates and pull request template under `.github/`.
- Added GitHub Actions CI (`pytest` + `ruff`) and Dependabot updates.

### Toolchain Hygiene

- Standardized project guidance to Python `3.12+` (non-EOL baseline).
