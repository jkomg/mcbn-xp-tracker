import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { describe, expect, it } from "vitest"
import { Ceremonies, characterHasCeremonyPrerequisite } from "~/data/Ceremonies"
import { disciplines } from "~/data/Disciplines"
import { ceremonyProblem } from "~/generator/ccPurchases"
import { getBasicTestCharacter } from "./testUtils"

// Issue #545 item 2. The web app checks Ceremony prerequisites at submit from
// its own copy of `prerequisitePowers` (apps/web/app/cc_ceremonies.py). This
// keeps the copy equal to Ceremonies.ts: a Ceremony added or changed here
// fails until the table is updated. The web app's own test
// (apps/web/tests/test_cc_ceremonies.py) compares the same files.

describe("the web app's table of Ceremony prerequisites", () => {
    it("equals Ceremonies.ts", () => {
        const source = readFileSync(resolve(process.cwd(), "../web/app/cc_ceremonies.py"), "utf8")
        const start = source.indexOf("CEREMONY_PREREQUISITES: dict")
        const block = source.slice(start, source.indexOf("\n}", start))
        const parsed = new Map<string, string[]>()
        for (const line of block.split("\n").slice(1)) {
            const m = line.match(/^\s+(?:'([^']+)'|"([^"]+)"):\s*\((.*)\),$/)
            expect(m, `unparsed table line: ${line}`).not.toBeNull()
            const powers = [...m![3].matchAll(/'([^']+)'|"([^"]+)"/g)].map((p) => p[1] ?? p[2])
            parsed.set(m![1] ?? m![2], powers)
        }
        const expected = new Map(Ceremonies.map((c) => [c.name, c.prerequisitePowers]))
        expect([...parsed]).toEqual([...expected])
        expect(parsed.size).toBeGreaterThan(20)
    })
})

const ceremony = (name: string) => Ceremonies.find((c) => c.name === name)!
const oblivion = (...names: string[]) =>
    (disciplines.oblivion?.powers ?? []).filter((p) => names.includes(p.name))

describe("Ceremony prerequisites in the creator", () => {
    it("names only Oblivion powers the creator offers", () => {
        const powers = new Set((disciplines.oblivion?.powers ?? []).map((p) => p.name))
        for (const c of Ceremonies) {
            for (const need of c.prerequisitePowers) {
                expect(powers.has(need), `${c.name} needs ${need}`).toBe(true)
            }
        }
    })

    it("treats an empty prerequisite list as no prerequisite", () => {
        const maw = ceremony("Maw of Ahriman")
        expect(maw.prerequisitePowers).toEqual([])
        const bare = { ...getBasicTestCharacter(), disciplines: [] }
        expect(characterHasCeremonyPrerequisite(bare, maw)).toBe(true)
    })

    it("lets the Ceremony pickers' check take Maw of Ahriman with only its level", () => {
        const maw = ceremony("Maw of Ahriman")
        const held = oblivion("Shadow Cloak", "Shadow Cast")
        const character = { ...getBasicTestCharacter(), disciplines: held }
        expect(held.length).toBeGreaterThanOrEqual(maw.level)
        expect(ceremonyProblem(character, maw)).toBeNull()
        expect(ceremonyProblem({ ...character, disciplines: held.slice(0, 1) }, maw)).toBe(
            `Needs Oblivion ${maw.level}`
        )
    })

    it("opens Death Rattle to a character who knows Fatal Prediction", () => {
        const rattle = ceremony("Death Rattle")
        expect(rattle.prerequisitePowers).toEqual(["Fatal Prediction"])
        const base = getBasicTestCharacter()
        const knows = { ...base, disciplines: oblivion("Fatal Prediction") }
        expect(characterHasCeremonyPrerequisite(knows, rattle)).toBe(true)
        expect(characterHasCeremonyPrerequisite({ ...base, disciplines: [] }, rattle)).toBe(false)
    })

    it("still requires a named power when the list is not empty", () => {
        const gift = ceremony("The Gift of False Life")
        const bare = { ...getBasicTestCharacter(), disciplines: [] }
        expect(characterHasCeremonyPrerequisite(bare, gift)).toBe(false)
    })
})
