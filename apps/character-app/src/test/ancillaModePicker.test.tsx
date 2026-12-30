import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { Character } from "~/data/Character"
import AncillaModePicker from "~/generator/components/AncillaModePicker"
import { getBasicTestCharacter } from "./testUtils"

// #626: picking Standard Ancilla must save what its card says: Blood Potency 2 and
// Humanity 6 (a predator type already picked stacks on top).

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

const pickStandard = (character: Character) => {
    const setCharacter = vi.fn()
    const nextStep = vi.fn()
    render(
        <MantineProvider>
            <AncillaModePicker
                character={character}
                setCharacter={setCharacter}
                nextStep={nextStep}
            />
        </MantineProvider>,
    )
    fireEvent.click(screen.getByText("Standard Ancilla"))
    expect(setCharacter).toHaveBeenCalledTimes(1)
    expect(nextStep).toHaveBeenCalledTimes(1)
    return setCharacter.mock.calls[0][0] as Character
}

describe("AncillaModePicker, Standard Ancilla", () => {
    it("saves Blood Potency 2 and Humanity 6 and the 35 XP", () => {
        const saved = pickStandard({ ...getBasicTestCharacter(), age_category: "ancilla" })
        expect(saved).toMatchObject({ bloodPotency: 2, humanity: 6, cc_xp_budget: 35 })
        expect(saved.in_memoriam?.use_standard).toBe(true)
    })

    it("stacks a predator type already picked on top", () => {
        const base = getBasicTestCharacter()
        const saved = pickStandard({
            ...base,
            age_category: "ancilla",
            predatorType: { ...base.predatorType, name: "Blood Leech" },
        })
        expect(saved).toMatchObject({ bloodPotency: 3, humanity: 5 })
    })
})
