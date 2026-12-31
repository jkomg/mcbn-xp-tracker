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

There is no in-app editor for the map's own layers yet. Design and next steps:
[design/ATLAS.md](design/ATLAS.md).

## Haven pins

A haven pin marks where one of your characters' havens is. It is a note on a
map and nothing more: it grants no Haven dots, territory or any other game
benefit.

**Who sees a pin.** Only you (the character's player) and staff. Nobody else
gets its position, label or description in the map, the search, the list or any
response from the server.

**Placing, moving and removing (players).**

1. Open the atlas, turn on the **Havens** layer if it is off, and press
   **Place a haven pin** above the map (or choose one of your characters in the
   Haven pin panel).
2. Tap or click the map where the haven is. On a phone, or without a mouse, use
   **Use the map centre** (pan the map first) or type the latitude and longitude.
3. Give it a label (required, up to 80 characters) and, if you like, a short
   description (up to 300). Press **Save pin**. It is placed at once; there is no
   approval step.
4. To move or edit it, select the pin (map or list) and press **Move or edit this
   pin**. To remove it, press **Remove pin** twice (the second press confirms).

Each character has at most one pin; saving again moves it. Placing needs the
street map: if the map tiles did not load, or the browser has no map, the panel
says placing is unavailable (the list and search still work). A pin that is already
placed keeps its spot, so its label and description can still be edited and saved then.
The map only accepts positions inside the Nashville area the atlas covers.

**Retired and deceased characters.** A character who is not active has no pin
on the map, in search or in the list, for anyone, staff included. The pin is kept,
and comes back if the character is made active again. Nobody can place or move
a pin for an inactive character.

**Staff.** Staff can place, move and remove a pin for any active character (pick the character in the panel). For a retired or deceased
character, staff can only remove the pin, from the **Remove haven pin** form on
the staff character page; the form names the pin by its label and shows nothing
else about it. While previewing as a player, staff cannot change pins.
Deleting a character for good deletes its pin.

**Records.** Every placement, move and removal writes an audit entry
(`haven_placed`, `haven_moved`, `haven_removed`) saying who and when, with no
position, label or description. Pins themselves are not copied to the Google
Sheets backup; the audit entries are, as every audit entry is, which is why they
carry no pin data. Because of that, a move or removal cannot be undone from the
history: the old position is not kept.

**For admins and developers.** The table is `haven_pins` (one row per character,
unique on `character_id`; migration `c4e8a1d7b3f5`). Pins ride in
`/atlas/data.json` under `havens`, built per viewer in
`app/atlas_havens.py`. Routes: `POST` and `DELETE /atlas/havens/<character_id>`
and `POST /atlas/havens/<character_id>/remove` (staff character page). A pin
is deleted with its character by a model event in `app/db.py`; raw SQL that deletes
characters must delete pins itself (the seed and cleanup scripts do). Design and
the decisions behind this: [design/ATLAS.md](design/ATLAS.md#addendum-haven-pins-built).
