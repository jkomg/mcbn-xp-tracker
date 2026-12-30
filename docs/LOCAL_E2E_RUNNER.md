# Local full-stack e2e runner

One command starts the real Flask app on a throwaway SQLite database, signs a
made-up staff user in, and drives the real character creator and staff pages
with Playwright. Nothing is stubbed and nothing leaves your machine, except
that the browser fetches OpenFreeMap map tiles (keyless, third-party) when a spec
opens the atlas page; the server itself calls nothing.

```bash
cd apps/character-app
npm ci                                  # first time
npx playwright install chromium         # first time
(cd ../web && python3.12 -m venv venv && ./venv/bin/pip install -r requirements.txt)   # first time
npm run e2e:local
```

It builds the SPA, starts Flask, runs the specs in `apps/character-app/e2e-local/`,
stops Flask and deletes its scratch directory. A run takes about a minute and a half
(81 s measured with the build, before the atlas spec was added): 53 tests, about 58 s of them Playwright, the SPA
build about 5 s (`--skip-build` saves the build, and the rest is the isolation
self-checks and start-up). `--repeat-each 3` takes about three minutes.

The launcher switches off the app's global limit of 120 requests a minute per
address (`lift_request_rate_limit`, on the already-built scratch app; nothing in
`apps/web` changes). Every worker and forged player reaches Flask from 127.0.0.1,
so the suite shares one allowance and a repeated run was refused with `429`.
No spec asserts the limit, and a unit test shows the app does refuse without the lift.

