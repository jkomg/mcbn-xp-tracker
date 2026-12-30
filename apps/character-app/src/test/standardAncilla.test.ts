import { describe, expect, it } from "vitest"
import { Character } from "~/data/Character"
import { calculateBloodPotency, calculateHumanity, isStandardAncilla } from "~/data/BloodPotency"
import { PredatorTypes } from "~/data/PredatorType"
import { updateHealthAndWillpowerAndBloodPotencyAndHumanity } from "~/generator/utils"
import { withAgeCategory } from "~/generator/ageCategory"
import { getBasicTestCharacter } from "./testUtils"

// #626: the Standard Ancilla card promises "-1 Humanity ... Blood Potency 2".
const inMemoriam = (useStandard: boolean): NonNullable<Character["in_memoriam"]> => ({
    use_standard: useStandard,
    embrace_age: "",
    eras: [],
    total_xp: 0,
    total_humanity_loss: 0,
    humanity_sacrifice: false,
    starting_touchstones: [],
    era_xp_spends: [],
})

const build = (
    predator: keyof typeof PredatorTypes,
    age: Character["age_category"],
    im?: Character["in_memoriam"],
): Character => {
    const base = getBasicTestCharacter()
    return {
        ...base,
        age_category: age,
        in_memoriam: im,
        predatorType: { ...base.predatorType, name: predator },
    }
}

const settled = (character: Character) => {
    updateHealthAndWillpowerAndBloodPotencyAndHumanity(character)
    return character
}

describe("Standard Ancilla starting Blood Potency and Humanity", () => {
    it("is Blood Potency 2 and Humanity 6 with a neutral predator type", () => {
        const c = settled(build("Sandman", "ancilla", inMemoriam(true)))
        expect(PredatorTypes.Sandman).toMatchObject({ bloodPotencyChange: 0, humanityChange: 0 })
        expect(c.bloodPotency).toBe(2)
        expect(c.humanity).toBe(6)
    })

    it("stacks the predator type's changes on top", () => {
        // Blood Leech: Blood Potency +1, Humanity -1.  Alleycat: Humanity -1.
        const leech = settled(build("Blood Leech", "ancilla", inMemoriam(true)))
        expect(leech.bloodPotency).toBe(3)
        expect(leech.humanity).toBe(5)
        const alleycat = settled(build("Alleycat", "ancilla", inMemoriam(true)))
        expect(alleycat.bloodPotency).toBe(2)
        expect(alleycat.humanity).toBe(5)
    })

    it("stays put when the sheet is recomputed again", () => {
        const c = settled(build("Sandman", "ancilla", inMemoriam(true)))
        updateHealthAndWillpowerAndBloodPotencyAndHumanity(c)
        expect(c).toMatchObject({ bloodPotency: 2, humanity: 6 })
    })
})

describe("characters that are not a Standard Ancilla", () => {
    it("keep Blood Potency 1 and Humanity 7 as a neonate", () => {
        const c = settled(build("Sandman", "neonate"))
        expect(isStandardAncilla(c)).toBe(false)
        expect(c).toMatchObject({ bloodPotency: 1, humanity: 7 })
        const leech = settled(build("Blood Leech", "neonate"))
        expect(leech).toMatchObject({ bloodPotency: 2, humanity: 6 })
    })

    it("keep their values as a fledgling, without a path record", () => {
        expect(settled(build("Sandman", "fledgling"))).toMatchObject({ bloodPotency: 1, humanity: 7 })
        expect(settled(build("Sandman", ""))).toMatchObject({ bloodPotency: 1, humanity: 7 })
    })

    it("are untouched for mortals and ghouls", () => {
        expect(calculateBloodPotency(build("Sandman", "mortal"))).toBe(0)
        expect(calculateBloodPotency(build("Sandman", "ghoul"))).toBe(0)
    })

    it("leave In Memoriam alone (not the Standard card)", () => {
        const im = build("Sandman", "ancilla", inMemoriam(false))
        expect(isStandardAncilla(im)).toBe(false)
        expect(calculateBloodPotency(im)).toBe(1)
        expect(calculateHumanity(im)).toBe(7)
    })

    it("ignore a leftover Standard path record once the age category changes", () => {
        const c = build("Sandman", "neonate", inMemoriam(true))
        expect(isStandardAncilla(c)).toBe(false)
        expect(settled(c)).toMatchObject({ bloodPotency: 1, humanity: 7 })
    })
})

describe("changing the age category", () => {
    it("drops a Standard Ancilla's Blood Potency 2 and -1 Humanity", () => {
        const ancilla = settled(build("Sandman", "ancilla", inMemoriam(true)))
        expect(ancilla).toMatchObject({ bloodPotency: 2, humanity: 6 })
        // The player completes the Ancilla path, then changes to Neonate.
        expect(withAgeCategory(ancilla, "neonate")).toMatchObject({ bloodPotency: 1, humanity: 7 })
        expect(withAgeCategory(ancilla, "mortal")).toMatchObject({ bloodPotency: 0, humanity: 7 })
    })

    it("gives a Neonate who becomes a Standard Ancilla the card's figures, predator included", () => {
        const neonate = settled(build("Blood Leech", "neonate"))
        expect(neonate).toMatchObject({ bloodPotency: 2, humanity: 6 })
        const ancilla = withAgeCategory({ ...neonate, in_memoriam: inMemoriam(true) }, "ancilla")
        expect(ancilla).toMatchObject({ bloodPotency: 3, humanity: 5 })
    })
})
