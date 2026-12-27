import { describe, expect, it } from "vitest"
import { Character } from "~/data/Character"
import { disciplines } from "~/data/Disciplines"
import { LORESHEETS } from "~/data/Loresheets"
import { describeEffect } from "~/data/loresheetEffects"
import { amalgamSubstitutes, loresheetPowerProblems } from "~/data/loresheetPowers"
import { powerProblem } from "~/generator/ccPurchases"
import { getBasicTestCharacter } from "./testUtils"

const VOLLGIRRE = "descendant-of-baron-vollgirre"
const ANKOU = "descendant-of-the-ankou"

const named = (discipline: string, name: string, extra: object = {}) => {
    const found = disciplines[discipline].powers.find((p) => p.name === name)
    if (!found) throw new Error(`no power ${name}`)
    return { ...found, ...extra }
}

const sheet = (powers: Character["disciplines"], dots: [string, number][], overrides: Partial<Character> = {}): Character => ({
    ...getBasicTestCharacter(),
    clan: "Toreador",
    merits: [],
    cc_xp_purchases: [],
    disciplines: powers,
    loresheet_purchases: dots.map(([loresheet_id, dot]) => ({ loresheet_id, dot })),
    ...overrides,
})

const LINE =
    "Descendant of Baron Vollgirre • Prodigy of Flesh: once you know 2 Protean powers, Vicissitude must be one of them."

/**
 * The same cases as apps/web/tests/test_cc_loresheet_powers.py runs against the
 * server's check, with the same expected lines: the two must agree (#478).
 */
const CASES: { name: string; powers: () => Character["disciplines"]; dots: [string, number][]; expected: string[] }[] = [
    {
        name: "two Protean powers, no Vicissitude",
        powers: () => [named("protean", "Eyes of the Beast"), named("protean", "Feral Weapons")],
        dots: [[VOLLGIRRE, 2]],
        expected: [LINE],
    },
    {
        name: "two Protean powers with Vicissitude",
        powers: () => [named("protean", "Eyes of the Beast"), named("protean", "Vicissitude")],
        dots: [[VOLLGIRRE, 2]],
        expected: [],
    },
    {
        name: "one Protean power is below the second dot",
        powers: () => [named("protean", "Eyes of the Beast")],
        dots: [[VOLLGIRRE, 2]],
        expected: [],
    },
    {
        name: "no Protean at all",
        powers: () => [named("presence", "Awe")],
        dots: [[VOLLGIRRE, 2]],
        expected: [],
    },
    {
        name: "a Vicissitude held under another Discipline does not count",
        powers: () => [named("protean", "Eyes of the Beast"), named("protean", "Feral Weapons"), { ...named("protean", "Vicissitude"), discipline: "presence" as never }],
        dots: [[VOLLGIRRE, 2]],
        expected: [LINE],
    },
    {
        name: "a client-authored ingrained marker does not hide a power from the count",
        powers: () => [named("protean", "Eyes of the Beast"), named("protean", "Feral Weapons", { source: "ingrained" })],
        dots: [[VOLLGIRRE, 2]],
        expected: [LINE],
    },
    {
        name: "an Ingrained Vicissitude satisfies the rule",
        powers: () => [named("protean", "Eyes of the Beast"), named("protean", "Vicissitude", { source: "ingrained" })],
        dots: [[VOLLGIRRE, 2]],
        expected: [],
    },
    {
        name: "every power tagged ingrained still counts toward the rating",
        powers: () => [named("protean", "Eyes of the Beast", { source: "ingrained" }), named("protean", "Feral Weapons", { source: "ingrained" })],
        dots: [[VOLLGIRRE, 2]],
        expected: [LINE],
    },
    {
        name: "three Protean powers still need it",
        powers: () => [named("protean", "Eyes of the Beast"), named("protean", "Feral Weapons"), named("protean", "Earth Meld")],
        dots: [[VOLLGIRRE, 2]],
        expected: [LINE],
    },
    {
        name: "another dot of the sheet asks nothing",
        powers: () => [named("protean", "Eyes of the Beast"), named("protean", "Feral Weapons")],
        dots: [[VOLLGIRRE, 3]],
        expected: [],
    },
    {
        name: "Ankou 2 asks nothing the creator can check",
        powers: () => [named("oblivion", "Shadow Cloak")],
        dots: [[ANKOU, 2]],
        expected: [],
    },
]