This is part of #432. Slice 1 added the runner and a smoke scenario. Slice 2 added the revision, refusal, tampering,
normalisation and phone-width specs. Slice 3 added the review-page, damaged-sheet, XP-figures, unencodable-text and
roster-name-match specs. The haven-pins slice (#497) added the atlas spec. What each covers is under [Coverage](#coverage-by-manual-plan-step).

## What it is for

The other two suites each leave a gap:

| Suite | Real Flask? | Needs | Runs in CI |
|-------|-------------|-------|------------|
| `npm run test:e2e` (`e2e/`) | No: every `/api/cc/*` call is stubbed | nothing | Yes |
| `npm run e2e:live` (`e2e-live/`) | Yes | a staff Discord session on dev | No |
| `npm run e2e:local` (`e2e-local/`) | Yes | nothing | **No** |

This runner is the one a fleet agent or a contributor can use to check a change
to the creator, the CC API or the staff review pages against the real backend,
with no Discord account, no `.env` and no shared environment. It does not replace
staff testing on dev, which stays the sign-off for anything a person has to look
at.

## What it runs, and what it does not

**Runs.** Thirteen spec files in `apps/character-app/e2e-local/`, each hermetic (one
server, one scratch database per run, made-up sessions; see
[Sessions](#sessions-staff-and-three-players)):

- `character-creation-local.spec.ts` is the smoke scenario (slice 1). A neonate is built through the real wizard,
  submitted, approved by staff and read back from the roster edit form and roster list. A second test checks the
  login is real: with no cookie, `/api/auth/me` is 401 and `/cc-admin/drafts` redirects to login.
- `revision-cycle.spec.ts` is manual plan Set 4. A player builds and submits a neonate; staff send it back with a
  two-line note; the player's My Characters shows the status and the note; Edit, in a fresh browser context, opens
  that draft; the player resubmits; staff see the note still on the review page; staff approve; the roster holds
  the character. Also asserts the status, the stored note and exactly one `cc_draft_request_revision` audit row.
- `submit-refusals.spec.ts` covers drafts that cannot be submitted. Through the wizard: Review & Submit names the
  unwritten background stories, disables Submit and links back; writing them lets the same draft submit (Set 10). At
  the API, on copies of a finished sheet: no stories, a raised attribute that overspends the Starting XP budget, and
  a Folkloric Bane flaw with no detail each get a `422` with its code (`missing_background_stories`,
  `over_xp_budget`, `missing_merit_detail`); the draft stays `draft` and has no `cc_draft_submitted` audit row; a
  fixed draft then submits, is listed for staff and is audited once (Sets 10 and 12; the overspend check is a
  separate server refusal, not plan step 2.13).
- `tampering.spec.ts` is manual plan Set 7. A player edits the saved sheet by hand (the creator's own PUT) and staff
  approve: a 500 XP budget and 20 `inherited_xp` change nothing (the sheet first spends 12 of its 15 XP, so an honest
  approval banks 3; unspent, it would bank the 5-XP cap and hide a trusted budget; the review page's budget, spent
  and banked figures are checked first), a ghoul's 50 banks 0, a junk clan is stored blank (read from the roster
  page's printed text, since the edit form's clan `<select>` shows a blank for any value it has no option for), an
  unknown age reads Neonate on the roster and banks nothing (7.1 to 7.5). A `backgrounds` list that is the number 7
  (one variant of 7.9) blocks approval with the red notice and the flash message, leaves nothing on the roster, and
  can still be sent back. Ownership and roles: a second player the creator is open to (a pilot, like the owner)
  gets the ownership check's `403` `{"error": "Forbidden"}` on read, change, submit and delete of someone else's
  draft, so the check itself is what is tested; a player the creator is not open to gets `403`
  `character_creation_disabled` from the rollout gate; a player is turned away from the staff pages and from a
  hand-built approve that carries a valid CSRF token; an approved draft is locked; no session means a redirect to
  login.
- `normalisation.spec.ts` is manual plan Set 6, at the approval end: a Ministry character reads *The Ministry* and
  the clan filter finds it, a Thin-blood reads *Thin-Blood*, a ghoul stays a Ghoul with 0 creation XP, a mortal
  reads Mortal for both clan and age (6.1 to 6.5, 6.7). Each is checked both in the edit form and in the text the
  roster page prints under the character's name.
- `phone-width.spec.ts` is a phone layout check at 390 px wide. My Characters with a draft, a long staff note and
  its Edit and Delete buttons: nothing sticks out sideways, the controls are fully on screen and wide enough to
  press. The whole creator is walked on the phone from the first step to Review & Submit, and submitted, with no
  sideways scroll at the age step, Starting XP, Background Stories and Review. A third test (#630) saves a draft named
  with one unbroken 77-character word and checks that My Characters wraps it: no sideways scroll, and Edit and
  Delete stay across the screen.
  A fourth test (#497) gives an approved character a 40-character unbroken name and an active wiki page and checks
  that My Characters keeps the wiki link on the screen with no sideways scroll, and that the staff roster list and
  the roster character page do not scroll sideways either.
- `wiki-links.spec.ts` (#497) is the character-to-wiki link. Each test makes a character through the real draft,
  submit and approve route and its wiki page through the real `/wiki/new` post. A player's My Characters links the
  character to its active page (one link, same tab, and it opens the page); a draft page is linked on staff's roster
  list and roster character page and not on the player's My Characters (and the wiki itself answers the player 404);
  a coterie page with the character's name is linked from neither.
- `review-xp-figures.spec.ts` (slice 3) is manual plan 3.2, 3.3, 3.4 and 3.7. Five honest neonates, each given a
  hand-edited spend after submit, leave 15, 6, 5, 3 and (overspent by 3) minus 3 XP. The review page's Creation XP
  card is read as text: budget, spent and banks into play are 15/0/5, 15/9/5, 15/10/5, 15/12/3 and 15/18/0; the
  forfeit warning's exact wording shows at 15 and at 6 unspent and is absent at 5 and at 3 (the cap itself forfeits
  nothing); the over-budget note shows for the overspent one (not a numbered step). After approval the roster's
  `creation_xp` equals the figure read from the page.
- `damaged-sheet.spec.ts` (slice 3) is manual plan 7.15. A submitted draft's sheet is replaced by a small one with
  one wrong-typed field (`attributes` as text, `disciplines` as 7, `merits` as `[null]`, `skillSpecialties` as an
  object, `touchstones` as `[1]`). Staff see the red "saved data is damaged" notice, Request Revision and Delete
  Draft and no Approve button. A hand-built approve with the right fingerprint (worked out from the sheet the spec
  saved) gets *Approval aborted: this draft's saved data is damaged* and not the "changed since you opened" message,
  leaves the draft `submitted`, the roster empty and no `cc_draft_approve` row. Request Revision then works, with
  its audit row, and the player can read the draft back. A control with `touchstones` as text opens with an Approve
  button and the same hand-built approve goes through.
- `review-page.spec.ts` (slice 3) is what the staff review page says and approval then files. 7.7: a draft at the
  current schema version has no old-format warning; one at version 3, one at version 8 and one with no version each
  show *Older character-creator format* with the version and exactly the `v<n>:` lines the contract lists for what it
  missed (version 8: every line after 8, today v9, v10 and v11), and still approve. 7.8 and 3.10: two Descendant of
  Helena dots (a Freebies merit and a Starting XP purchase) on a Brujah are listed with where each came from and *Descendant of Helena is
  Toreador only*, both rows are badged *Not open to clan*, and approval works; the same dots on a Toreador draw no
  warning. An unknown loresheet id is listed as *could not be checked* and its approval is refused (since #479; the
  plan's 7.8 says so). 3.6: a Brujah who chose Camarilla, and one who chose Hecata, is filed under that sect and not
  the Anarch the clan maps to.
- `unencodable-text.spec.ts` (slice 3) is the request half of manual plan 7.10. A raw JSON body holding a lone
  surrogate in a background name, the character name, a nested story field or a field name is refused on save and on
  create with `400` `unencodable_text` naming the place; the saved draft is unchanged, no draft is made and no
  `cc_draft_save` or `cc_draft_create` row is written. The same body with clean text is accepted and audited first.
- `roster-name-match.spec.ts` (slice 3) is manual plan 3.8 and 3.8a. A second draft of the same player under a roster
  character's name, in the same capitals and in lower case, links to it: the approved draft's review page offers "Also
  delete linked roster entry" (shown only when the draft's roster link is set), one roster row, `creation_xp` still 5
  although the new draft would bank 3, same owner. The same name from another player, and from a player when staff
  made the roster character with no player on it, is refused with the exact message and the draft stays `submitted`
  and shows no roster link, the roster character untouched.
- `atlas-haven-pins.spec.ts` (#497, haven pins) is the atlas at 390 px against the real app, with the tile host
  answered by the spec itself (a TileJSON document and empty tiles, so it runs offline). A player's approved
  character is pinned with "Use the map centre", moved by typing a position, and removed with two presses; the
  server's data holds one pin, a second player's copy of the data never contains the label, staff's does, and the page
  does not scroll sideways, with the form's buttons at least 40 px tall and on the screen. The rest of the pin rules
  (ownership, retired characters, bad values) are in the web unit tests and the DOM harness.

The shared pieces are in `e2e-local/support.ts`: the `player`, `otherPlayer` and `unlistedPlayer` fixtures (each
closed after its test), the `template` fixture (one finished sheet built through the wizard once per run and copied
by the later specs), `saveDraftCopy`, `putEditedSheet`, `approveInReview`, `rosterRow`, `rosterHero`,
`rosterListCount`, `auditCount` and `auditTotal`, `reviewXpFigures`, and `reviewFingerprint` with `postApprove` for
a hand-built approval.

**Does not run.**

- Discord sign-in, the bot, and anything that posts to Discord (Manual Test Plan Set 1's sign-in and the Discord
  round trips, and the notification a send-back or approval sends). 7.13 needs the bot's API token, which the
  launcher blanks.
- Google Sheets mirroring, Turso and Cloud Storage. None is configured, and the launcher checks at start-up that
  none is (see below).
- Most of the manual plan. [Coverage](#coverage-by-manual-plan-step) says which steps each spec covers and which
  are still manual. The existing live spec covers some of Sets 3 to 8 against dev.
- Ancilla and In Memoriam: Ancilla needs a roster character 60 days old, and no spec here makes one.
- Anything in CI. `ci.yml` does not call this runner.

## Coverage by manual plan step

"Spec" is the file in `apps/character-app/e2e-local/`. A step is **manual** when no spec reaches it. The same list
is the pointer in [MANUAL_TEST_PLAN_CHARACTER_CREATION.md](MANUAL_TEST_PLAN_CHARACTER_CREATION.md).

- **2.14, 2.15** (Review, Submit, draft becomes `submitted`): `character-creation-local`, `revision-cycle`,
  `phone-width`. A whole wizard walk; the 2.1 to 2.13 content is only what that walk picks.
- **Over-budget submit refused** (not a numbered step; a server check next to 2.13, which stays **manual**):
  `submit-refusals`. A hand-built sheet whose raised attribute overspends the Starting XP budget gets `422`
  `over_xp_budget`. **Manual:** 2.13 itself (the reload and budget-reset exploit).
- **3.1** (staff list): `submit-refusals` asserts a submitted draft is listed for staff.
- **3.2, 3.3, 3.4, 3.7** (Creation XP card, the banked figure, the forfeit warning, `creation_xp`):
  `review-xp-figures`, for an honest neonate whose spend is hand-edited after submit (unspent 15, 6, 5, 3; one
  overspent). Also, for the 3 and 5 banked, `tampering` 7.1 and 7.3. **Manual:** the card's look, and any draft
  that is not a neonate (an Ancilla or In Memoriam budget).
- **3.5, 3.7** (approve, roster `creation_xp`): `character-creation-local`, `revision-cycle`, `submit-refusals`,
  `tampering`, `normalisation`, `review-xp-figures`.
- **3.6** (roster clan, age category and sect): clan and age in `normalisation` and `tampering`; the chosen sect in
  `review-page` for Camarilla and Hecata on a Brujah, read from the review page, the roster page's printed text and
  the edit form. **Manual:** Autarkis and None (the Set 15 flags), and a draft with no sect (filed by the clan).
- **3.8, 3.8a** (a draft whose name is already on the roster): `roster-name-match`. The same player's draft links
  (one roster row, same owner, `creation_xp` untouched, in the same and in other capitals); another player's, and a
  character staff added with no player, are refused. **Manual:** two roster characters whose names differ only in
  capitals (approval refuses to guess).
- **3.9** and **3.10a to 3.10h**: **manual**.
- **3.10** (loresheet picks the clan cannot take): `review-page` (the Helena dots on a Brujah, with a Toreador
  control). Not covered: a dot open to more than one clan, or a pick from the other loresheets.
- **4.1 to 4.5** (revision cycle): `revision-cycle`. All, including the audit row; 4.3 in a context that never
  opened the draft.
- **6.1 to 6.5, 6.7** (normalisation): `normalisation`. Approval end only, with the clan or age set on the saved
  sheet. **Manual:** 6.6, 6.8, 6.9 to 6.11 (the wizard's own clan, basics, Starting XP and Freebies steps; they
  could run here but the real server adds little to them, so they stay with the stubbed `npm run test:e2e` and by
  hand).
- **7.1 to 7.5** (tampering): `tampering`. All five; 7.5's roster reads Neonate but banks 0 (see the plan note).
- **7.7** (a draft from before the current schema): `review-page`. Versions 3, 8 and none against the current one
  (plus a current-version control). **Manual:** other versions.
- **7.8** (loresheet picks the clan cannot take): `review-page`. Both forms the plan names, a merit and a
  purchase: warned, approval works. A purchase with a loresheet id that is not in the catalogue is listed as
  *could not be checked*; approval of that draft is refused (since #479 every pick must be in the catalogue).
- **7.9** (damaged `backgrounds`), one variant: `tampering`. Only `backgrounds = 7`: the blocked notice, the
  refused approval, an empty roster, and a working send back with its audit row. **Manual:** the other malformed
  variants (`"x"`, `{}`, an entry with a null name, `[7]`, a text or fractional level) and "`Allies` 3 and `allies`
  1 approve as one `Allies` at 3".
- **7.10** (a lone surrogate), the request half: `unencodable-text`. **Manual:** a draft already stored that way
  (it needs a stored value no endpoint here can write), and what the review page, the lists, the sheet, approval,
  the sheet import and the staff sheet editor do with it.
- **7.15** (wrong-typed field, #598): `damaged-sheet`, the five fields the plan names and a text `touchstones`
  control. **Manual:** text that is not JSON and JSON that is not an object (a stored value no endpoint here can
  write), and the database-outage page.
- **7.6** needs a database write the app has no endpoint for; **7.13** needs the bot's API token (blanked here) and
  **7.14** spends made through the bot. **7.11, 7.12 and 7.16** (the staff sheet editor's specialties and the Realm
  of Darkness import form) could run here and are not yet automated. All **manual**.
- **10** (background stories): `submit-refusals`, `character-creation-local`. The wizard gate, the server's refusal
  and the happy path; not the sphere picker for Allies, Contacts and Influence.
- **12** (merit and flaw details): `submit-refusals`. The server's `missing_merit_detail` refusal only.
  **Manual:** the detail boxes, lists and display (12.1 to 12.23).
- **Player pages on a phone** (not a numbered step: a phone layout check only): `phone-width`. My Characters (with a
  staff note, with a very long unbroken draft name, and with a long character name beside a wiki link) and the
  creator walk at 390 px: no sideways scroll, controls
  on screen. It does not run Set 1's steps (1.1 to 1.6) or
  2.3b. **Manual:** those, how it feels, and a real phone.
- **Access and ownership** (not a numbered step; TESTING_CHARACTER_CREATION.md "Tampering checks"): `tampering`.
  Another (creation-enabled) player's draft: the ownership refusal on every verb; the rollout gate for an unlisted
  player; staff-only pages, a forged approve, the locked approved draft.

Everything else is manual: Set 1 (sign-in, new-player landing), Set 2's wizard content (2.1 to 2.13d, 2.13
included), the rest of Set 3 as listed above, Set 5 (In Memoriam, closed), Set 8 (volume; it needs a dev
database), Set 9 (the landing page's Save and start new), and Sets 11 and 13 to 19. Set 15 (the sect choice) is
touched only by the 3.6 row above.

## Sessions: staff and three players

The launcher signs four session cookies for the run and writes each as a Playwright
storage state in the scratch directory. The runner passes their paths to Playwright as
`E2E_LOCAL_STORAGE_STATE` (staff, the default for every spec's `page`),
`E2E_LOCAL_PLAYER_STORAGE_STATE`, `E2E_LOCAL_OTHER_PLAYER_STORAGE_STATE` and
`E2E_LOCAL_UNLISTED_PLAYER_STORAGE_STATE`. All four use ids that belong to nobody.

| Session | `is_staff` | May create characters | Used for |
|---------|-----------|-----------------------|----------|
| staff (`...01`) | yes | yes (creation mode `staff`) | review, approval, roster |
| player (`...02`) | no | yes: on `CHARACTER_CREATION_PILOT_DISCORD_IDS` | building, submitting, resubmitting |
| other player (`...03`) | no | yes: also a pilot | "someone else": the ownership check stops them |
| unlisted player (`...04`) | no | no: on no list | the rollout gate itself (`character_creation_disabled`) |

Why two pilots: a player the creator is closed to gets the gate's `403` before the
ownership check runs, so a test that used only that player would pass even if the
ownership check were deleted. The ownership refusal is `403` with `{"error": "Forbidden"}`
and no `code`; the gate's is `403` with `code: "character_creation_disabled"`, and the
spec asserts the first exactly. (Checked by bypassing the ownership check in a throwaway
edit to `character_creator.py`, one verb at a time and all four together: each run failed,
then the edit was reverted. That check was done once by hand; it is not part of the
suite or the repository.)

The player cookies carry only what the Discord callback writes for a person who is not
staff (`discord_id`, `discord_name`): no `authenticated` flag, no `staff_user`. Whether
a session is staff is decided by the app (`is_staff()` against the allow-list), so the
cookie cannot grant it. `mint_player_storage_state` refuses an id on the staff
allow-list, and the guard refuses to serve unless the app's effective creation mode
(`character_creation_mode()`) is `staff` and its effective pilot list
(`pilot_discord_ids()`, read inside an app context so a settings-table override counts) is
exactly the two made-up pilot ids, none of the four ids is shared, and no player id is on
the staff list. `test_server_isolation.py` checks all of it with the real app: no player
is staff, only staff and the two pilots may open the creator, and a player cannot reach a
staff page. There is still no login route, flag
or setting in `apps/web` (see "Why the login is not in the app").

## Flags

```bash
npm run e2e:local -- --skip-build   # reuse the SPA already in apps/web/app/static/character-app
npm run e2e:local -- --keep         # keep the scratch directory (database, storage state)
npm run e2e:local -- --headed       # these and the options below go to `playwright test`
npm run e2e:local -- --grep roster
npm run e2e:local -- --repeat-each=5 e2e-local/character-creation-local.spec.ts
```

`--skip-build` and `--keep` belong to the runner. Everything else is checked
against an allow-list (`e2e-local/args.mjs`) before anything starts, and a
refused argument exits with status 2 and a message. The reason is that the
runner's guarantee, that Playwright can only reach the throwaway local server,
rests on `playwright.local.config.ts`, and a later `--config` would swap it for
the live suite (whose default target is the dev site and which uses a saved
Discord session).

- **Accepted:** `--headed`, `--debug` (or `--debug=inspector|cli`), `--list`,
  `--quiet`, `--fully-parallel`, `--forbid-only`, `--fail-on-flaky-tests`,
  `--last-failed`, `--pass-with-no-tests`; with a value, `--repeat-each`,
  `--grep`/`-g`, `--grep-invert`, `--workers`/`-j`, `--retries`, `--timeout`,
  `--max-failures`, `--global-timeout`, `--trace` and `--reporter` (only `list`,
  `line`, `dot`, `null`).
- **Refused:** `-c`/`--config` in any spelling, `--project`, `--browser`,
  `--output`, `--ui`, `--shard`, `--test-list`, `--tsconfig`, `--update-snapshots`,
  `--`, file-writing reporters, and any option not listed above, so one added to
  Playwright later stays refused until someone adds it.
- **Test filters** (positional arguments) are regular expressions Playwright
  matches against files inside the configured test directory, so they can only
  narrow the run. Absolute paths, `..` and `e2e/` or `e2e-live/` paths are
  refused.

The target cannot come from the environment either: the runner hands Playwright
only `PATH`, `HOME`, `USER`, `LANG`, `LC_ALL`, `TMPDIR`, `TERM`, `SHELL` and `CI`
from your shell (so no `PLAYWRIGHT_*` variable), sets `E2E_LOCAL_BASE_URL` and
the four storage-state paths itself to the server it just started, and the config refuses any host but loopback.

Use `--skip-build` only when you have not changed `apps/character-app` since the
last build: the server serves whatever is in `apps/web/app/static/character-app/`
(gitignored), so a stale build tests the old wizard. `E2E_LOCAL_PYTHON` points at
a specific interpreter; by default the runner uses `apps/web/venv/bin/python`,
then `python3.12`, and refuses to start if neither can import Flask.

Failure output (traces, screenshots, video) goes to
`apps/character-app/test-results/e2e-local/`, which is gitignored.

## How it works

`run.mjs` (the runner) does the following:

1. Builds the catalogues and the SPA, unless `--skip-build`.
2. Runs the self-checks (`test_server_isolation.py`, `test_kill_tagged.py`
   and `args.test.mjs`; see below) and refuses to start a server if one fails.
3. Makes a scratch directory under the system temp directory and a random run
   token.
4. Starts `server.py`, the launcher, handing it the token and only `PATH`,
   `LANG`, `LC_ALL`, `TMPDIR` and `TERM`. The launcher knows the token before
   Playwright exists.
5. Waits for the launcher to report a port, then checks `/api/health`.
6. Runs Playwright with `playwright.local.config.ts`, which refuses any host but
   `127.0.0.1` or `localhost`. Playwright is started with the Node option
   `--title=e2e-local-<token>` (it appears in its command line and its worker
   inherits it) and as the leader of its own process group, so one signal reaches
   the Playwright runner and its worker. Chromium and ffmpeg lead groups of their
   own (see Cleanup).
7. When Playwright finishes, or the runner is told to stop: sends the Playwright
   group `SIGTERM`, then `SIGKILL` after 5 seconds if it has not exited, and a
   final `SIGKILL` to whatever is left in that group. Then it closes the
   launcher's stdin, its cue to shut down, and waits for it; only a launcher
   that has not stopped after 5 seconds gets `SIGTERM`, and only one that
   ignores that for 3 more gets `SIGKILL`. Then it removes the scratch directory.

`server.py` (the launcher) does the following:

- Empties its own environment, keeping only `PATH`, `LANG`, `LC_ALL`, `TMPDIR`
  and `TERM`, even if it is started by hand with a full shell environment.
- Points `HOME` and `CLOUDSDK_CONFIG` inside the scratch directory, so the app
  cannot read `~/.config/gcloud` or any other credential store of the person
  running it. `NO_GCE_CHECK` is set and `GCE_METADATA_HOST` points at a closed
  loopback port, so nothing asks the GCE metadata server for credentials.
- Forces every setting that could reach a live service to empty (the table
  below). It sets `PYTHON_DOTENV_DISABLED=1`, so `config.py` never loads a `.env`.
  python-dotenv older than 1.2 ignores that switch, so the launcher refuses to
  start under one, before it imports the app (`requirements-lock.txt` pins 1.2.2). It also refuses when a
  `dotenv` module can be imported but its version cannot be read (a vendored copy with no package metadata, or
  metadata with no `Version` line): "no metadata" is not taken to mean "not installed".
- Invents a session-signing secret, keeps it in memory, and writes nothing that
  contains it except the session cookie below.
- Points `DATABASE_URL` at a fresh SQLite file in the scratch directory. Flask's
  own start-up builds the schema and stamps the migration head.
- Sets `CHARACTER_CREATION_MODE=staff`, puts one made-up Discord id on the
  staff and settings-admin allow-lists, and puts two made-up player ids on the
  creator's pilot list (`CHARACTER_CREATION_PILOT_DISCORD_IDS`; a third player is on no list).
- After `create_app()`, checks the result and **refuses to serve** if the database is not the scratch file, any
  live-service setting is non-empty, a Sheets client exists, the Google credential variables are set, `HOME` or
  `CLOUDSDK_CONFIG` is outside the scratch directory, the staff list is anything but the made-up id, the effective
  creation mode is not `staff`, the effective pilot list is anything but the two made-up pilot ids, a made-up
  player id is on the staff list, or the four made-up ids are not four different ids.
- Signs four session cookies (staff and three players), with the same fields
  the Discord callback writes, and saves each as a Playwright storage state in the
  scratch directory.
- Serves on `127.0.0.1` with an OS-chosen port, and shuts down when its stdin
  closes or it gets `SIGTERM` or `SIGHUP`. It ignores `SIGINT`: Ctrl-C reaches it
  and the runner together, and if it acted on it, its sweep would `SIGKILL`
  Playwright before the runner's `SIGTERM` let Playwright save its trace. On the
  way out it kills any leftover process of this run, found by its token (see
  Cleanup), and deletes the scratch directory. Once that cleanup has started it ignores `SIGTERM` and `SIGHUP`
  too, so a late signal cannot skip the steps still to come (the runner's `SIGKILL` still ends a launcher that is
  stuck). A signal in the instant before the cleanup begins is not covered.
- Accepts `--scratch` only if it is a directory that does not exist yet (it is
  created mode 0700), or an existing one that is not a symlink, is owned by the
  current user and is empty. A symlinked directory, a planted `db.sqlite`, or any
  other content is refused before anything is written.

`test_server_isolation.py` runs the launcher's environment setup and the real `create_app()` in a process whose
environment is deliberately poisoned (a bucket name, a spreadsheet id, a Turso URL, a webhook,
`GOOGLE_APPLICATION_CREDENTIALS` and the rest). It asserts that the built app holds none of it, that
`google.auth.default()` finds no credentials, that a Discord cover URL is not fetched or mirrored, and that the
guard refuses each live setting, a non-scratch database, ambient Google credentials and a `HOME` outside the scratch
directory. It also pins the python-dotenv check: in real processes, with a stand-in `app` package found by an import
hook, an old, a vendored (no metadata) and a no-`Version` python-dotenv each stop `main()` before anything asks to
import `app` (so before `config.py` could read a `.env`), and a new one lets it import `app` and reach
`create_app()`. The stand-in also replaces `werkzeug.serving`, so that test needs no installed package and is
unaffected by `-I` hiding a user site-packages. A last pair runs the launcher's cleanup with a `SIGTERM` and a
`SIGHUP` landing part-way and checks the later steps (server shutdown, deleting the scratch) still run, and that
without the protection they would not.

`test_kill_tagged.py` pins what the launcher kills on the way out and what scratch
it accepts. It starts real throwaway processes: a Node process started the way
`run.mjs` starts Playwright, with a child of its own in a separate process group
(the stand-in for Chromium). Only that pair dies. Bystanders survive: one with a
different token, one with none, and ones that carry this run's token as a prefix,
suffix, path, bare argument, `sh -c` body, `python -c` argument or `node -e`
argument. Every real-kill test uses a fresh random token per test process, so two
copies of the tests (or two `e2e:local` runs) at once do not touch each other. It also
checks that a process that appears after the first scan is still caught, that
the launcher never signals itself, that the token must be in the anchored shape
rather than a substring, that a malformed token (empty, short, non-hex, upper
case, not a string) kills nothing, that errors from `ps` or `kill` do not escape,
that the result does not depend on `TZ` or locale, and a symlinked, non-empty,
foreign-owned or non-directory `--scratch` is refused. `args.test.mjs` pins the
argument allow-list, including every spelling of `--config`.

Run them by hand (build the SPA first, with `npm run build` in `apps/character-app`:
`test_server_isolation.py` requests `/player/new`, which is a 404 on a fresh worktree
until `apps/web/app/static/character-app/` exists) with
`cd apps/web && ./venv/bin/python -m unittest discover -s ../character-app/e2e-local`
and `cd apps/character-app && node --test e2e-local/args.test.mjs`.

### Outbound integrations in `apps/web/app`, and how each is shut

Swept by searching `apps/web/app` and `apps/web/config.py` for environment reads,
config keys, and HTTP, Google and Turso client use.

- **Google Sheets mirror** (`sheets.py`, `sheets_sync.py`): `SPREADSHEET_ID`, `GOOGLE_CREDENTIALS_JSON` and
  `GOOGLE_CREDENTIALS_FILE` are empty, so no client or worker is created; the guard checks both
- **Turso** (`turso_http.py`): `DATABASE_URL` is the scratch SQLite file, `TURSO_AUTH_TOKEN` is empty; the guard
  checks `TURSO_CONNECT_URL`
- **Google Cloud Storage (wiki cover and image mirroring)** (`gcs.py`, `wiki.py`, `blueprints/api.py`):
  `GCS_BUCKET_NAME` is empty, application-default credentials are unreachable (`HOME`, `CLOUDSDK_CONFIG`,
  `GOOGLE_APPLICATION_CREDENTIALS`, metadata server). An empty bucket does not stop `mirror_to_gcs` from running: it
  still builds a storage client, and stops at `google.auth.default()` finding no credentials because `HOME` and
  `CLOUDSDK_CONFIG` are redirected. The proper guard (refusing to mirror with an empty bucket) belongs in `apps/web`,
  which this runner does not change. The test shows `google.auth.default()` finds nothing and a Discord cover URL is
  returned unchanged with no download
- **Cloud spend (BigQuery)** (`cloud_spend.py`, settings): `CLOUD_SPEND_BILLING_TABLE` and
  `CLOUD_SPEND_ADMIN_DISCORD_IDS` are empty, so the page is closed and the code stops before it asks for credentials
- **Discord alerts** (`discord_alert.py`): `DISCORD_WEBHOOK_URL` is empty
- **Discord sign-in** (`blueprints/dashboard.py`): `DISCORD_CLIENT_ID` and `DISCORD_CLIENT_SECRET` are empty.
  `/auth/discord` would send a person's own browser to discord.com with no client id; the server calls Discord only in
  the callback, which needs a Discord code the run never has
- **Bot-facing API tokens** (`blueprints/api.py`): the three `WEB_APP_API_*TOKEN` values are empty
- **Atlas basemap** (`static/atlas/atlas.js`): Not shut: the *browser* fetches OpenFreeMap tiles (keyless,
  third-party) when the atlas page is open; the server makes no call. Offline, the atlas shows its "street map could
  not be loaded" notice and the shapes still draw
- **Log files** (`WEB_LOG_DIR`): empty

Two things are not blocked, because neither is an integration of this app: the
pages the browser itself loads (for example web fonts or images that templates
link to), and a person who types a real URL into a form. Neither sends the
server's data anywhere or uses a credential.

### Why the login is not in the app

There is no test login route, flag or environment variable in `apps/web`, and
this change adds none. The "login" is only a cookie signed with a secret that
exists for the length of one run, so it is worthless against any other server,
production included. The launcher lives under `apps/character-app/e2e-local/`,
which the web image does not copy (the Dockerfile takes only the built SPA from
the character app). Do not add a login shortcut to `apps/web`; if the cookie
approach stops being enough, ask the owner first.

### Cleanup

`E2E_LOCAL_TEST_HOLD_AFTER_SPAWN=1` is a test-only hook: it makes the runner sleep
120 seconds right after starting Playwright, so a test can kill the runner at that
moment. Nothing sets it in normal use.

A normal run, a failed run, `SIGINT`, `SIGTERM` and `SIGHUP` sent to the runner
alone (not to its process group, which is what a harness or `timeout` does) all
stop the Playwright run, stop the server, and remove the scratch directory. A
Ctrl-C reaches the launcher as well, which ignores it, so Playwright gets the
runner's `SIGTERM` and has time to save its trace before anything is killed. A
second signal while it is stopping ends it at once, and the exit handler still
sends `SIGKILL` to the Playwright group and the launcher. That `SIGKILL` gives the launcher no chance to run its
token sweep, so in that case Chromium and ffmpeg (each in a group of its own) are left to exit when their pipe to
the dead worker closes, as they do on a normal stop. Making the runner run the sweep itself on a second signal
needs a separate sweep command for the launcher and is not done.

What a signal reaches. Playwright is started as the leader of its own process
group, and that group holds the Playwright runner and its one worker. The runner
signals that group (`SIGTERM`, then `SIGKILL` after 5 seconds). Chromium and
ffmpeg are **not** in it: each leads a process group of its own, so no signal to
the Playwright group reaches them. On a normal stop they exit because their pipe
to the worker closes when the worker dies.

`SIGKILL` of the runner cannot be handled, so the launcher covers it, and it does
so without trusting a file, a pid or a timestamp. The runner makes a random
128-bit token and gives it to the launcher when it starts it, before Playwright
exists. Playwright is started with `--title=e2e-local-<token>`, which shows in
its command line and in its worker's. The match is anchored to the two shapes
that really occur: at exec the line is `<path>/node --title=e2e-local-<token> ...`
(the option is the first argument), and once Node has renamed the process `ps`
shows only `e2e-local-<token>`. A process that merely has the token somewhere
in its arguments (an argument to `sh -c`, `python -c` or `node -e`, a prefix,
suffix or path) is not matched and is left alone. `ps` flattens argv into one
string, so it cannot tell a real `node --title=...` from someone typing the same
words; the residual risk is a person pasting the run's 128-bit token into their
own `node --title=e2e-local-<token>` command during cleanup. The runner refuses
to start under a Node whose path contains whitespace, or whose binary is not
named exactly `node` (`nodejs`, `node22`, `bun`), because such a process could
not be matched. When the launcher's stdin closes it lists processes with `ps`,
takes every one of those shapes, adds everything descended from them (that is
how Chromium and ffmpeg are found), and sends `SIGKILL` to each. It scans at
least twice, 0.3 s apart, and keeps scanning while it finds anything, so a Playwright that was only just being
started when the runner died is caught too. A token that is not 32 lower-case hex characters kills
nothing, and the launcher never signals itself. Each pid is signalled within
milliseconds of the scan that listed it; a pid recycled inside that gap is not a
realistic case. The launcher then stops and deletes the scratch directory. If
something kills both the runner and the launcher, a small `mcbn-e2e-local-*`
directory stays in the system temp directory, and a Playwright left running keeps
going until its remaining tests have failed against the dead server; delete the
directory by hand and check `ps` for the token's processes.

To re-check it by hand, start `node e2e-local/run.mjs --skip-build --repeat-each=60`
(a run long enough that the signal lands mid-test), send `kill -TERM <pid>` to that
node pid only, and look with `ps -axo pid,ppid,pgid,command` for a leftover
`@playwright/test/cli.js`, `chrome-headless-shell`, `ffmpeg` or `e2e-local/server.py`.
Do not search with a `pgrep -f` pattern typed into the same shell line: it matches
that line.

## Safe for agents on a fresh worktree

The runner never reads, writes or needs `apps/web/.env`, `apps/web/credentials/`
or any secret. It does not call `bootstrap-local.sh`, so it does not stop or
replace the `mcbn-xp-tracker-web` container and does not need Docker.

## Adding a scenario

Put a `*.spec.ts` file in `apps/character-app/e2e-local/` and import `test` and
`expect` from `./support`, not from `@playwright/test`: that `test` adds the
`player`, `otherPlayer`, `unlistedPlayer` and `template` fixtures (see "Sessions" above) and makes
the staff `page` accept the review page's confirm dialogs. The base URL and the
sessions come from the config, so use relative URLs (`page.goto("/player/new")`)
and `page.request`. Reuse `e2e/wizard.ts` for the wizard steps so a changed test id
breaks every suite at once; to avoid walking the wizard again, copy the `template`
sheet with `saveDraftCopy` and change what the scenario is about. Each run starts
with an empty database, and the server is shared by all specs in the run, so build
names with `uniqueName("Tag")`. A spec must not rely on another spec having run, and
must not change what the others read (the creation mode, the pilot list, staff).
When a step becomes automated, update the coverage table above and the pointer in the
manual plan in the same change.

The specs are not type-checked by `npm run typecheck` (it covers `src/`), and
Playwright strips types without checking them. Check a new spec with:

```bash
npx tsc --noEmit --skipLibCheck --module esnext --moduleResolution bundler --target esnext --strict \
  --types node e2e-local/*.ts e2e/wizard.ts
```

Note for anyone moving the live specs here: `e2e-live/character-creation-live.spec.ts`
takes the same steps as `e2e/wizard.ts` and does not fill in the Background Stories
step the wizard now requires after Starting XP (#494). Run against this server,
the same steps never reach Review & Submit. Check that spec before reusing its
helpers; it needs its own fix, which this runner does not make.
