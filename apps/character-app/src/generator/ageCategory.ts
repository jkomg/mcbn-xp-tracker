import { Character, getEmptyCharacter } from "~/data/Character"
import { CC_XP_BUDGETS, withBaselineTraits } from "./ccXp"
import { calculateBloodPotency, calculateHumanity } from "~/data/BloodPotency"
import { flawsForClan, meritsForClan } from "./clanMerits"

/**
 * Set the age category and drop whatever it rules out, because the step that
 * would let the player undo it is no longer shown.
 */
export function withAgeCategory(
    character: Character,
    age: Exclude<Character["age_category"], "">
): Character {
    const budget = CC_XP_BUDGETS[age] ?? 0
    let next: Character = { ...character, age_category: age, cc_xp_budget: budget }

    // No Starting XP: undo what it paid for, or the draft stays over budget and
    // cannot be submitted. (cc_xp_purchases is dropped when the step saves.)
    if (budget === 0) {
        next = {
            ...withBaselineTraits(next),
            cc_base_attributes: undefined,
            cc_base_skills: undefined,
            loresheet_purchases: [],
        }
    }

    // Ghouls do not hunt, and know one level 1 power at most. A power already
    // picked as a ghoul survives choosing Ghoul again.
    if (age === "ghoul") {
        const keepsPower =
            next.disciplines.length === 1 &&
            next.disciplines[0].level === 1 &&
            next.predatorType.name === ""
        next = {
            ...next,
            predatorType: getEmptyCharacter().predatorType,
            disciplines: keepsPower ? next.disciplines : [],
            rituals: [],
            ceremonies: [],
        }
    }

    // Mortals have no vampire to take a clan, Disciplines or a hunting style from.
    if (age === "mortal") {
        const empty = getEmptyCharacter()
        next = {
            ...next,
            clan: empty.clan,
            sire: empty.sire,
            predatorType: empty.predatorType,
            availableDisciplineNames: [],
            disciplines: [],
            rituals: [],
            ceremonies: [],
            merits: meritsForClan("", next),
            flaws: flawsForClan("", next),
        }
    }

    // Blood Potency and Humanity depend on the age category (a Standard Ancilla
    // starts at 2 and -1), so a change of category must not carry the old one's
    // figures forward (#626).
    return {
        ...next,
        bloodPotency: calculateBloodPotency(next),
        humanity: calculateHumanity(next),
    }
}
