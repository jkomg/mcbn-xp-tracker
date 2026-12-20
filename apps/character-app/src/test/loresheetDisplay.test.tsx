/**
 * Where loresheet grants and the reviewed powers' rules text show (#479):
 * the sidebar lists each grant with its full name and source, and power
 * cards show a power's full text when it has one.
 */
import { MantineProvider } from "@mantine/core"
import { render, screen, within } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import type { SheetOptions } from "~/character_sheet/CharacterSheet"
import SheetMeritsAndFlaws from "~/character_sheet/sections/MeritsAndFlaws"
import SheetSkills from "~/character_sheet/sections/Skills"
import type { Character } from "~/data/Character"
import { disciplines } from "~/data/Disciplines"
import { choiceKey } from "~/data/loresheetEffects"
import { listsWithGrants } from "~/data/loresheetGrants"
import PowerDetails from "~/generator/components/PowerDetails"
import MeritsAndFlawsDisplay from "~/sidebar/components/MeritsAndFlawsDisplay"
import { getBasicTestCharacter } from "./testUtils"

beforeEach(() => {
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
        matches: false, media: query, onchange: null,
        addListener: vi.fn(), removeListener: vi.fn(),
        addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn(),
    }))
})

const wrap = (node: React.ReactNode) => render(<MantineProvider>{node}</MantineProvider>)

describe("the sidebar", () => {
    it("lists a granted background apart from the bought one, with its source", () => {
        const character = {
            ...getBasicTestCharacter(),
            backgrounds: [{ name: "Allies: Effectiveness", level: 1, summary: "", excludes: [], type: "merit" as const }],
            merits: [],
            loresheet_purchases: [{ loresheet_id: "wolves-in-sheeps-clothing", dot: 5 }],
            loresheet_choices: {
                [choiceKey("wolves-in-sheeps-clothing", 5, "0")]: { split: { "Allies: Effectiveness": 3, "Allies: Reliability": 1 } },
            },
        }
        const lists = listsWithGrants(character)
        wrap(<MeritsAndFlawsDisplay {...lists} />)
        const rows = screen.getAllByText("Allies: Effectiveness:")
        expect(rows).toHaveLength(2)
        const sources = screen.getAllByTestId("sidebar-grant-source").map((n) => n.textContent)
        expect(sources).toEqual([
            "From Wolves in Sheep's Clothing • The Shepherd",
            "From Wolves in Sheep's Clothing • The Shepherd",
        ])
        expect(within(rows[0].closest("li")!).queryByTestId("sidebar-grant-source")).toBeNull()
    })
})

describe("power cards", () => {
    it("show a reviewed power's full text, and nothing for powers without it", () => {
        const atavism = disciplines.animalism.powers.find((p) => p.name === "Atavism")!
        wrap(<PowerDetails power={atavism} />)
        expect(screen.getByTestId("power-details-Atavism")).toHaveTextContent(/Fight .* or Flight/)
        const bare = { ...atavism, description: "" }
        wrap(<PowerDetails power={{ ...bare, name: "Bare" }} />)
        expect(screen.queryByTestId("power-details-Bare")).toBeNull()
    })
})

describe("the playable character sheet (#511 review)", () => {
    const sheetOptions = (character: Character): SheetOptions => ({
        mode: "play",
        primaryColor: "red",
        character,
        setCharacter: () => {},
        diceModalOpened: false,
        preferences: {} as SheetOptions["preferences"],
        onUpdatePreferences: () => {},
    })

    it("lists loresheet-granted flaws and backgrounds, read-only, with their source", () => {
        const character: Character = {
            ...getBasicTestCharacter(),
            merits: [],
            flaws: [],
            backgrounds: [],
            loresheet_purchases: [{ loresheet_id: "the-nictuku", dot: 4 }, { loresheet_id: "wolves-in-sheeps-clothing", dot: 5 }],
            loresheet_choices: {
                [choiceKey("the-nictuku", 4, "1")]: { split: {} },
                [choiceKey("wolves-in-sheeps-clothing", 5, "0")]: { split: { "Allies: Effectiveness": 3, "Allies: Reliability": 1 } },
            },
        }
        wrap(<SheetMeritsAndFlaws options={sheetOptions(character)} />)
        expect(screen.getByText(/Adversary/)).toBeInTheDocument()
        expect(screen.getByText(/Allies: Effectiveness/)).toBeInTheDocument()
    })

    it.each(["bought", "Siren"])("upgrades %s Beautiful on the playable sheet and restores it when the dot is dropped", (source) => {
        const character: Character = {
            ...getBasicTestCharacter(),
            merits: source === "bought"
                ? [{ name: "Beautiful", level: 2, summary: "", excludes: [], type: "merit" }]
                : [],
            flaws: [],
            backgrounds: [],
            loresheet_purchases: [{ loresheet_id: "child-of-the-angel-michael", dot: 2 }],
            loresheet_choices: {},
        }
        character.predatorType = { ...character.predatorType, name: source === "Siren" ? "Siren" : "", pickedMeritsAndFlaws: [] }
        const savedMerits = structuredClone(character.merits)
        const { rerender } = wrap(<SheetMeritsAndFlaws options={sheetOptions(character)} />)
        expect(screen.getByText("Stunning")).toBeInTheDocument()
        expect(screen.queryByText("Beautiful")).not.toBeInTheDocument()
        expect(character.merits).toEqual(savedMerits)

        rerender(<MantineProvider><SheetMeritsAndFlaws options={sheetOptions({ ...character, loresheet_purchases: [] })} /></MantineProvider>)
        expect(screen.queryByText("Stunning")).not.toBeInTheDocument()
        expect(screen.getByText("Beautiful")).toBeInTheDocument()
    })

    it("shows a loresheet specialty under its skill", () => {
        const character: Character = {
            ...getBasicTestCharacter(),
            merits: [],
            skillSpecialties: [],
            loresheet_purchases: [{ loresheet_id: "the-nictuku", dot: 5 }],
            loresheet_choices: {},
        }
        character.skills = { ...character.skills, brawl: 1 }
        const count = (c: Character) => {
            const { unmount } = wrap(<SheetSkills options={sheetOptions(c)} />)
            const n = screen.queryAllByText(/^kindred$/i).length
            unmount()
            return n
        }
        // However many places the section prints one specialty's name.
        const once = count({ ...character, loresheet_purchases: [], skillSpecialties: [{ skill: "brawl", name: "Kindred" }] })
        expect(once).toBeGreaterThan(0)
        expect(count({ ...character, loresheet_purchases: [] })).toBe(0)
        expect(count(character)).toBe(once)
        // Bought already (any case): listed once, not twice.
        expect(count({ ...character, skillSpecialties: [{ skill: "brawl", name: "Kindred" }] })).toBe(once)
    })
})
