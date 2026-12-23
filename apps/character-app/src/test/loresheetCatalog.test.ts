// @vitest-environment node
// Node, not jsdom: this loads vite.config.ts, and esbuild refuses jsdom.
import * as fs from "fs"
import * as os from "os"
import * as path from "path"
import { afterEach, describe, expect, it } from "vitest"
import {
    DEFAULT_LORESHEET_CATALOG_PATH,
    LORESHEET_CATALOG_PLUGIN_NAME,
    loresheetCatalogPlugin,
} from "~/vite/loresheetCatalogPlugin"
import { LoresheetCatalogEntry } from "~/data/loresheetCatalog"
import { LORESHEETS } from "~/data/Loresheets"
import type { UserConfig } from "vite"

// Staff review (apps/web cc_admin.py) checks loresheet picks against the clan
// restrictions in this file. A hand-written fixture there would pass even if
// the build dropped them, so this runs the real build plugin over the real
// LORESHEETS and compares every entry, sheet and dot.

const tempDirs: string[] = []
afterEach(() => {
    for (const dir of tempDirs.splice(0)) fs.rmSync(dir, { recursive: true, force: true })
})

/** Run the plugin's build hook into a temp file and read back what it wrote. */
const generate = (): LoresheetCatalogEntry[] => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "loresheet-catalog-"))
    tempDirs.push(dir)
    const out = path.join(dir, "nested", "loresheet-catalog.json")
    const hook = loresheetCatalogPlugin(out).closeBundle as () => void
    hook()
    return JSON.parse(fs.readFileSync(out, "utf8"))
}

const restriction = (clans?: string[]) => (clans?.length ? clans : null)

