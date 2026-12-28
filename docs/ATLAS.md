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
- Toggle each layer, search by name, or use the list instead of the map. If
  the basemap fails to load, the shapes and the list still work.
- The basemap is © OpenStreetMap contributors © CARTO. It needs the
  `CARTO_BASEMAP_KEY` environment variable. Without it the atlas draws no
  street map, only the shapes on a dark background, with a "Street map
  unavailable" note. Production and dev each need the variable bound in the
  deploy workflows (the owner does this; see `docs/ENV_AND_SECRETS.md`).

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
