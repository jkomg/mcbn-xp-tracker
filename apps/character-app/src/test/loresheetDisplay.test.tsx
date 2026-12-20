/**
 * Where loresheet grants and the reviewed powers' rules text show (#479):
 * the sidebar lists each grant with its full name and source, and power
 * cards show a power's full text when it has one.
 */
import { MantineProvider } from "@mantine/core"
import { render, screen, within } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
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
