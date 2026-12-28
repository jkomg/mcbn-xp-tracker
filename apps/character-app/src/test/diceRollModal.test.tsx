/**
 * The roll modal, rendered on the phone layout (#430 slice 1): the optional
 * Difficulty field and the 3-die cap on the mobile Willpower reroll.
 */
import { MantineProvider } from "@mantine/core"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import DiceRollModal from "~/character_sheet/components/diceRollModal/DiceRollModal"
import { useDiceRollModalStore } from "~/character_sheet/stores/diceRollModalStore"
import type { Character } from "~/data/Character"
import { getBasicTestCharacter } from "./testUtils"

vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }))

/** The face the next roll will show: crypto is mocked to return these in order. */
let faces: number[] = []
const queue = (...values: number[]) => {
    faces = [...values]
}

beforeEach(() => {
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
        matches: true, // every max-width query matches: the phone layout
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
    vi.spyOn(globalThis.crypto, "getRandomValues").mockImplementation(((arr: Uint32Array) => {
        const face = faces.shift() ?? 1
        arr[0] = Math.floor(((face - 1 + 0.5) / 10) * 2 ** 32)
        return arr
    }) as typeof crypto.getRandomValues)
    useDiceRollModalStore.getState().reset()
})

afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
})

/** Phone layout (default) or desktop layout. */
const setPhone = (phone: boolean) => {
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
        matches: phone,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn()
    }))
}

const mount = (character?: Character, setCharacter?: (c: Character) => void) =>
    render(
        <MantineProvider>
            <DiceRollModal
                opened
                onClose={() => {}}
                primaryColor="grape"
                character={character}
                setCharacter={setCharacter}
            />
        </MantineProvider>
    )

const roll = async (count: number) => {
    act(() => useDiceRollModalStore.getState().setDiceCount(count))
    fireEvent.click(await screen.findByRole("button", { name: "Roll Dice" }))
}

describe("Difficulty field", () => {
    it("is optional: blank, a roll with no successes is Failed with no difficulty line", async () => {
        queue(2, 3)
        mount()
        expect(screen.getByLabelText(/Difficulty \(optional\)/)).toHaveProperty("value", "")
        await roll(2)
        expect(await screen.findByText(/Total Successes: 0 · Failed/)).toBeTruthy()
        expect(screen.queryByText(/^Difficulty \d/)).toBeNull()
    })

    it("a difficulty above the successes fails the roll and shows what is missing", async () => {
        queue(8, 2)
        mount()
        await userEvent.type(screen.getByLabelText(/Difficulty \(optional\)/), "3")
        await roll(2)
        expect(await screen.findByText(/Total Successes: 1 · Failed/)).toBeTruthy()
        expect(screen.getByText("Difficulty 3: missing 2")).toBeTruthy()
    })

    it("meeting the difficulty is a Success with the margin", async () => {
        queue(8, 9)
        mount()
        await userEvent.type(screen.getByLabelText(/Difficulty \(optional\)/), "1")
        await roll(2)
        expect(await screen.findByText(/Total Successes: 2 · Success/)).toBeTruthy()
        expect(screen.getByText("Difficulty 1: margin of 1")).toBeTruthy()
    })
})

describe("mobile Willpower reroll cap", () => {
    it("rerolls only the 3 lowest failed dice and charges 1 Willpower", async () => {
        const setCharacter = vi.fn()
        // Five failed dice, then five 8s waiting: an uncapped reroll would use all of them.
        queue(5, 3, 4, 1, 2, 8, 8, 8, 8, 8)
        mount(getBasicTestCharacter(), setCharacter)
        await roll(5)
        await screen.findByText("No successes")
        expect(screen.getByText("3 WP rerollable")).toBeTruthy()

        const refresh = document.querySelector("button .tabler-icon-refresh")?.closest("button")
        expect(refresh).toBeTruthy()
        fireEvent.click(refresh as HTMLElement)

        // 1, 2 and 3 were rerolled (to 8s); the 4 and the 5 stayed.
        await waitFor(() => expect(screen.getByText(/Total Successes: 3/)).toBeTruthy())
        expect(setCharacter).toHaveBeenCalledTimes(1)
        expect(
            setCharacter.mock.calls[0][0].ephemeral.superficialWillpowerDamage
        ).toBe(1)
        expect(faces).toEqual([8, 8]) // only 3 dice were rerolled
    })
})

describe("modal body scrolls instead of clipping (#430 repair 2)", () => {
    it("desktop: the body is a keyboard-focusable scroll region, not overflow hidden", async () => {
        setPhone(false)
        mount()
        const body = await screen.findByTestId("dice-modal-body")
        expect(body.style.overflowY).toBe("auto")
        expect(body.getAttribute("tabindex")).toBe("0")
        expect(body.style.overflow).not.toBe("hidden")
    })

    it("phone: the one scroll region is the wrapper around the content", async () => {
        mount()
        const bodies = await screen.findAllByTestId("dice-modal-body")
        expect(bodies).toHaveLength(1)
        expect(bodies[0].style.overflowY).toBe("auto")
        expect(bodies[0].getAttribute("tabindex")).toBe("0")
    })

    it("the result (summary first) sits above the dice area on desktop", async () => {
        setPhone(false)
        vi.useFakeTimers({ shouldAdvanceTime: true })
        try {
            queue(8, 2)
            mount()
            act(() => useDiceRollModalStore.getState().setDiceCount(2))
            fireEvent.click(await screen.findByRole("button", { name: "Roll Dice" }))
            await act(async () => {
                await vi.advanceTimersByTimeAsync(2000)
            })
            const summary = await screen.findByTestId("success-results-summary")
            const body = screen.getByTestId("dice-modal-body")
            expect(body.contains(summary)).toBe(true)

            // DOM order: the child of the body that holds the result comes BEFORE
            // the dice container (the wrapping, clipped Group, DiceContainer.tsx).
            const children = [...body.children] as HTMLElement[]
            const resultChild = children.find((c) => c.contains(summary))
            const diceContainer = children.find(
                (c) => c.style.flexWrap === "wrap" && c.style.overflow === "hidden"
            )
            expect(resultChild, "the result is a direct child of the body").toBeTruthy()
            expect(diceContainer, "the dice container is a direct child of the body").toBeTruthy()
            expect(resultChild).not.toBe(diceContainer)
            expect(
                resultChild!.compareDocumentPosition(diceContainer!) &
                    Node.DOCUMENT_POSITION_FOLLOWING,
                "the result precedes the dice container"
            ).toBeTruthy()
        } finally {
            vi.useRealTimers()
        }
    })
})
