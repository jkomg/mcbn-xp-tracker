import * as fs from "fs"
import * as path from "path"
import type { Plugin } from "vite"
import { buildLoresheetCatalog } from "../data/loresheetCatalog"
import { LORESHEETS } from "../data/Loresheets"
import { buildMeritCatalog } from "../data/meritCatalog"

/** Where Flask's CC admin reads the catalogue from (copied in by the Dockerfile). */
export const DEFAULT_LORESHEET_CATALOG_PATH = path.resolve(
    __dirname,
    "../../../web/app/static/character-app/loresheet-catalog.json"
)

export const LORESHEET_CATALOG_PLUGIN_NAME = "loresheet-catalog"

/** Written beside the loresheet catalogue; read by apps/web cc_admin (merit and flaw restrictions). */
export const MERIT_CATALOG_FILE = "merit-flaw-catalog.json"

/**
 * Writes the catalogue to `outPath`. Used by the build plugin below and by
 * `npm run catalog` (scripts/write-loresheet-catalog.ts), which CI's web job
 * runs so the server's tests read the real catalogue without a full build.
 */
export function writeLoresheetCatalog(outPath: string = DEFAULT_LORESHEET_CATALOG_PATH): number {
    const entries = buildLoresheetCatalog(LORESHEETS)
    // Serialise before touching the file, so a failure leaves any
    // previous catalogue in place rather than an empty one.
    const json = JSON.stringify(entries, null, 2)
    const meritEntries = buildMeritCatalog()
    const meritJson = JSON.stringify(meritEntries, null, 2)
    fs.mkdirSync(path.dirname(outPath), { recursive: true })
    fs.writeFileSync(outPath, json)
    console.log(`[loresheet-catalog] Wrote ${entries.length} entries to ${path.basename(outPath)}`)
    // The merit and flaw list staff restrictions are set against (#485), beside it.
    const meritPath = path.join(path.dirname(outPath), MERIT_CATALOG_FILE)
    fs.writeFileSync(meritPath, meritJson)
    console.log(`[loresheet-catalog] Wrote ${meritEntries.length} entries to ${MERIT_CATALOG_FILE}`)
    return entries.length
}

/**
 * Emits loresheet-catalog.json at the end of the build so Flask's CC admin can
 * read loresheet names, clan restrictions and dot names without the TypeScript
 * source. It used to pull id/name/source out of Loresheets.ts with a regex,
 * which could not see restrictions; it now serialises LORESHEETS itself.
 */
export function loresheetCatalogPlugin(outPath: string = DEFAULT_LORESHEET_CATALOG_PATH): Plugin {
    return {
        name: LORESHEET_CATALOG_PLUGIN_NAME,
        // Builds only: a dev server or vite-node also calls closeBundle when it
        // shuts down, which would rewrite the file each time.
        apply: "build",
        closeBundle() {
            try {
                writeLoresheetCatalog(outPath)
            } catch (e) {
                // Fail the build: the web app works out what loresheet dots
                // grant from this file (#479), so an image without it would
                // refuse every loresheet character's submission.
                console.error("[loresheet-catalog] Failed to generate catalog:", e)
                throw e
            }
        },
    }
}
