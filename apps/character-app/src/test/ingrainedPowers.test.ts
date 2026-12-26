import { describe, expect, it } from "vitest"
import { countsTowardRating, disciplines, Power, powerSchema } from "~/data/Disciplines"
import { buildDisciplinePowerCatalog } from "~/data/disciplinePowerCatalog"
import { getDisciplineCost } from "~/character_sheet/utils/xp"
import { createInconnuJson } from "~/generator/inconnuJsonCreator"
import { createWoD5EVttJson } from "~/generator/foundryWoDJsonCreator"
import { disciplineRating } from "~/generator/ccPurchases"
import { getBasicTestCharacter } from "./testUtils"

// Ingrained Discipline powers (#530) sit in `disciplines` marked source "ingrained"
// and must not change the Discipline's rating wherever it is worked out.
const ingrainedPower = (): Power => ({
    name: "Zapped",
    description: "",
    summary: "a power bought through the flaw",
    dicePool: "",
    level: 3,
    discipline: "potence",
    rouseChecks: 1,
    amalgamPrerequisites: [],
    source: "ingrained"
})

describe("Ingrained Discipline powers keep the rating (#530)", () => {
    it("the saved shape keeps the source marker", () => {
        expect(powerSchema.parse(ingrainedPower()).source).toBe("ingrained")
    })

    it("does not count an ingrained power toward the rating", () => {
        const character = getBasicTestCharacter()
        const before = disciplineRating(character, "potence")
        character.disciplines.push(ingrainedPower())
        expect(disciplineRating(character, "potence")).toBe(before)
        expect(countsTowardRating(ingrainedPower())).toBe(false)
        expect(countsTowardRating({ ...ingrainedPower(), source: undefined })).toBe(true)
    })

    it("does not make the next dot dearer", () => {
        const character = getBasicTestCharacter()
        const before = getDisciplineCost(character, "potence")
        character.disciplines.push(ingrainedPower())
        expect(getDisciplineCost(character, "potence")).toBe(before)
    })

    it("lists the power in an export without raising the Discipline's value", () => {
        const character = getBasicTestCharacter()
        const foundryBefore = createWoD5EVttJson(character).json.system.disciplines.potence.value
        character.disciplines.push(ingrainedPower())
        const foundry = createWoD5EVttJson(character).json.system.disciplines.potence
        expect(foundry.powers).toContain("Zapped")
        expect(foundry.value).toBe(foundryBefore)
        const potence = createInconnuJson(character).traits.find((t) => t.name === "Potence")
        expect(potence?.rating).toBe(foundryBefore)
        expect(potence?.subtraits).toContain("Zapped")
    })
})

describe("the Discipline power catalogue", () => {
    const catalog = buildDisciplinePowerCatalog()

    it("lists each built-in power with its level, under the sheet's Discipline key", () => {
        const dominate = catalog.filter((e) => e.discipline === "dominate")
        expect(dominate.length).toBe(disciplines.dominate.powers.length)
        const compel = dominate.find((e) => e.name === "Compel")
        expect(compel?.level).toBe(1)
    })
})
