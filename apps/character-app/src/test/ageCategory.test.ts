import { describe, expect, it } from "vitest"
import { Character } from "~/data/Character"
import { calculateBloodPotency } from "~/data/BloodPotency"
import { disciplines } from "~/data/Disciplines"
import { withAgeCategory } from "~/generator/ageCategory"
import { earlierStepView } from "~/generator/ccPurchases"
import { computeCcXpSpent } from "~/generator/ccXp"
import { getNextGeneratorStepId, getVisibleGeneratorSteps } from "~/generator/steps"
import { getBasicTestCharacter } from "./testUtils"

const as = (age: Character["age_category"]): Character => ({
    ...getBasicTestCharacter(),
    age_category: age,
})
const steps = (c: Character) => getVisibleGeneratorSteps(c).map((s) => s.id)

describe("mortals", () => {
    it("skip clan, predator type and Disciplines", () => {
        const visible = steps(withAgeCategory(as("neonate"), "mortal"))
        for (const id of ["clan", "predator-type", "disciplines", "rituals", "ceremonies"]) {
            expect(visible).not.toContain(id)
        }
        expect(getNextGeneratorStepId(as("mortal"), "age-category")).toBe("attributes")
        expect(getNextGeneratorStepId(as("mortal"), "skills")).toBe("basics")
        expect(getNextGeneratorStepId(as("mortal"), "basics")).toBe("touchstones")
    })

    it("lose vampire picks made before switching", () => {
        const mortal = withAgeCategory(as("neonate"), "mortal")
        expect(mortal).toMatchObject({
            clan: "", sire: "", disciplines: [], rituals: [], ceremonies: [],
            availableDisciplineNames: [],
        })
        expect(mortal.predatorType.name).toBe("")
        expect(calculateBloodPotency(mortal)).toBe(0)
    })
})

describe("ghouls", () => {
    it("are asked for their domitor's clan", () => {
        const label = (c: Character) => getVisibleGeneratorSteps(c).find((s) => s.id === "clan")?.label
        expect(label(as("ghoul"))).toBe("Domitor's Clan")
        expect(label(as("neonate"))).toBe("Clan")
    })

    it("pick a Discipline but no predator type, rituals or ceremonies", () => {
        const before = as("neonate")
        const ghoul = withAgeCategory(before, "ghoul")
        expect(ghoul.clan).toBe(before.clan)
        expect(ghoul.disciplines).toEqual([])
        expect(ghoul.predatorType.name).toBe("")
        expect(calculateBloodPotency(ghoul)).toBe(0)
        expect(steps(ghoul)).toContain("disciplines")
        const sorcerer: Character = {
            ...ghoul,
            disciplines: ["blood sorcery", "oblivion"].map((d) => disciplines[d].powers[0]),
        }
        for (const id of ["predator-type", "rituals", "ceremonies"]) {
            expect(steps(sorcerer)).not.toContain(id)
        }
    })

    it("keep their one power when Ghoul is chosen again", () => {
        const ghoul = withAgeCategory(as("neonate"), "ghoul")
        const withPower = { ...ghoul, disciplines: [disciplines["celerity"].powers[0]] }
        expect(withAgeCategory(withPower, "ghoul").disciplines).toEqual(withPower.disciplines)
    })
})

describe("switching to an age with no Starting XP", () => {
    const base = getBasicTestCharacter()
    const spent: Character = {
        ...as("neonate"),
        cc_base_attributes: { ...base.attributes, strength: 1 },
        cc_base_skills: { ...base.skills, brawl: 0 },
        attributes: { ...base.attributes, strength: 2 },
        skills: { ...base.skills, brawl: 1 },
        loresheet_purchases: [{ loresheet_id: "low-clan", dot: 1 }],
        cc_xp_purchases: [{ kind: "background", name: "Mawla", dots: 1 }],
    }

    it.each(["mortal", "ghoul", "fledgling"] as const)("undoes the spending for a %s", (age) => {
        const { view, save } = earlierStepView("age-category", spent)
        const saved = save(withAgeCategory(view, age))
        expect(computeCcXpSpent(saved)).toBe(0)
        expect(saved.attributes.strength).toBe(1)
        expect(saved.skills.brawl).toBe(0)
        expect(saved.cc_xp_purchases).toEqual([])
    })

    it("keeps the spending between neonate and ancilla", () => {
        expect(computeCcXpSpent(withAgeCategory(spent, "ancilla"))).toBe(computeCcXpSpent(spent))
    })
})
