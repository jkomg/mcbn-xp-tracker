/**
 * Merits and flaws a loresheet dot grants clash with the rest of the sheet the
 * way bought ones do: Stunning (Descendant of Marconius, Child of the Angel
 * Michael) excludes Ugly and Repulsive, and Nosferatu can't have it. Beautiful
 * is the exception: a granted Stunning upgrades it (GRANT_UPGRADES).
 * Both directions are checked: a dot whose grant clashes with what the
 * character already has can't be taken (loresheetDotClash), and an ordinary
 * merit or flaw that clashes with a grant can't be bought (grants count in
 * the pickers' exclusion lists through loresheetGrantLists, whose entries
 * carry the merit's own excludes).
 *
 * Only grants with no choice to make are checked; a merit inside a "pick"
 * option is up to the player and the staff reviewing the sheet.
 */
import type { Character } from "./Character"
import { clans } from "./Clans"
import { LORESHEETS, type Loresheet, type LoresheetDot } from "./Loresheets"
import { pickedLoresheetDots } from "./loresheetEffects"
import { characterLoresheetEffects, excludesOf, GRANT_UPGRADES } from "./loresheetGrants"
import { PredatorTypes } from "./PredatorType"
import type { SkillsKey } from "./Skills"

/**
 * Skills a held dot forbids specialties in. Descendant of Phaedyme 1: "you
 * can't take specialties in Academics, Science, or Medicine." The dot can't
 * be taken over such a specialty, and none can be bought while it's held.
 */
const SPECIALTY_BANS: { loresheet_id: string; dot: number; skills: SkillsKey[] }[] = [
    { loresheet_id: "descendant-of-phaedyme", dot: 1, skills: ["academics", "science", "medicine"] },
]

/** Skills the character's loresheet dots forbid specialties in. */
export const bannedSpecialtySkills = (character: Pick<Character, "merits" | "loresheet_purchases">): SkillsKey[] => {
    const held = pickedLoresheetDots(character, LORESHEETS)
    return SPECIALTY_BANS.filter((ban) => held.some((p) => p.loresheet.id === ban.loresheet_id && p.dot.dot === ban.dot)).flatMap(
        (ban) => ban.skills
    )
}

/** Merit and flaw names a dot puts on the sheet whatever the player chooses. */
export const dotFixedAdvantages = (loresheet: Loresheet, dot: LoresheetDot): string[] =>
    [...(dot.effects ?? []), ...(loresheet.anyDotEffects ?? [])]
        .flatMap((effect) => (effect.kind === "merit" || effect.kind === "flaw" ? [effect.name] : []))

/**
 * Specialties the character holds in Skills a held dot forbids, for the final
 * step to block submission on (an older draft, or a specialty added on an
 * earlier step after the dot was taken).
 */
export const heldSpecialtyConflicts = (character: Character): string[] => {
    const banned = bannedSpecialtySkills(character)
    if (banned.length === 0) return []
    return [...character.skillSpecialties, ...(character.predatorType?.pickedSpecialties ?? [])]
        .filter((s) => banned.includes(s.skill))
        .map((s) => `${s.skill.charAt(0).toUpperCase() + s.skill.slice(1)} (${s.name})`)
}

type ClashInput = Pick<
    Character,
    "clan" | "merits" | "flaws" | "predatorType" | "loresheet_purchases" | "loresheet_choices"
> &
    Partial<Pick<Character, "skillSpecialties">>

/**
 * Why a dot can't be taken because a merit or flaw it grants clashes with the
 * character's clan, merits, flaws, predator type, or another loresheet's
 * grants; undefined if it can. A dot already held can always be dropped, so
 * callers check this only for dots not yet held.
 */
export const loresheetDotClash = (
    loresheet: Loresheet,
    dot: LoresheetDot,
    character: ClashInput
): string | undefined => {
    const ban = SPECIALTY_BANS.find((b) => b.loresheet_id === loresheet.id && b.dot === dot.dot)
    const forbidden = ban
        ? [...(character.skillSpecialties ?? []), ...(character.predatorType?.pickedSpecialties ?? [])].find((s) => ban.skills.includes(s.skill))
        : undefined
    if (forbidden) {
        const skill = forbidden.skill.charAt(0).toUpperCase() + forbidden.skill.slice(1)
        return `This dot forbids ${skill} specialties, and you have ${skill} (${forbidden.name}).`
    }
    const names = dotFixedAdvantages(loresheet, dot)
    if (names.length === 0) return undefined
    const clanExcluded = clans[character.clan]?.excludedMeritsAndFlaws ?? []
    const banned = names.find((name) => clanExcluded.includes(name))
    if (banned) return `${character.clan} can't have ${banned}, which this dot grants.`
    const owned = [
        ...(character.merits ?? []),
        ...(character.flaws ?? []),
        ...(PredatorTypes[character.predatorType?.name]?.meritsAndFlaws ?? []),
        ...(character.predatorType?.pickedMeritsAndFlaws ?? []),
        ...characterLoresheetEffects(character)
            .grants.filter((g) => (g.kind === "merit" || g.kind === "flaw") && g.loresheet_id !== loresheet.id)
            .map((g) => ({ name: g.name, excludes: [] as string[] })),
    ]
    for (const name of names) {
        const excludes = excludesOf(name)
        const upgrades = GRANT_UPGRADES[name] ?? []
        const clash = owned.find(
            (o) =>
                o.name !== name &&
                // Beautiful isn't a clash for a granted Stunning: it's upgraded.
                !upgrades.includes(o.name) &&
                (excludes.includes(o.name) || (o.excludes ?? []).includes(name) || excludesOf(o.name).includes(name))
        )
        if (clash) return `This dot grants ${name}, which clashes with ${clash.name}.`
    }
    return undefined
}
