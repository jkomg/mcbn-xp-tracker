import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { useState } from "react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { CcXpPurchase, Character, MeritFlaw } from "~/data/Character"
import { Ceremonies } from "~/data/Ceremonies"
import { characterHasCeremonyPrerequisite } from "~/data/Ceremonies"
import { buildDisciplinePowerCatalog } from "~/data/disciplinePowerCatalog"
import { disciplines } from "~/data/Disciplines"
import { advancedMeritsAndFlaws } from "~/data/MeritsAndFlawsAdvanced"
import {
    MYSTIC_OF_THE_VOID,
    eligibleMysticPowers,
    mysticKnownPowers,
    mysticLevelProblem,
    mysticPowerCount,
    mysticProblems,
    oblivionPowerLevels
} from "~/data/MysticOfTheVoid"
import {
    addCcPurchase,
    advantageProblem,
    earlierStepView,
    ceremonyProblem,
    removeCcPurchase,
    revalidateCcPurchases,
    setCcPurchasePowers
} from "~/generator/ccPurchases"
import Final from "~/generator/components/Final"
import MeritsAndFlawsPicker from "~/generator/components/MeritsAndFlawsPicker"
import { MeritOrFlawCard } from "~/generator/components/MeritsAndFlawsPicker"
import MysticPowerPicker from "~/generator/components/MysticPowerPicker"
import StartingXpPurchases from "~/generator/components/StartingXpPurchases"
import { getBasicTestCharacter } from "./testUtils"

// Issue #481. Mystic of the Void counts chosen Oblivion powers as known for
// Ceremony prerequisites. The web app's twin of these cases is
// apps/web/tests/test_cc_mystic_of_the_void.py.

vi.mock("~/utils/api", () => ({
    cc: { getRestrictions: () => new Promise(() => {}), submitDraft: vi.fn() }
}))

beforeAll(() => {
    window.matchMedia = vi.fn((query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn()
    }))
    window.ResizeObserver = class {
        observe() {}
        unobserve() {}
        disconnect() {}
    }
})

afterEach(cleanup)

const power = (name: string) => {
    const found = disciplines.oblivion.powers.find((p) => p.name === name)
    if (!found) throw new Error(`no Oblivion power ${name}`)
    return found
}
/** The first n Oblivion powers of level 1, 2, ... in book order, as held powers. */
const held = (...names: string[]) => names.map(power)

const mystic = (level: number, powers?: unknown): MeritFlaw =>
    ({ name: MYSTIC_OF_THE_VOID, level, type: "merit", summary: "", excludes: [], ...(powers === undefined ? {} : { powers }) }) as MeritFlaw

/** A sheet with the given clan, Oblivion powers held, and the merit. */
const sheet = (clan: Character["clan"], known: string[], merit?: MeritFlaw, extra: Partial<Character> = {}): Character => ({
    ...getBasicTestCharacter(),
    clan,
    age_category: "neonate",
    cc_xp_budget: 15,
    sect: "Camarilla",
    predatorType: { name: "" as never, pickedDiscipline: "oblivion" as never, pickedSpecialties: [], pickedMeritsAndFlaws: [] },
    disciplines: held(...known),
    rituals: [],
    ceremonies: [],
    backgrounds: [],
    merits: merit ? [merit] : [],
    flaws: [],
    skillSpecialties: [],
    loresheet_purchases: [],
    cc_xp_purchases: [],
    ...extra
})

// Hecata with Oblivion 3 (Shadow Cloak, Oblivion's Sight, Shadow Cast).
const THREE = ["Shadow Cloak", "Oblivion's Sight", "Shadow Cast"]

describe("how many powers, and who may take two dots", () => {
    it("is one at one dot for anyone", () => {
        for (const clan of ["Brujah", "Lasombra", "Hecata", "Thin-blood"] as const) {
            expect(mysticPowerCount(1, clan)).toBe(1)
            expect(mysticLevelProblem(clan, 1)).toBeNull()
        }
    })
    it("is three at two dots for Hecata and Lasombra only", () => {
        expect(mysticPowerCount(2, "Hecata")).toBe(3)
        expect(mysticPowerCount(2, "Lasombra")).toBe(3)
        expect(mysticLevelProblem("Hecata", 2)).toBeNull()
        for (const clan of ["Brujah", "Tremere", "Caitiff", "Thin-blood", ""] as const) {
            expect(mysticPowerCount(2, clan)).toBe(0)
            expect(mysticLevelProblem(clan, 2)).toMatch(/Hecata and Lasombra only/)
        }
    })
    it("is the merit's own ratings in the data", () => {
        const entry = advancedMeritsAndFlaws.flatMap((c) => c.merits).find((m) => m.name === MYSTIC_OF_THE_VOID)
        expect(entry?.cost).toEqual([1, 2])
    })
})

