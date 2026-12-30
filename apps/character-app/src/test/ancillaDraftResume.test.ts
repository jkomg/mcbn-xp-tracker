import { act, renderHook } from "@testing-library/react"
import { beforeEach, describe, expect, it } from "vitest"
import { getEmptyCharacter, schemaVersion } from "~/data/Character"
import { useCharacterLocalStorage } from "~/hooks/useCharacterLocalStorage"

// #626: a Standard Ancilla draft saved by the old creator is resumed from the
// browser through this hook, which used to skip the migrations for a draft that
// already validated, then stamped the current version on the next edit.

Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: () => ({
        matches: false,
        media: "",
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
    }),
})

const savedByOldCreator = (over: Record<string, unknown> = {}) => {
    const base = getEmptyCharacter()
    return JSON.stringify({
        ...base,
        age_category: "ancilla",
        in_memoriam: {
            use_standard: true,
            embrace_age: "",
            eras: [],
            total_xp: 0,
            total_humanity_loss: 0,
            humanity_sacrifice: false,
            starting_touchstones: [],
            era_xp_spends: [],
        },
        generation: 13,
        predatorType: { ...base.predatorType, name: "Sandman" },
        bloodPotency: 1,
        humanity: 7,
        version: 10,
        ...over,
    })
}

describe("resuming a saved Standard Ancilla draft", () => {
    beforeEach(() => localStorage.clear())

    it("loads it at Blood Potency 2 and Humanity 6, and keeps them when only the name is edited", () => {
        localStorage.setItem("character", savedByOldCreator())
        const { result } = renderHook(() => useCharacterLocalStorage())
        expect(result.current[0]).toMatchObject({ bloodPotency: 2, humanity: 6 })

        act(() => result.current[1]({ ...result.current[0], name: "Renamed" }))
        const stored = JSON.parse(localStorage.getItem("character")!)
        expect(stored).toMatchObject({
            name: "Renamed",
            bloodPotency: 2,
            humanity: 6,
            version: schemaVersion,
        })
    })

    it("works out a draft the old picker saved as Blood Potency 2 without raising it to 3", () => {
        localStorage.setItem("character", savedByOldCreator({ bloodPotency: 2 }))
        const { result } = renderHook(() => useCharacterLocalStorage())
        expect(result.current[0]).toMatchObject({ bloodPotency: 2, humanity: 6 })
    })

    it("adds a predator type's change on top", () => {
        const base = getEmptyCharacter()
        localStorage.setItem(
            "character",
            savedByOldCreator({ predatorType: { ...base.predatorType, name: "Blood Leech" } }),
        )
        const { result } = renderHook(() => useCharacterLocalStorage())
        expect(result.current[0]).toMatchObject({ bloodPotency: 3, humanity: 5 })
    })

    it("leaves a Neonate draft alone", () => {
        localStorage.setItem("character", savedByOldCreator({ age_category: "neonate" }))
        const { result } = renderHook(() => useCharacterLocalStorage())
        expect(result.current[0]).toMatchObject({ bloodPotency: 1, humanity: 7 })
    })
})
