# MCbN map reference

Two files feed the atlas. `apps/web/scripts/build_atlas_geojson.py` combines them
into `apps/web/app/atlas_data/mcbn-domains-and-merits.geojson`, which is what the
atlas serves. Neither file is served or imported by the application itself.

## `mcbn-domains-and-merits.kml`: names, descriptions, merits, sewers

The original, unmodified user-supplied **Music City by Night Domains and Merits
(3).kml**, titled **Music City by Night: Domains and Merits**. **Never edit it**;
a test pins its checksum.

Preserved for [issue #497](https://github.com/jkomg/mcbn-xp-tracker/issues/497),
the proposed wiki-linked atlas and player haven placement feature.

The file contains 59 placemarks in three folders:

- Domains: 9
- The Sewers: 6
- Domain Merits: 44

The geometries comprise 9 polygons, 47 points and 3 lines. Coordinates,
descriptions and styles are preserved. The nine hand-drawn polygons are no
longer used for the map: the borders file below replaces their geometry (names,
descriptions and styles still come from the KML). Review the content and
visibility policy before using it as live atlas data; inclusion does not
establish current canon, player visibility or authority to change game mechanics.

Original SHA-256: `1691631ccd72958e1fb03f90f351e366957677d90ffbaff0afef6bf1b7bb9511`

## `mcbn-domain-borders.geojson`: the nine domain outlines (#639)

The owner-approved redrawn domain borders, one `Polygon` per domain, matched to
the KML's domains by `name`. The build script replaces ONLY the geometry of the
nine domain features with these; a rebuild cannot restore the KML's old lines.

- **Source of the lines: OpenStreetMap.** They follow OpenStreetMap roads
  (interstates, Charlotte Avenue, Page Road, Bell Road and others), the
  Cumberland and Stones rivers, rail lines and the Davidson County boundary.
  The data is **© OpenStreetMap contributors, available under the Open
  Database Licence (ODbL) 1.0**: <https://www.openstreetmap.org/copyright>.
  Keep that credit with the file and on the map (the atlas always shows
  "OpenStreetMap" in its attribution line).
- **Full detail**: this file is not simplified (about 3,300 vertices). The build
  script simplifies it as one shared topology when it builds the served file
  (see the script's docstring), so neighbours keep identical edges.
- **Edits to the owner's approved draft** (the only three; everything else is
  the draft as approved):
  1. The jagged Midtown / West Nashville line near Belle Meade (from the
     I-440 / Harding Pike diagonal near 36.132 N down to Harding Place, and the
     hook at the Belle Meade place node) is replaced by a smooth curve. It runs
     down the east edge of the old staircase. About 0.8 km² moves from Midtown
     to West Nashville. Belle Meade, its country club and Saint Thomas West stay
     in West Nashville (Saint Thomas West now has about 840 m of room; the
     draft had 230 m), and Green Hills and Forest Hills stay in Midtown.
  2. A 12 m hook at the west end of the wedge on North Nashville's north-west
     edge, and
  3. a 32 m stub at the wedge's apex, are removed.
- Every named place and merit pin the owner checked sits in the right domain; the
  tests in `apps/web/tests/test_atlas_borders.py` keep it that way.

SHA-256: `0c36dc68ed651468ae14ce9d2e6b286a2ae4149e99f2c51190b1953cbe698cff`

To change a border: edit this file, update the checksum here, run
`python scripts/build_atlas_geojson.py` from `apps/web`, and commit the three files
together.