describe("which powers can be chosen", () => {
    it("offers none to a character with no Oblivion", () => {
        expect(eligibleMysticPowers(sheet("Brujah", []))).toEqual([])
    })
    it("offers powers up to the character's dots in Oblivion, and none they know", () => {
        const eligible = eligibleMysticPowers(sheet("Hecata", THREE)).map((p) => p.name)
        // Three dots: levels 1 to 3; the three held are not offered.
        expect(eligible).toContain("Ashes to Ashes")
        expect(eligible).toContain("Where the Shroud Thins")
        expect(eligible).toContain("Aura of Decay")
        for (const known of THREE) expect(eligible).not.toContain(known)
        expect(eligible).not.toContain("Necrotic Plague")
        expect(eligible).not.toContain("Shadow Step")
    })
    it("counts the dots as the Oblivion powers held", () => {
        const one = eligibleMysticPowers(sheet("Brujah", ["Shadow Cloak"]))
        expect(one.every((p) => p.level === 1)).toBe(true)
        expect(one.map((p) => p.name)).toEqual(["Oblivion's Sight", "Ashes to Ashes", "The Binding Fetter"])
    })
})

describe("what is wrong with the merit", () => {
    it("is nothing when it is not taken", () => {
        expect(mysticProblems(sheet("Hecata", THREE))).toEqual([])
    })
    it("accepts exactly one power at one dot, and three at two dots for Hecata", () => {
        expect(mysticProblems(sheet("Brujah", ["Shadow Cloak"], mystic(1, ["Ashes to Ashes"])))).toEqual([])
        expect(
            mysticProblems(sheet("Hecata", THREE, mystic(2, ["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"])))
        ).toEqual([])
    })
    it.each([
        ["none chosen", mystic(1)],
        ["two at one dot", mystic(1, ["Ashes to Ashes", "The Binding Fetter"])],
        ["a non-list", mystic(1, "Ashes to Ashes")],
        ["a null", mystic(1, null)]
    ])("refuses a wrong count: %s", (_label, merit) => {
        expect(mysticProblems(sheet("Hecata", THREE, merit)).join(" ")).toMatch(/needs exactly 1 Oblivion power/)
    })
    it("wants three at two dots", () => {
        const problems = mysticProblems(sheet("Lasombra", THREE, mystic(2, ["Ashes to Ashes"])))
        expect(problems.join(" ")).toMatch(/needs exactly 3 Oblivion powers chosen \(you have 1\)/)
    })
    it("refuses two dots for another clan, and says why", () => {
        const problems = mysticProblems(sheet("Brujah", THREE, mystic(2, ["Ashes to Ashes"])))
        expect(problems.join(" ")).toMatch(/Hecata and Lasombra only/)
    })
    it("allows it with no Oblivion at all and nothing chosen (owner ruling)", () => {
        expect(mysticProblems(sheet("Brujah", [], mystic(1, [])))).toEqual([])
        expect(mysticProblems(sheet("Hecata", [], mystic(2, [])))).toEqual([])
    })
    it("still refuses a power held under the level rule with no Oblivion dots", () => {
        const problems = mysticProblems(sheet("Brujah", [], mystic(1, ["Ashes to Ashes"])))
        expect(problems.join(" ")).toMatch(/Ashes to Ashes is level 1 and you have 0 dots of Oblivion/)
    })
    it("allows Umbrous Clutch and Arms of Ahriman (no prerequisite check)", () => {
        const c = sheet("Hecata", [...THREE, "Necrotic Plague"], mystic(2, ["Umbrous Clutch", "Arms of Ahriman", "Fatal Prediction"]))
        expect(mysticProblems(c)).toEqual([])
    })
    it("refuses a power the character knows", () => {
        expect(mysticProblems(sheet("Hecata", THREE, mystic(1, ["Shadow Cloak"]))).join(" ")).toMatch(
            /already know Shadow Cloak/
        )
    })
    it("refuses a power above the character's dots", () => {
        const problems = mysticProblems(sheet("Brujah", ["Shadow Cloak"], mystic(1, ["Shadow Cast"])))
        expect(problems.join(" ")).toMatch(/Shadow Cast is level 2 and you have 1 dot of Oblivion/)
    })
    it("refuses a power chosen twice", () => {
        const problems = mysticProblems(sheet("Hecata", THREE, mystic(2, ["Ashes to Ashes", "Ashes to Ashes", "The Binding Fetter"])))
        expect(problems.join(" ")).toMatch(/Ashes to Ashes is chosen twice/)
    })
    it("refuses a name that is not an Oblivion power, and a non-string", () => {
        const problems = mysticProblems(sheet("Hecata", THREE, mystic(2, ["Celerity", 5, "Ashes to Ashes"])))
        expect(problems.join(" ")).toMatch(/Celerity is not an Oblivion power/)
        expect(problems.join(" ")).toMatch(/not a power name/)
    })
    it("refuses a rating that is not one or two", () => {
        expect(mysticProblems(sheet("Hecata", THREE, mystic(3, ["Ashes to Ashes"]))).join(" ")).toMatch(/one or two dot merit/)
    })
    it("re-opens a pick once the character learns the power", () => {
        const chosen = sheet("Hecata", THREE, mystic(1, ["Ashes to Ashes"]))
        expect(mysticProblems(chosen)).toEqual([])
        const learned = { ...chosen, disciplines: [...chosen.disciplines, power("Ashes to Ashes")] }
        expect(mysticProblems(learned).join(" ")).toMatch(/already know Ashes to Ashes/)
        // The pick stays stored (not silently dropped), but no longer counts.
        expect(learned.merits[0].powers).toEqual(["Ashes to Ashes"])
        expect(mysticKnownPowers(learned)).toEqual([])
    })
    it("re-opens a pick when the clan changes under a two-dot choice", () => {
        const two = sheet("Hecata", THREE, mystic(2, ["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"]))
        expect(mysticProblems(two)).toEqual([])
        expect(mysticProblems({ ...two, clan: "Brujah" }).join(" ")).toMatch(/Hecata and Lasombra only/)
    })
})

