import * as fs from "fs"
import * as path from "path"
import { createServer, type Plugin } from "vite"
import type { DisciplinePowerCatalogEntry } from "../data/disciplinePowerCatalog"

/** Written beside the loresheet catalogue; read by apps/web cc_ingrained_powers (#530). */
export const DISCIPLINE_POWER_CATALOG_FILE = "discipline-power-catalog.json"

export const DEFAULT_DISCIPLINE_POWER_CATALOG_PATH = path.resolve(
    __dirname,
    "../../../web/app/static/character-app",
    DISCIPLINE_POWER_CATALOG_FILE
)

export const DISCIPLINE_POWER_CATALOG_PLUGIN_NAME = "discipline-power-catalog"

const APP_ROOT = path.resolve(__dirname, "../..")

/**
 * Writes the Discipline power catalogue to `outPath`.
 *
 * Disciplines.ts imports the Discipline logos as SVGs, which the config loader
 * (esbuild) cannot bundle, so unlike the other catalogues this module cannot be
 * imported by the code vite.config.ts pulls in. It is loaded through a throwaway
 * vite server instead, which treats the SVGs as the assets they are.
 */
export async function writeDisciplinePowerCatalog(
    outPath: string = DEFAULT_DISCIPLINE_POWER_CATALOG_PATH
): Promise<number> {
    const server = await createServer({
        root: APP_ROOT,
        configFile: false,
        appType: "custom",
        logLevel: "silent",
        server: { middlewareMode: true, hmr: false, watch: null }
    })
    try {
        const mod = await server.ssrLoadModule("/src/data/disciplinePowerCatalog.ts")
        const entries = (mod.buildDisciplinePowerCatalog as () => DisciplinePowerCatalogEntry[])()
        // Serialise before touching the file, so a failure leaves the old one in place.
        const json = JSON.stringify(entries, null, 2)
        fs.mkdirSync(path.dirname(outPath), { recursive: true })
        fs.writeFileSync(outPath, json)
        console.log(`[discipline-power-catalog] Wrote ${entries.length} entries to ${path.basename(outPath)}`)
        return entries.length
    } finally {
        await server.close()
    }
}

/** Emits discipline-power-catalog.json at the end of a build. Fails the build if it cannot,
 * since the web app refuses Ingrained Discipline power purchases it cannot check. */
export function disciplinePowerCatalogPlugin(outPath: string = DEFAULT_DISCIPLINE_POWER_CATALOG_PATH): Plugin {
    return {
        name: DISCIPLINE_POWER_CATALOG_PLUGIN_NAME,
        apply: "build",
        async closeBundle() {
            try {
                await writeDisciplinePowerCatalog(outPath)
            } catch (e) {
                console.error("[discipline-power-catalog] Failed to generate catalog:", e)
                throw e
            }
        }
    }
}