describe("loresheet-catalog.json", () => {
    it("is written by the plugin the Vite build runs, next to the bundle Flask serves", async () => {
        // By path: vite.config.ts belongs to tsconfig.node.json, so a static
        // import fails typecheck (TS6305) although vitest would load it.
        const configPath = path.resolve(__dirname, "../../vite.config.ts")
        const viteConfig = ((await import(/* @vite-ignore */ configPath)) as { default: UserConfig })
            .default
        const plugins = (viteConfig.plugins ?? []).flat() as { name?: string }[]
        expect(plugins.map((p) => p?.name)).toContain(LORESHEET_CATALOG_PLUGIN_NAME)
        const outDir = path.resolve(__dirname, "../..", viteConfig.build!.outDir!)
        expect(DEFAULT_LORESHEET_CATALOG_PATH).toBe(path.join(outDir, "loresheet-catalog.json"))
    })

    it("matches every canonical loresheet, restriction and dot exactly", () => {
        const catalog = generate()
        expect(catalog).toHaveLength(LORESHEETS.length)
        expect(catalog).toEqual(
            LORESHEETS.map((sheet) => ({
                id: sheet.id,
                name: sheet.name,
                source: sheet.source,
                clanRestriction: restriction(sheet.clanRestriction),
                status: sheet.status ?? null,
                bloodline: sheet.bloodline === true,
                anyDotEffects: expect.any(Array),
                legacyMeritNames: expect.any(Object),
                dots: sheet.dots.map((dot) => ({
                    dot: dot.dot,
                    name: dot.name,
                    clanRestriction: restriction(dot.clanRestriction),
                    status: sheet.status === "banned" ? "banned" : (dot.status ?? null),
                    effects: expect.any(Array),
                    formerNames: dot.formerNames ?? [],
                })),
            }))
        )
    })

    it("carries each dot's effects, with each split option's top rating", () => {
        const byId = new Map(generate().map((e) => [e.id, e]))
        const cell = byId.get("the-nictuku")?.dots.flatMap((d) => d.effects).find(
            (e) => e.kind === "split" && e.options.includes("Cell")
        )
        expect(cell).toMatchObject({ kind: "split", max: { Cell: 1, "Hidden Armory": 1, Watchmen: 1 } })
        for (const sheet of LORESHEETS) {
            for (const dot of sheet.dots) {
                const entry = byId.get(sheet.id)?.dots.find((d) => d.dot === dot.dot)
                expect(entry?.effects.length).toBe(dot.effects?.length ?? 0)
            }
        }
    })

    it("marks every Descendant-of sheet as a bloodline", () => {
        const descendants = generate().filter((e) => e.id.startsWith("descendant-of-"))
        expect(descendants.length).toBeGreaterThan(15)
        expect(descendants.every((e) => e.bloodline)).toBe(true)
    })

    it("carries the server's rulings: banned sheets, dot statuses and bloodlines", () => {
        const byId = new Map(generate().map((e) => [e.id, e]))
        expect(byId.get("minneapolis")?.status).toBe("banned")
        expect(byId.get("minneapolis")?.dots.every((d) => d.status === "banned")).toBe(true)
        expect(byId.get("st-paul")?.status).toBe("banned")
        expect(byId.get("the-pyramid")?.dots.find((d) => d.dot === 3)?.status).toBe("restricted")
        expect(byId.get("the-pyramid")?.dots.find((d) => d.dot === 4)?.status).toBe("banned")
        expect(byId.get("the-pyramid")?.dots.find((d) => d.dot === 1)?.status).toBeNull()
        expect(byId.get("descendant-of-xaviar")?.bloodline).toBe(true)
        expect(byId.get("victoria-ash")?.bloodline).toBe(false)
        expect(byId.get("victoria-ash")?.status).toBeNull()
    })

    it("carries every sheet- and dot-level restriction in the source", () => {
        const catalog = generate()
        const sheetLevel = catalog.filter((e) => e.clanRestriction)
        const dotLevel = catalog.flatMap((e) => e.dots.filter((d) => d.clanRestriction))
        expect(sheetLevel).toHaveLength(LORESHEETS.filter((s) => s.clanRestriction?.length).length)
        expect(dotLevel).toHaveLength(
            LORESHEETS.flatMap((s) => s.dots.filter((d) => d.clanRestriction?.length)).length
        )
        // Counted again from the source text, independently of the import.
        const src = fs.readFileSync(path.resolve(__dirname, "../data/Loresheets.ts"), "utf8")
        const written = src.match(/clanRestriction: \[/g) ?? []
        expect(sheetLevel.length).toBeGreaterThan(0)
        expect(dotLevel.length).toBeGreaterThan(0)
        expect(sheetLevel.length + dotLevel.length).toBe(written.length)
        // Every entry says explicitly whether it is restricted, so the web app
        // can tell an unrestricted sheet from one built without the data.
        for (const entry of catalog) {
            expect(entry).toHaveProperty("clanRestriction")
            for (const dot of entry.dots) expect(dot).toHaveProperty("clanRestriction")
        }
    })

    it("spells the thin-blood sheets' restriction like the clan, so thin-bloods can take them", () => {
        // The source said "Thin-Blood"; the clan is "Thin-blood", and matching is
        // exact, so no thin-blood could take either sheet (#476).
        const byId = new Map(generate().map((e) => [e.id, e]))
        expect(byId.get("student-of-kirin-taunk")?.clanRestriction).toEqual(["Thin-blood"])
        expect(byId.get("ashfinders")?.clanRestriction).toEqual(["Thin-blood"])
    })

    it("carries Ducheski's any-dot Retainer and each split's minimums", () => {
        const byId = new Map(generate().map((e) => [e.id, e]))
        expect(byId.get("revenant-family-ducheski")?.anyDotEffects).toEqual([
            expect.objectContaining({ kind: "background", name: "Retainer", level: 1 }),
        ])
        const split = byId.get("circulatory-system")?.dots.find((d) => d.dot === 5)?.effects.find((e) => e.kind === "split")
        expect(split).toMatchObject({ min: { "Spare Plates": 2, "Business Establishment": 2, Contacts: 1 } })
    })

    it("maps the older list's bare dot names to their dots, spelling and all", () => {
        const byId = new Map(generate().map((e) => [e.id, e]))
        expect(byId.get("high-clan")?.legacyMeritNames).toMatchObject({ Peacock: 1, "Sway the Low": 2, "Blessed, not Cursed": 5 })
        expect(byId.get("low-clan")?.legacyMeritNames).toMatchObject({ "Thick Hide": 1, "Trade Among Equals": 4 })
        // The older list spelled some dots differently; it's the saved name that counts.
        expect(byId.get("la-famiglia-giovanni")?.legacyMeritNames).toMatchObject({ "Faded Glamour": 2, "Aspiring Anziani": 5 })
        expect(byId.get("minneapolis")?.legacyMeritNames).toEqual({})
        // Renamed sheets pair through LEGACY_TITLE_IDS.
        expect(byId.get("flesh-eaters")?.legacyMeritNames).toMatchObject({ Viscus: 1 })
        expect(byId.get("nasyon-san-an")?.legacyMeritNames).toMatchObject({ "CSI Shit": 1 })
    })

    it("still has everything the old regex extractor gave the admin pages", () => {
        // Before #476 the plugin pulled id/name/source out of Loresheets.ts with
        // this regex; the loresheet list and review page read those fields.
        const src = fs.readFileSync(path.resolve(__dirname, "../data/Loresheets.ts"), "utf8")
        const pattern = /\{\s*\n\s+id:\s*"([^"]+)",\s*\n\s+name:\s*"([^"]+)",\s*\n\s+source:\s*"([^"]+)"/g
        const old = [...src.matchAll(pattern)].map((m) => ({ id: m[1], name: m[2], source: m[3] }))
        expect(old.length).toBeGreaterThan(0)
        expect(generate().map(({ id, name, source }) => ({ id, name, source }))).toEqual(old)
    })
})