describe("Oblivion Ceremony prerequisites", () => {
    const ceremony = (name: string) => Ceremonies.find((c) => c.name === name)!
    // The Gift of False Life needs Ashes to Ashes.
    const gift = ceremony("The Gift of False Life")

    it("is not met without the power or the merit", () => {
        expect(characterHasCeremonyPrerequisite(sheet("Brujah", ["Shadow Cloak"]), gift)).toBe(false)
    })
    it("is met by the held power, as before", () => {
        expect(characterHasCeremonyPrerequisite(sheet("Brujah", ["Ashes to Ashes"]), gift)).toBe(true)
    })
    it("is met by a power the merit names", () => {
        const c = sheet("Brujah", ["Shadow Cloak"], mystic(1, ["Ashes to Ashes"]))
        expect(characterHasCeremonyPrerequisite(c, gift)).toBe(true)
        expect(ceremonyProblem({ ...c, disciplines: c.disciplines }, gift)).toBeNull()
    })
    it("counts the powers of a two-dot Hecata, and only those named", () => {
        const c = sheet("Hecata", THREE, mystic(2, ["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"]))
        const knowingStone = ceremony("Knowing Stone")
        expect(characterHasCeremonyPrerequisite(c, gift)).toBe(true)
        expect(characterHasCeremonyPrerequisite(c, ceremony("Summon Spirit"))).toBe(true)
        expect(characterHasCeremonyPrerequisite(c, knowingStone)).toBe(true)
        // Needs Where the Shroud Thins: neither held nor chosen.
        expect(characterHasCeremonyPrerequisite(c, ceremony("Awaken the Homuncular Servant"))).toBe(false)
        expect(mysticKnownPowers(c)).toEqual(["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"])
    })
    it("does not count a power the character could not choose", () => {
        const tooHigh = sheet("Brujah", ["Shadow Cloak"], mystic(1, ["Where the Shroud Thins"]))
        expect(characterHasCeremonyPrerequisite(tooHigh, ceremony("Compel Spirit"))).toBe(false)
        const unknownName = sheet("Brujah", ["Shadow Cloak"], mystic(1, ["Nonsense"]))
        expect(mysticKnownPowers(unknownName)).toEqual([])
    })
    it("does not count more powers than the rating and clan allow", () => {
        const c = sheet("Brujah", THREE, mystic(1, ["Ashes to Ashes", "The Binding Fetter"]))
        expect(mysticKnownPowers(c)).toEqual(["Ashes to Ashes"])
        const brujahTwo = sheet("Brujah", THREE, mystic(2, ["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"]))
        expect(mysticKnownPowers(brujahTwo)).toEqual([])
        expect(characterHasCeremonyPrerequisite(brujahTwo, gift)).toBe(false)
    })
    it("reads the clan without regard to case or spaces", () => {
        expect(mysticPowerCount(2, " hecata " as never)).toBe(3)
        expect(mysticLevelProblem("LASOMBRA" as never, 2)).toBeNull()
        expect(mysticLevelProblem("brujah" as never, 2)).not.toBeNull()
    })
    it("does not count anything without Oblivion dots", () => {
        expect(mysticKnownPowers(sheet("Brujah", [], mystic(1, ["Ashes to Ashes"])))).toEqual([])
    })
    it("survives a malformed sheet", () => {
        for (const powers of ["x", 5, {}, [null, 3, {}]]) {
            expect(() => characterHasCeremonyPrerequisite(sheet("Hecata", THREE, mystic(1, powers)), gift)).not.toThrow()
        }
    })
})

