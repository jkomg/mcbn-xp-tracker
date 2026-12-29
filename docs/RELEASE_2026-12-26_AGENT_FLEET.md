# Release: Agent Fleet — 2026-12-26

## Summary

This release gathers everything that was under `## Unreleased` in
`CHANGELOG.md` on 2026-12-26: 75 top-level entries, now filed under
`## [2026-12-26] Agent Fleet Release`. It is mostly character creation and
staff tooling, plus the Server Time calendar, a read-only Atlas, a run of
robustness fixes, and a change to how production deploys are approved.
Entries cite issue numbers, following the changelog convention.

**Why "Agent Fleet".** About half of the entries (37 of the 75, counting the
three that describe #527 itself) come from pull requests merged from
23 December, after #527, by an agent fleet: Claude Code and Codex running
through T3 Code. Each pull request was built by one agent, then checked by a
code review and a separate process review before it merged. The review records
are the PR descriptions. #527 is the change that authorized the fleet and put
production deploys behind the owner's approval.

On `main`, 31 commits run from #527 (`b65db31`) to the head at the time of
writing (`ad21411`). They include #527 itself, which is process only, and #529,
a tests-only refactor of the dice roller that has no changelog entry.

**What predates the fleet.** The other 38 entries were merged before #527 and
are not fleet work: Server Time (#501), the loresheet review (loresheet
effects, the part 2 rules, the Courts of the Damned bloodlines, the owner's
rulings on the dots under ST review), the Thin-blood Alchemy dice-pool fix,
background stories, the `/lasombra approve` and PvP consent changes, and the
older creator and deploy-tooling entries at the bottom of the section. Those
are grouped with their topics below and marked "earlier".

Merge order is what separates the two groups here. This document does not
check who wrote each pull request.

---

## Character creation

### Loresheets

- **Dot effects (earlier).** Each loresheet dot can grant backgrounds, merits,
  flaws, bonuses and specialties, with staff rulings (bans, ST-approval dots,
  house-ruled text, bloodlines) in `loresheetRules.ts`. The web app never
  trusts the creator's grants: it works them out again from the dots, the
  player's choices and `loresheet-catalog.json`. Draft format is now v10
  (`loresheet_choices`).
- **Review part 2 and the 40 uncovered sheets (earlier).** About 66 more sheets
  grant what the review says; 40 sheets the review had not covered now have
  rules, and 19 of them are banned. Sheets tied to other cities are banned.
  Thin-blood sheets use the clan's spelling (#476); High Clan, Low Clan,
  Dracula, Vasantasena and Child of the Angel Michael have clan limits.
- **Bloodlines and new sheets (earlier).** Descendant of Meerlinda and of
  Marconius (Courts of the Damned), Descendant of Count Jocalo, and Reveal
  the Invisible Leash as an Auspex 3 power.
- **Grants checked against the sheet (earlier).** A merit a loresheet grants
  cannot also be bought; granted merits clash like bought ones; a granted
  Stunning upgrades Beautiful.
- **The owner's rulings (earlier).** On 22 December 2026 the owner ruled on
  every dot that waited on the ST team, so none shows *Under ST review*. The
  Red Lady, Descendant of Kerwiya 4 and The Promise of 1528 2 are banned;
  Succubus Club Franchise and Copycat, and the Nail of Dismus, have
  staff-checked caps. The owner also ruled (2026-12-21) that Count Jocalo's
  chosen specialties and Descendant of Dracula 3's free Persuasion specialty
  do not count toward the usual limit.
- **Dots that open a Discipline (fleet, #478).** Five dots (Ankou 2, Vollgirre
  2, Tegyrius the Vizier 4, Machinations of Saulot 5, Kerwiya 1) now work in
  Starting XP. A new `discipline` loresheet effect carries the price and the
  staff flag through `ccPurchases.ts` and `cc_xp.py`.
- **Vollgirre 2 and Presence (fleet, #478 step 2).** A character with two
  Protean powers must hold Vicissitude. Review & Submit blocks, and the server
  refuses with 422 `loresheet_required_power_missing` (staff saves and
  approval are exempt). Presence stands in for Dominate or Blood Sorcery in a
  Protean amalgam. Submit's status change is now bound to the sheet it
  checked (409 `draft_changed_during_submit`). The staff review's price note
  now follows the rate actually charged.
- **Bans enforced (fleet, #540).** A staff ban at CC Admin → Loresheets now
  makes the server refuse a submit with 422 `loresheet_banned`. Banning and
  unbanning are audit-logged (`cc_loresheet_restriction_set` and
  `cc_loresheet_restriction_removed`).
- **Trade Among Equals (fleet, #480).** The 4-dot Low Clan dot asks which
  Discipline it applies to. After approval, an XP spend for that Discipline is
  priced in-clan, in the player form, the bot API, the wish list and bulk
  approval. An integral float pick (`1.0`) is read as that index.

### Merits and flaws

- **Details (fleet, #482).** Folkloric Bane, Grief Phobia, Linguistics,
  Object of Power and the other items whose book text names a subject now ask
  for it. The list lives in `packages/rules/merit_flaw_details.json`. Submit is
  refused with 422 `missing_merit_detail` when one is missing.
- **Detail gaps closed (fleet, #538).** Background rows show their detail.
  Inherited Bane, Baneful Blood, Clan Curse and Discipline Affinity use clan or
  Discipline pickers, and Clan Curse and Discipline Affinity are now required.
  Merits and flaws added after approval ask for a detail. The wiki stats block
  lists predator-type entries.
- **Background flaws (fleet, #264).** Flaws such as Creepy or Haunted link to
  the Haven, Mask or Fame they modify, show as "on Haven", and pre-fill the
  staff Flaw Notes box on a coterie donation.
- **Ban, cap or flag (fleet, #485).** CC Admin has a Merit & Flaw Restrictions
  page. Defaults: Object of Power is capped at 2 dots and every Cult item is
  flagged. The server refuses `merit_banned` and `merit_over_cap`.
- **Ingrained Discipline (fleet, #475).** It can be taken in the creator
  (a 0-dot entry, a clan Discipline held at 3 or more dots) and the server
  enforces the same rules. Staff approval needs a consent tick.
- **Mystic of the Void (fleet, #481, #545).** It now names its Oblivion powers:
  one at one dot, three at two dots for Hecata and Lasombra only. The server
  refuses bad picks with `mystic_*` codes. The powers show on the player's
  sheet, the import review, the PDF and the wiki stats block.

### Disciplines and Ceremonies

- **Ingrained Discipline powers with XP (fleet, #530).** Up to three levels,
  each at level x 5 XP, as the new spend category `Ingrained Discipline power`.
  The power is added to the sheet marked `source: "ingrained"` and does not
  raise the Discipline's rating.
- **Ceremony prerequisites (fleet, #545 item 2).** Submit refuses a Ceremony
  whose prerequisite power is unknown, with 422
  `ceremony_prerequisite_missing`. Death Rattle now names *Fatal Prediction*,
  and Maw of Ahriman is offered. A successful submit writes a
  `cc_draft_submitted` audit row.
- **Thin-blood Alchemy and opposed pools (earlier).** Alchemy dice pools say
  "Thin-blood Alchemy" so the sheet and Foundry export count the Discipline.
  Opposed pools count only the character's side.

### Sect and coterie

- **Sect (fleet, #483).** The Clan step has a required sect choice. Autarkis
  needs staff approval; None is flagged for review. The server refuses
  `sect_missing` and `sect_invalid`.
- **Coterie plan (fleet, #395, #429).** Review & Submit has an optional
  Coterie section. It is a note for staff only; nothing is linked.
- **Coterie sign-off (fleet, #395).** The bot's `/api/coteries/activate` no
  longer activates a coterie that is not signed off (409 `not_signed_off`).

### Drafts, approval and the creator

- **Approve what was reviewed (fleet).** Review pages carry a fingerprint,
  both approve routes check it, and sheet-import approval writes a
  `sheet_import_approve` audit entry. A draft save can return 409 when its
  status changed.
- **Background stories (earlier).** A Background Stories step after Starting
  XP; the server refuses `missing_background_stories`. Backgrounds a predator
  type grants now reach the roster.
- **`/lasombra approve` and PvP consent (earlier).** Approve asks type, sect,
  clan and consent level and grants the Discord roles. Characters have a PvP
  consent level (Level 1 or 2); migration `a6c2e8f4b1d3` adds the column, and
  `b7d3f9a2c5e1` adds `background_stories`.
- **Creator housekeeping (earlier).** Clan changes remove loresheet dots the
  new clan cannot take; an About button; Save and start new now saves first;
  hunting pools on the Predator Type step and a **Browse hunting pools**
  button on Attributes and Skills (looking a type up there does not choose
  it); Reset Starting XP; every draft save writes a `cc_draft_save` audit
  row. A save can name the status it read (`expected_status`) and is refused
  with 409 if the draft has moved on.
- **Progeny cleanup and tester access (earlier).** What was left of the
  upstream Progeny template (its name, the free cloud account, sharing and
  session chat, its disclaimer) is gone from the creator's landing page and
  sheet; account links go to the player portal.
  `docs/TESTING_CHARACTER_CREATION.md` explains how to let a tester create
  characters on dev and what Discord permissions a tester role needs (none
  server-wide).

---

## Staff tools

- **Blanks dashboard (fleet, #431).** Roster → Blanked Backgrounds
  (`/roster/blanks`) lets staff blank a background with a reason and note.
  Release timing now comes from the calendar at the moment of blanking for
  every route. Before the January 4 2027 cutover, a blank on any old night
  returns with Night 7 (April 5).
- **Draft editor details (fleet, #531).** `/st/draft/<id>` can set a merit,
  flaw or background detail, including an Ingrained Discipline outside the
  clan limit. The audit entry records the change.
- **Import review details (fleet, #532).** The sheet import review has a
  "Merit and flaw details" card, saved with a `sheet_import_detail_set` audit
  entry and guarded by the review fingerprint.
- **Merit bans and caps (fleet, #485).** See Merits and flaws above.
- **Spend approval warning (fleet, #560).** Approving a spend warns staff when
  the sheet was not updated.
- **Audit coverage (fleet, #562).** Status changes, staff sync, wiki page
  writes, boons, scene requests, rumors and `#kindred-contact` threads are
  audit-logged.
- **Draft review (earlier).** Staff review warns about clan-limited
  loresheet dots and has a "From Loresheets" card.

---

## Server Time and play periods (earlier)

- **Server Time (#501).** A new game starts at Night 1 on Monday, January 4,
  2027 at 12 PM Central, from `packages/rules/server_calendar.json`. The bot
  posts what `GET /api/calendar/state` reports instead of its `PASSAGE_*`
  cadence.
- **Play periods follow the calendar (#501 follow-up).** Automatic creation
  uses the calendar's dates, and automatic closing closes each new-game night
  after it ends.
- **Blank release (fleet, #431).** See Staff tools above.

The go-live steps and rollback are in
`docs/RELEASE_2027-01-04_SERVER_TIME.md`.

---

## Atlas (fleet, #497)

A read-only `/atlas/` page for logged-in players, with toggleable layers
(Domains, The Sewers, Domain Merits, Coteries), search and a list alternative.
Geometry comes from a checked-in GeoJSON built by
`apps/web/scripts/build_atlas_geojson.py`. This release's basemap was CARTO
tiles behind a `CARTO_BASEMAP_KEY` env var; that was replaced after this release
by MapLibre over OpenFreeMap, which needs no key (#627, see `docs/ATLAS.md`). No
coterie has a location, so none is drawn on the map.

---

## Robustness fixes (fleet)

- **Odd age (fleet, #542).** A non-string `age_category` no longer crashes
  the review page or pricing: it is read as blank and earns no creation
  budget. Approval does not refuse it; it records the roster age as Neonate.
- **Malformed backgrounds (fleet, #552).** A `backgrounds` value that is not
  a list of well-formed entries no longer crashes review. The review page
  warns and keeps Send back, and approve refuses before writing anything.
- **Lone surrogates (#555, #557, #560, #562).** Text with an unpaired UTF-16
  surrogate is refused with 400 `unencodable_text` on draft saves, the sheet
  import, staff sheet edits, and the bot routes that store text, before
  anything is written. Six routes scrub instead, replacing it with U+FFFD and
  succeeding: `POST /api/bot-log`, `POST /api/wiki-sync-ack`,
  `POST /api/retirement-automation/{id}/discord-failed`, and the display names
  on the activity, member-event and staff-sync batch routes. Stored text shows
  a replacement mark instead of crashing pages.
- **Non-object bodies (#562).** Every `api.py` route that reads a JSON object
  answers a body that is not an object (`[1]`, `7`, `true`, `"x"`, and now
  `[]`, `0`, `false`) with 400 `invalid_body`. A missing, empty or `null` body
  behaves as before, and `POST /api/bot-log` (which takes an array) is
  unchanged. A non-object element inside a list no longer raises a 500
  (#564, #565).
- **Specialty removal (#557).** Remove now deletes the entry you named when
  two differ only in case.
- **Test clock (#550).** The blanking tests' clock is now the opt-in fixture
  `blank_clock_follows_period`. Tests and docs only.

---

## Process and ops

- **Prod deploys wait for the owner (#527).** The prod deploy job uses the
  `production` GitHub Environment, so a run queued by a successful dev deploy
  sits until the owner approves it in the Actions UI. Dev deploys are
  unchanged.
- **Standing fleet authorization (#527).** `.paddock/RULES.md` lets agents
  branch, open PRs and merge each other's reviewed PRs, with hard stops for
  databases, secrets, deploys, settings and Discord outside the dev guild.
  `.claude/settings.json` allows routine git, `gh pr`, and npm check and test
  commands, and denies deploys, ops scripts, admin merges and workflow edits.
- **Dev deploys (earlier).** Dev deploys queue one at a time, verify the exact
  image digest, and ask the staff testing role to test or to check the site
  after a failed verification. `/lasombra retired-prune` archives retired
  cubbies.

---

## Not included / known limits

- **The production gate can be bypassed.** Repository admins can bypass it.
  A manual dispatch from an older branch runs that branch's ungated workflow
  and can still deploy, because the dev and prod workflows share one deploy
  key. Agent permission rules cover matched commands only, are not a sandbox,
  and do not bind Codex; the hard stops in `.paddock/RULES.md` bind both.
- **Owner rulings, not code checks.** Descendant of the Ankou 2 (the first
  Oblivion power must relate to perception or gathering information) and
  Vollgirre 2's fourth-dot power are staff checks only: the Discipline data
  cannot say, and the owner ruled both stay staff notes. Vollgirre 2 applies
  at creation only. Powers a loresheet gives that are tied to one place or
  faction (Status, Domain) are placed by staff by hand.
- **Mystic of the Void.** With no Oblivion dots it may still be taken, by the
  owner's ruling, and staff see a flag. Powers with amalgam prerequisites are
  allowed with no prerequisite check. Replacing a power after approval is a
  Storyteller sheet edit.
- **Ceremonies.** A custom Ceremony is not checked. The creator's era XP picker
  does not enforce prerequisites, so a player can pick a Ceremony that submit
  then refuses.
- **Ingrained Discipline.** Two Ingrained Discipline power requests submitted
  at the same moment can both be accepted and leave surplus pending requests;
  approval refuses whichever exceeds three levels. The playable sheet's
  add-a-flaw window does not list Ingrained Discipline in its regular list,
  which holds only essential flaws; a Custom flaw named Ingrained Discipline
  does ask for a Discipline.
- **Trade Among Equals.** The bot's `/xp spend-cost` preview does not know
  the pick and can quote the out-of-clan price; the submit is priced
  correctly. The Sheets mirror can show the out-of-clan figure for that row.
  The creator cannot see a JSON `1.0` pick, though the server now reads it.
- **Coteries.** The coterie pick is a note: nothing is linked, no membership,
  no dots, no donation. The `coterie` and `lasombra.coterie-create` commands
  stay disabled in Settings. Map placement of coteries waits on #546.
- **Blanks.** Blanks already stored keep their old release number, and the
  archive script refuses active characters' blanks, so the owner decides on
  those.
- **Loresheet content.** Paths of Enlightenment are not in the creator. The
  Sabbat restriction on Sabbat powers and rituals is flagged for staff, not
  enforced.
- **Server Time.** XP submission periods and deadlines stay staff controls,
  and nothing enforces the scene and hunting rules.

---

## Deployment status

Production last deployed `c44db86` on 2026-12-23. Every entry from before #527
has been live since then, including Server Time (#501), the loresheet work, the
Thin-blood Alchemy fix, and migrations `a6c2e8f4b1d3` and `b7d3f9a2c5e1`
(#507 and #508). The 31 commits from `b65db31` (#527) onward are on `main` but
reach production only when the owner approves the pending production deploy,
because production deploys now wait for owner approval (#527). Those entries
ship to production with the first owner-approved production deploy after
`c44db86`.

The bot is not deployed by that approval. CI publishes a bot image from
`main`, and shipping it is a separate step: bump the image tag in
`home-automation`.

## Migrations

None are pending. `git diff c44db86 origin/main -- apps/web/migrations` is
empty, so the migrations that have shipped are the only ones.

## Rollback and deploy notes

Per-feature rollback and deploy notes are in each linked release doc; for
Server Time, see `docs/RELEASE_2027-01-04_SERVER_TIME.md`.
