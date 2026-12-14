import { describe, expect, it } from "vitest"
import { Character, MeritFlaw } from "~/data/Character"
import { getAllKnownMeritsAndFlaws } from "~/data/MeritsAndFlaws"
import {
    backgroundStoryGroups,
    getMissingStories,
    getRequiredStories,
    influenceSpheres,
} from "~/data/backgroundStories"
import { getVisibleGeneratorSteps } from "~/generator/steps"
import { getBasicTestCharacter } from "./testUtils"

const pick = (name: string, level: number, type: "merit" | "flaw" = "merit"): MeritFlaw => ({
    name,
    level,
    summary: "",
    excludes: [],
    type,
})

const bare = (): Character => ({
    ...getBasicTestCharacter(),
    backgrounds: [],
    merits: [],
    flaws: [],
    background_stories: {},
    // No predator type, so no fixed grants (Sandman would add Resources •).
    predatorType: { ...getBasicTestCharacter().predatorType, name: "", pickedMeritsAndFlaws: [] },
})

describe("background story rules", () => {
    it("only name merits and flaws the creator actually offers", () => {
        const known = getAllKnownMeritsAndFlaws()
        for (const group of backgroundStoryGroups) {
            for (const name of group.names) {
                expect(known.has(name), `${group.key}: "${name}"`).toBe(true)
            }
        }
    })

    it("has fifteen spheres with five dot levels each", () => {
        expect(influenceSpheres).toHaveLength(15)
        for (const sphere of influenceSpheres) expect(sphere.levels).toHaveLength(5)
    })
})

describe("getRequiredStories", () => {
    it("is empty for a character with no story backgrounds or flaws", () => {
        expect(getRequiredStories(bare())).toEqual([])
        expect(getVisibleGeneratorSteps(bare()).map((s) => s.id)).not.toContain("background-stories")
    })

    it("collects backgrounds, merits, flaws and predator-type picks, grouping both Allies entries", () => {
        const character = {
            ...bare(),
            backgrounds: [pick("Allies: Effectiveness", 2), pick("Allies: Reliability", 1), pick("Haven", 1)],
            merits: [pick("Mask", 1)],
            flaws: [pick("Adversary", 1, "flaw")],
            predatorType: { ...bare().predatorType, pickedMeritsAndFlaws: [pick("Herd", 2)] },
        }
        const required = getRequiredStories(character)
        expect(required.map((r) => r.group.key)).toEqual(["Allies", "Haven", "Herd", "Mask", "Adversary"])
        const allies = required[0]
        expect(allies.picks.map((p) => p.name)).toEqual(["Allies: Effectiveness", "Allies: Reliability"])
        expect(allies.level).toBe(2)
        expect(getVisibleGeneratorSteps(character).map((s) => s.id)).toContain("background-stories")
    })

    it("asks Dark Secret's questions by dot rating", () => {
        const one = getRequiredStories({ ...bare(), flaws: [pick("Dark Secret", 1, "flaw")] })[0]
        const two = getRequiredStories({ ...bare(), flaws: [pick("Dark Secret", 2, "flaw")] })[0]
        expect(one.questions.join(" ")).toContain("debt")
        expect(two.questions.join(" ")).toContain("blood hunt")
    })

    it("ignores merits without a story prompt", () => {
        expect(getRequiredStories({ ...bare(), merits: [pick("Linguistics", 1)] })).toEqual([])
    })
})

describe("getMissingStories", () => {
    it("needs a write-up for each group, and a sphere for Allies, Contacts and Influence", () => {
        const character = { ...bare(), backgrounds: [pick("Contacts", 2), pick("Resources", 1)] }
        expect(getMissingStories(character)).toEqual(["Contacts", "Resources"])

        const written = {
            ...character,
            background_stories: {
                Contacts: { text: "A desk sergeant I grew up with.", sphere: "" },
                Resources: { text: "   ", sphere: "" },
            },
        }
        expect(getMissingStories(written)).toEqual(["Contacts", "Resources"])

        const done = {
            ...character,
            background_stories: {
                Contacts: { text: "A desk sergeant I grew up with.", sphere: "Police" },
                Resources: { text: "Bartending.", sphere: "" },
            },
        }
        expect(getMissingStories(done)).toEqual([])
    })

    it("does not accept a sphere that is not on the list", () => {
        const character = {
            ...bare(),
            backgrounds: [pick("Influence", 1)],
            background_stories: { Influence: { text: "City council aide.", sphere: "Astrology" } },
        }
        expect(getMissingStories(character)).toEqual(["Influence"])
    })
})
