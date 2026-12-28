/**
 * The roller's result box (#430): the outcome label and difficulty line from
 * describeRollOutcome are shown under the successes.
 */
import { MantineProvider } from "@mantine/core"
import { render, screen } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import {
    describeRollOutcome,
    scoreDice
} from "~/character_sheet/components/diceRollModal/diceRollLogic"
import SuccessResults from "~/character_sheet/components/diceRollModal/parts/SuccessResults"

const reg = (value: number) => ({ value, isBloodDie: false })
const hun = (value: number) => ({ value, isBloodDie: true })

beforeEach(() => {
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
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
    } as unknown as typeof ResizeObserver
})

const show = (dice: { value: number; isBloodDie: boolean }[], difficulty?: number | null) => {
    const scored = scoreDice(dice, difficulty)
    render(
        <MantineProvider>
            <SuccessResults
                results={scored.results}
                totalSuccesses={scored.totalSuccesses}
                outcome={describeRollOutcome(scored)}
                primaryColor="grape"
            />
        </MantineProvider>
    )
}

describe("SuccessResults outcome", () => {
    it("shows Messy Critical next to the total", () => {
        show([reg(10), hun(10)])
        expect(screen.getByText(/Total Successes: 4 · Messy Critical/)).toBeTruthy()
    })

    it("shows the difficulty line, with what is missing on a failed roll", () => {
        show([reg(7), reg(2)], 3)
        expect(screen.getByText(/Total Successes: 1 · Failed/)).toBeTruthy()
        expect(screen.getByText("Difficulty 3: missing 2")).toBeTruthy()
    })

    it("shows Bestial Failure on a failed roll with a Hunger 1", () => {
        show([reg(3), hun(1)])
        expect(screen.getByText(/Total Successes: 0 · Bestial Failure/)).toBeTruthy()
    })

    it("labels a failed roll with no icons at all as Failed", () => {
        show([reg(3)])
        expect(screen.getByText("No successes")).toBeTruthy()
        expect(screen.getByText("Failed")).toBeTruthy()
    })

    it("adds nothing for a plain success with no difficulty", () => {
        show([reg(7)])
        expect(screen.getByText("Total Successes: 1")).toBeTruthy()
        expect(screen.queryByText(/Difficulty/)).toBeNull()
    })
})