describe("the power picker", () => {
    const Harness = ({ character, level, initial }: { character: Character; level: number; initial?: unknown }) => {
        const [powers, setPowers] = useState<string[] | undefined>(initial as string[] | undefined)
        return (
            <MantineProvider>
                <MysticPowerPicker character={character} entry={{ level, powers }} onChange={setPowers} />
                <output data-testid="chosen">{JSON.stringify(powers ?? null)}</output>
            </MantineProvider>
        )
    }
    const chosen = () => JSON.parse(screen.getByTestId("chosen").textContent ?? "null")
    const box = (name: string) => screen.getByTestId(`mystic-power-${name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")}`)

    it("lists only the powers that can be chosen", () => {
        render(<Harness character={sheet("Hecata", THREE)} level={1} />)
        expect(screen.queryByTestId("mystic-power-shadow-cloak")).toBeNull()
        expect(screen.queryByTestId("mystic-power-necrotic-plague")).toBeNull()
        expect(screen.getByTestId("mystic-power-ashes-to-ashes")).toBeTruthy()
        expect(screen.getByTestId("mystic-count")).toHaveTextContent("choose 1 Oblivion power")
    })
    it("takes one at one dot and locks the rest", () => {
        render(<Harness character={sheet("Hecata", THREE)} level={1} />)
        fireEvent.click(box("Ashes to Ashes"))
        expect(chosen()).toEqual(["Ashes to Ashes"])
        expect(box("The Binding Fetter")).toBeDisabled()
        fireEvent.click(box("Ashes to Ashes"))
        expect(chosen()).toEqual([])
        expect(box("The Binding Fetter")).not.toBeDisabled()
    })
    it("takes three at two dots, no more", () => {
        render(<Harness character={sheet("Lasombra", THREE)} level={2} />)
        for (const name of ["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"]) fireEvent.click(box(name))
        expect(chosen()).toHaveLength(3)
        expect(box("Aura of Decay")).toBeDisabled()
    })
    it("says why nothing is offered with no Oblivion, and that the merit may still be taken", () => {
        render(<Harness character={sheet("Brujah", [])} level={1} />)
        expect(screen.getByTestId("mystic-no-oblivion")).toHaveTextContent("You may still take it")
        expect(screen.queryByTestId("mystic-count")).toBeNull()
        expect(screen.queryByTestId("mystic-power-ashes-to-ashes")).toBeNull()
    })
    it("offers nothing at two dots for a clan that may not, and says why", () => {
        render(<Harness character={sheet("Brujah", THREE)} level={2} />)
        expect(screen.getByTestId("mystic-level-problem")).toHaveTextContent("Hecata and Lasombra only")
        expect(screen.queryByTestId("mystic-power-ashes-to-ashes")).toBeNull()
    })
    it("keeps a pick that no longer qualifies on show, with the reason, and lets it be replaced", () => {
        const learned = sheet("Hecata", [...THREE, "Ashes to Ashes"])
        render(<Harness character={learned} level={1} initial={["Ashes to Ashes"]} />)
        expect(screen.getByTestId("mystic-power-stale")).toHaveTextContent(/Ashes to Ashes: You already know Ashes to Ashes/)
        fireEvent.click(screen.getByTestId("mystic-power-stale").querySelector("input")!)
        expect(chosen()).toEqual([])
        fireEvent.click(box("The Binding Fetter"))
        expect(chosen()).toEqual(["The Binding Fetter"])
    })
    it("shows odd saved entries without crashing, and clears them on any change", () => {
        render(<Harness character={sheet("Hecata", THREE)} level={2} initial={[5, "<b>x</b>", "Ashes to Ashes"] as never} />)
        expect(screen.getAllByTestId("mystic-power-stale")).toHaveLength(2)
        expect(document.body.innerHTML).not.toContain("<b>x</b>")
        fireEvent.click(box("The Binding Fetter"))
        expect(chosen()).toEqual(["Ashes to Ashes", "The Binding Fetter"])
    })
    it("does not crash on a non-list", () => {
        expect(() => render(<Harness character={sheet("Hecata", THREE)} level={1} initial={"Ashes to Ashes" as never} />)).not.toThrow()
    })
})

