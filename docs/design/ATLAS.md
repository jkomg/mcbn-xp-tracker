# Atlas design record (#497)

Status: first slice read-only; haven pins **built on branch
`feat/atlas-haven-pins-497`, not yet merged**. The owner approved the design
(all eight questions answered with the recommended option, 30 December 2026, on
the issue) and the new table; the code change waits for the owner's decision
before it merges. See [Addendum: haven pins](#addendum-haven-pins-built).
Issue: [#497](https://github.com/jkomg/mcbn-xp-tracker/issues/497).

## Decisions (owner, binding for this slice)

- **Scope.** A read-only, layered map of domains and coteries, linked to the
  wiki. No editing, no staff boundary management. (Haven placement was added
  afterwards as a separate slice: see the addendum at the end.)
- **Basemap.** OpenFreeMap vector tiles
  (`https://tiles.openfreemap.org/planet`, no key, no account) drawn by
  MapLibre GL in a dark style built in `atlas.js`, replacing Leaflet and the
  CARTO raster tiles (owner decision on #627, 29 Dec 2026: "yes, build the new
  Atlas with OpenFreeMap, keep today's borders"). The attribution
  "OpenFreeMap © OpenMapTiles Data from OpenStreetMap" is always shown, not
  collapsed, and built from DOM nodes (links carry `rel="noopener noreferrer"`)
  rather than MapLibre's own attribution control. The tile URL is a `data-tiles-url` attribute on the page, so the
  script holds no host. Domains, sewers and merits are GeoJSON layers drawn
  over the tiles, so if the tile host is down or blocked they still draw on a
  plain dark background with a short notice, and their labels still render
  because the label glyphs are vendored (below). The CARTO key
  (`CARTO_BASEMAP_KEY`) and its config are removed.
- **Visibility.** Logged-in players only, enforced server-side on the page and
  on the JSON. A logged-out visitor is redirected to login from `/atlas/` and
  gets `401` (no body data) from `/atlas/data.json`. Responses are
  `private, no-store`, `Vary: Cookie`.
- **Vendored, no CDN.** MapLibre GL JS 5.24.1 (BSD-3-Clause), the 19 merit
  icons from Bootstrap Icons 1.13.2 (MIT) and the Noto Sans label glyphs
  (SIL OFL 1.1) live under `app/static/vendor/` with their licences and a
  README naming the versions; a test checks the pinned version against the file.
- **Content-Security-Policy.** The app sets none, so nothing blocks the map and
  no header was changed. If one is added to `/atlas/` it needs, narrowly:
  `script-src 'self'`, `worker-src blob:` (MapLibre's worker),
  `img-src 'self' data: blob:` (the zoom buttons are `data:` images in
  MapLibre's CSS), `connect-src 'self' https://tiles.openfreemap.org` (data,
  glyph and tile requests) and `style-src 'self'` (the script sets element styles
  through the CSSOM, which `style-src` does not block). Safari before 15.5 also
  wants `child-src blob:` for the worker. A test fails if the atlas starts
  sending a policy that lacks the worker, image or tile-host grants, or uses a
  wildcard. Checked in Chromium on 29 Dec 2026 by injecting a policy with exactly
  those grants on `/atlas/`: the map drew and the only violations were the site
  template's own Google Fonts stylesheet; dropping `worker-src blob:`, the tile
  host or `data:` each broke the map (worker blocked, tile fetch blocked, zoom
  buttons and checkbox images blocked).
- **Keep from the first slice.** Login requirement, `401` on the data endpoint,
  the server-side field allowlist (the data output is unchanged), the coteries
  list with wiki links, layer toggles, a keyboard-usable list as the map's
  alternative, and `textContent`-only rendering.

## Map design (#627)

- Per-domain colours (a table in `atlas.js`, keyed by domain name; a domain
  with no entry gets a spare colour), domain name labels, merit pins coloured by
  the merit's domain. The domain and the merit type are read from the
  description's `Domain:` and `Merit:` lines on the client, so the data endpoint
  is untouched.
- Pins are small dots zoomed out and larger dots carrying the merit type's icon
  zoomed in. Sewer tunnels are dashed gold lines; outfalls are gold dots.
- Search (names first, then descriptions), merit-type chips (one at a time, with
  counts), a detail card, and the list in the panel. Search and chips narrow
  the pins and the list; domains stay as context.
- **Pins and labels.** A domain's name is drawn *on top of* the pins, at the point
  inside the border that is farthest from the border and from every pin
  (`labelPoint`), so a label is not written across a cluster of merits.
- **Selected outline.** The selected domain's border is a separate layer drawn
  after every domain's border, so a neighbour's border cannot hide any part of it.
- **Attribution and the card on phones.** The detail card sits 34 px above the
  map's bottom edge, which leaves the attribution line free, and is at most 45 %
  of the map's height. A script check on a 390 px viewport confirmed the two
  rectangles do not intersect.
- **Notices sit above the map**, not in the panel under it, because on a phone
  the panel is below the map and a notice there would never be seen.
- **Focus and filters.** Picking a place from the list or from search moves
  focus to the detail card (a labelled region, since the list button that was
  pressed is rebuilt); closing it (button or Escape) puts focus back on that
  list item, the search box, or the map. A pick that the active merit chip,
  search text or layer toggle would hide widens the filter first, and the
  selection ring only draws on a pin that is itself showing. Behaviour like this
  is covered by `tests/atlas_dom/harness.mjs` (jsdom, MapLibre faked), run from
  `tests/test_atlas.py`; it needs `npm ci` in `apps/character-app` for jsdom, and
  fails (rather than skips) when `REQUIRE_LORESHEET_CATALOG=1` and it is missing.
- **Tile outage versus an empty tile.** A 404/204 on one tile request is empty
  ground and is ignored. The same 404 on the source's TileJSON document, any
  other status, or a network failure raises the notice; the next tile that loads
  clears it.
- **Screenshots** (local run, real tiles, 29 Dec 2026):
  [desktop](../images/atlas-maplibre-desktop.png),
  [zoomed to a merit](../images/atlas-maplibre-desktop-zoomed-merit.png),
  [selected domain](../images/atlas-maplibre-desktop-selected-domain.png),
  [phone with the card open](../images/atlas-maplibre-phone-card.png),
  tiles blocked ([desktop](../images/atlas-maplibre-desktop-tiles-failed.png),
  [phone](../images/atlas-maplibre-phone-tiles-failed.png)) and
  [no WebGL](../images/atlas-maplibre-desktop-no-webgl.png).
- **Failure states.** Tiles down: notice, map still has domains, sewers, merits
  and labels. No WebGL (or the library did not load): the map is not created, a
  notice says so, and search, chips, layer toggles, list and the detail card all
  work. A lost WebGL context takes the same path.

## What is in the slice

| Layer | Source | On the map? |
|---|---|---|
| Domains (9) | KML-derived GeoJSON | polygons |
| The Sewers (6) | KML-derived GeoJSON | 3 lines, 3 outfall points |
| Domain Merits (44) | KML-derived GeoJSON | points |
| Coteries | existing coterie records + wiki pages | **list only** |

Plus a legend, search, a list alternative to the map (for phones and
assistive technology) and a detail panel. KML text is rendered with
`textContent` only; there is no `innerHTML`, popup HTML or string tooltip.
Layer colours on the map are the atlas's own (the KML's dark sewer brown is
unreadable on a dark basemap); the KML's colours are kept in the GeoJSON.

## Who owns each field

| Field | Owner |
|---|---|
| Geometry, names, descriptions of domains, sewers, merits | The reference KML (`docs/reference/maps/`), converted to GeoJSON by `apps/web/scripts/build_atlas_geojson.py`. Changed only by regenerating. |
| Coterie name | Coterie record (`coteries.name`), active status only |
| Coterie summary and link | The coterie's Chronicle Wiki page (`wiki_pages`, category `coteries`, status active/upcoming), found by title = coterie name |
| Coterie location | **Nobody yet.** No record ties a coterie to a domain or place. |

No second copy of coterie text is kept: a rename or an edit to the wiki page
shows on the map on the next request, and a coterie without a public wiki page
is not named on the map at all. The coterie sheet (members, ratings, notes,
Discord ids) is private and never enters the payload; the JSON is built from
explicit field allowlists.

## The coterie location gap

The `Coterie` model has `chasse`/`lien`/`portillon` domain *ratings* (V5
Domain traits), which are not places, and the wiki page body is free text.
Placing a coterie by guessing from either would be exactly what the issue
forbids. Giving coteries a real location needs a schema decision (for
example, a staff-set domain id per coterie, matching the GeoJSON feature ids
such as `domains-downtown`). That is a migration, so it is **out of this
slice**. The owner made it a follow-up: issue #546.

## What comes next

1. The coterie-to-domain link (#546); show coteries on their domain.
2. Haven pins: a player places, moves and removes a pin for a character they
   own. Visibility by default: the owner and staff only. Placing a pin grants
   no Haven dots or territory. Built; see the
   [addendum](#addendum-haven-pins-built).
3. Staff management of boundaries and layers, and publication controls.
4. Shared/coterie havens, once ownership and edit rights are defined.

## Issue #497 acceptance criteria: this slice

| Criterion | This slice |
|---|---|
| Reviewed design records decisions and initial scope | Met: this file |
| KML seed features render in their layers, provenance kept | Met |
| Coterie wiki updates reach the map; no orphans | Met: read per request |
| Player places/moves/removes an owned haven | Built in the haven-pins slice (addendum) |
| Visibility holds at the payload level | Met: logged-in only |
| Staff controls, shared havens | Staff may place, move and remove pins (haven-pins slice); boundary management and shared havens deferred |
| Audit entries, Sheets-mirror decision | Haven-pins slice: audited, pins not mirrored (addendum) |
| Entry-point tests; phone-width check | Tests met; phone width checked in the haven-pins slice (DOM test at 390 px, local e2e spec) |
| User/admin docs | Met: `docs/ATLAS.md` |

Issue #497 stays open after this slice.

## Addendum: haven pins (built)

Status: **approved and built, awaiting merge.** The owner answered all eight
questions below with the recommended option A on 30 December 2026
([#497](https://github.com/jkomg/mcbn-xp-tracker/issues/497)) and approved the
new `haven_pins` table. The text below is the proposal as it was reviewed; the
"As built" section after it records where the build differs. Where this file and
`docs/ATLAS.md` differ about what the atlas does, `docs/ATLAS.md` wins. Nothing
here ships before the Server Time go-live on 4 January 2027
([release notes](../RELEASE_2027-01-04_SERVER_TIME.md)) without the owner's say.

### As built

Differences and choices made while building, against the proposal below:

- **Cleanup on character delete is a model event, not a helper (option A
  became a listener).** `db.py` registers a SQLAlchemy `before_delete`
  listener on `DbCharacter` that deletes the character's pin in the same
  transaction, before the character row's DELETE. It covers all three app
  paths and any later ORM delete without each having to remember. A bulk
  `Query.delete()` or a Core delete statement on the roster table bypasses
  it, so a test scans `app/` for those. Raw SQL has no ORM events, so the three
  scripts clear pins themselves.
- **A fourth script was covered:** `apps/web/scripts/clear_roster.py` (it
  empties the roster) now deletes pins first in its `DELETE_ORDER`.
- **Scripts.** `generate-test-data.py --cleanup` deletes pins through their
  parent characters per prefix, before the `characters` delete. `seed-dev-turso.py`
  clears pins (clear-only; production pins are never copied) and stops the run
  if that clear fails for any reason other than the table not existing yet.
  `seed-local-db.py` clears local pins before replacing any character and stops
  the run if that fails.
- **Routes.** `POST /atlas/havens/<character_id>` places or moves (an upsert, so
  one pin per character), `DELETE /atlas/havens/<character_id>` removes, and
  `POST /atlas/havens/<character_id>/remove` is the form on the staff character
  page. CSRF is the `X-CSRFToken` header (JSON) or the form token. A player who
  does not own the character gets the same 404 as for a character that does not
  exist; an inactive character is 409 except that staff may remove its pin; a
  body over 4096 bytes is 413; a caller who is not signed in gets a JSON 401.
- **Staff preview is read-only.** While staff preview as a player (`view_as`,
  where `is_staff()` is false), writes are refused with 403. The proposal said
  staff cannot place, move or remove "as staff" in preview; refusing outright
  is the simpler reading and avoids a staff user editing a player's pin as that
  player.
- **Payload.** `/atlas/data.json` gains `havens`: `pins`, `places` (the
  viewer's own placeable characters), `bounds`, `can_write`, `staff` and
  `limits`. A viewer gets only their own active characters' pins; staff get all
  active characters' pins; nobody gets an inactive character's pin.
- **Validation.** `lat`/`lng` must be finite numbers (booleans, strings, `NaN`
  and infinity are refused) inside the GeoJSON extent plus 0.1 degrees. The
  label is required, at most 80 characters, with no control characters. The
  description is at most 300 characters; only a newline is allowed as a control
  character.
- **Audit.** `haven_placed`, `haven_moved`, `haven_removed`, with `details` the
  fixed word `placed`, `moved` or `removed`, actor the staff user or
  `player:<discord name>`, written with `stage_audit_row` in the same commit as
  the pin. All three are in `_character_action_types`, so a rename carries them.
- **Client.** A "Havens" layer (gold dots), a form in the side panel, and a
  toolbar button "Place a haven pin". Placement works only when the street map
  has loaded. The keyboard and phone alternative is "Use the map centre" plus
  typed latitude and longitude fields; removal is a two-press button; Escape
  cancels placing. Every server string is drawn with `textContent` or `.value`.
- **Staff character page.** `roster/detail.html` shows a "Remove haven pin"
  form only for an inactive character that has a pin, naming its label but not
  its coordinates or description.
- **Migration.** `c4e8a1d7b3f5_add_haven_pins_table.py`, down revision
  `b7d3f9a2c5e1`, guarded by a `sqlite_master` check, additive.

### What is already settled

- The first slice is read-only, and it is done (everything above).
- A pin's default visibility is the owner and staff only (see "What comes next").
- Placing a pin grants no Haven dots, territory, ownership or any other
  mechanical benefit. A pin is a note on a map.
- Pins belong to a character the player owns. Shared and coterie havens are not
  part of this proposal (see "Deferred").

### The eight questions

Six are from #497. Questions 7 and 8 were added after review, because staff
placing pins and staff removing a retired character's pin were left unclear.
Each one gives the options, the recommended one and a one-line reason. Every
answer is yours to change.

**1. Exact point or approximate?**
Options: A) the exact spot the player taps. B) A rounded spot.
Recommended: A.
Why: only the owner and staff can see a pin, so exact costs nothing in privacy.
If pins are ever shown to more people, rounding can be added then.

**2. Placed straight away, or staff approve first?**
Options: A) Placed immediately. B) Hidden until staff approve.
Recommended: A.
Why: only the owner and staff see it, staff can move or remove any pin, every
change is logged, and a note on a map has no game effect worth an approval queue.

**3. One pin per character, or several?**
Options: A) One pin, with a label and a short description. B) Several pins.
Recommended: A.
Why: smallest first step, and allowing several later is a small change.

**4. What happens to a retired character's pin?**
Options: A) Hidden on the map, in search and in the list for everyone, but
kept, so it returns if the character is made active again. B) Deleted when the
character is retired. C) Kept and shown to staff only.
Recommended: A.
Why: nothing is lost if a retirement is reversed, and no one sees a retired
character's haven. Question 8 covers whether staff can still remove it. Here
"retired" means the character is not active, which covers both retired and
deceased. Deleting a character for good will also delete its pin.

