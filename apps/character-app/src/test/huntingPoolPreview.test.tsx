import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { Character, getEmptyCharacter } from "~/data/Character"
import { PredatorTypeName, predatorTypeNameSchema } from "~/data/NameSchemas"
import Generator from "~/generator/Generator"
import { GeneratorStepId } from "~/generator/steps"

// Rendered through Generator, so these cover what the Attributes and Skills
// stages actually show rather than the preview on its own.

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

const neonate = (clan: Character["clan"], predator: PredatorTypeName = ""): Character => ({
    ...getEmptyCharacter(),
    age_category: "neonate",
    clan,
    predatorType: { ...getEmptyCharacter().predatorType, name: predator }
})

const renderStage = (step: GeneratorStepId, character: Character) => {
    const setCharacter = vi.fn<(saved: Character) => void>()
    const setSelectedStep = vi.fn<(next: GeneratorStepId) => void>()
    const stage = (shownCharacter: Character) => (
        <MantineProvider>
            <Generator
                character={shownCharacter}
                setCharacter={setCharacter}
                selectedStep={step}
                setSelectedStep={setSelectedStep}
            />
        </MantineProvider>
    )
    const view = render(stage(character))
    return {
        setCharacter,
        setSelectedStep,
        update: (next: Character) => view.rerender(stage(next))
    }
}

const openPreview = async () => {
    fireEvent.click(screen.getByTestId("hunting-preview-toggle"))
    await screen.findByTestId("hunting-preview")
}
const select = () => screen.getByTestId<HTMLSelectElement>("hunting-preview-select")
const browse = (name: string) => fireEvent.change(select(), { target: { value: name } })
const lines = () =>
    Array.from(screen.getByTestId("hunting-preview-hunting").children, (line) => line.textContent)
const offered = () => Array.from(select().options, (option) => option.value).filter(Boolean)
const expectNothingShown = () => {
    expect(select().value).toBe("")
    expect(screen.getByText("Choose a style to see its hunting pool.")).toBeInTheDocument()
    expect(screen.queryByTestId("hunting-preview-hunting")).not.toBeInTheDocument()
}
const click = (testId: string) => fireEvent.click(screen.getByTestId(testId))

const SANDMAN = ["Dexterity + Stealth", "The Crimson Gutter, p. 153"]
const TRAPDOOR = [
    "Charisma + Stealth to lure in guests",
    "Dexterity + Stealth to feed on intruders",
    "Finding your way around your den is a separate roll: Wits + Awareness + Haven dots.",
    "Players Guide, p. 109"
]

