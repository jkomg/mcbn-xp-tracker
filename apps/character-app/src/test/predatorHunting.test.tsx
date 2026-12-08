import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { Character, characterSchema, getEmptyCharacter } from "~/data/Character"
import { clans } from "~/data/Clans"
import { PredatorTypeName, predatorTypeNameSchema } from "~/data/NameSchemas"
import { predatorHunting } from "~/data/PredatorHunting"
import PredatorTypePicker from "~/generator/components/PredatorTypePicker"

// What a player must read for each type, kept separate from the catalogue so a
// changed or dropped formula, condition, note or page fails here.
const EXPECTED: Record<Exclude<PredatorTypeName, "">, string[]> = {
    Alleycat: [
        "Strength + Brawl",
        "Wits + Streetwise to find criminal prey",
        "The Crimson Gutter, p. 152"
    ],
    Bagger: ["Intelligence + Streetwise", "The Crimson Gutter, p. 152"],
    "Blood Leech": [
        "No fixed pool: it varies with each hunt. Your Storyteller sets it.",
        "The Crimson Gutter, p. 152"
    ],
    Cleaver: ["Manipulation + Subterfuge", "The Crimson Gutter, p. 152"],
    Consensualist: ["Manipulation + Persuasion", "The Crimson Gutter, p. 152"],
    Farmer: ["Composure + Animal Ken", "The Crimson Gutter, p. 152"],
    Osiris: ["Manipulation + (Subterfuge or Intimidation) + Fame", "The Crimson Gutter, p. 153"],
    Sandman: ["Dexterity + Stealth", "The Crimson Gutter, p. 153"],
    "Scene Queen": ["Manipulation + Persuasion", "The Crimson Gutter, p. 153"],
    Siren: ["Charisma + Subterfuge", "The Crimson Gutter, p. 153"],
    Extortionist: [
        "Strength + Intimidation for open coercion",
        "Manipulation + Intimidation for subtle coercion",
        "Players Guide, p. 107"
    ],
    Graverobber: [
        "Resolve + Medicine to find a usable corpse",
        "Manipulation + Insight to feed on mourners or other vulnerable people",
        "Players Guide, p. 108"
    ],
    "Grim Reaper": ["Intelligence + (Awareness or Medicine)", "Players Guide, p. 108"],
    Montero: [
        "Intelligence + Stealth to plan the hunt with your retainers",
        "Resolve + Stealth to wait out a well-practised plan",
        "Players Guide, p. 108"
    ],
    Pursuer: [
        "Intelligence + Investigation to choose prey who won't be missed",
        "Stamina + Stealth for a long stalk",
        "Players Guide, pp. 108–109"
    ],
    Trapdoor: [
        "Charisma + Stealth to lure in guests",
        "Dexterity + Stealth to feed on intruders",
        "Finding your way around your den is a separate roll: Wits + Awareness + Haven dots.",
        "Players Guide, p. 109"
    ],
    "Roadside Killer": [
        "The book entry gives no fixed pool. Agree your approach with your Storyteller.",
        "Let the Streets Run Red, p. 76"
    ]
}

const NAMES = Object.keys(EXPECTED) as Exclude<PredatorTypeName, "">[]
const slug = (name: string) => name.toLowerCase().replace(/\s+/g, "-")
const linesOf = (element: HTMLElement) => Array.from(element.children, (child) => child.textContent)

beforeAll(() => {
    // jsdom has neither, and Mantine's modal and controls need both.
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

const renderPicker = (clan: Character["clan"]) => {
    const character = { ...getEmptyCharacter(), clan }
    const setCharacter = vi.fn<(saved: Character) => void>()
    const nextStep = vi.fn()
    render(
        <MantineProvider>
            <PredatorTypePicker
                character={character}
                setCharacter={setCharacter}
                nextStep={nextStep}
            />
        </MantineProvider>
    )
    return { setCharacter, nextStep }
}

describe("predator hunting reference", () => {
    it("covers every named predator type, and nothing for the empty selection", () => {
        const allNames = predatorTypeNameSchema.options.map((option) => option.value)
        expect([...NAMES, ""].sort()).toEqual([...allNames].sort())
        expect(Object.keys(predatorHunting).sort()).toEqual([...allNames].sort())
        expect(predatorHunting[""]).toBeNull()
        expect(NAMES).toHaveLength(17)
    })

    it("shows every type's pools and citation in its row", () => {
        renderPicker("Brujah")

        for (const name of NAMES) {
            const row = screen.getByTestId(`predator-type-${slug(name)}-card`)
            const info = within(row).getByTestId(`predator-type-${slug(name)}-hunting`)
            expect(linesOf(info), name).toEqual(EXPECTED[name])
        }
    })

    it.each(NAMES)("shows %s's pools and citation in the details modal", async (name) => {
        renderPicker("Brujah")

        fireEvent.click(screen.getByTestId(`predator-type-${slug(name)}-card`))

        const dialog = await screen.findByRole("dialog")
        const info = within(dialog).getByTestId("predator-type-modal-hunting")
        expect(linesOf(info)).toEqual(EXPECTED[name])
    })

    it("tells the player how to get back to Attributes and Skills", () => {
        renderPicker("Brujah")

        expect(screen.getByText(/open Attributes or Skills in the Stages list/)).toBeInTheDocument()
    })

    it("leaves a clan-excluded row without pools and unopenable", () => {
        const excluded = clans["Ventrue"].excludedPredatorTypes as PredatorTypeName[]
        expect(excluded).toEqual(["Bagger", "Farmer"])
        renderPicker("Ventrue")

        for (const name of excluded) {
            const row = screen.getByTestId(`predator-type-${slug(name)}-card`)
            expect(row).toHaveTextContent("excluded for Ventrue")
            expect(
                screen.queryByTestId(`predator-type-${slug(name)}-hunting`)
            ).not.toBeInTheDocument()
            fireEvent.click(row)
        }
        expect(screen.queryByRole("dialog")).not.toBeInTheDocument()
        expect(screen.getByTestId("predator-type-sandman-hunting")).toBeInTheDocument()
    })

    it("still offers Thin-bloods no predator types", () => {
        renderPicker("Thin-blood")

        expect(screen.getByText(/do not have a predator type/)).toBeInTheDocument()
        expect(screen.queryByTestId("predator-type-sandman-card")).not.toBeInTheDocument()
        expect(screen.queryByText(/Dexterity \+ Stealth/)).not.toBeInTheDocument()
    })

    it("saves the same predator selection on confirm, with no pool data", async () => {
        const { setCharacter, nextStep } = renderPicker("Brujah")

        fireEvent.click(screen.getByTestId("predator-type-sandman-card"))
        await screen.findByRole("dialog")
        fireEvent.click(screen.getByTestId("predator-type-confirm-button"))

        await waitFor(() => expect(nextStep).toHaveBeenCalledOnce())
        const saved = setCharacter.mock.calls[0][0]
        expect(saved.predatorType).toEqual({
            name: "Sandman",
            pickedDiscipline: "auspex",
            pickedSpecialties: [{ skill: "medicine", name: "Anesthetics" }],
            pickedMeritsAndFlaws: []
        })
        expect(characterSchema.parse(saved).predatorType).toEqual(saved.predatorType)
        expect(Object.keys(saved).sort()).toEqual(Object.keys(getEmptyCharacter()).sort())
    })
})
