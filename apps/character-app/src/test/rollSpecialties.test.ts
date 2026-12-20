/**
 * A specialty counts once in a dice roll (#511 review): a loresheet granting
 * one the player already bought must not add a second checkbox and die.
 */
import { describe, expect, it } from "vitest"
import { loresheetMeritName } from "~/data/loresheetEffects"
import { getLoresheetById } from "~/data/Loresheets"
import { rollSpecialties } from "~/character_sheet/utils/rollSpecialties"
import { getBasicTestCharacter } from "./testUtils"

const withNictuku5 = () => {
    const character = getBasicTestCharacter()
    const sheet = getLoresheetById("the-nictuku")!
    const dot = sheet.dots.find((d) => d.dot === 5)!
    character.merits = [{ name: loresheetMeritName(sheet, dot), level: 5, summary: "", excludes: [], type: "merit" }]
    character.loresheet_purchases = []
    character.predatorType = { ...character.predatorType, pickedSpecialties: [] }
    return character
}

describe("rollSpecialties", () => {
    it("adds a loresheet specialty the player doesn't have", () => {
        const character = withNictuku5()
        character.skillSpecialties = []
        expect(rollSpecialties(character, "brawl")).toEqual([{ skill: "brawl", name: "kindred", fromLoresheet: true }])
    })

    it("keeps one checkbox when the player bought the same specialty in another case", () => {
        const character = withNictuku5()
        character.skillSpecialties = [{ skill: "brawl", name: "Kindred" }]
        expect(rollSpecialties(character, "brawl")).toEqual([{ skill: "brawl", name: "Kindred" }])
    })

    it("only lists the rolled skill", () => {
        const character = withNictuku5()
        character.skillSpecialties = [{ skill: "melee", name: "Knives" }]
        expect(rollSpecialties(character, "melee")).toEqual([{ skill: "melee", name: "Knives" }])
    })
})
