/**
 * Writes apps/web/app/static/character-app/discipline-power-catalog.json without
 * a full `vite build`; `npm run catalog` runs it after the loresheet catalogue.
 */
import { writeDisciplinePowerCatalog } from "../src/vite/disciplinePowerCatalogPlugin"

await writeDisciplinePowerCatalog()