describe("the Freebies card", () => {
    const entry = advancedMeritsAndFlaws.flatMap((c) => c.merits).find((m) => m.name === MYSTIC_OF_THE_VOID)!
    let latest: MeritFlaw[] = []
    const Card = ({ clan, known, initial = [] }: { clan: Character["clan"]; known: string[]; initial?: MeritFlaw[] }) => {
        const [picked, setPicked] = useState<MeritFlaw[]>(initial)
        latest = picked
        return (
            <MantineProvider>
                <MeritOrFlawCard
                    meritOrFlaw={entry}
                    type="merit"
                    pickedByName={new Map(picked.map((m) => [m.name, m]))}
                    exclusionMap={new Map()}
                    predatorTypeMeritsByName={new Map()}
                    remainingMerits={7}
                    remainingFlaws={0}
                    remainingThinbloodMeritPoints={0}
                    phoneScreen={false}
                    ingrainedOptions={[]}
                    clan={clan}
                    disciplines={held(...known)}
                    setPickedMeritsAndFlaws={setPicked}
                    setRemainingMerits={() => {}}
                    setRemainingFlaws={() => {}}
                    setRemainingThinbloodMeritPoints={() => {}}
                />
            </MantineProvider>
        )
    }
    const button = (level: number) => screen.getByTestId(`merit-mystic-of-the-void-level-${level}-button`)

    it("disables the two-dot option for another clan, with the reason", () => {
        render(<Card clan="Brujah" known={THREE} />)
        expect(button(1)).not.toBeDisabled()
        expect(button(2)).toBeDisabled()
        expect(button(2)).toHaveAttribute("title", "Two dots is for Hecata and Lasombra only")
        expect(screen.getByTestId("mystic-two-dot-note")).toBeTruthy()
    })
    it("allows both ratings to Hecata and Lasombra", () => {
        for (const clan of ["Hecata", "Lasombra"] as const) {
            cleanup()
            render(<Card clan={clan} known={THREE} />)
            expect(button(1)).not.toBeDisabled()
            expect(button(2)).not.toBeDisabled()
        }
    })
    it("can be taken with no Oblivion, with a note instead of a block", () => {
        render(<Card clan="Hecata" known={[]} />)
        expect(button(1)).not.toBeDisabled()
        expect(button(2)).not.toBeDisabled()
        expect(screen.getByTestId("mystic-none-eligible")).toHaveTextContent("You may still take it")
        fireEvent.click(button(1))
        expect(latest[0]).toMatchObject({ name: MYSTIC_OF_THE_VOID, level: 1 })
        expect(screen.getByTestId("mystic-no-oblivion")).toBeTruthy()
    })
    it("marks Umbrous Clutch as one staff will check", () => {
        render(<Card clan="Hecata" known={[...THREE, "Necrotic Plague"]} initial={[mystic(1, [])]} />)
        expect(screen.getByText("Umbrous Clutch (level 4, Sabbat-restricted: staff will check)")).toBeTruthy()
    })
    it("shows the picker once taken, and keeps the powers (trimmed) across a change of rating", () => {
        render(<Card clan="Hecata" known={THREE} />)
        fireEvent.click(button(2))
        expect(screen.getByTestId("mystic-picker")).toBeTruthy()
        for (const name of ["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"]) {
            fireEvent.click(screen.getByTestId(`mystic-power-${name.toLowerCase().replace(/\s+/g, "-")}`))
        }
        expect(latest[0].powers).toEqual(["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"])
        fireEvent.click(button(1))
        expect(latest[0]).toMatchObject({ level: 1, powers: ["Ashes to Ashes"] })
    })
})

