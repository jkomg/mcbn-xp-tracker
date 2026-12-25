/**
 * The merits and flaws the creator offers, as the web app reads them
 * (merit-flaw-catalog.json, written next to loresheet-catalog.json by the
 * build, see src/vite/loresheetCatalogPlugin.ts). Staff set a ban, cap or flag
 * per item in CC Admin (#485); the form lists these and checks a cap against
 * the item's own top rating.
 */
import {
    advancedMeritsAndFlaws,
    essentialMeritsAndFlaws,
    MeritOrFlaw,
    MeritsAndFlaws,
    thinbloodMeritsAndFlaws,
} from "./MeritsAndFlaws"

export type MeritCatalogEntry = {
    name: string
    kind: "merit" | "flaw"
    /** The creator's category heading, as shown to players. */
    category: string
    /** The highest rating the item has anywhere in the creator's lists. */
    max: number
}

/** One entry per name: the first category it appears under, its highest rating overall. */
export const buildMeritCatalog = (
    categories: MeritsAndFlaws[] = [thinbloodMeritsAndFlaws, ...essentialMeritsAndFlaws, ...advancedMeritsAndFlaws]
): MeritCatalogEntry[] => {
    const byName = new Map<string, MeritCatalogEntry>()
    const add = (item: MeritOrFlaw, kind: "merit" | "flaw", category: string) => {
        const top = Math.max(1, ...item.cost)
        const held = byName.get(item.name)
        if (held) held.max = Math.max(held.max, top)
        else byName.set(item.name, { name: item.name, kind, category, max: top })
    }
    for (const category of categories) {
        category.merits.forEach((m) => add(m, "merit", category.title))
        category.flaws.forEach((f) => add(f, "flaw", category.title))
    }
    return [...byName.values()]
}
