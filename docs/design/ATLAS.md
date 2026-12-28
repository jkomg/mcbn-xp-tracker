# Atlas design record (#497)

Status: first slice, read-only. Haven pins are a **proposal**, not
built or approved: see [Addendum: haven pins](#addendum-haven-pins-proposal).
Issue: [#497](https://github.com/jkomg/mcbn-xp-tracker/issues/497).

## Decisions (owner, binding for this slice)

- **Scope.** A read-only, layered map of domains and coteries, linked to the
  wiki. No haven placement, no editing, no staff boundary management.
- **Basemap.** CARTO dark raster tiles
  (`basemaps.cartocdn.com/rastertiles/dark_all/{z}/{x}/{y}.png?key=...`),
  shown with the attribution "© OpenStreetMap contributors © CARTO". The key
  comes from `CARTO_BASEMAP_KEY` (Flask config). If it is unset or empty no
  tile layer is added and no CARTO request is made (keyless tiles only return
  an "API KEY REQUIRED" watermark): the shapes show on a dark background with
  a "Street map unavailable" note. The key is passed in the login-gated page
  (a `data-tile-url` attribute), never in `/atlas/data.json`. A browser tile
  key is necessarily visible to signed-in users' browsers, so the owner should
  restrict it to the site's domains in the CARTO dashboard. Production and dev
  need the variable bound in the deploy workflows (owner's job). Tiles are the
  only external request the map makes; if they fail at runtime a notice says
  so and the shapes and list still work.
- **Visibility.** Logged-in players only, enforced server-side on the page and
  on the JSON. A logged-out visitor is redirected to login from `/atlas/` and
  gets `401` (no body data) from `/atlas/data.json`. Responses are
  `private, no-store`, `Vary: Cookie`.
- **Leaflet 1.9.4** is vendored under `app/static/vendor/leaflet/` (BSD-2,
  licence included). The app sets no Content-Security-Policy, so no header
  needed changing; if one is added later it must allow
  `img-src https://basemaps.cartocdn.com` and nothing broader for the map.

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
   no Haven dots or territory. Needs a table, an audit entry, and an explicit
   Sheets-mirror decision. The proposed answers are in the
   [addendum](#addendum-haven-pins-proposal).
3. Staff management of boundaries and layers, and publication controls.
4. Shared/coterie havens, once ownership and edit rights are defined.

## Issue #497 acceptance criteria: this slice

| Criterion | This slice |
|---|---|
| Reviewed design records decisions and initial scope | Met: this file |
| KML seed features render in their layers, provenance kept | Met |
| Coterie wiki updates reach the map; no orphans | Met: read per request |
| Player places/moves/removes an owned haven | Deferred: next slice |
| Visibility holds at the payload level | Met: logged-in only |
| Staff controls, shared havens | Deferred |
| Audit entries, Sheets-mirror decision | Deferred: no writes yet |
| Entry-point tests; phone-width check | Tests met; phone width is a manual check on dev |
| User/admin docs | Met: `docs/ATLAS.md` |

Issue #497 stays open after this slice.

## Addendum: haven pins (proposal)

Status: **proposed, docs only.** No code, table or migration exists, and nothing
here is approved. It exists so the owner can answer the open questions on
[#497](https://github.com/jkomg/mcbn-xp-tracker/issues/497) in one pass. Each
answer below is a recommended default, not a decision. Where this file and
`docs/ATLAS.md` describe what the atlas does today, they win: haven pins do not
exist yet.

### What is already settled

- The first slice is read-only, and it is done (everything above).
- A pin's default visibility is the owner and staff only (see "What comes next").
- Placing a pin grants no Haven dots, territory, ownership or any other
  mechanical benefit. A pin is a note on a map.
- Pins belong to a character the player owns. Shared and coterie havens are not
  part of this proposal (see "Deferred").

### The six open questions

| # | Question | Recommended default | Why |
|---|---|---|---|
| 1 | Exact point or approximate? | **Exact point** (latitude and longitude as placed). | Only the owner and staff can see a pin, so an exact point costs nothing in privacy, and approximation would be extra work nobody has asked for. The payload builder takes the viewer into account, so rounding or snapping can be added for a wider audience later without a schema change. If the visibility default is ever widened, revisit this first. |
| 2 | Placed immediately, or staff-approved first? | **Immediate.** | The pin is visible only to its owner and staff, staff can move or remove any pin, and every write is audited. An approval queue adds a state machine for a note that carries no mechanical effect. |
| 3 | One pin per character, or several? | **One per character**, with a label and an optional description. | Smallest first slice. It is enforced by a unique constraint on the character, so allowing several later is a migration that drops the constraint, not a redesign. |
| 4 | A retired character's pin? | **Hidden from the map and every payload, but kept in the table.** It reappears if staff set the character active again. | Nothing is lost if a retirement is reversed, and a retired character's haven is not shown to anyone, the owner included. "Retired" means the character record is not active (`characters.active` false: status `retired` or `deceased`). A hard delete of a character removes its pin. |
| 5 | Mirrored to the Google Sheets backup? | **No mirror.** Log-only. | Sheets is a best-effort backup of game data, and a map marker is not game data. This is the repository's "log-only" pattern (the blanking routes use it too), so the audit entry is written with `log_action` and no `sync_log_action`. The reason belongs in the code comment when the route is written, since silence reads as an oversight. |
| 6 | Schema approval? | **Needs the owner's approval before any pull request.** | It needs a new table and an Alembic migration. `AGENTS.md` ("Ask before doing these") and `.paddock/RULES.md` reserve schema changes for the owner: a branch that adds a migration or changes `apps/web/app/db.py` may be pushed but gets no PR until the owner approves in `needs-owner`, because every CI pass on an open PR redeploys the shared dev site and runs `flask db upgrade` against the dev database. |

### Sketch of the change, to be reviewed with question 6

This is a sketch for the owner to approve or reject, not a specification.

**Table `haven_pins`** (one row per pin):

| Column | Type | Notes |
|---|---|---|
| `id` | integer, primary key | |
| `character_id` | integer, foreign key to `characters.id`, **unique**, not null | The key is the character's id, not its name, so `db_service.rename_character` needs no new entry (its list holds only tables keyed by name). `delete_character` must remove the pin, because that method deletes the character row directly: check this when building it, as an existing foreign key does not do it by itself. |
| `lat`, `lng` | float, not null | Validated server-side: finite numbers, inside a bounding box around the atlas's own GeoJSON extent plus a margin, so a request cannot place a pin in another country or send `NaN`. |
| `label` | string (80), not null | Plain text only; the page renders it with `textContent`, as the rest of the atlas does. |
| `description` | string (300), default empty | Same rule. |
| `created_at`, `updated_at` | datetime | |

The migration needs a hand-written table-exists guard: `db.create_all()` runs
before Alembic's autogenerate diff, so against a fresh database the generated
body is empty (`AGENTS.md`, "Database"). It must also be an additive-only,
backwards-compatible step, because the previous Cloud Run revision is still
serving while it runs.

**Routes** (all under the atlas blueprint, none public):

- Place or move a pin, and remove it. The server derives the owner from the
  session and compares it with `characters.player_discord`; it never trusts a
  submitted character id or name. A player acting on another player's character
  gets a refusal and nothing changes. Staff may move or remove any pin.
  Retired characters cannot have a pin placed.
- Every write is a POST or DELETE with the same CSRF protection as the other
  forms, and writes the pin row and its audit row in **one commit**
  (`DBService.stage_audit_row`, the pattern #549 used), so a failed audit leaves
  no unaudited pin.
- Audit actions: `haven_placed`, `haven_moved`, `haven_removed`, naming the
  character; staff actions name the staff user. Log-only (question 5).

**Payload and visibility.** `/atlas/data.json` is already login-gated, built
from explicit field allowlists, and sent `private, no-store` with
`Vary: Cookie`. Pins join it as a per-viewer layer:

- A viewer receives only their own characters' pins; staff receive all of them
  (retired characters excluded for everyone, question 4).
- A pin's coordinates, label and description appear nowhere else: not in search
  results, not in the list view's text, not in the page HTML, and not in any
  response for another viewer. Search and the list are built from the same
  per-viewer payload so they cannot disagree with the map.
- The layer list stays the same for everyone. A viewer with no pins sees an
  empty "Havens" layer, not a missing one, so the layer's presence says nothing
  about who has a pin.

**Phone and keyboard.** Placement needs a tap-to-place gesture on the map, and a
way to move a pin that does not depend on dragging (for example a "move here"
button after tapping a spot) plus keyboard access. The existing list view stays
the text alternative for reading; the design review should decide what the text
alternative for placing is. Placement should be disabled, with a clear note,
when no street map is available (`CARTO_BASEMAP_KEY` unset): placing a pin on a
blank dark background would be guesswork.

### Tests the change should carry

Through the real routes, not helpers (`AGENTS.md`, "Verify, don't assert"):

- Ownership: another player submitting a character's id cannot place, move or
  remove its pin; staff can.
- Visibility: another player's response, and the signed-out response, contain
  no pin coordinates, labels or descriptions anywhere in the JSON or the page.
- Retirement: a retired or deceased character's pin is absent from every
  payload, present in the table, and back when the character is active again.
- One pin per character: a second placement moves the existing pin.
- Audit: each write has its entry, in the same commit as the pin.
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

From #497, only if the proposal is approved and built:

| Criterion | Closed by |
|---|---|
| A player can place, move and remove an owned character's haven; another player cannot edit it by submitting that character's id | Routes and ownership tests above |
| Visibility holds at the API and payload level, including coordinates, search results and details | Per-viewer payload and visibility tests |
| Writes have audit entries and an explicit Sheets-mirror decision | Audit in the same commit; question 5 |
| Entry-point tests cover ownership, visibility and updates; phone width is checked | Tests above plus a manual phone-width check |
| User and admin documentation explains placement and visibility | `docs/ATLAS.md`, written with the change |

Issue #497 stays open after the addendum. The remaining criteria (staff
controls, shared havens) are in "Deferred".
