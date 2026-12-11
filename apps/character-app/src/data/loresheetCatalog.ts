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
 */
import type { Loresheet } from "./Loresheets"

export type LoresheetCatalogDot = {
    dot: number
    name: string
    clanRestriction: string[] | null
}

export type LoresheetCatalogEntry = {
    id: string
    name: string
    source: string
    clanRestriction: string[] | null
    dots: LoresheetCatalogDot[]
}

const restriction = (clans?: string[]): string[] | null => (clans?.length ? [...clans] : null)

export const buildLoresheetCatalog = (sheets: Loresheet[]): LoresheetCatalogEntry[] =>
    sheets.map((sheet) => ({
        id: sheet.id,
        name: sheet.name,
        source: sheet.source,
        clanRestriction: restriction(sheet.clanRestriction),
        dots: sheet.dots.map((dot) => ({
            dot: dot.dot,
            name: dot.name,
            clanRestriction: restriction(dot.clanRestriction),
        })),
    }))
