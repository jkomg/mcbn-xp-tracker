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
import { FIRST_DOT_OPTION } from "./loresheetRules"
import type { LoresheetEffect } from "./loresheetEffects"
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
    Partial<Pick<Character, "skillSpecialties" | "backgrounds">>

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
    // A merit the dot grants that the player bought: the grant makes it
    // redundant, so the bought one goes first (its points come back).
    // Some merits (Side Hustler) are stored with the backgrounds.
    const bought = [...(character.merits ?? []), ...(character.backgrounds ?? [])].find((m) => names.includes(m.name))
    if (bought) return `This dot grants ${bought.name}, which you already have. Remove yours first.`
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

/** Whether a dot offers a Skill's first dot in place of a specialty (Phaedyme 1, Fallen Lord 1, Count Jocalo 2). */
const offersFirstDot = (effects: LoresheetEffect[] = []): boolean =>
    effects.some((e) => e.kind === "pick" && e.options.some((o) => o.label.endsWith(FIRST_DOT_OPTION) || offersFirstDot(o.effects)))

const skillName = (skill: string) => skill.charAt(0).toUpperCase() + skill.slice(1)

/**
 * What the character's loresheet grants break, for the final step to block
 * submission on: a specialty chosen for a Skill with no dots when the sheet
 * offered its first dot instead, a loresheet specialty that takes the Skill
 * past one specialty per dot, and a merit both bought and granted (an older
 * draft, or one bought on an earlier step after the dot was taken).
 */
export const loresheetGrantProblems = (character: Character): string[] => {
    const { grants } = characterLoresheetEffects(character)
    const problems: string[] = []
    const specialties = grants.filter((g) => g.kind === "specialty" && g.skill)
    for (const g of specialties) {
        const dot = LORESHEETS.find((l) => l.id === g.loresheet_id)?.dots.find((d) => d.dot === g.dot)
        if ((character.skills[g.skill as SkillsKey] ?? 0) < 1 && offersFirstDot(dot?.effects)) {
            problems.push(`${g.loresheet} gives ${skillName(g.skill!)} (${g.name}), but you have no ${skillName(g.skill!)} dots: choose its first dot instead.`)
        }
    }
    const counted = new Set(specialties.filter((g) => !g.outside_limit).map((g) => g.skill!))
    for (const skill of counted) {
        const dots = character.skills[skill as SkillsKey] ?? 0
        if (dots < 1) continue
        const names = new Set(
            [
                ...character.skillSpecialties,
                ...(character.predatorType?.pickedSpecialties ?? []),
                ...specialties.filter((g) => !g.outside_limit).map((g) => ({ skill: g.skill!, name: g.name })),
            ]
                .filter((s) => s.skill === skill)
                .map((s) => s.name.trim().toLowerCase())
        )
        if (names.size > dots) problems.push(`${skillName(skill)} has ${names.size} specialties and ${dots} dot${dots === 1 ? "" : "s"}, counting your loresheet's.`)
    }
    const grantedMerits = new Set(grants.filter((g) => g.kind === "merit").map((g) => g.name))
    for (const m of [...character.merits, ...(character.backgrounds ?? [])]) {
        if (grantedMerits.has(m.name)) problems.push(`You bought ${m.name}, which a loresheet you hold already gives. Remove yours.`)
    }
    return problems
}