**5. Copy pins to the Google Sheets backup?**
Options: A) No. The pin itself stays out of Sheets. B) Copy pins to a new
Sheets tab like other game data.
Recommended: A.
Why: the pin stays out of Sheets, but a short who/when log line still goes
there. That line carries no coordinates, label or description (see "Audit
entries and the Sheets backup" below).

**6. May this be built, given it needs a new place in the database?**
Options: A) Yes: approve this design, so the work can be built and put up as a
code change. B) Not yet: leave pins out for now.
Recommended: A.
Why: a new place in the database changes the shared dev site as soon as the
code change is opened, and the rules say only you approve that. Nothing is
built until you answer, and not before the 4 January 2027 go-live in any case.

**7. May staff place a pin for a player?**
Options: A) Yes: staff can place, move and remove a pin on any active
character. B) Staff can only move or remove pins players have placed.
Recommended: A.
Why: staff already pass the ownership check on every character's pages, so A
needs no extra rule, and it lets staff help a player who cannot use the map.

**8. Can staff remove a retired character's pin?** (Please confirm.)
Options: A) Yes: staff can remove it, but not place or move it, from the staff
character page. B) No: nobody can touch it, and it goes only when the
character is deleted.
Recommended: A.
Why: a stale private pin would otherwise be stuck on the map data for good.
Under A the pin is still hidden from everyone, staff included, on the atlas; the
only way to reach it is the removal control on the character page.

