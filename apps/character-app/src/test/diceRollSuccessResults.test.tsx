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
        expect(screen.getByText(/Total Successes: 0 · Failed/)).toBeTruthy()
    })

    it("adds nothing for a plain success with no difficulty", () => {
        show([reg(7)])
        expect(screen.getByText("Total Successes: 1")).toBeTruthy()
        expect(screen.queryByText(/Difficulty/)).toBeNull()
    })
})

/**
 * Layout guard (#430 repairs 1-2). jsdom cannot measure layout, so this pins
 * the structure that kept hiding the outcome: the summary (total, outcome,
 * difficulty) comes first, in plain flow, and only the icon grid below it
 * scrolls. Nothing that holds the summary may clip, scroll or have a fixed
 * height. The measured check, at phone and desktop sizes with nothing
 * scrolled into view, is e2e-measure/dice-result-box.spec.ts.
 */
describe("SuccessResults layout", () => {
    const CLIPPING = ["hidden", "auto", "scroll", "clip"]
    const clips = (el: HTMLElement) =>
        CLIPPING.includes(el.style.overflow) ||
        CLIPPING.includes(el.style.overflowX) ||
        CLIPPING.includes(el.style.overflowY)
    const fixedHeight = (el: HTMLElement) =>
        [el.style.height, el.style.maxHeight].some((v) => v !== "" && v !== "none")

    const manyIcons = [10, 9, 8, 7, 6, 6, 7, 8, 9, 6, 7, 8, 9, 6, 7].map(reg)

    it.each([
        ["a long label and a difficulty line", [reg(10), hun(10), ...manyIcons], 40],
        ["eight plain successes against difficulty 10", [8, 8, 8, 8, 8, 8, 8, 8].map(reg), 10],
        ["a failed roll with no icons", [reg(2)], 3]
    ])("keeps the summary out of any clipping or fixed-height element: %s", (_n, dice, difficulty) => {
        show(dice, difficulty as number)
        const box = screen.getByTestId("success-results-box")
        const summary = screen.getByTestId("success-results-summary")
        expect(fixedHeight(box)).toBe(false)
        expect(clips(box)).toBe(false)
        for (const line of [screen.getByText(/Total Successes/), screen.getByText(/^Difficulty \d+:/)]) {
            expect(summary.contains(line)).toBe(true)
            for (let el = line.parentElement; el && el !== box.parentElement; el = el.parentElement) {
                expect(clips(el), `ancestor ${el.tagName} clips`).toBe(false)
                expect(fixedHeight(el), `ancestor ${el.tagName} has a fixed height`).toBe(false)
            }
        }
    })

    it("puts the summary before the icons, and only the icon grid scrolls", () => {
        show(manyIcons, 40)
        const summary = screen.getByTestId("success-results-summary")
        const icons = screen.getByTestId("success-results-icons")
        expect(summary.compareDocumentPosition(icons) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
        expect(icons.style.overflowY).toBe("auto")
        expect(icons.style.maxHeight).not.toBe("")
        expect(icons.contains(summary)).toBe(false)
    })
})
