/**
 * Which background another one came with: a Retainer's Resources, a Mawla's Haven.
 *
 * The creator holds each background once, by name, and rebuilds entries as the player goes
 * back and forth, so the player's answers are kept apart from them, in `background_owners`
 * ({background: owner}). The web app reads that, and once a sheet is approved it can also
 * put `belongs_to` on an entry and a `uid` on its owner, which win and tell two Havens
 * apart (apps/web/app/background_owners.py, which also decides what counts).
 */
import type { Character, MeritFlaw } from "./Character"
import { heldBackgroundNames } from "./backgroundFlawLinks"
import { advancedMeritsAndFlaws, essentialMeritsAndFlaws, getKnownBackgroundNames } from "./MeritsAndFlaws"
import { nameWithDetail } from "./MeritFlawDetail"
import { listsWithPredatorTypeGrants } from "./predatorTypeGrants"

const nameKey = (name: string): string => name.toLowerCase().split(/\s+/).filter(Boolean).join(" ")

// Part of another background rather than one of its own: what the catalogue lists under
// Haven and Fame, and an ally group's Reliability. The web app works out whose those are.
const PARTS = new Set<string>(["Allies: Reliability"])
for (const category of [...essentialMeritsAndFlaws, ...advancedMeritsAndFlaws]) {
    const parent = ["Haven", "Fame"].find((name) => category.title.endsWith(name))
    if (parent) for (const merit of category.merits) if (merit.name !== parent) PARTS.add(merit.name)
}

/** Someone who can come with backgrounds of their own. */
const isPerson = (name: string): boolean =>
    /^(mawla|retainers?|allies)(\W|$)/.test(nameKey(name)) && !PARTS.has(name)

const picks = (character: Character): MeritFlaw[] =>
    (character.predatorType?.pickedMeritsAndFlaws ?? []).filter((pick) => pick.type === "merit" && pick.level > 0)

/** The Mawla, Retainer and Allies the character has. */
export const backgroundOwnerNames = (character: Character): string[] =>
    [...new Set([...heldBackgroundNames(character), ...picks(character).map((pick) => pick.name)])]
        .filter(isPerson)
        .sort()

const savedOwner = (character: Character, name: string): string | undefined => character.background_owners?.[name]

/** Whether `name` belongs, through others, to `owner`. */
const belongsTo = (character: Character, name: string, owner: string): boolean => {
    const seen = new Set<string>()
    for (let at: string | undefined = name; at && !seen.has(at); at = savedOwner(character, at)) {
        if (at === owner) return true
        seen.add(at)
    }
    return false
}

export type OwnableBackground = { name: string; level: number; options: string[]; owner: string | null }

/** The backgrounds that could have come with someone, and with whom. */
export const ownableBackgrounds = (character: Character): OwnableBackground[] => {
    const people = backgroundOwnerNames(character)
    const known = getKnownBackgroundNames()
    const levels = new Map<string, number>()
    for (const item of [...listsWithPredatorTypeGrants(character).backgrounds, ...picks(character)]) {
        if (known.has(item.name) && !PARTS.has(item.name) && item.level > 0) {
            levels.set(item.name, Math.max(item.level, levels.get(item.name) ?? 0))
        }
    }
    return [...levels].flatMap(([name, level]) => {
        const options = people.filter((person) => !belongsTo(character, person, name))
        if (options.length === 0) return []
        const saved = savedOwner(character, name)
        return [{ name, level, options, owner: saved && options.includes(saved) ? saved : null }]
    })
}

export const withBackgroundOwner = (character: Character, name: string, owner: string | null): Character => {
    const { [name]: _was, ...rest } = character.background_owners ?? {}
    return { ...character, background_owners: owner ? { ...rest, [name]: owner } : rest }
}

const heldEntries = (character: Character): MeritFlaw[] => [
    ...(character.backgrounds ?? []),
    ...character.merits,
    ...picks(character),
]

/** "#2" for the second of two Havens that read the same, as the web app numbers them, or "". */
const ownNumber = (held: MeritFlaw[], item: MeritFlaw): string => {
    if (!isPerson(item.name) && !/^(haven|mask|fame)(\W|$)/.test(nameKey(item.name))) return ""
    const same = held.filter((entry) => nameKey(nameWithDetail(entry)) === nameKey(nameWithDetail(item)))
    return same.length > 1 && same.includes(item) ? `#${same.indexOf(item) + 1}` : ""
}

/** "on Haven #2", "with Retainer", or "". */
const belongsNote = (character: Character, item: MeritFlaw): string => {
    const word = (owner: string) => `${isPerson(owner) ? "with" : "on"} ${owner}`
    const held = heldEntries(character)
    const recorded = item.belongs_to ?? savedOwner(character, item.name)
    if (recorded) {
        const owner = held.find((entry) => entry.uid === recorded)
        if (owner) {
            return word([nameWithDetail(owner), ownNumber(held, owner)].filter(Boolean).join(" "))
        }
        // By name, or a grant's id, which ends in its name.
        const name = [...heldBackgroundNames(character), ...held.map((entry) => entry.name)].find(
            (n) => nameKey(n) === nameKey(recorded) || (recorded.includes(":") && recorded.endsWith(`:${nameKey(n)}`))
        )
        return name ? word(name) : ""
    }
    if (item.belongs_to === undefined && item.background && heldBackgroundNames(character).has(item.background)) {
        const parent = nameKey(item.background)
        const several = held.filter((entry) => nameKey(entry.name).split(/[(:#]/)[0].trim() === parent)
        if (several.length > 1) return `which ${item.background}? not recorded`
        return word(item.background)
    }
    return ""
}

/** What the sheet says after an entry: its own number, if it needs one, and what it belongs to. */
export const ownerNote = (character: Character, item: MeritFlaw): string =>
    [ownNumber(heldEntries(character), item), belongsNote(character, item)].filter(Boolean).join(", ")
