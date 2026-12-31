/**
 * What a predator type grants outright (Sandman's Resources •, and so on).
 *
 * The creator never writes these into backgrounds/merits/flaws: the Freebies
 * budget, upgrade costs and the PDF all derive them from the predator type's
 * name. The server cannot do that (it has no predator-type data), so every
 * draft save also carries them as `predator_type_grants`, recomputed from the
 * predator type each time so they can never go stale. The web app counts them
 * for background stories and copies granted backgrounds to the roster on
 * approval.
 */
import { Character, MeritFlaw } from "./Character"
import { getKnownBackgroundNames } from "./MeritsAndFlaws"
import { PredatorTypes } from "./PredatorType"
import { PredatorTypeName } from "./NameSchemas"

export type PredatorTypeGrant = {
    name: string
    level: number
    type: "merit" | "flaw"
    /** True when the creator files this name under Backgrounds. */
    background: boolean
}

// Mortals and ghouls skip the predator-type step; a leftover name grants nothing.
const NO_PREDATOR_TYPE = new Set(["mortal", "ghoul"])

export const predatorTypeGrants = (
    character: Pick<Character, "predatorType" | "age_category">
): PredatorTypeGrant[] => {
    if (NO_PREDATOR_TYPE.has(character.age_category ?? "")) return []
    const predatorType = PredatorTypes[character.predatorType?.name as PredatorTypeName]
    if (!predatorType) return []
    const backgroundNames = getKnownBackgroundNames()
    return predatorType.meritsAndFlaws.map((item) => ({
        name: item.name,
        level: item.level,
        type: item.type,
        background: item.type === "merit" && backgroundNames.has(item.name),
    }))
}

/** Draft payload for the server: the character plus its predator-type grants. */
export const withPredatorTypeGrants = <T>(characterData: T): T => {
    if (!characterData || typeof characterData !== "object") return characterData
    const character = characterData as unknown as Character
    if (!character.predatorType) return characterData
    return { ...characterData, predator_type_grants: predatorTypeGrants(character) }
}

/** Bought after approval under a nickname of its own (the web app gives it an 8-character id):
 * another one than what the predator type gave under that name. */
export const boughtUnderANickname = (item: Pick<MeritFlaw, "uid">): boolean => /^[0-9a-f]{8}$/.test(item.uid ?? "")

/**
 * The sheet's backgrounds, merits and flaws with predator-type grants folded in,
 * for display. A grant the player raised in Freebies keeps the higher rating. One lost in
 * play is left out, and so is one raised under its other name (Retainers, as Retainer),
 * whose entry the web app gives the grant's id.
 */
export const listsWithPredatorTypeGrants = (
    character: Pick<Character, "predatorType" | "age_category" | "backgrounds" | "merits" | "flaws" | "lost_grants">
): Pick<Character, "backgrounds" | "merits" | "flaws"> => {
    const lists = {
        backgrounds: [...(character.backgrounds ?? [])],
        merits: [...character.merits],
        flaws: [...character.flaws],
    }
    for (const grant of predatorTypeGrants(character)) {
        const id = `predator:${grant.name.toLowerCase()}`
        const raised = !grant.name.startsWith("Allies") && [...lists.backgrounds, ...lists.merits].some((i) => i.uid === id)
        if (raised || character.lost_grants?.includes(id)) continue
        const list = grant.type === "flaw" ? lists.flaws : grant.background ? lists.backgrounds : lists.merits
        const existing = list.findIndex((item) => item.name === grant.name && !boughtUnderANickname(item))
        if (existing >= 0) {
            if (list[existing].level < grant.level) list[existing] = { ...list[existing], level: grant.level }
            continue
        }
        list.push({ name: grant.name, level: grant.level, type: grant.type, summary: "", excludes: [] })
    }
    return lists
}
