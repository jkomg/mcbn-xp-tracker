import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { Character } from "~/data/Character"
import PredatorTypeModal from "~/components/PredatorTypeModal"
import { DisciplineName, PredatorTypeName } from "~/data/NameSchemas"
import AncillaModePicker from "~/generator/components/AncillaModePicker"
import { updateHealthAndWillpowerAndBloodPotencyAndHumanity } from "~/generator/utils"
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

// The predator type modal derived Blood Potency and Humanity from the character
// it was replacing, so a changed pick saved the previous predator's figures.
describe("PredatorTypeModal on a Standard Ancilla", () => {
    const ancillaWith = (predator: PredatorTypeName, discipline: DisciplineName): Character => {
        const base = getBasicTestCharacter()
        const character: Character = {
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
            predatorType: {
                ...base.predatorType,
                name: predator,
                pickedDiscipline: discipline,
                pickedMeritsAndFlaws: [],
            },
        }
        updateHealthAndWillpowerAndBloodPotencyAndHumanity(character)
        return character
    }

    const confirm = async (
        character: Character,
        picked: PredatorTypeName,
        specialty: string,
        discipline: DisciplineName,
    ) => {
        let saved: Character | undefined
        render(
            <MantineProvider>
                <PredatorTypeModal
                    modalOpened
                    closeModal={() => {}}
                    character={character}
                    pickedPredatorType={picked}
                    setCharacter={(c) => (saved = c)}
                    nextStep={() => {}}
                    specialty={specialty}
                    setSpecialty={() => {}}
                    discipline={discipline}
                    setDiscipline={() => {}}
                />
            </MantineProvider>,
        )
        fireEvent.click(screen.getByTestId("predator-type-confirm-button"))
        await vi.waitFor(() => expect(saved).toBeDefined())
        return saved!
    }

    it("saves the new predator's Humanity, keeping the Discipline", async () => {
        // Sandman -> Consensualist (Humanity +1), both with Auspex.
        const before = ancillaWith("Sandman", "auspex")
        expect(before).toMatchObject({ bloodPotency: 2, humanity: 6 })
        const saved = await confirm(before, "Consensualist", "medicine_Phlebotomy", "auspex")
        expect(saved.predatorType.name).toBe("Consensualist")
        expect(saved).toMatchObject({ bloodPotency: 2, humanity: 7 })
    })

    it("saves the new predator's Blood Potency as well", async () => {
        // Blood Leech (Blood Potency +1, Humanity -1) -> Sandman.
        const before = ancillaWith("Blood Leech", "celerity")
        expect(before).toMatchObject({ bloodPotency: 3, humanity: 5 })
        const saved = await confirm(before, "Sandman", "medicine_Anesthetics", "auspex")
        expect(saved).toMatchObject({ bloodPotency: 2, humanity: 6 })
    })
})
