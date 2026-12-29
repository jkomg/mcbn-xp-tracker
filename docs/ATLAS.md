# Atlas — where the map's information comes from

The atlas is at `/atlas/` (the map icon in the player header, "Atlas" in the
staff sidebar). It needs a Discord sign-in; there is no public version.

## What you see

- **Domains, The Sewers, Domain Merits** — drawn from a checked-in GeoJSON
  file, `apps/web/app/atlas_data/mcbn-domains-and-merits.geojson`. Names and
  descriptions are the original map author's text. Domain boundaries are
  approximate.
- **Coteries** — active coteries that already have a public Chronicle Wiki
  page. Each links to that page and shows the page's own summary. Coteries are
  **not placed on the map**: nothing in the coterie records says where one is
  (follow-up #546). The coterie page links here ("Atlas"); placing a coterie
  on the map waits on #546.
- Toggle each layer, search by name or description, show one kind of merit
  with the chips above the map, or use the list instead of the map. Domains
  have their own colour and name on the map; merit pins take their domain's
  colour (small dots zoomed out, the merit type's icon zoomed in); the sewers
  are dashed lines.
- The map is [MapLibre GL JS](https://maplibre.org) 5.24.1 drawing
  [OpenFreeMap](https://openfreemap.org) vector tiles
  (`https://tiles.openfreemap.org/planet`, free, no key). The attribution
  "OpenFreeMap © OpenMapTiles Data from OpenStreetMap" is always shown. Nothing
  needs configuring: there is no key and no environment variable. MapLibre, the
  merit icons and the label fonts are vendored in `apps/web/app/static/vendor/`
  (see its README for versions and licences); the only request the map makes to
  another host is for tiles, from the viewer's browser.
- If the tiles fail to load (the host is down or blocked), the domains, sewers,
  merits and their labels still draw on a plain dark background, with a "street
  map could not be loaded" notice above the map. If the browser has no WebGL
  (or the map library did not load), no map is drawn, a notice says so, and the
  search, chips, layer toggles and list still work. Both notices sit above the
  map, which on a phone is above the panel.
- The app sends no Content-Security-Policy. If one is ever added to `/atlas/`,
  MapLibre needs `worker-src blob:`, `img-src data: blob:`,
  `connect-src https://tiles.openfreemap.org` and script from this site
  ([design record](design/ATLAS.md)); a test enforces this for the atlas.

## What it never shows

Coterie members, domain ratings, staff notes, Discord ids or channels. Only
the coterie name, its wiki summary and its wiki link leave the server.

## How the information is updated

| To change | Do this |
|---|---|
| A coterie's name, summary or page | Change the coterie or its wiki page as usual. The atlas reads them on each request. |
| Domains, sewers, merits | Replace the KML in `docs/reference/maps/`, update its SHA-256 in that folder's README, then from `apps/web` run `python scripts/build_atlas_geojson.py` and commit the KML, README and GeoJSON together. A test fails if the GeoJSON no longer matches the KML. |

There is no in-app editor yet. Design and next steps:
[design/ATLAS.md](design/ATLAS.md).

Haven pins (a player marking where a character's haven is) do not exist yet.
A design proposal with recommended answers to the open questions is in the
[addendum to the design record](design/ATLAS.md#addendum-haven-pins-proposal);
it needs the owner's approval, including a database change, before anything is
built.