### Sketch of the change, as reviewed with question 6

This is the sketch the owner approved; "As built" above lists where the build
differs.

**Table `haven_pins`** (one row per pin):

| Column | Type | Notes |
|---|---|---|
| `id` | integer, primary key | |
| `character_id` | integer, foreign key to `characters.id`, **unique**, not null | The key is the character's id, not its name, so `db_service.rename_character` has no pin row to update. Deleting a character must also delete its pin: see "Deleting a character" below, which covers three app code paths and three scripts, not one. |
| `lat`, `lng` | float, not null | Validated server-side: finite numbers, inside a bounding box around the atlas's own GeoJSON extent plus a margin, so a request cannot place a pin in another country or send `NaN`. |
| `label` | string (80), not null | Plain text only; the page renders it with `textContent`, as the rest of the atlas does. |
| `description` | string (300), default empty | Same rule. |
| `created_at`, `updated_at` | datetime | |

The migration is a hand-written, guarded create-table (check `sqlite_master`
for `haven_pins` first, as `f4c8b2e6a1d9` does for `wiki_sync_blocks`), because
`db.create_all()` runs before Alembic on every boot (`AGENTS.md`, "Database").
It is additive only, so the previous Cloud Run revision, which is still serving
while it runs, ignores the new table. Verify it on local SQLite only (the
production and dev databases are off limits to an agent):

