import { describe, expect, it } from "vitest"
import { countsTowardRating, disciplineRatingOf, disciplines, Power, powerSchema } from "~/data/Disciplines"
import { effectiveDiscLevel } from "~/generator/components/EraXpPicker"
import { oblivionDots } from "~/data/MysticOfTheVoid"
import { eligibleIngrainedDisciplines } from "~/data/MeritFlawDetail"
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

const dominate = (n: number, source?: "ingrained"): Power[] =>
    Array.from({ length: n }, (_, i) => ({
        ...ingrainedPower(),
        name: `${source ?? "own"} ${i}`,
        discipline: "dominate" as const,
        level: 1,
        source
    }))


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

describe("every place the creator reads a Discipline's rating skips ingrained powers (#530)", () => {
    it("rolls a Discipline pool from the rating, not the powers held", () => {
        const powers = [...dominate(4), ...dominate(1, "ingrained")]
        // Resolve 3 + Dominate 4 = 7 dice, not 8.
        expect(3 + disciplineRatingOf(powers, "dominate")).toBe(7)
    })

    it("counts Oblivion dots without ingrained powers (Mystic of the Void)", () => {
        const character = getBasicTestCharacter()
        character.disciplines = [
            ...dominate(3).map((p) => ({ ...p, discipline: "oblivion" as const })),
            { ...ingrainedPower(), discipline: "oblivion", name: "Bought", level: 1 }
        ]
        expect(oblivionDots(character)).toBe(3)
    })

    it("does not let an ingrained power satisfy Ingrained Discipline's three dots", () => {
        const character = getBasicTestCharacter()
        character.clan = "Ventrue"
        character.disciplines = [
            ...dominate(2),
            ...dominate(1, "ingrained").map((p) => ({ ...p, name: "Bought" }))
        ]
        expect(eligibleIngrainedDisciplines(character)).not.toContain("Dominate")
        character.disciplines = dominate(3)
        expect(eligibleIngrainedDisciplines(character)).toContain("Dominate")
    })
})

describe("era XP", () => {
    it("takes a Discipline's level from the powers that count, not the ingrained ones", () => {
        const character = getBasicTestCharacter()
        character.disciplines = [
            ...dominate(2).map((p) => ({ ...p, level: 2 })),
            ...dominate(1, "ingrained").map((p) => ({ ...p, name: "Bought", level: 3 }))
        ]
        expect(effectiveDiscLevel("dominate", character, [])).toBe(2)
    })
})
