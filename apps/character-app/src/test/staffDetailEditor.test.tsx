import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { useState } from "react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import type { Character, MeritFlaw } from "~/data/Character"
import { addCcPurchase } from "~/generator/ccPurchases"
import { disciplineDetailOptions, eligibleIngrainedDisciplines, textDetailProblems } from "~/data/MeritFlawDetail"
import SheetMeritsAndFlaws from "~/character_sheet/sections/MeritsAndFlaws"
import type { SheetOptions } from "~/character_sheet/CharacterSheet"
import { getBasicTestCharacter } from "./testUtils"

// Issue #531. The staff draft editor sets a merit or flaw's detail on the sheet
// view. Ingrained Discipline offers every known Discipline (staff may waive the
// clan limit), not only the ones the player's picker allows.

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
    Element.prototype.scrollIntoView = vi.fn()
})

afterEach(cleanup)

const flaw = (name: string, detail?: string): MeritFlaw => ({
    name,
    level: name === "Ingrained Discipline" ? 0 : 1,
    summary: "s",
    excludes: [],
    type: "flaw",
    ...(detail ? { detail } : {})
})

let latest: Character

const Harness = ({ initial, canEditDetails }: { initial: Character; canEditDetails: boolean }) => {
    const [character, setCharacter] = useState(initial)
    latest = character
    const options: SheetOptions = {
        mode: "play",
        primaryColor: "red",
        character,
        setCharacter,
        diceModalOpened: false,
        preferences: {} as SheetOptions["preferences"],
        onUpdatePreferences: () => {},
        canEditDetails
    }
    return (
        <MantineProvider>
            <SheetMeritsAndFlaws options={options} />
        </MantineProvider>
    )
}

const sheet = (flaws: MeritFlaw[], merits: MeritFlaw[] = []): Character => ({
    ...getBasicTestCharacter(),
    clan: "Toreador",
    predatorType: { ...getBasicTestCharacter().predatorType, name: "", pickedMeritsAndFlaws: [] },
    flaws,
    merits,
    backgrounds: [],
    disciplines: [],
    cc_xp_purchases: []
})

