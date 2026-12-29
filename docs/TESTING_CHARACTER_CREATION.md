# Testing Character Creation on Dev

How to exercise the character-creation pipeline end to end on
`https://dev.mcbn.jkomg.us`, and what to look at when something is wrong.

Dev runs the same code as prod against a **separate Turso database** and
separate Discord OAuth app. Nothing you do here touches production data.

> **Dev is shared.** Every CI-passing run on *any* branch redeploys it. If you
> are mid-test and the page changes under you, someone pushed. Check
> `gh run list --workflow=deploy-web-dev.yml --limit 3`.

> **The creator is gated.** `CHARACTER_CREATION_MODE` defaults to `off`, which
> hides every entry point and makes `/player/new` redirect and the CC API return
> 403 — including for staff. If the "Create a Character" button is missing or the
> wizard bounces you to the dashboard, that is the gate, not a bug. Set it in
> **Settings → Web App · Flags & Tuning → Character Creation** (no redeploy):
> `staff` to test yourself, plus **Pilot Discord IDs** for specific players, or
> `everyone` once it is live. Note that **View As** drops staff to the player
> gate on purpose, so previewing as a player in `staff` mode shows no button
> unless that player's id is on the pilot list.

> **No Discord account, or dev is busy?** `npm run e2e:local` (in `apps/character-app`)
> runs the creator and staff review against a throwaway local Flask and SQLite
> database, signed in as a made-up staff user, and made-up players.
> It runs the wizard to the roster, the revision cycle, submit refusals, tampered
> sheets, name and category normalisation, the player's pages at phone width, the
> staff review page's XP figures and warnings, damaged sheets, roster name matches
> and text that cannot be saved, and its coverage list says which manual-plan steps
> those are. The rest of the plan, and
> anything that needs Discord, stays manual. See [LOCAL_E2E_RUNNER.md](LOCAL_E2E_RUNNER.md).

## Getting in

1. Go to `https://dev.mcbn.jkomg.us` and sign in with Discord. Dev uses its own
   OAuth app (`mcbn-dev-discord-client-id`), so you will be asked to authorize
   separately from prod.