describe("hunting pool preview on Attributes and Skills", () => {
    it.each(["attributes", "skills"] as const)(
        "shows pools on %s before any dots are spent, without choosing a type",
        async (step) => {
            const { setCharacter, setSelectedStep } = renderStage(step, neonate("Brujah"))

            await openPreview()
            expect(screen.getByText(/does not choose or change your predator type/)).toBeInTheDocument()
            expectNothingShown()
            expect(offered()).toHaveLength(predatorTypeNameSchema.options.length - 1)

            browse("Sandman")
            expect(lines()).toEqual(SANDMAN)
            browse("Trapdoor")
            expect(lines()).toEqual(TRAPDOOR)

            expect(setCharacter).not.toHaveBeenCalled()
            expect(setSelectedStep).not.toHaveBeenCalled()
        }
    )

    it("keeps half-picked attributes and the saved predator type while browsing", async () => {
        const { setCharacter, setSelectedStep } = renderStage(
            "attributes",
            neonate("Brujah", "Sandman")
        )

        click("attribute-strength-button")
        click("attribute-manipulation-button")
        click("attribute-dexterity-button")
        await openPreview()
        expect(lines()).toEqual(SANDMAN)
        browse("Trapdoor")
        expect(setCharacter).not.toHaveBeenCalled()
        click("attribute-charisma-button")
        click("attribute-wits-button")

        expect(setCharacter).toHaveBeenCalledOnce()
        const saved = setCharacter.mock.calls[0][0]
        expect(saved.attributes).toMatchObject({
            strength: 4,
            manipulation: 1,
            dexterity: 3,
            charisma: 3,
            wits: 3,
            resolve: 2
        })
        expect(saved.predatorType).toEqual(neonate("Brujah", "Sandman").predatorType)
        expect(setSelectedStep).toHaveBeenCalledExactlyOnceWith("skills")
    })

    it("keeps half-picked skills and the saved predator type while browsing", async () => {
        const { setCharacter, setSelectedStep } = renderStage("skills", neonate("Brujah", "Sandman"))
        const pick = (names: string[]) => names.forEach((name) => click(`skill-${name}-button`))

        click("skill-distribution-balanced-button")
        pick(["athletics", "brawl", "intimidation", "awareness", "insight", "drive", "firearms"])
        await openPreview()
        expect(lines()).toEqual(SANDMAN)
        browse("Trapdoor")
        expect(setCharacter).not.toHaveBeenCalled()
        pick(["melee", "stealth", "persuasion", "streetwise", "subterfuge", "investigation"])
        pick(["occult", "technology"])
        fireEvent.click(await screen.findByTestId("skill-specialty-confirm-button"))

        await waitFor(() => expect(setCharacter).toHaveBeenCalledOnce())
        const saved = setCharacter.mock.calls[0][0]
        expect(saved.skills).toMatchObject({
            athletics: 3,
            brawl: 3,
            intimidation: 3,
            awareness: 2,
            firearms: 2,
            melee: 2,
            stealth: 1,
            technology: 1,
            medicine: 0
        })
        expect(saved.predatorType).toEqual(neonate("Brujah", "Sandman").predatorType)
        expect(setSelectedStep).toHaveBeenCalledExactlyOnceWith("predator-type")
    })

    it.each(["attributes", "skills"] as const)(
        "leaves excluded types out on %s, including an excluded saved type",
        async (step) => {
            const { setCharacter } = renderStage(step, neonate("Ventrue", "Bagger"))

            await openPreview()
            expectNothingShown()
            expect(offered()).not.toContain("Bagger")
            expect(offered()).not.toContain("Farmer")
            expect(offered()).toContain("Sandman")
            expect(setCharacter).not.toHaveBeenCalled()
        }
    )

    it("re-checks what may be shown when the character changes", async () => {
        const { setCharacter, update } = renderStage("attributes", neonate("Brujah", "Sandman"))

        await openPreview()
        browse("Farmer")
        expect(lines()).toContain("Composure + Animal Ken")

        // Farmer is closed to Ventrue, so the saved type is shown instead.
        update(neonate("Ventrue", "Sandman"))
        expect(lines()).toEqual(SANDMAN)

        update(neonate("Ventrue", "Bagger"))
        expectNothingShown()

        update({ ...neonate("Ventrue"), age_category: "mortal" })
        expect(screen.queryByTestId("hunting-preview-toggle")).not.toBeInTheDocument()
        expect(setCharacter).not.toHaveBeenCalled()
    })

    const STAGE_CONTROL = {
        attributes: "attribute-strength-button",
        skills: "skill-distribution-balanced-button"
    }
    const withoutPredatorType: [string, Character][] = [
        ["a mortal", { ...neonate(""), age_category: "mortal" }],
        ["a ghoul", { ...neonate("Brujah"), age_category: "ghoul" }],
        ["a Thin-blood", neonate("Thin-blood")]
    ]
    it.each(withoutPredatorType)("shows no preview to %s", (_, character) => {
        for (const step of ["attributes", "skills"] as const) {
            renderStage(step, character)
            expect(screen.getByTestId(STAGE_CONTROL[step])).toBeInTheDocument()
            expect(screen.queryByTestId("hunting-preview-toggle")).not.toBeInTheDocument()
            cleanup()
        }
    })
})
