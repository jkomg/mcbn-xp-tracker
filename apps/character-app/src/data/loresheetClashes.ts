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
import type { Loresheet, LoresheetDot } from "./Loresheets"
import { characterLoresheetEffects, excludesOf, GRANT_UPGRADES } from "./loresheetGrants"
import { PredatorTypes } from "./PredatorType"

/** Merit and flaw names a dot puts on the sheet whatever the player chooses. */
export const dotFixedAdvantages = (loresheet: Loresheet, dot: LoresheetDot): string[] =>
    [...(dot.effects ?? []), ...(loresheet.anyDotEffects ?? [])]
        .flatMap((effect) => (effect.kind === "merit" || effect.kind === "flaw" ? [effect.name] : []))

type ClashInput = Pick<
    Character,
    "clan" | "merits" | "flaws" | "predatorType" | "loresheet_purchases" | "loresheet_choices"
>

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