describe("staff set a detail on the sheet view", () => {
    it("offers every known Discipline for Ingrained Discipline, not only the eligible ones", () => {
        const character = sheet([flaw("Ingrained Discipline", "Auspex")])
        // Nothing is held, so the player's picker would offer nothing at all.
        expect(eligibleIngrainedDisciplines(character)).toEqual([])
        render(<Harness initial={character} canEditDetails />)
        fireEvent.click(screen.getByTestId("staff-detail-Ingrained Discipline"))
        const offered = screen.getAllByRole("option").map((o) => o.textContent)
        expect(offered).toEqual(disciplineDetailOptions())
        expect(offered).toContain("Thin-Blood Alchemy")
    })

    it("saves a Discipline outside the clan onto the flaw", () => {
        render(<Harness initial={sheet([flaw("Ingrained Discipline", "Auspex")])} canEditDetails />)
        fireEvent.click(screen.getByTestId("staff-detail-Ingrained Discipline"))
        fireEvent.click(screen.getByRole("option", { name: "Potence" }))
        expect(latest.flaws[0]).toMatchObject({ name: "Ingrained Discipline", detail: "Potence" })
        expect(screen.getByText("Ingrained Discipline (Potence)")).toBeInTheDocument()
    })

    it("sets one that has no Discipline yet", () => {
        render(<Harness initial={sheet([flaw("Ingrained Discipline")])} canEditDetails />)
        fireEvent.click(screen.getByTestId("staff-detail-Ingrained Discipline"))
        fireEvent.click(screen.getByRole("option", { name: "Celerity" }))
        expect(latest.flaws[0].detail).toBe("Celerity")
    })

    it("uses the player's own text input for a merit or flaw on the required list", () => {
        render(<Harness initial={sheet([flaw("Folkloric Bane", "Silver")])} canEditDetails />)
        fireEvent.change(screen.getByTestId("staff-detail-Folkloric Bane"), { target: { value: "Running water" } })
        expect(latest.flaws[0].detail).toBe("Running water")
    })

    it("uses the player's clan list for Inherited Bane", () => {
        render(<Harness initial={sheet([flaw("Inherited Bane", "Brujah")])} canEditDetails />)
        fireEvent.click(screen.getByTestId("staff-detail-Inherited Bane"))
        fireEvent.click(screen.getByRole("option", { name: "Ventrue" }))
        expect(latest.flaws[0].detail).toBe("Ventrue")
    })

    it("sets the detail of a merit", () => {
        const merit: MeritFlaw = { ...flaw("Discipline Affinity", "Auspex"), type: "merit" }
        render(<Harness initial={sheet([], [merit])} canEditDetails />)
        fireEvent.click(screen.getByTestId("staff-detail-Discipline Affinity"))
        fireEvent.click(screen.getByRole("option", { name: "Potence" }))
        expect(latest.merits[0].detail).toBe("Potence")
    })

    it("leaves other merits and flaws without a control", () => {
        render(<Harness initial={sheet([flaw("Shunned")])} canEditDetails />)
        expect(screen.queryByTestId("staff-detail-Shunned")).toBeNull()
    })

    it("shows no control on a player's own sheet", () => {
        render(<Harness initial={sheet([flaw("Ingrained Discipline", "Auspex"), flaw("Folkloric Bane", "Silver")])} canEditDetails={false} />)
        expect(screen.queryByTestId("staff-detail-Ingrained Discipline")).toBeNull()
        expect(screen.queryByTestId("staff-detail-Folkloric Bane")).toBeNull()
    })

    describe("an item bought with Starting XP", () => {
        const bought = (): Character =>
            addCcPurchase(
                {
                    ...sheet([]),
                    age_category: "neonate",
                    cc_xp_budget: 15,
                    predatorType: { name: "Osiris", pickedDiscipline: "presence", pickedSpecialties: [], pickedMeritsAndFlaws: [] },
                    rituals: [],
                    ceremonies: [],
                    skillSpecialties: [],
                    loresheet_purchases: []
                },
                { kind: "merit", name: "Object of Power", dots: 1, detail: "A sword" }
            )

        it("changes the sheet's detail and the purchase's together", () => {
            const c = bought()
            expect(c.merits[0].detail).toBe("A sword")
            render(<Harness initial={c} canEditDetails />)
            fireEvent.change(screen.getByTestId("staff-detail-Object of Power"), { target: { value: "A shield" } })
            expect(latest.merits[0].detail).toBe("A shield")
            expect(latest.cc_xp_purchases?.[0].detail).toBe("A shield")
            expect(textDetailProblems(latest)).toEqual([])
        })

        it("clears the purchase's detail when the field is cleared", () => {
            render(<Harness initial={bought()} canEditDetails />)
            fireEvent.change(screen.getByTestId("staff-detail-Object of Power"), { target: { value: "" } })
            expect(latest.merits[0].detail).toBeUndefined()
            expect(latest.cc_xp_purchases?.[0].detail).toBeUndefined()
        })

        it("leaves a purchase that carries a different detail alone", () => {
            const c = bought()
            const other = { kind: "merit" as const, name: "Object of Power", dots: 1, detail: "A ring" }
            const two: Character = { ...c, cc_xp_purchases: [...(c.cc_xp_purchases ?? []), other] }
            render(<Harness initial={two} canEditDetails />)
            fireEvent.change(screen.getByTestId("staff-detail-Object of Power"), { target: { value: "A shield" } })
            expect(latest.merits[0].detail).toBe("A shield")
            expect(latest.cc_xp_purchases?.map((p) => p.detail)).toEqual(["A shield", "A ring"])
        })

        it("keeps a rating staff changed by hand and every other field", () => {
            const c = bought()
            const adjusted: Character = { ...c, merits: c.merits.map((m) => ({ ...m, level: 2 })) }
            render(<Harness initial={adjusted} canEditDetails />)
            fireEvent.change(screen.getByTestId("staff-detail-Object of Power"), { target: { value: "A shield" } })
            expect(latest.merits[0]).toMatchObject({ level: 2, detail: "A shield" })
            expect(latest.cc_xp_purchases?.[0]).toMatchObject({ dots: 1, detail: "A shield" })
            expect({ ...latest, merits: [], cc_xp_purchases: [] }).toEqual({ ...adjusted, merits: [], cc_xp_purchases: [] })
        })
    })
})
