import { Attributes } from "~/data/Attributes"
import { Character, getEmptyCharacter } from "~/data/Character"
import { Skills } from "~/data/Skills"
import { CC_XP_BUDGETS } from "./ccXp"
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
            ...next,
            attributes: { ...next.attributes, ...(next.cc_base_attributes as Partial<Attributes>) },
            skills: { ...next.skills, ...(next.cc_base_skills as Partial<Skills>) },
            cc_base_attributes: undefined,
            cc_base_skills: undefined,
            loresheet_purchases: [],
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
    return next
}