1. **Fresh database.** `create_all()` builds the table, startup stamps the head
   revision, the migration never runs. Check the table has the unique key on
   `character_id` and matches the model.
2. **Existing database at the old head.** `create_all()` creates the table
   first, then `flask db upgrade` runs the migration, which finds the table and
   does nothing. Check the revision is recorded and no data changed.
3. **Upgrade twice.** The second run changes nothing and does not error.
4. **Table-absent branch.** Normal startup runs `create_all()` first, so checks
   1 to 3 can pass with a broken `op.create_table`. Add a test that never lets
   `create_all()` build the table: start from a database at the old head with no
   `haven_pins`, run the migration's `upgrade()` directly, and check the table,
   its unique key on `character_id` and its foreign key all exist and match the
   model.
5. **Partial completion.** On Turso, DDL is not transactional, and
   `a3c7d1e9f2b4` exists because a revision was recorded
   while its change may not have been committed. Test both states: table present but revision not recorded
   (upgrade must record it without erroring), and revision recorded but table
   missing (the next boot's `create_all()` must build it).

Aside, not changed here: `apps/web/migrations/README` ("Production
(Turso/libsql)") says schema changes must be applied by hand until libsql
supports Alembic. That looks stale: `entrypoint.sh` runs `flask db upgrade` on
every deploy. Worth a separate docs fix.

**Routes** (all under the atlas blueprint, none public):

- Place or move a pin, and remove it. The server derives the owner from the
  session and compares it with `characters.player_discord`; it never trusts a
  submitted character id or name. A player acting on another player's character
  gets a refusal and nothing changes. Staff may place, move or remove a pin for
  any character (recommended answer to question 7; `require_character_owner`
  already lets staff through for every character). If the answer is B, staff
  lose placement only. Nobody can place or move a pin for a retired
  character. Under the recommended answer to question 8, staff can remove one:
  the same remove route accepts a retired character when the caller is staff
  (not in player preview), and the control is a "remove haven pin" button on the
  staff character page (`roster.detail`), not on the atlas. Under B, that button
  does not exist.
- Every write is a POST or DELETE with the same CSRF protection as the other
  forms, and writes the pin row and its audit row in **one commit**
  (`DBService.stage_audit_row`, the pattern #549 used), so a failed audit leaves
  no unaudited pin.
- Audit actions: `haven_placed`, `haven_moved`, `haven_removed`, naming the
  character; staff actions name the staff user. They are written with
  `log_action` and never `sync_log_action`, so nothing mirrors the pin table
  (question 5), but see the next heading: that does not keep them out of Sheets.
- Add the three new action names to `_character_action_types` in
  `DBService.rename_character`. That list decides which audit rows follow a
  renamed character; without them, pin history stays under the old name.

**Audit entries and the Sheets backup.** `SheetsSyncWorker._reconcile_audit()`
(`sheets_sync.py`) appends every audit row missing from the sheet, with its full
details, and `DBService.get_all_audit_entries()` has no action filter. So a pin
audit row will reach Sheets whether or not `sync_log_action` is called. "No
mirror" therefore means no pin-table mirror, and this proposal accepts that
audit rows are replicated. The safe rule is an allowlist for what goes into a
pin audit row:

- Allowed: the action name, the character name, the staff or player user, and a
  fixed word for `details` (`placed`, `moved` or `removed`).
- Never: coordinates, label, description, or any text a player typed, in
  `details` or anywhere else in the row.

The pin table is the record of where a pin is; the audit row only says who did
what and when. Known limit: because the audit row holds no coordinates, a move
or removal cannot be undone from audit history. The old position is gone once
the pin moves or is removed. If the owner wants undo, that needs a separate,
staff-only history of positions, which this proposal does not include.

**Deleting a character.** A character row is hard-deleted on three paths in the
web app, and only one goes through `DBService.delete_character`. Three operational
scripts in `scripts/` delete, clear or replace character rows too (listed after
the three, with their own requirements):

1. `roster.py`, the staff "delete character" action, calls
   `db_service.delete_character`.
2. `api.py`, `DELETE /roster/character/<name>` (the bot's route), calls
   `db.session.delete(row)` itself.
3. `cc_admin.py`, `draft_delete` with "also delete the roster entry", calls
   `db.session.delete(roster_row)` itself.

Other deletions in the app are drafts, not roster rows:
`character_creator.py:548` (a player deleting their own draft) and
`roster.py:1191` (staff deleting a living sheet's draft). A search of the whole
repository (`scripts/`, `apps/`, `infra/`, `docs/`) for `DELETE FROM`,
`DROP TABLE` and `TRUNCATE` found no other deletion of a character row than the
three above and the scripts below, excluding tests and migrations. A second
search for `INSERT OR REPLACE`, `REPLACE INTO`, `ON CONFLICT` and `merge(` found
two more hits that touch characters, `seed-dev-turso.py:107` and
`seed-local-db.py:109`, both covered below. The build should repeat both
searches. Two scripts were read and need nothing:

- `scripts/restore-local-db.sh` restores a dump into a temporary file and moves
  it to a new `backup-<db>-<date>.sqlite`; it never touches `data/db.sqlite`, so
  pins stay with the characters they were dumped with.
- `apps/web/scripts/migrate_sheets_to_db.py` only adds characters that are not
  already there (it skips a name that exists) and never deletes, replaces or
  clears one, so it cannot attach a pin to a different character.

The app does not turn on
`PRAGMA foreign_keys`, so no database-level foreign key can be relied on to
refuse the delete or to cascade it. Changing only `delete_character` would leave
two paths that leave an **orphan pin**. Worse, SQLite can hand a deleted row's
integer id to the next character created, so an old private pin could end up on a
different character and be shown to that character's owner.

So the change must make all three paths clean up the pin, by one of:

- **A. One shared helper** (recommended): a single function that deletes a
  character's pin, called by all three paths in the same commit as the character
  delete. A fourth path added later has to call it too, so add a test that fails
  if a character row can be deleted with a pin left behind.
- **B. An ORM cascade** on the character-to-pin relationship, with the cascade
  shown by a test on each path. This must not rely on the database foreign key,
  for the reason above.

Either way, each of the three paths needs a route-level test, through the real
route: place a pin, delete the character, and check no pin row remains and that
a character created afterwards, including one that reuses the id, has no pin.
The bot route and the draft route also need their existing refusals (409 for
history, the active-character and name-confirmation checks) shown to leave the
pin alone.

**The three scripts.** None goes through the app, so none is covered by the
helper or the cascade above. They write raw SQL to a Turso or local SQLite
database, so the build must change them and test them without running them
against a real database (a SQLite stub standing in for the database call, in a
test of its own):

- `scripts/generate-test-data.py` `--cleanup` (`cleanup_db`) deletes rows whose
  `character_name` starts with a test prefix, from `CLEANUP_TABLES`
  (`character_drafts`, `xp_claims`, `spend_requests`, `characters`) through
  `turso_delete_prefixed`. `haven_pins` has no `character_name`, so it cannot
  join that loop as it is. Add a pins step that selects pins through their
  parent characters, for example `DELETE FROM haven_pins WHERE character_id IN
  (SELECT id FROM characters WHERE substr(character_name, 1, ?) = ?)`, and run
  it **before** the `characters` delete for each prefix; afterwards the parents
  are gone and the pins can no longer be found. Test: a pinned `ZZTest_`
  character and a pinned real one; after cleanup the first pin is gone, the
  second is untouched, and a later character that reuses an id has no pin.
- `scripts/seed-dev-turso.py` copies prod rows into dev with their ids. It
  clears dev by running `DELETE FROM` for each name in `TABLES` in reverse
  order, then copies the tables in order. Dev pins left behind would attach to
  whichever characters now have those ids. Add `haven_pins` to the clear, in the
  right place: `TABLES` lists `characters` first, so a table added **after**
  `characters` is cleared **before** it. Recommended: clear pins but do not copy
  production pins into dev, since they are private and dev has no need of them
  (a clear-only list beside `TABLES`). Also note that the clear loop prints and
  carries on if a delete fails ("may not exist yet, continuing"), so a failed
  pins clear would be silent: once the table exists, a failure to clear it must
  stop the run. Test: dev with a pin, run the clear and copy against stubs, and
  check no pin row remains. Its copy step also uses `INSERT OR REPLACE`, which
  is harmless only because the clear ran first; a failed clear is exactly the
  case the stop rule above is for.
- `scripts/seed-local-db.py` copies production rows into the local
  `apps/web/data/db.sqlite` with their ids, for `characters`, `play_periods`,
  `xp_claims`, `spend_requests` and `ledger_entries`. It does not clear anything
  first: `seed_table` runs `INSERT OR REPLACE` for each row (line 109), over a
  plain `sqlite3` connection, where foreign keys are not enforced. A local pin
  on character id 1 therefore survives and attaches to whichever character the
  import puts at id 1. `characters.character_name` is also unique, so a replace
  can delete a local character that has the same name under a different id, and
  its pin is orphaned. Requirement: before the `characters` step, delete every
  local pin whose character is about to be replaced (simplest and safest: clear
  `haven_pins` entirely, since local pins are not production data), and **stop
  the run before replacing any character if that clear fails**; do not print and
  continue as the other scripts do. If the table does not exist yet (an older
  local database), skip the clear. Test: a local database with a pin on id 1,
  an import that puts a different character at id 1, and a second case with the
  same name at a different id; afterwards no pin is attached to a character it
  was not placed for, and a forced failure of the pin clear leaves the
  characters untouched.

**Payload and visibility.** `/atlas/data.json` is already login-gated, built
from explicit field allowlists, and sent `private, no-store` with
`Vary: Cookie`. Today `data()` and `_visible_coteries()` in
`apps/web/app/blueprints/atlas.py` take no viewer; the payload builder can be
made to take the viewer into account, and doing so is part of this proposal.
(Rounding, if pins are ever widened under question 1, would go in the same
place.) Pins join the payload as a per-viewer layer:

- A viewer receives only their own characters' pins; staff receive all of them
  (a retired character's pin is left off the map, search and list for everyone,
  question 4; question 8 only decides whether staff can remove it from the
  character page).
- A pin's coordinates, label and description reach only a viewer allowed to see
  that pin: its owner, and staff. Those viewers get the pin on the map, its name in
  the list view, and its description in the detail panel and in search
  (`renderList` in `atlas.js` shows names only; the description is in the detail
  panel and is matched by search). Any other viewer gets none of it, in any response and not in the page HTML. Search
  and the list are built from the same per-viewer payload, so they cannot
  disagree with the map or leak what the map hides.
- The layer list stays the same for everyone. A viewer with no pins sees an
  empty "Havens" layer, not a missing one, so the layer's presence says nothing
  about who has a pin.

**Phone and keyboard.** Placement needs a tap-to-place gesture on the map, and a
way to move a pin that does not depend on dragging (for example a "move here"
button after tapping a spot) plus keyboard access. The existing list view stays
the text alternative for reading; the design review should decide what the text
alternative for placing is. Placement should be disabled, with a clear note,
when no street map is available (the tiles failed to load, so the map is the
plain dark background): placing a pin on a blank background would be guesswork.

### Tests the change should carry

Through the real routes, not helpers (`AGENTS.md`, "Verify, don't assert"):

- Ownership: another player submitting a character's id cannot place, move or
  remove its pin; staff can place, move and remove one (or, if question 7 is
  answered B, move and remove only).
- Visibility: another player's response, and the signed-out response, contain
  no pin coordinates, labels or descriptions anywhere in the JSON or the page.
- Retirement: a retired or deceased character's pin is absent from every
  payload, present in the table, and back when the character is active again.
- One pin per character: a second placement moves the existing pin.
- Audit: each write has its entry, in the same commit as the pin, and the entry
  contains no coordinates, label or description, including after a run of the
  Sheets audit reconcile against a fake sheet.
- Rejected writes: a refused request (another player's character, a retired
  character, a bad value, a missing login) returns an error that contains no pin
  data, not even the existing pin's coordinates or label.
- Staff preview: while staff are previewing as a player (`view_as`, where
  `is_staff()` is false), the map shows only that player's pins, and staff
  cannot place, move or remove as staff.
- Retired characters: nobody can place or move a pin for a retired or deceased
  character, and no response shows it, except the staff remove control under
  answer A of question 8. Then test the answer to question 8: under
  A, staff can remove it through the character-page control and a player
  cannot; under B, nobody can and the control is absent.
- Rename: after renaming a character, its pin is still there and its pin audit
  entries follow the new name.
- Character delete: the route-level tests for all three app deletion paths, and
  the three script tests, above.
- Migration: the five checks under the table, including the table-absent one run directly.
- Bounds and text: out-of-range, `NaN` and over-long values are refused with
  nothing stored; markup in a label is shown as text.
- A fixture built by placing a pin through the route, not by inserting a row.
- Phone width: a manual check, as for the rest of the atlas.

### Deferred, and not part of this proposal

- Shared or coterie havens, until ownership and edit rights are defined.
- The coterie-to-domain link (#546), which is a separate migration.
- Staff management of boundaries and layers, and publication controls.
- A wider audience for pins (other coterie members, all players). That is a
  visibility decision for the owner and would reopen question 1.

### Acceptance criteria this would close

From #497, as the approved proposal is built:

| Criterion | Closed by |
|---|---|
| A player can place, move and remove an owned character's haven; another player cannot edit it by submitting that character's id | Routes and ownership tests above |
| Visibility holds at the API and payload level, including coordinates, search results and details | Per-viewer payload and visibility tests |
| Writes have audit entries and an explicit Sheets-mirror decision | Audit in the same commit with an allowlisted `details`; question 5 |
| Entry-point tests cover ownership, visibility and updates; phone width is checked | Tests above plus a manual phone-width check |
| User and admin documentation explains placement and visibility | `docs/ATLAS.md`, written with the change |

Issue #497 stays open after the addendum. The remaining criteria (staff
controls, shared havens) are in "Deferred".