2. Staff access is controlled by `ALLOWED_DISCORD_IDS` / `SETTINGS_ADMIN_DISCORD_IDS`,
   which on dev come from dev-only secrets, plus staff added in Settings. Being
   staff in prod does not make you staff on dev. See
   [DEV_ENVIRONMENT.md](DEV_ENVIRONMENT.md#staff-access-on-dev).
3. To test as a *player* without a second Discord account, use **View As** from
   the staff dashboard. Staff see extra UI on the player pages otherwise (the
   full character search), which hides the empty-state paths new players hit.

## Giving a tester access

The creator's sign-in and access gate do not read Discord roles. Sign-in asks Discord only for
`identify`, so any Discord account can sign in to dev as a player. Who may create
characters is decided by the creation mode plus staff and pilot IDs
(`apps/web/app/cc_access.py`), never by role membership.

To let someone create characters on dev while the mode is `staff`:

1. Get their Discord user ID (Developer Mode, then right-click their name and
   **Copy User ID**).
2. On **dev**, add it to **Settings → Web App · Flags & Tuning → Character
   Creation → Pilot Discord IDs**. No redeploy is needed, and dev's settings are
   separate from production's.
3. They sign in at `https://dev.mcbn.jkomg.us` and use **My Characters → Create a
   new character**.

Take the ID out again when they are done.

A Discord role for testers is a label, so it needs **no server-wide
permissions**. If testers get a private channel, allow the role there to **View
Channel**, **Read Message History** and **Send Messages**, and **Attach Files**
or the thread permissions only if they will need them. It needs no Administrator,
manage permissions (roles, channels, webhooks, server), moderation permissions,
or **Mention @everyone, @here and All Roles**. Leave **Allow anyone to @mention
this role** off. See Discord's
[Channel Permissions Settings 101](https://support.discord.com/hc/en-us/articles/10543994968087-Channel-Permissions-Settings-101).

The bot's staff gate checks its configured staff-role ID; a new Tester role does
not grant that access. Other features use configured role IDs or names (plot
roles, for example, have a configured prefix). Use a plain **Tester** name and
do not reuse staff, verification, exemption or plot-role configuration. It is also not
the staff testing role that dev deploy messages mention
(the `DISCORD_STAFF_TESTING_ROLE_ID` Actions variable, see
[DEV_ENVIRONMENT.md](DEV_ENVIRONMENT.md#staff-testing-requests)).
Leave that setting as it is unless testers should be pinged on every deploy.

## Help, credits and legal in the creator

The **About** button in the creator's top bar is on every step. It has the
contact address (jay@jkomg.us), links to the player portal, coteries, wiki and
all campaigns (gaming.jkomg.us), the Dark Pack notice as the wiki shows it, and
credits.

The creator's own landing page and local sheet have it too. Staff can reach them
through the draft editor's sheet menu; the player wizard has no such entry.
Staff can also open **Sheet menu → About & legal** directly in that editor.
What was kept from the upstream template, and which pages can be loaded directly, is in
[CHARACTER_CREATOR_AUDIT.md](CHARACTER_CREATOR_AUDIT.md).

## The happy path

Entry point: **My Characters → Create a new character** (`/player/new`). If you
have no characters and no drafts, the landing page shows *Create a Character* /
*Link an Existing Character* side by side.

1. **Age category** — the first step. Budgets come from
   `packages/rules/cc_xp.json`: Ghoul/Mortal/Fledgling 0, Neonate 15, Ancilla 35.
   Ancilla is gated on having a roster character at least 60 days old
   (`/api/cc/eligibility`), so a fresh test account can only pick the others.
2. Work through clan → attributes → skills → predator type → basics →
   disciplines → touchstones → merits.
3. **Starting XP step** (neonate/ancilla only) — spend on attributes, skills,
   specialties, Disciplines, rituals, ceremonies, merits, backgrounds and
   loresheets. Watch the sidebar and the step agree on Remaining. **Reset
   Starting XP** undoes all of it after a confirmation.
4. **Review & Submit** — the finish line is *Submit for Review*, not a PDF
   download. The draft goes to `submitted`.
5. As staff: **CC Admin → Drafts** (`/cc-admin/drafts`), open the draft, check
   the **Budget / Spent / Banks into play** row, then **Approve**.
6. Confirm the roster character exists with the right clan, age category, sect
   (the one the player chose on the Clan step, not one worked out from the
   clan), and `creation_xp` equal to the banked figure.

## What to try to break

These are the behaviors most recently changed. Each has an expected result.

| Test | Expected |
|---|---|
| Neonate spends 10 of 15, submit, approve | roster `creation_xp` = 5 |
| Neonate spends nothing, submit, approve | `creation_xp` = 5 (capped, not 15) |
| Neonate spends all 15 | `creation_xp` = 0 |
| Ghoul / Mortal / Fledgling, any path | `creation_xp` = 0 |
| In-Memoriam ancilla who spends all era XP (path closed since 2026-12-02; skip) | `creation_xp` = 0, not 5 |
| **Raise an attribute on the XP step, then hard-reload** | Spent still counts it. Previously reset to 0 and the budget could be spent twice. |
| Raise an attribute, compare sidebar vs step "Remaining" | Same number in both places |
| Buy several things, **Reset Starting XP**, then Cancel or press Escape | Nothing changes |
| Same, but confirm, then hard-reload | Spent is 0, every purchase is gone, health and willpower are back, and choices from earlier steps (including a freebie background raised with XP) are as before |
| Create a Ministry character | roster clan reads **The Ministry**, appears in clan filters |
| Create a Thin-blood character | roster clan reads **Thin-Blood** |
| Take a Toreador-only loresheet dot on Freebies and on Starting XP, then change clan to Brujah | Both are removed, with notices naming each one and the Advantage Points and Starting XP freed. Loresheets open to every clan stay |
| Pick the clan you already have again | Nothing is removed and no notice appears |
| Create a ghoul | roster age category stays **Ghoul**, not Ancilla |
| Request revision, then resubmit | status returns to `submitted`, staff notes still visible; send-back writes one `cc_draft_request_revision` audit row (same commit as the status change) |
| Approve a draft whose name matches the same player's roster character | links to it, no duplicate row, existing XP untouched |
| Approve a draft whose name matches another player's or an unlinked roster character | refused with an error, draft stays submitted, that character untouched |
| Take **Folkloric Bane** (or Grief Phobia, Object of Power, ...) and leave its box empty | Confirm on Freebies and **Submit for Review** stay disabled and name it. A direct submit is `422` `missing_merit_detail` (set 12 in the manual plan) |
| Give a detail `**bold** @everyone <script>alert(1)</script>` | Reads as plain words on the review page, both Flask sheet pages, the character app, the PDF and the wiki block: no markup, no ping, no script |
| Take **Baneful Blood**, **Inherited Bane**, **Clan Curse** or (as a Thin-blood) **Discipline Affinity** | A list, not a text box. Baneful Blood offers only the seven clans its catalogue text names; the other clan merits offer the 14 clans (not Caitiff or Thin-blood); Discipline Affinity offers the Disciplines. All four are required. Old free text in a draft still shows and is accepted (set 12.20-12.22 in the manual plan, #538) |
| Open a sheet with a `Banned From...` background that has a detail | Reads **Banned From... (Prague)** on the CC Admin review page, the import review, and the character app's playable sheet and Me page (12.19; not the Flask player pages, which do not list `backgrounds` rows) |
| On the character app's sheet, add a merit or flaw that needs a detail | The window asks for it, as Freebies does, and **Add** waits (12.23) |

### Optional coterie pick

On **Review & Submit**, pick *I plan to join a coterie* (or *form a new one*),
name one, and submit. Submit is never blocked by it. Staff see a *Coterie plan*
card on the review page, and **Approve** adds no coterie member and moves no
dots (Set 17 in the manual plan). `GET /api/cc/coteries` is login-gated and
returns names only. Both the first autosave `POST` and later `PUT`s clean the
pick on the server. Join or form with no name stores nothing, so it reads
*No coterie for now* after a reload.

### Tampering checks

The server no longer trusts the draft's own budget. To confirm, edit the
**pending draft's** `character_data` and then approve it.

`/roster/<name>/edit-sheet` is the wrong tool here: it loads the *approved*
draft attached to an existing roster character, which a not-yet-approved
character does not have. Use the authenticated draft API instead — the same
endpoint the creator autosaves through, so the edit lands on the data approval
actually reads:

```bash
# Signed in as the draft's owner (or staff); <draft_id> is in the URL of the
# staff review page, /cc-admin/drafts/<draft_id>.
curl -X PUT "https://dev.mcbn.jkomg.us/api/cc/characters/<draft_id>" \
  -H "Content-Type: application/json" \
  -b "session=<your session cookie>" \
  -d '{"character_data": { ...the draft JSON with your edits... }}'
```

Fetch the current JSON first with `GET /api/cc/characters/<draft_id>`, change
one field, and PUT it back. The staff draft editor at `/st/draft/<draft_id>`
works too if you would rather do it in the UI, and on its sheet view staff can
set a merit or flaw's detail (#531), Ingrained Discipline's from every known
Discipline, to waive the clan limit. A staff save that changes a detail adds
`detail changes: ...` to its `cc_draft_save` audit entry, which is staged in
the save's own commit.

A Realm of Darkness import carries no detail at all (the importer reads only
`name`, `rating`, `description` and `notes`), so staff set it on the import
review page, in its *Merit and flaw details* card, before approving (#532).
`POST /cc-admin/sheet-imports/<id>/detail` takes `detail_<list>_<index>` fields
(`detail_flaws_0`) and writes a `sheet_import_detail_set` audit entry. The
form must also carry the page's current `reviewed_fingerprint`; a missing or
stale one is refused with nothing written.

Then approve and check the roster row:

- Set `cc_xp_budget: 500` on a neonate → still banks at most 5.
- Set `cc_xp_budget: 50` on a ghoul → banks 0.
- Set `inherited_xp: 20` → ignored entirely.

### Robustness

- Save a draft with deliberately corrupt `character_data` → `/cc-admin/drafts`
  should still list every other draft, and `/api/cc/characters` should return
  that draft with `character_data: null` rather than 500.
- Open a draft written before the current schema → the review screen shows an
  "older character-creator format" warning listing what it missed.
- The web app also reads `merit-flaw-catalog.json` (restrictions) and
  `discipline-power-catalog.json` (Ingrained Discipline powers, #530) from the
  same folder; `npm run catalog` and the SPA build write all three. Without the
  power catalogue an Ingrained power request is refused, not trusted.
- Put a loresheet dot the clan cannot take into a draft (tamper as above) → the
  review screen warns about it and approval still works. If
  `loresheet-catalog.json` is missing, damaged, empty or built before #476, the
  screen says the loresheet picks could not be checked instead of saying nothing.
- Edit an approved draft so the Mystic of the Void merit's `powers` is a string,
  a number, an object, or a list holding `null`, `3` and `<script>x</script>`
  (#545) → the player's character page and `/sheet`, the staff views, the
  pending-import review and the wiki stats block still render, show only the
  valid names cleaned of markup and mentions, and the PDF still downloads. A
  sheet whose merit names powers shows *Mystic of the Void powers:* with each
  level on the web pages, and the PDF's merit row lists them in brackets.

## Saving drafts: the conditional PUT and its audit row

`PUT /api/cc/characters/<draft_id>` saves a draft. Body fields: `character_name`,
`character_data` and an optional `expected_status`.

- **Without `expected_status`** (the creator's autosave, the staff draft editor
  at `/st/draft/<id>`, and the `curl` in *Tampering checks*): the save is one
  `UPDATE ... WHERE id = ... AND status IN (draft, submitted, revision_requested)`,
  so it works as it always has on an editable draft, and a save that lands just
  after an approval is `409` instead of overwriting it. A save whose
  `character_data` holds Ingrained Discipline, a merit or flaw that needs a
  detail (#482), a merit or flaw staff ban or cap (#485), a loresheet staff
  ban (#540) or the catalogue's own ban (#568), Mystic of the Void with its powers wrong (#481; taken with
  no Oblivion dots it is allowed and only flagged for staff, as is Umbrous
  Clutch), a Ceremony none of whose prerequisite powers is known (#545), a
  power a loresheet dot requires and the sheet lacks (#478), no
  recognised sect (#483), or an open loresheet choice (#480), is
  instead bound to the status the server read
  (`AND status = <that status>`), so it is `409` if a submit or approval landed
  first. Staff can still edit a submitted draft this way. When a *player*
  (not staff) saves a submitted or revision-requested draft that holds a
  banned loresheet's dot, the save is refused `422` with
  `"code": "loresheet_banned"` (the lines are in `problems`) and nothing is
  written; the same save with the dot removed lands. Likewise a Ceremony the
  draft does not know a prerequisite power for (the sheet's `ceremonies`, a
  Starting XP `ceremony` purchase or an In Memoriam era spend; a Mystic of the
  Void pick counts) is refused `422` with
  `"code": "ceremony_prerequisite_missing"` and one line per Ceremony in
  `problems`. So is a held loresheet dot whose required power is missing
  (#478: Descendant of Baron Vollgirre 2 needs Vicissitude once two Protean
  powers are known), with `"code": "loresheet_required_power_missing"`. Staff
  saves are exempt from all three. The required-power count ignores the
  `source: "ingrained"` marker: a creation draft never legitimately carries
  it, so tagging a power with it does not lower the Protean count (a known
  Vicissitude counts whatever its source). The rule is for creation only.
- **Discipline powers above their dots are a warning, not a refusal (#571).**
  Submit and save accept a sheet whose `disciplines` hold a power of a higher
  level than the Discipline's dots (the powers held in it). On a sheet import,
  powers the server marked `source: "ingrained"` are neither counted nor judged, so
  the "holds only N powers" count leaves them out; on a draft that marker is
  ignored. Duplicate entries of a power count once, unnamed powers count each, a
  power is judged at the higher of its claimed level and its catalogue level, and
  every entry is examined but at most 25 warning lines are listed, largest gap
  first, then "and N more.". The
  routes through loresheet dots and In Memoriam era XP are **not covered by
  tests** and could still warn falsely. The staff draft
  review page, while the draft awaits a decision, and the sheet-import review page
  show a yellow `discipline-power-warnings` box naming the Discipline, power,
  level and dots. Approval is never blocked. The same box also warns of a held power whose
  catalogue amalgam prerequisite (another Discipline at a level) the sheet's
  ratings do not meet, honouring a held Vollgirre 2 substitution and skipping
  custom powers; amalgam lines follow the level lines under the same cap. Not
  checked: the number of powers against the dots, since the dots are the powers
  held (`app/cc_discipline_powers.py`).
- **Submit** (`POST .../submit`) has one more refusal. Its status change is a
  single `UPDATE` bound to the status and the exact `character_data` the
  checks read. If a save changed either in between, no row matches: nothing is
  written, no `cc_draft_submitted` audit row is staged, and the answer is
  `409` with `"code": "draft_changed_during_submit"`. Reload and submit
  again; the checks then run on the new sheet.
- **With `expected_status`** (only the landing page's *Save and start new* sends
  it): the save is one `UPDATE ... WHERE id = ... AND status = <expected_status>`.
  If the row has that status the save is applied. If not (a submission landed
  after the status was read) nothing changes and the answer is `409`:

  ```json
  {"error": "This draft changed status since it was loaded, so your save was not applied; reload it.",
   "code": "draft_status_conflict", "status": "submitted"}
  ```

  `status` is the draft's current status. A value that is not a string, or not
  one of `draft`, `submitted`, `revision_requested`, `approved`, is `400`
  (`invalid_expected_status`). Order of checks: `404` unknown draft, `403` not
  yours (and you are not staff), `422` status not editable (an approved draft),
  `400` `unencodable_text` (a lone surrogate anywhere in the name or sheet),
  `400` invalid condition, `409` condition differs from the loaded status,
  `422` closed creation path, then the write. The initial status comparison
  ensures these checks describe the state named in the condition: a caller
  cannot name a future `approved` or `submitted` status to bypass them. The SQL
  predicate still rejects a transition that happens after the comparison.
  `expected_status` is never stored in `character_data`.
  `POST /api/cc/characters` makes the same `400` `unencodable_text` check on the
  name and sheet before it creates anything. Staff's living-sheet editor
  (`/roster/<name>/edit-sheet`) shows a stored lone surrogate as the escaped
  text `\ud800`, not a replacement mark; staff must remove it before the save
  is accepted. In the editor's specialty list, such an entry shows a
  replacement mark and the note "Has unsaveable text; fix it in the JSON box",
  with no Remove button.

Try the conflict by hand, as the draft's owner, with a draft that is already
`submitted`:

```bash
curl -X PUT "https://dev.mcbn.jkomg.us/api/cc/characters/<draft_id>" \
  -H "Content-Type: application/json" -b "session=<your session cookie>" \
  -d '{"expected_status": "draft", "character_name": "Should Not Save"}'
# 409, and GET shows the draft unchanged
```

**Audit log.** Every successful save through this route writes one `audit_log`
row with action type `cc_draft_save`, staged in the save's own commit: the actor
is the signed-in Discord display name (the Discord ID if there is none), the
target is the character name (or the draft id when unnamed), and the details are
the draft id, its status, `expected_status=<status>` when a condition was
sent and, for a staff save that changes a merit or flaw's detail (#531),
`detail changes: ...`. They never contain the character. Rejected saves
(`400`, `403`, `404`, `409`, `422`) write no row. Consequences to know about:

- **Volume.** Autosaves count. The creator saves 1.5 seconds after the last edit,
  so an editing session adds a row per pause, and each staff edit adds one. The
  audit page shows only the newest 500 rows, so a busy creator can push other
  entries off it.
- **Sheets.** Drafts have no Sheets representation, so the route makes no mirror
  call. Sheets reconciliation still copies audit-log rows from the database into
  the Sheets audit tab, so these rows grow that tab too.
- **All or nothing.** The audit row and the save share one commit. If the row
  cannot be written the save is rolled back and the request returns an error,
  with the draft unchanged.

Automated coverage: `apps/web/tests/test_cc_draft_atomic_save.py` builds drafts
through the real routes and, for the race, changes the row's status after the
route's checks and just before its `UPDATE`, so only a guard in the `UPDATE`'s
`WHERE` clause passes. It runs on SQLite; Turso is not exercised. The browser side
is `src/test/ccDraftSave.test.ts`, `src/test/landingSaveAndStartNew.test.tsx` and
`e2e/creator-entry-and-legal.spec.ts` (the in-flight submission test). They assert
that the `PUT` carries `expected_status` and that a `409` leaves the character,
`cc-draft-id` and the page alone.

## When something looks wrong

- **Container won't start after a deploy** — usually a migration, not the app.
  `entrypoint.sh` runs `flask db upgrade` under `set -e` before gunicorn, so a
  branch missing a migration the dev DB is already stamped at cannot boot. Fix
  is `git fetch && git rebase origin/main && git push --force-with-lease`, not a
  retry. See CONTRIBUTING.md.
- **Cloud Run logs**: filter the `mcbn-xp-tracker-dev` service in the GCP
  console, or `gcloud run services logs read mcbn-xp-tracker-dev --region us-central1`.
- **Health check**: `curl -s -o /dev/null -w '%{http_code}' https://dev.mcbn.jkomg.us/api/health`
- **Which commit is live**: the latest "Dev web deployed" Discord message names
  the last verified one. A later health check request or failed deploy means dev
  may be running something else. The site shows no version, and `gh run list`
  does not help: a run's `headSha` is `main`'s, while a feature-branch run
  deploys that branch. With Cloud Run access, see
  [Which image is deployed](DEV_ENVIRONMENT.md#which-image-is-deployed).
  Superseded runs deploy nothing and conclude with failure.
- **Secret changes don't apply until redeploy** — Cloud Run pins `secret:latest`
  at deploy time. Run `apps/web/deploy.sh dev` to trigger one.

## Running the same checks locally

Faster than waiting on a deploy, and the same code:

```bash
./scripts/bootstrap-local.sh web-only     # http://127.0.0.1:5001
cd apps/web && ./venv/bin/pytest -q       # 500+ tests
cd apps/character-app && npm run test:run # creator unit tests
```

The creator's dev server proxies `/api` to Flask on 5001, so
`cd apps/character-app && npm run dev` gives you hot reload against a local web
app — much faster than a dev deploy for wizard UI work.
