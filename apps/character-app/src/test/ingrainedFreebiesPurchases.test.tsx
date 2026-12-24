import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { Character, CcXpPurchase, MeritFlaw } from "~/data/Character"
import { disciplines } from "~/data/Disciplines"
import { addCcPurchase, earlierStepView } from "~/generator/ccPurchases"
import MeritsAndFlawsPicker from "~/generator/components/MeritsAndFlawsPicker"
import { getBasicTestCharacter } from "./testUtils"

// #475 review: Freebies works on a sheet without Starting XP purchases, but
// Ingrained Discipline is judged on the complete sheet (as Review & Submit and
// the server do). A Toreador who buys a third Celerity dot with Starting XP
// qualifies, so Freebies must offer it and must not block on a choice of it.

vi.mock("~/utils/api", () => ({
    cc: { getRestrictions: () => new Promise(() => {}) },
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
        dispatchEvent: vi.fn(),
    }))
    window.ResizeObserver = class {
        observe() {}
        unobserve() {}
        disconnect() {}
    }
})

afterEach(cleanup)

const power = (discipline: string, level: number, nth = 0) =>
    disciplines[discipline].powers.filter(
        (p) => p.level === level && p.amalgamPrerequisites.length === 0
    )[nth]

const thirdCelerity: CcXpPurchase = {
    kind: "discipline",
    discipline: "celerity",
    name: power("celerity", 3).name,
}

const ingrained = (detail?: string): MeritFlaw => ({
    name: "Ingrained Discipline",
    level: 0,
    summary: "s",
    excludes: [],
    type: "flaw",
    ...(detail ? { detail } : {}),
})

const toreador = (flaws: MeritFlaw[] = []): Character => ({
    ...getBasicTestCharacter(),
    clan: "Toreador",
    age_category: "neonate",
    cc_xp_budget: 15,
    predatorType: { name: "Osiris", pickedDiscipline: "presence", pickedSpecialties: [], pickedMeritsAndFlaws: [] },
    disciplines: [power("celerity", 1), power("celerity", 2), power("presence", 1), power("presence", 2)],
    rituals: [],
    ceremonies: [],
    backgrounds: [],
    merits: [],
    flaws,
    skillSpecialties: [],
    loresheet_purchases: [],
    cc_xp_purchases: [],
})

const renderFreebies = (full: Character, withFull: boolean) => {
    // What Generator hands the Freebies step.
    const { view } = earlierStepView("merits", full)
    render(
        <MantineProvider>
            <MeritsAndFlawsPicker
                character={view}
                fullCharacter={withFull ? full : undefined}
                setCharacter={() => {}}
                nextStep={() => {}}
            />
        </MantineProvider>
    )
    return view
}

const flawButton = () => screen.getByTestId("flaw-ingrained-discipline-level-0-button")

describe("Ingrained Discipline on Freebies after buying a Discipline dot with Starting XP", () => {
    it("the stripped view really has only 2 Celerity dots", () => {
        const full = addCcPurchase(toreador(), thirdCelerity)
        const { view } = earlierStepView("merits", full)
        expect(full.disciplines.filter((p) => p.discipline === "celerity")).toHaveLength(3)
        expect(view.disciplines.filter((p) => p.discipline === "celerity")).toHaveLength(2)
    })

    it("offers the flaw, judged on the complete sheet", () => {
        const full = addCcPurchase(toreador(), thirdCelerity)
        renderFreebies(full, true)
        fireEvent.click(screen.getByText("Merits & Flaws"))
        expect(flawButton()).not.toBeDisabled()
        expect(screen.queryByTestId("ingrained-none-eligible")).toBeNull()
    })

    it("does not block Confirm for a Celerity choice the full sheet supports", () => {
        const full = addCcPurchase(toreador([ingrained("Celerity")]), thirdCelerity)
        renderFreebies(full, true)
        expect(screen.queryByTestId("ingrained-problem")).toBeNull()
    })

    it("without the full sheet, the stripped view would block it (the bug)", () => {
        const full = addCcPurchase(toreador([ingrained("Celerity")]), thirdCelerity)
        renderFreebies(full, false)
        expect(screen.getByTestId("ingrained-problem")).toBeInTheDocument()
    })

    it("still disables the flaw, with the reason, before any third dot is held", () => {
        renderFreebies(toreador(), true)
        fireEvent.click(screen.getByText("Merits & Flaws"))
        expect(flawButton()).toBeDisabled()
        expect(screen.getByTestId("ingrained-none-eligible")).toBeInTheDocument()
    })
})
