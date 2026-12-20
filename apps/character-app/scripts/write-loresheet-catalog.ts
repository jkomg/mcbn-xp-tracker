/**
 * Writes apps/web/app/static/character-app/loresheet-catalog.json without a
 * full `vite build`. CI's web job runs this (`npm run catalog`) so the
 * server's loresheet tests read the real catalogue instead of skipping.
 */
import { writeLoresheetCatalog } from "../src/vite/loresheetCatalogPlugin"

writeLoresheetCatalog()
