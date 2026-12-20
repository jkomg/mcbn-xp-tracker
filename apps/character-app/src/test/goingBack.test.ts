import { describe, expect, it } from "vitest"
import { Character, MeritFlaw } from "~/data/Character"
import { clans } from "~/data/Clans"
import { disciplines } from "~/data/Disciplines"
import { loresheetPurchasesForClan, meritsForClan } from "~/generator/clanMerits"
import { savedFreePowers } from "~/generator/savedPowers"
import { getBasicTestCharacter } from "./testUtils"

// Copies, as a saved sheet holds.
const power = (discipline: string, name: string) => {
    const found = disciplines[discipline].powers.find((p) => p.name === name)
    if (!found) throw new Error(`no power ${name}`)
    return { ...found }
}
const picks = [
    power("potence", "Lethal Body"),
    power("potence", "Prowess"),
    power("celerity", "Cat's Grace"),
    power("auspex", "Heightened Senses"),
]
const brujah = (over: Partial<Character> = {}): Character => ({
    ...getBasicTestCharacter(),
    age_category: "neonate",
    availableDisciplineNames: clans["Brujah"].nativeDisciplines,
    disciplines: picks,
    ...over,
})

describe("reopening the Disciplines step", () => {
    it("restores the clan powers and the predator type's power", () => {
        const { clanPowers, predatorPower } = savedFreePowers(brujah())
        expect(clanPowers.map((p) => p.name)).toEqual(["Lethal Body", "Prowess", "Cat's Grace"])
        expect(predatorPower?.name).toBe("Heightened Senses")
        expect(disciplines["potence"].powers).toContain(clanPowers[0])
    })

    it("restores a ghoul's one power", () => {
        const ghoul = brujah({ age_category: "ghoul", disciplines: [picks[0]] })
        expect(savedFreePowers(ghoul).clanPowers.map((p) => p.name)).toEqual(["Lethal Body"])
    })

    it("starts empty when the saved powers do not fit the step", () => {
        const none = { clanPowers: [], predatorPower: undefined }
        expect(savedFreePowers(brujah({ disciplines: [] }))).toEqual(none)
        expect(savedFreePowers(brujah({ disciplines: picks.slice(0, 3) }))).toEqual(none)
        expect(savedFreePowers(brujah({ availableDisciplineNames: ["presence"] }))).toEqual(none)
        expect(savedFreePowers(brujah({ age_category: "ghoul" }))).toEqual(none)
    })
})

describe("changing clan", () => {
    const merit = (name: string): MeritFlaw => ({
        name, level: 1, summary: "", excludes: [], type: "merit",
    })
    const malkavian = brujah({
        clan: "Malkavian",
        merits: [merit("Descendant of the Ankou: Bleed Them Dry"), merit("Golconda: Seeds of Golconda")],
        loresheet_purchases: [
            { loresheet_id: "descendant-of-the-ankou", dot: 2 },
            { loresheet_id: "golconda", dot: 1 },
        ],
    })

    it("drops loresheets the new clan cannot have", () => {
        expect(loresheetPurchasesForClan("Toreador", malkavian).map((p) => p.loresheet_id))
            .toEqual(["golconda"])
        expect(meritsForClan("Toreador", malkavian).map((m) => m.name))
            .toEqual(["Golconda: Seeds of Golconda"])
    })

    it("keeps them for the clan they belong to", () => {
        expect(loresheetPurchasesForClan("Malkavian", malkavian)).toHaveLength(2)
        expect(meritsForClan("Malkavian", malkavian)).toHaveLength(2)
    })
})
