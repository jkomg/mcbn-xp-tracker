# Vendored third-party files

Nothing here is loaded from a CDN by the atlas. Each directory keeps its licence.

| Directory | What | Version | Licence |
|---|---|---|---|
| `maplibre-gl/` | MapLibre GL JS (`dist/maplibre-gl.js` with its source-map comment removed, `dist/maplibre-gl.css`) | 5.24.1 (npm `maplibre-gl`) | BSD-3-Clause (`LICENSE`, which also lists bundled third-party notices) |
| `bootstrap-icons/` | The 19 merit-type glyphs the atlas draws on its map (`icons/*.svg` from the npm package, unmodified) | 1.13.2 (npm `bootstrap-icons`) | MIT (`LICENSE`) |
| `noto-sans-glyphs/` | Map label glyphs as served by OpenFreeMap: Basic Latin and Latin-1 (`0-255.pbf`) for Noto Sans Regular and Bold, and General Punctuation (`8192-8447.pbf`) for Regular. Any other range the map asks for 404s and MapLibre draws that character with the browser's own font. Fetched from `https://tiles.openfreemap.org/fonts/` | OpenFreeMap build of 2026-12-29 | SIL Open Font License 1.1 (`LICENSE`) |

To update MapLibre: `npm pack maplibre-gl@<version>` in an empty directory, copy
`package/dist/maplibre-gl.js`, `maplibre-gl.css` and `package/LICENSE.txt`, delete the
trailing `//# sourceMappingURL=` line from the JS, and change the version here and in
`docs/ATLAS.md`.

Leaflet was removed when the atlas moved to MapLibre (#627).
