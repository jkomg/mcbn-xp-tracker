/**
 * A draft can hold a dot of a sheet that is banned later (#479). The picker
 * keeps that sheet listed so the dot can be dropped on its own, without
 * touching anything else, and takes no new dots of it.
 */
import { MantineProvider } from "@mantine/core"
import { fireEvent, render, screen, within } from "@testing-library/react"
import { useState } from "react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { Character } from "~/data/Character"
import { computeCcXpSpent } from "~/generator/ccXp"
import LoresheetPicker from "~/generator/components/LoresheetPicker"
import MeritsAndFlawsPicker from "~/generator/components/MeritsAndFlawsPicker"
import { loresheetMeritName } from "~/data/loresheetEffects"
import { getLoresheetById } from "~/data/Loresheets"
import { getBasicTestCharacter } from "./testUtils"

vi.mock("~/utils/api", () => ({
    cc: { getRestrictions: () => new Promise(() => {}) },
}))
vi.mock("~/utils/analytics", () => ({ trackEvent: () => {} }))

beforeEach(() => {
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
        matches: false, media: query, onchange: null,
        addListener: vi.fn(), removeListener: vi.fn(),
        addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn(),
    }))
    window.ResizeObserver = class {
        observe() {}
        unobserve() {}
        disconnect() {}
    }
})

const legacyDraft = (): Character => ({
    ...getBasicTestCharacter(),
    clan: "Toreador",
    age_category: "neonate",
    cc_xp_budget: 200,
    loresheet_purchases: [
        { loresheet_id: "minneapolis", dot: 1 },
        { loresheet_id: "theo-bell", dot: 1 },
    ],
    cc_xp_purchases: [],
})

function renderPicker(initial: Character, Picker: typeof LoresheetPicker = LoresheetPicker) {
    const saved = { current: initial }
    const Harness = () => {
        const [character, setCharacter] = useState(initial)
        return (
            <Picker
                character={character}
                setCharacter={(next) => {
                    saved.current = next
                    setCharacter(next)
                }}
                nextStep={() => {}}
            />
        )
    }
    render(
        <MantineProvider>
            <Harness />
        </MantineProvider>
    )
    if (Picker === LoresheetPicker) fireEvent.click(screen.getByTestId("starting-xp-loresheets-tab"))
    else fireEvent.click(screen.getByRole("tab", { name: "Loresheets" }))
    return saved
}

const sheetCard = (testId: string) => screen.getByTestId(testId).closest("button")!.parentElement!

describe("a banned loresheet the draft already holds", () => {
    it("stays listed so its dot can be dropped alone", () => {
        const initial = legacyDraft()
        const spentBefore = computeCcXpSpent(initial)
        const saved = renderPicker(initial)

        // Banned and not held: not listed at all.
        expect(screen.queryByTestId("ls-closed-the-ruby-throat")).toBeNull()

        fireEvent.click(screen.getByTestId("ls-closed-minneapolis"))
        const card = sheetCard("ls-closed-minneapolis")
        const dot = (name: string) => within(card).getByText(name).closest("button")!

        // A banned dot not held can't be taken.
        expect(dot("The Artist Formerly Known As...")).toBeDisabled()

        fireEvent.click(dot("The Nod Lot"))
        expect(saved.current.loresheet_purchases).toEqual([{ loresheet_id: "theo-bell", dot: 1 }])
        expect(computeCcXpSpent(saved.current)).toBeLessThan(spentBefore)
        // Nothing held is left, so the sheet leaves the list.
        expect(screen.queryByTestId("ls-closed-minneapolis")).toBeNull()
    })
})

const meritFor = (id: string, dot: number) => {
    const ls = getLoresheetById(id)!
    const d = ls.dots.find((x) => x.dot === dot)!
    return { name: loresheetMeritName(ls, d), level: dot, summary: "", excludes: [], type: "merit" as const }
}

describe("a held sheet the character's clan can't take", () => {
    it("Starting XP: stays listed so it can be dropped, and then another bloodline opens", () => {
        const saved = renderPicker({
            ...legacyDraft(),
            loresheet_purchases: [{ loresheet_id: "descendant-of-xaviar", dot: 1 }, { loresheet_id: "theo-bell", dot: 1 }],
        })
        expect(screen.getByTestId("ls-closed-descendant-of-xaviar")).toHaveTextContent("Gangrel only")
        fireEvent.click(screen.getByTestId("ls-closed-descendant-of-xaviar"))
        const card = sheetCard("ls-closed-descendant-of-xaviar")
        fireEvent.click(within(card).getByText("Martyred Ancestor").closest("button")!)
        expect(saved.current.loresheet_purchases).toEqual([{ loresheet_id: "theo-bell", dot: 1 }])
        expect(screen.queryByTestId("ls-closed-descendant-of-xaviar")).toBeNull()
        // Helena, a Toreador bloodline, is open now that Xaviar is gone.
        const header = screen.getByText("Descendant of Helena").closest("button")!
        fireEvent.click(header)
        const dots = within(header.parentElement!).getAllByRole("button").slice(1)
        expect(dots[0]).toBeEnabled()
        fireEvent.click(dots[0])
        expect(saved.current.loresheet_purchases).toContainEqual({ loresheet_id: "descendant-of-helena", dot: 1 })
    })
})

describe("the Freebies picker", () => {
    it("lists a banned sheet the draft holds and drops its dot alone", () => {
        const initial: Character = {
            ...legacyDraft(),
            loresheet_purchases: [],
            merits: [meritFor("minneapolis", 1), meritFor("theo-bell", 1)],
        }
        const saved = renderPicker(initial, MeritsAndFlawsPicker)
        expect(screen.queryByTestId("ls-closed-the-ruby-throat")).toBeNull()
        fireEvent.click(screen.getByTestId("ls-closed-minneapolis"))
        const card = sheetCard("ls-closed-minneapolis")
        fireEvent.click(within(card).getByText("The Nod Lot").closest("button")!)
        expect(saved.current.merits.map((m) => m.name)).toEqual([meritFor("theo-bell", 1).name])
        expect(screen.queryByTestId("ls-closed-minneapolis")).toBeNull()
    })

    it("saves a new loresheet dot with its sheet and dot", () => {
        const saved = renderPicker({ ...legacyDraft(), loresheet_purchases: [], merits: [] }, MeritsAndFlawsPicker)
        const header = screen.getByText("Theo Bell").closest("button")!
        fireEvent.click(header)
        fireEvent.click(within(header.parentElement!).getAllByRole("button")[1])
        expect(saved.current.merits).toEqual([
            expect.objectContaining({ name: meritFor("theo-bell", 1).name, loresheet_id: "theo-bell", loresheet_dot: 1 }),
        ])
    })
})

describe("a sheet that gives something for any dot", () => {
    for (const Picker of [LoresheetPicker, MeritsAndFlawsPicker]) {
        it(`shows it before purchase in ${Picker === LoresheetPicker ? "Starting XP" : "Freebies"}`, () => {
            renderPicker({ ...legacyDraft(), clan: "Tremere", loresheet_purchases: [], merits: [] }, Picker)
            expect(screen.queryByTestId("ls-anydot-revenant-family-ducheski")).toBeNull()
            fireEvent.click(screen.getByText("Revenant Family: Ducheski").closest("button")!)
            expect(screen.getByTestId("ls-anydot-revenant-family-ducheski")).toHaveTextContent(/^Any dot: Retainer •/)
        })
    }
})