describe("Starting XP", () => {
    const buy = (dots = 1, powers?: string[]): CcXpPurchase => ({ kind: "merit", name: MYSTIC_OF_THE_VOID, dots, ...(powers ? { powers } : {}) })
    const entry = (c: Character) => c.merits.find((m) => m.name === MYSTIC_OF_THE_VOID)
    const render_ = (character: Character, onChange: (c: Character) => void = () => {}) =>
        render(
            <MantineProvider>
                <StartingXpPurchases tab="advantages" character={character} remaining={15} onChange={onChange} />
            </MantineProvider>
        )

    it("is allowed with no Oblivion, and refused at two dots for another clan", () => {
        const merit = advancedMeritsAndFlaws.flatMap((c) => c.merits).find((m) => m.name === MYSTIC_OF_THE_VOID)!
        expect(advantageProblem(sheet("Hecata", []), merit, 1)).toBeNull()
        expect(advantageProblem(sheet("Brujah", THREE), merit, 2)).toBe("Two dots is for Hecata and Lasombra only")
        expect(advantageProblem(sheet("Brujah", THREE), merit, 1)).toBeNull()
        expect(advantageProblem(sheet("Hecata", THREE), merit, 2)).toBeNull()
        expect(addCcPurchase(sheet("Brujah", []), buy(1, [])).merits).toHaveLength(1)
    })
    it("shows the buy buttons with the reason on the two-dot one", () => {
        render_(sheet("Brujah", THREE))
        expect(screen.getByTestId("starting-xp-buy-mystic-of-the-void-1")).not.toBeDisabled()
        expect(screen.getByTestId("starting-xp-buy-mystic-of-the-void-2")).toBeDisabled()
        expect(screen.getByTestId("starting-xp-buy-mystic-of-the-void-2")).toHaveAttribute(
            "title",
            "Two dots is for Hecata and Lasombra only"
        )
        cleanup()
        render_(sheet("Lasombra", THREE))
        expect(screen.getByTestId("starting-xp-buy-mystic-of-the-void-2")).not.toBeDisabled()
    })
    it("is bought without powers, which Review & Submit then asks for", () => {
        const c = addCcPurchase(sheet("Hecata", THREE), buy(1))
        expect(entry(c)?.level).toBe(1)
        expect(mysticProblems(c).join(" ")).toMatch(/needs exactly 1 Oblivion power/)
    })
    it("keeps the powers it was bought with through every replay", () => {
        const c = addCcPurchase(sheet("Hecata", THREE), buy(1, ["Ashes to Ashes"]))
        for (const replayed of [c, revalidateCcPurchases(c)]) {
            expect(entry(replayed)?.powers).toEqual(["Ashes to Ashes"])
            expect(replayed.cc_xp_purchases?.[0].powers).toEqual(["Ashes to Ashes"])
            expect(mysticProblems(replayed)).toEqual([])
        }
    })
    it("sets the powers on the entry and on every purchase, and a raise carries the held ones", () => {
        const first = addCcPurchase(sheet("Hecata", THREE), buy(1))
        const edited = setCcPurchasePowers(first, ["Ashes to Ashes"])
        const raised = addCcPurchase(edited, buy(1))
        expect(entry(raised)?.level).toBe(2)
        expect(raised.cc_xp_purchases?.map((p) => p.powers)).toEqual([["Ashes to Ashes"], ["Ashes to Ashes"]])
        const three = setCcPurchasePowers(raised, ["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"])
        for (const c of [three, revalidateCcPurchases(three)]) {
            expect(entry(c)?.powers).toEqual(["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"])
            expect(c.cc_xp_purchases?.map((p) => p.powers)).toEqual([
                ["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"],
                ["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"]
            ])
            expect(mysticProblems(c)).toEqual([])
        }
    })
    it("is dropped with its powers when undone", () => {
        const c = addCcPurchase(sheet("Hecata", THREE), buy(1, ["Ashes to Ashes"]))
        expect(entry(removeCcPurchase(c, 0))).toBeUndefined()
    })
    it("is picked from the bought list", () => {
        let next: Character | undefined
        render_(addCcPurchase(sheet("Hecata", THREE), buy(1)), (c) => (next = c))
        const picker = screen.getByTestId("starting-xp-mystic")
        fireEvent.click(picker.querySelector('[data-testid="mystic-power-ashes-to-ashes"]')!)
        expect(entry(next!)?.powers).toEqual(["Ashes to Ashes"])
        expect(next!.cc_xp_purchases?.[0].powers).toEqual(["Ashes to Ashes"])
    })
    it("lets a ceremony be bought on a power the merit names", () => {
        const c = addCcPurchase(sheet("Brujah", ["Shadow Cloak", "Oblivion's Sight"]), buy(1, ["Ashes to Ashes"]))
        const gift = Ceremonies.find((x) => x.name === "The Gift of False Life")!
        expect(ceremonyProblem(c, gift)).toBeNull()
        // Take the merit's power away and the prerequisite goes with it.
        expect(ceremonyProblem(setCcPurchasePowers(c, []), gift)).toBe("Needs Ashes to Ashes")
    })
    it("removes a bought Ceremony when its power is unticked and nothing else holds it", () => {
        const bought = [buy(1, ["Ashes to Ashes"]), { kind: "ceremony", name: "The Gift of False Life" } as CcXpPurchase]
            .reduce((x, p) => addCcPurchase(x, p), sheet("Brujah", ["Shadow Cloak", "Oblivion's Sight"]))
        expect((bought.ceremonies ?? []).map((x) => x.name)).toEqual(["The Gift of False Life"])
        const unticked = setCcPurchasePowers(bought, [])
        expect(unticked.ceremonies ?? []).toEqual([])
        expect((unticked.cc_xp_purchases ?? []).map((p) => p.name)).toEqual([MYSTIC_OF_THE_VOID])
    })
})

