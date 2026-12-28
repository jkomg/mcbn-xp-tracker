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

/**
 * Layout guard (#430 repair 1). jsdom cannot measure layout, so this pins the
 * structure that made the outcome unreadable: a fixed-height box with
 * overflow: hidden clipped the outcome label and the difficulty line once the
 * icons wrapped. The outcome text must sit in a box that can grow, outside any
 * element that clips or scrolls. (The measured check at 390px and desktop
 * widths is e2e-measure/dice-result-box.spec.ts.)
 */
describe("SuccessResults layout", () => {
    const clips = (el: HTMLElement) => {
        const style = el.style
        return (
            ["hidden", "auto", "scroll", "clip"].includes(style.overflow) ||
            ["hidden", "auto", "scroll", "clip"].includes(style.overflowY)
        )
    }
    const fixedHeight = (el: HTMLElement) =>
        [el.style.height, el.style.maxHeight].some((v) => v !== "" && v !== "none")

    const manyIcons = [10, 9, 8, 7, 6, 6, 7, 8, 9, 6, 7, 8, 9, 6, 7].map(reg)

    it.each([
        ["a long label and a difficulty line", [reg(10), hun(10), ...manyIcons], 40],
        ["eight plain successes against difficulty 10", [8, 8, 8, 8, 8, 8, 8, 8].map(reg), 10],
        ["a failed roll with no icons", [reg(2)], 3]
    ])("never clips the outcome text: %s", (_name, dice, difficulty) => {
        show(dice, difficulty as number)
        const box = screen.getByTestId("success-results-box")
        const detail = screen.getByText(/^Difficulty \d+:/)
        expect(fixedHeight(box)).toBe(false)
        expect(clips(box)).toBe(false)
        // No clipping or scrolling ancestor between the detail line and the box.
        for (let el = detail.parentElement; el && el !== box.parentElement; el = el.parentElement) {
            expect(clips(el), `ancestor ${el.tagName} clips`).toBe(false)
            expect(fixedHeight(el), `ancestor ${el.tagName} has a fixed height`).toBe(false)
        }
        // The headline total line is outside the clipping area too.
        const total = screen.getByText(/Total Successes|No successes/)
        for (let el = total.parentElement; el && el !== box.parentElement; el = el.parentElement) {
            expect(clips(el), `ancestor ${el.tagName} clips`).toBe(false)
        }
    })

    it("keeps the icons in their own scroll area so many dice cannot push the text out", () => {
        show(manyIcons, 40)
        const area = screen.getByTestId("success-results-icons")
        expect(area.style.overflowY).toBe("auto")
        expect(area.style.maxHeight).not.toBe("")
        expect(area.contains(screen.getByText(/^Difficulty \d+:/))).toBe(false)
    })
})
