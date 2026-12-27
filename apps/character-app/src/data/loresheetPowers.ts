/**
 * Powers a held loresheet dot says must be taken, and the amalgam
 * substitution it allows (#478, step 2 after #535).
 *
 * Three effect kinds carry this (loresheetEffects.ts):
 * - requiresPower: once the character knows `atRating` powers of a Discipline,
 *   the named power must be one of them. Enforced here, in the creator's Final
 *   step, and on the server at submit (apps/web/app/cc_loresheet_powers.py).
 *   Only the powers the Discipline data names can be required.
 * - staffPowerCheck: a rule the Discipline data cannot check. Never enforced;
 *   the staff review page prints it with the powers the sheet holds.
 * - amalgamSubstitute: read by the Starting XP power check (ccPurchases.ts).
 *
 * The problem lines are word for word what the server prints, and a test in
 * each app runs the same cases (loresheetPowers.test.ts,
 * apps/web/tests/test_cc_loresheet_powers.py). Keep the two in step.
 *
 * Only a dot's own top-level effects are read, not ones inside a `pick`.
 * The rating counts every power held in the Discipline and ignores the
 * "ingrained" marker (unlike countsTowardRating): a creation draft never
 * legitimately carries it, so honouring a client-authored one would let a player
 * tag a regular power and drop below the rating. A known power counts by name
 * whatever its source, so an Ingrained Vicissitude satisfies the rule. The rule
 * is for creation only.
 */
import type { Character } from "./Character"
import { isDotBanned, pickedLoresheetDots, type LoresheetEffect } from "./loresheetEffects"
import { LORESHEETS, type Loresheet } from "./Loresheets"

type PowerSheet = Pick<Character, "disciplines" | "merits" | "loresheet_purchases">

const title = (text: string) => text.replace(/\b\w/g, (c) => c.toUpperCase())
const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase()

/** Each held, unbanned dot's top-level effects of one kind, with where they came from. */
const heldEffects = <K extends LoresheetEffect["kind"]>(
    character: Pick<Character, "merits" | "loresheet_purchases">,
    kind: K,
    loresheets: Loresheet[]
) =>
    pickedLoresheetDots(character, loresheets).flatMap(({ loresheet, dot }) =>
        isDotBanned(loresheet, dot)
            ? []
            : (dot.effects ?? [])
                  .filter((effect): effect is Extract<LoresheetEffect, { kind: K }> => effect.kind === kind)
                  .map((effect) => ({ loresheet, dot, effect }))
    )

const rating = (character: Pick<Character, "disciplines">, discipline: string) =>
    (character.disciplines ?? []).filter((p) => same(p.discipline, discipline)).length

/**
 * One line per required power a held dot asks for and the sheet lacks; [] when
 * none. The server's required_power_problems (cc_loresheet_powers.py) prints
 * the same lines.
 */
export const loresheetPowerProblems = (character: PowerSheet, loresheets: Loresheet[] = LORESHEETS): string[] =>
    heldEffects(character, "requiresPower", loresheets).flatMap(({ loresheet, dot, effect }) => {
        if (rating(character, effect.discipline) < effect.atRating) return []
        const known = (character.disciplines ?? []).some(
            (p) => same(p.discipline, effect.discipline) && same(p.name, effect.power)
        )
        return known
            ? []
            : [
                  `${loresheet.name} • ${dot.name}: once you know ${effect.atRating} ${title(effect.discipline)} powers, ${effect.power} must be one of them.`,
              ]
    })

/** The substitutions the character's held dots allow in a Discipline's amalgam prerequisites. */
export const amalgamSubstitutes = (
    character: Pick<Character, "merits" | "loresheet_purchases">,
    discipline: string,
    loresheets: Loresheet[] = LORESHEETS
): { use: string; instead: string[] }[] =>
    heldEffects(character, "amalgamSubstitute", loresheets)
        .filter(({ effect }) => same(effect.discipline, discipline))
        .map(({ effect }) => ({ use: effect.use, instead: effect.instead }))
