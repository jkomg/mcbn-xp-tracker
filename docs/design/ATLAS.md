# Atlas design record (#497)

Status: first slice, read-only. Issue:
[#497](https://github.com/jkomg/mcbn-xp-tracker/issues/497).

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
slice** and is an open owner question.

## What comes next

1. Decide the coterie-to-domain link (above); show coteries on their domain.
2. Haven pins: a player places, moves and removes a pin for a character they
   own. Visibility by default: the owner and staff only. Placing a pin grants
   no Haven dots or territory. Needs a table, an audit entry, and an explicit
   Sheets-mirror decision.
3. Staff management of boundaries and layers, and publication controls.
4. Shared/coterie havens, once ownership and edit rights are defined.