describe("replacing a pick under a Ceremony bought on it", () => {
    const gift = (): CcXpPurchase => ({ kind: "ceremony", name: "The Gift of False Life" })
    const ashes = (): CcXpPurchase => ({ kind: "discipline", discipline: "oblivion", name: "Ashes to Ashes" })
    const mysticBuy = (powers: string[]): CcXpPurchase => ({ kind: "merit", name: MYSTIC_OF_THE_VOID, dots: 1, powers })
    const names = (c: Character) => (c.cc_xp_purchases ?? []).map((p) => p.name)

    // Mystic names Ashes to Ashes, buy the Gift of False Life on it, then buy Ashes to Ashes.
    const sequence = () =>
        [mysticBuy(["Ashes to Ashes"]), gift(), ashes()].reduce(
            (c, p) => addCcPurchase(c, p),
            sheet("Hecata", ["Shadow Cloak"])
        )

    it("keeps the Ceremony the final character still qualifies for", () => {
        const before = sequence()
        expect(names(before)).toEqual([MYSTIC_OF_THE_VOID, "The Gift of False Life", "Ashes to Ashes"])
        const changed = setCcPurchasePowers(before, ["The Binding Fetter"])
        expect(changed.ceremonies?.map((c) => c.name)).toEqual(["The Gift of False Life"])
        expect(names(changed)).toContain("The Gift of False Life")
        expect(changed.disciplines.map((p) => p.name)).toContain("Ashes to Ashes")
        expect(changed.merits[0].powers).toEqual(["The Binding Fetter"])
        expect(mysticProblems(changed)).toEqual([])
        // A further replay is stable.
        expect(names(revalidateCcPurchases(changed))).toEqual(names(changed))
    })

    it("still drops a Ceremony nothing holds the prerequisite for", () => {
        const changed = setCcPurchasePowers(sequence(), ["The Binding Fetter"])
        // Undo Ashes to Ashes: the Ceremony then rests on nothing.
        const index = (changed.cc_xp_purchases ?? []).findIndex((p) => p.name === "Ashes to Ashes")
        const without = removeCcPurchase(changed, index)
        expect(names(without)).not.toContain("The Gift of False Life")
        expect(without.ceremonies ?? []).toEqual([])
    })

    it("does not let a Ceremony with no purchase behind its prerequisite in", () => {
        const c = [mysticBuy(["Ashes to Ashes"]), gift()].reduce((x, p) => addCcPurchase(x, p), sheet("Hecata", ["Shadow Cloak"]))
        expect(names(c)).toContain("The Gift of False Life")
        expect(names(setCcPurchasePowers(c, ["The Binding Fetter"]))).not.toContain("The Gift of False Life")
    })
})

