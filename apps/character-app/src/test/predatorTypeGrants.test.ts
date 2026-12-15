import { describe, expect, it } from "vitest"
import { Character } from "~/data/Character"
import { getRequiredStories } from "~/data/backgroundStories"
import {
    listsWithPredatorTypeGrants,
    predatorTypeGrants,
    withPredatorTypeGrants,
} from "~/data/predatorTypeGrants"
import { getBasicTestCharacter } from "./testUtils"

const sandman = (overrides: Partial<Character> = {}): Character => {
    const base = getBasicTestCharacter()
    return {
        ...base,
        age_category: "neonate",
        backgrounds: [],
        merits: [],
        flaws: [],
        predatorType: { ...base.predatorType, name: "Sandman", pickedMeritsAndFlaws: [] },
        ...overrides,
    }
}

describe("predator-type grants", () => {
    it("Sandman grants Resources •, filed as a background", () => {
        expect(predatorTypeGrants(sandman())).toEqual([
            { name: "Resources", level: 1, type: "merit", background: true },
        ])
    })

    it("grants nothing to mortals and ghouls, whatever predator type is left over", () => {
        expect(predatorTypeGrants(sandman({ age_category: "mortal" }))).toEqual([])
        expect(predatorTypeGrants(sandman({ age_category: "ghoul" }))).toEqual([])
    })

    it("are sent with every draft save, recomputed from the predator type", () => {
        const stale = { ...sandman(), predator_type_grants: [{ name: "Herd", level: 3 }] }
        const payload = withPredatorTypeGrants(stale) as { predator_type_grants: unknown }
        expect(payload.predator_type_grants).toEqual(predatorTypeGrants(sandman()))
        expect(withPredatorTypeGrants(null)).toBeNull()
    })

    it("show in the sidebar lists, keeping a rating raised in Freebies", () => {
        expect(listsWithPredatorTypeGrants(sandman()).backgrounds.map((b) => [b.name, b.level])).toEqual([
            ["Resources", 1],
        ])
        const raised = sandman({
            backgrounds: [{ name: "Resources", level: 3, type: "merit", summary: "", excludes: [] }],
        })
        expect(listsWithPredatorTypeGrants(raised).backgrounds.map((b) => [b.name, b.level])).toEqual([
            ["Resources", 3],
        ])
    })

    it("need a background story", () => {
        expect(getRequiredStories(sandman()).map((r) => r.group.key)).toEqual(["Resources"])
    })
})
