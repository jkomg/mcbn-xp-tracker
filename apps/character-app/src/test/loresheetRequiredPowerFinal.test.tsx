import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { Character } from "~/data/Character"
import { disciplines } from "~/data/Disciplines"
import Final from "~/generator/components/Final"
import StartingXpPurchases from "~/generator/components/StartingXpPurchases"
import { getBasicTestCharacter } from "./testUtils"

// #478: the Review step blocks a submission the server would refuse for a power
// a loresheet dot requires. The pure check is in loresheetPowers.test.ts.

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

const power = (name: string) => disciplines.protean.powers.find((p) => p.name === name)!

const toreador = (names: string[]): Character => ({
    ...getBasicTestCharacter(),
    clan: "Toreador",
    sect: "Camarilla",
    merits: [],
    loresheet_purchases: [{ loresheet_id: "descendant-of-baron-vollgirre", dot: 2 }],
    // Dot 1's specialties and flaw are not the subject here; dot 2 has no open choice.
    disciplines: names.map(power)
})

const renderFinal = (character: Character) =>
    render(
        <MantineProvider>
            <Final character={character} setCharacter={() => {}} setSelectedStep={() => {}} draftId="d1" onFlushSave={async () => "d1"} />
        </MantineProvider>
    )

describe("Review & Submit and a loresheet's required power", () => {
    it("blocks submission, saying which power, while Vicissitude is missing", () => {
        renderFinal(toreador(["Eyes of the Beast", "Feral Weapons"]))
        expect(screen.getByTestId("final-loresheet-required-power-problems")).toHaveTextContent(
            "once you know 2 Protean powers, Vicissitude must be one of them"
        )
        expect(screen.getByTestId("final-submit-button")).toBeDisabled()
    })

    it("says nothing once Vicissitude is known", () => {
        // The button stays off for other reasons here (the dot's Dark Secret wants its story).
        renderFinal(toreador(["Eyes of the Beast", "Vicissitude"]))
        expect(screen.queryByTestId("final-loresheet-required-power-problems")).toBeNull()
    })
})

describe("Starting XP's note on a loresheet-opened Discipline (#478 P3)", () => {
    const open = (character: Character, discipline: string) => {
        render(
            <MantineProvider>
                <StartingXpPurchases tab="disciplines" character={character} remaining={15} onChange={() => {}} />
            </MantineProvider>
        )
        fireEvent.click(screen.getByTestId(`starting-xp-discipline-${discipline}`))
    }
    const brujah = (loresheet_id: string, dot: number): Character => ({
        ...getBasicTestCharacter(),
        clan: "Brujah",
        // Not Auspex or Obfuscate, so the predator type's own Discipline is not what opens them.
        predatorType: { ...getBasicTestCharacter().predatorType, pickedDiscipline: "celerity" },
        merits: [],
        backgrounds: [],
        loresheet_purchases: [{ loresheet_id, dot }]
    })

    it("says Opened when the dot charges the in-clan price (Tegyrius 4: Auspex)", () => {
        open(brujah("tegyrius-the-vizier", 4), "auspex")
        expect(screen.getByText(/Opened\s+by Tegyrius the Vizier/)).toBeTruthy()
        expect(screen.queryByText(/Out-of-clan, allowed/)).toBeNull()
    })

    it("still says Out-of-clan when the dot keeps the out-of-clan price (Kerwiya 1: Obfuscate)", () => {
        open(brujah("descendant-of-kerwiya", 1), "obfuscate")
        expect(screen.getByText(/Out-of-clan, allowed\s+by Descendant of Kerwiya/)).toBeTruthy()
    })

    it("says the Caitiff price for a Caitiff (Kerwiya 1: Obfuscate)", () => {
        open({ ...brujah("descendant-of-kerwiya", 1), clan: "Caitiff" }, "obfuscate")
        expect(screen.getByText(/Charged the Caitiff price, allowed\s+by Descendant of Kerwiya/)).toBeTruthy()
        expect(screen.queryByText(/Out-of-clan, allowed/)).toBeNull()
    })
})