describe("reopening Freebies after Starting XP raised the merit", () => {
    const flaws: MeritFlaw[] = [
        { name: "Folkloric Bane", level: 1, type: "flaw", summary: "s", excludes: [], detail: "Silver" },
        { name: "Folkloric Block", level: 1, type: "flaw", summary: "s", excludes: [], detail: "Running water" }
    ]
    const THREE_POWERS = ["Ashes to Ashes", "The Binding Fetter", "Fatal Prediction"]
    // One dot at Freebies, raised to two with Starting XP, three powers chosen.
    const raised = (powers: string[] = THREE_POWERS, clan: Character["clan"] = "Hecata"): Character => {
        const base = sheet(clan, THREE, mystic(1, []), { flaws })
        const bought = addCcPurchase(base, { kind: "merit", name: MYSTIC_OF_THE_VOID, dots: 1 })
        return setCcPurchasePowers(bought, powers)
    }
    let saved: Character | undefined
    const open = (full: Character) => {
        const { view, save } = earlierStepView("merits", full)
        saved = undefined
        render(
            <MantineProvider>
                <MeritsAndFlawsPicker
                    character={view}
                    fullCharacter={full}
                    setCharacter={(c) => (saved = save(c))}
                    nextStep={() => {}}
                />
            </MantineProvider>
        )
        return view
    }
    const confirm = () => screen.getByTestId("merits-confirm-button")

    it("starts from the state the report describes", () => {
        const full = raised()
        expect(full.merits[0]).toMatchObject({ level: 2, powers: THREE_POWERS })
        const view = earlierStepView("merits", full).view
        expect(view.merits[0]).toMatchObject({ level: 1, powers: THREE_POWERS })
    })

    it("keeps Confirm enabled, and the powers survive an unrelated edit and the replay", () => {
        open(raised())
        expect(screen.queryByTestId("mystic-problem")).toBeNull()
        expect(confirm()).not.toBeDisabled()
        fireEvent.click(screen.getByTestId("merit-resources-level-1-button"))
        expect(confirm()).not.toBeDisabled()
        fireEvent.click(confirm())
        expect(saved).toBeDefined()
        const mystic_ = saved!.merits.find((m) => m.name === MYSTIC_OF_THE_VOID)
        expect(mystic_).toMatchObject({ level: 2, powers: THREE_POWERS })
        expect(saved!.cc_xp_purchases?.find((p) => p.name === MYSTIC_OF_THE_VOID)?.powers).toEqual(THREE_POWERS)
        expect(mysticProblems(saved!)).toEqual([])
        expect(saved!.backgrounds.some((b) => b.name === "Resources")).toBe(true)
    })

    it("still catches a true count mismatch: too few for the raised rating", () => {
        open(raised(["Ashes to Ashes", "The Binding Fetter"]))
        expect(screen.getByTestId("mystic-problem")).toHaveTextContent("needs exactly 3 Oblivion powers chosen (you have 2)")
        expect(confirm()).toBeDisabled()
    })

    it("still catches a true count mismatch: three powers at one dot with no raise", () => {
        const view = sheet("Hecata", THREE, mystic(1, THREE_POWERS), { flaws })
        open(view)
        expect(screen.getByTestId("mystic-problem")).toHaveTextContent("needs exactly 1 Oblivion power chosen (you have 3)")
        expect(confirm()).toBeDisabled()
    })

    it("still catches a raise another clan may not take (the raise is dropped, three powers are too many)", () => {
        open(raised(THREE_POWERS, "Brujah"))
        expect(screen.getByTestId("mystic-problem")).toHaveTextContent("needs exactly 1 Oblivion power chosen (you have 3)")
        expect(confirm()).toBeDisabled()
    })
})

describe("Review & Submit", () => {
    const renderFinal = (character: Character) =>
        render(
            <MantineProvider>
                <Final
                    character={character}
                    setCharacter={() => {}}
                    setSelectedStep={() => {}}
                    draftId="d1"
                    onFlushSave={async () => "d1"}
                />
            </MantineProvider>
        )

    it("blocks submission, saying why, while the powers are not chosen", () => {
        renderFinal(sheet("Hecata", THREE, mystic(1)))
        expect(screen.getByTestId("final-mystic-problems")).toHaveTextContent("needs exactly 1 Oblivion power")
        expect(screen.getByTestId("final-submit-button")).toBeDisabled()
    })
    it("blocks a pick that has become invalid", () => {
        renderFinal(sheet("Hecata", [...THREE, "Ashes to Ashes"], mystic(1, ["Ashes to Ashes"])))
        expect(screen.getByTestId("final-mystic-problems")).toHaveTextContent("already know Ashes to Ashes")
        expect(screen.getByTestId("final-submit-button")).toBeDisabled()
    })
    it("lets it through once chosen", () => {
        renderFinal(sheet("Hecata", THREE, mystic(1, ["Ashes to Ashes"])))
        expect(screen.queryByTestId("final-mystic-problems")).toBeNull()
        expect(screen.getByTestId("final-submit-button")).not.toBeDisabled()
    })
})

describe("the web app's table of Oblivion powers", () => {
    // The web app keeps no table of its own: cc_mystic_of_the_void.py reads the
    // Oblivion entries of discipline-power-catalog.json (npm run catalog), which is
    // buildDisciplinePowerCatalog() written out. So what it will know is what this
    // builds, and it must equal the powers the creator offers.
    it("is the catalogue's Oblivion entries, which equal the creator's", () => {
        const fromCatalogue = new Map(
            buildDisciplinePowerCatalog()
                .filter((e) => e.discipline === "oblivion")
                .map((e) => [e.name, e.level] as const)
        )
        expect(fromCatalogue).toEqual(oblivionPowerLevels())
        expect(fromCatalogue.size).toBeGreaterThan(20)
    })
})