describe("loresheet required powers (#478)", () => {
    it.each(CASES)("$name", ({ powers, dots, expected }) => {
        expect(loresheetPowerProblems(sheet(powers(), dots))).toEqual(expected)
    })

    it("reads a power name trimmed and in any case", () => {
        const powers = [named("protean", "Eyes of the Beast"), { ...named("protean", "Vicissitude"), name: "  vicissitude " }]
        expect(loresheetPowerProblems(sheet(powers, [[VOLLGIRRE, 2]]))).toEqual([])
    })

    it("finds the dot as a Freebies merit too", () => {
        const dot = LORESHEETS.find((l) => l.id === VOLLGIRRE)!.dots.find((d) => d.dot === 2)!
        const character = sheet([named("protean", "Eyes of the Beast"), named("protean", "Feral Weapons")], [], {
            merits: [{ name: `Descendant of Baron Vollgirre: ${dot.name}`, level: 2, summary: "", excludes: [], type: "merit", loresheet_id: VOLLGIRRE, loresheet_dot: 2 }],
        })
        expect(loresheetPowerProblems(character)).toEqual([LINE])
    })

    it("lists the rule on the dot's card", () => {
        const effects = LORESHEETS.find((l) => l.id === VOLLGIRRE)!.dots.find((d) => d.dot === 2)!.effects ?? []
        const text = effects.map(describeEffect)
        expect(text).toContain("Must take Vicissitude by Protean 2 (your second Protean dot)")
        expect(text).toContain("Presence counts for Dominate or Blood Sorcery in Protean amalgams")
        expect(text.some((t) => t.startsWith("At Protean 4") && t.endsWith("(staff check)"))).toBe(true)
    })

    it("marks the Ankou 2 rule for staff, with its text, and requires no power", () => {
        const effects = LORESHEETS.find((l) => l.id === ANKOU)!.dots.find((d) => d.dot === 2)!.effects ?? []
        expect(effects.some((e) => e.kind === "requiresPower")).toBe(false)
        const note = effects.find((e) => e.kind === "staffPowerCheck")
        expect(note).toMatchObject({ discipline: "oblivion" })
        expect(note && "text" in note ? note.text : "").toContain("perception or gaining information")
    })

    it("has no other required-power or staff-check effect in the whole catalogue", () => {
        const found = LORESHEETS.flatMap((l) =>
            l.dots.flatMap((d) =>
                (d.effects ?? []).filter((e) => e.kind === "requiresPower" || e.kind === "staffPowerCheck").map((e) => `${l.id}:${d.dot}:${e.kind}`)
            )
        )
        expect(found.sort()).toEqual([`${ANKOU}:2:staffPowerCheck`, `${VOLLGIRRE}:2:requiresPower`, `${VOLLGIRRE}:2:staffPowerCheck`].sort())
    })
})

describe("Presence in place of Dominate or Blood Sorcery (Descendant of Baron Vollgirre 2, #478)", () => {
    // A Toreador: Presence 2 in clan, Protean 1, nothing in Dominate or Blood Sorcery.
    const toreador = (dots: [string, number][]) =>
        sheet(
            [named("presence", "Awe"), named("presence", "Daunt"), named("protean", "Eyes of the Beast")],
            dots
        )

    it("lets Presence meet a Dominate amalgam of a Protean power", () => {
        const vicissitude = named("protean", "Vicissitude")
        expect(powerProblem(toreador([]), vicissitude)).not.toBeNull()
        expect(powerProblem(toreador([[VOLLGIRRE, 2]]), vicissitude)).toBeNull()
    })

    it("lets Presence meet a Blood Sorcery amalgam of a Protean power", () => {
        const power = named("protean", "Visceral Absorption")
        const withEarlier = (dots: [string, number][]) => ({
            ...toreador(dots),
            disciplines: [...toreador(dots).disciplines, named("protean", "Feral Weapons")],
        })
        // Without the dot Protean is out of clan; with it, only the amalgam is left to meet.
        expect(powerProblem(withEarlier([]), power)).not.toBeNull()
        expect(powerProblem(withEarlier([[VOLLGIRRE, 2]]), power)).toBeNull()
    })

    it("still asks for the Presence rating the amalgam names", () => {
        const onePresence = { ...toreador([[VOLLGIRRE, 2]]), disciplines: toreador([]).disciplines.filter((p) => p.name !== "Daunt") }
        expect(powerProblem(onePresence, named("protean", "Vicissitude"))).toBe("Needs Dominate 2")
    })

    it("does not stand in for other Disciplines", () => {
        const withProtean = { ...toreador([[VOLLGIRRE, 2]]), disciplines: [...toreador([]).disciplines, named("protean", "Feral Weapons"), named("protean", "Earth Meld"), named("protean", "Metamorphosis")] }
        expect(powerProblem(withProtean, named("protean", "The Heart of Darkness"))).toBe("Needs Fortitude 2")
    })

    it("does not stand in for amalgams of other Disciplines", () => {
        const held = toreador([[VOLLGIRRE, 2]])
        expect(amalgamSubstitutes(held, "protean")).toEqual([{ use: "presence", instead: ["dominate", "blood sorcery"] }])
        expect(amalgamSubstitutes(held, "oblivion")).toEqual([])
        expect(amalgamSubstitutes(toreador([]), "protean")).toEqual([])
    })
})
