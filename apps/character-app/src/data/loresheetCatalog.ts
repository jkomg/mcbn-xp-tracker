/**
 * The loresheet catalogue the web app reads (loresheet-catalog.json).
 *
 * Flask cannot import this TypeScript, so the Vite build writes the catalogue
 * next to the bundle (see src/vite/loresheetCatalogPlugin.ts). Staff review
 * uses the clan restrictions and dot names to flag picks a character's clan
 * cannot take, so they are copied from LORESHEETS exactly as written: no case
 * folding or alias mapping, the same exact match clanMerits.ts and the pickers
 * use. A restriction is always present, as null when there is none, so the web
 * app can tell "unrestricted" from "built before restrictions were included".
 *
 * Server rulings (#479) ride along: a loresheet's `status` ("banned" or null)
 * and `bloodline` flag, and each dot's `status` (banned, restricted, pending,
 * needs-review, or null), so staff review can flag picks the house rules
 * forbid or that need ST approval.
 *
 * So do each dot's `effects`, which the web app uses to work out what the
 * character's dots grant itself rather than trusting the draft (#479). A
 * split carries `max`, the most dots each option can take, and `min`, the
 * fewest it can take if it takes any (Spare Plates starts at two).
 */
import { type LoresheetEffect, splitOptionMax, splitOptionMin } from "./loresheetEffects"
import type { Loresheet } from "./Loresheets"
import { legacyMeritNames } from "./legacyLoresheetNames"

export type LoresheetCatalogEffect =
    | Exclude<LoresheetEffect, { kind: "split" } | { kind: "pick" }>
    | (Extract<LoresheetEffect, { kind: "split" }> & { max: Record<string, number>; min: Record<string, number> })
    | { kind: "pick"; prompt: string; options: { label: string; effects: LoresheetCatalogEffect[] }[] }

export type LoresheetCatalogDot = {
    dot: number
    name: string
    clanRestriction: string[] | null
    status: string | null
    effects: LoresheetCatalogEffect[]
    /** Names the dot had before a correction; "<Loresheet>: <former>" merits are this dot. */
    formerNames: string[]
}

export type LoresheetCatalogEntry = {
    id: string
    name: string
    source: string
    clanRestriction: string[] | null
    status: string | null
    bloodline: boolean
    /** Effects applied once when any dot of the sheet is held. */
    anyDotEffects: LoresheetCatalogEffect[]
    /**
     * Bare merit names older drafts saved this sheet's dots under (the older
     * loresheet list stored "Sway the Low", not "High Clan: Sway the Low"),
     * mapped to the dot. Staff review checks them against the clan too.
     */
    legacyMeritNames: Record<string, number>
    dots: LoresheetCatalogDot[]
}

const restriction = (clans?: string[]): string[] | null => (clans?.length ? [...clans] : null)

const catalogEffects = (effects: LoresheetEffect[]): LoresheetCatalogEffect[] =>
    effects.map((effect) => {
        if (effect.kind === "split") {
            return {
                ...effect,
                max: Object.fromEntries(effect.options.map((o) => [o, splitOptionMax(effect, o)])),
                min: Object.fromEntries(effect.options.map((o) => [o, splitOptionMin(o)])),
            }
        }
        if (effect.kind === "pick") {
            return { ...effect, options: effect.options.map((o) => ({ label: o.label, effects: catalogEffects(o.effects) })) }
        }
        return effect
    })

export const buildLoresheetCatalog = (sheets: Loresheet[]): LoresheetCatalogEntry[] =>
    sheets.map((sheet) => ({
        id: sheet.id,
        name: sheet.name,
        source: sheet.source,
        clanRestriction: restriction(sheet.clanRestriction),
        status: sheet.status ?? null,
        bloodline: sheet.bloodline === true,
        anyDotEffects: catalogEffects(sheet.anyDotEffects ?? []),
        legacyMeritNames: legacyMeritNames(sheet),
        dots: sheet.dots.map((dot) => ({
            dot: dot.dot,
            name: dot.name,
            clanRestriction: restriction(dot.clanRestriction),
            status: sheet.status === "banned" ? "banned" : (dot.status ?? null),
            effects: catalogEffects(dot.effects ?? []),
            formerNames: [...(dot.formerNames ?? [])],
        })),
    }))
