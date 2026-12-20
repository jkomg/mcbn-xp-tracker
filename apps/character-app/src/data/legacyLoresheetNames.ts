/**
 * Older drafts saved Freebies loresheet dots under the older loresheet list's
 * bare dot names ("Sway the Low", not "High Clan: Sway the Low"). This pairs
 * each of those names with the current sheet and dot, so the creator's clan
 * change and the server's staff review (through the catalogue's
 * `legacyMeritNames`) judge them by the same, current rules.
 *
 * A category pairs with the sheet of the same name, or through
 * LEGACY_TITLE_IDS where the sheet was renamed; a name pairs with the dot its
 * cost names, since a few dots were respelled ("Faded Glamour").
 */
import type { Loresheet } from "./Loresheets"
import { loresheets as legacyLoresheets } from "./MeritsAndFlawsEssentials"

/** Older list titles that differ from the current sheet's name, by sheet id. */
export const LEGACY_TITLE_IDS: Record<string, string> = {
    "Flesh-Eaters": "flesh-eaters",
    "The Nation of Blood / Descendants of the Baron": "nasyon-san-an",
    "Jeanette / Therese Voerman": "voerman-twins",
}

const categoryFor = (sheet: Loresheet) =>
    legacyLoresheets.find((c) => c.title === sheet.name || LEGACY_TITLE_IDS[c.title] === sheet.id)

/** The older list's bare dot names for `sheet`, mapped to the dot each one costs. */
export const legacyMeritNames = (sheet: Loresheet): Record<string, number> => {
    const dots = new Set<number>(sheet.dots.map((d) => d.dot))
    return Object.fromEntries(
        (categoryFor(sheet)?.merits ?? [])
            .filter((m) => m.cost.length === 1 && dots.has(m.cost[0]))
            .map((m) => [m.name, m.cost[0]])
    )
}

/** The sheet and dot a bare older name stands for, if exactly one sheet claims it. */
export const legacyLoresheetDot = (sheets: Loresheet[], name: string): { id: string; dot: number } | undefined => {
    const claims = sheets.flatMap((sheet) => {
        const dot = legacyMeritNames(sheet)[name]
        return dot === undefined ? [] : [{ id: sheet.id, dot }]
    })
    return claims.length === 1 ? claims[0] : undefined
}
