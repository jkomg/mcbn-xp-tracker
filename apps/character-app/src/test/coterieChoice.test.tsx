import { MantineProvider } from "@mantine/core"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { useState } from "react"
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest"
import { Character, characterSchema, getEmptyCharacter, parseStoredDraft } from "~/data/Character"
import { COTERIE_NAME_MAX, coterieMode, withCoteriePlan } from "~/data/CoterieChoice"
import CoterieChoice from "~/generator/components/CoterieChoice"
import Final from "~/generator/components/Final"
import { getBasicTestCharacter } from "./testUtils"

// Issue #429. An optional note for staff: which coterie the player plans to join or
// form. It is stored as `coterie_plan`, never blocks a submit, and acts on nothing
// (the server side is tests/test_cc_coterie_plan.py).

const { getCoteries } = vi.hoisted(() => ({ getCoteries: vi.fn() }))

vi.mock("~/utils/api", () => ({
    cc: { getRestrictions: () => new Promise(() => {}), submitDraft: vi.fn(), getCoteries },
}))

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
    Element.prototype.scrollIntoView = vi.fn()
})

beforeEach(() => {
    getCoteries.mockReset()
    getCoteries.mockResolvedValue({ coteries: ["The Night Market", "Rose Court"] })
})

afterEach(cleanup)

// A stateful host, so what the component stores can be read back.
let latest: Character
const Host = ({ start }: { start: Character }) => {
    const [character, setCharacter] = useState(start)
    latest = character
    return (
        <MantineProvider>
            <CoterieChoice character={character} setCharacter={setCharacter} />
        </MantineProvider>
    )
}

// Renders, then lets the coterie list resolve inside act.
const mount = async (character: Character) => {
    render(<Host start={character} />)
    await act(async () => {})
}

const start = (over: Partial<Character> = {}): Character => ({ ...getEmptyCharacter(), ...over })

describe("the stored shape", () => {
    it("is absent until the player chooses, and reads as none", () => {
        expect(getEmptyCharacter().coterie_plan).toBeUndefined()
        expect(coterieMode(getEmptyCharacter())).toBe("none")
    })

    it("keeps mode, name and note for join and form", () => {
        const c = getEmptyCharacter()
        expect(withCoteriePlan(c, "join", "Rose Court", "via Ana").coterie_plan).toEqual({
            mode: "join", name: "Rose Court", note: "via Ana",
        })
        expect(withCoteriePlan(c, "form", "The Lamplighters", "").coterie_plan).toEqual({
            mode: "form", name: "The Lamplighters", note: "",
        })
    })

    it("keeps nothing for none, and cuts a name to the server's length", () => {
        const joined = withCoteriePlan(getEmptyCharacter(), "join", "Rose Court", "x")
        expect(withCoteriePlan(joined, "none", "Rose Court", "x").coterie_plan).toEqual({
            mode: "none", name: "", note: "",
        })
        const long = withCoteriePlan(getEmptyCharacter(), "form", "n".repeat(500), "")
        expect(long.coterie_plan?.name).toHaveLength(COTERIE_NAME_MAX)
    })

    it("survives the schema, and an older draft without it still loads unchanged", () => {
        const withPlan = withCoteriePlan(getBasicTestCharacter(), "join", "Rose Court", "")
        expect(characterSchema.parse(withPlan).coterie_plan?.name).toBe("Rose Court")
        const old = JSON.parse(JSON.stringify(getBasicTestCharacter())) as Record<string, unknown>
        delete old["coterie_plan"]
        expect(parseStoredDraft(old).coterie_plan).toBeUndefined()
    })

    it("reads a malformed stored value as absent instead of failing the load", () => {
        const odd = JSON.parse(JSON.stringify(getBasicTestCharacter())) as Record<string, unknown>
        odd["coterie_plan"] = { mode: "recruit", name: 7 }
        expect(parseStoredDraft(odd).coterie_plan).toBeUndefined()
        odd["coterie_plan"] = "Rose Court"
        expect(parseStoredDraft(odd).coterie_plan).toBeUndefined()
    })
})

describe("the coterie pick", () => {
    it("starts on none, with no name field", async () => {
        await mount(start())
        expect(screen.getByTestId("coterie-mode-none")).toBeChecked()
        expect(screen.queryByTestId("coterie-name-input")).toBeNull()
    })

    it("stores a join with the typed name (free text is allowed)", async () => {
        await mount(start())
        fireEvent.click(screen.getByTestId("coterie-mode-join"))
        expect(getCoteries).toHaveBeenCalled()
        fireEvent.change(screen.getByTestId("coterie-name-input"), { target: { value: "Somewhere Unlisted" } })
        expect(latest.coterie_plan).toEqual({ mode: "join", name: "Somewhere Unlisted", note: "" })
    })

    it("offers the coteries the server lists", async () => {
        await mount(start())
        fireEvent.click(screen.getByTestId("coterie-mode-join"))
        const input = screen.getByTestId("coterie-name-input")
        fireEvent.focus(input)
        fireEvent.click(input)
        expect(await screen.findByText("Rose Court")).toBeTruthy()
        expect(screen.getByText("The Night Market")).toBeTruthy()
    })

    it("stores a form with a proposed name and a note", async () => {
        await mount(start())
        fireEvent.click(screen.getByTestId("coterie-mode-form"))
        fireEvent.change(screen.getByTestId("coterie-name-input"), { target: { value: "The Lamplighters" } })
        fireEvent.change(screen.getByTestId("coterie-note-input"), { target: { value: "three of us so far" } })
        expect(latest.coterie_plan).toEqual({
            mode: "form", name: "The Lamplighters", note: "three of us so far",
        })
    })

    it("clears the name and note when the player goes back to none", async () => {
        await mount(start({ coterie_plan: { mode: "join", name: "Rose Court", note: "hi" } }))
        fireEvent.click(screen.getByTestId("coterie-mode-none"))
        expect(latest.coterie_plan).toEqual({ mode: "none", name: "", note: "" })
        expect(screen.queryByTestId("coterie-name-input")).toBeNull()
    })

    it("still works when the list cannot be fetched", async () => {
        getCoteries.mockRejectedValue(new Error("offline"))
        await mount(start())
        fireEvent.click(screen.getByTestId("coterie-mode-join"))
        fireEvent.change(screen.getByTestId("coterie-name-input"), { target: { value: "Typed Anyway" } })
        expect(latest.coterie_plan?.name).toBe("Typed Anyway")
    })
})

describe("Review & Submit", () => {
    const renderFinal = (character: Character) =>
        render(
            <MantineProvider>
                <Final
                    character={character}
                    setCharacter={() => {}}
                    setSelectedStep={vi.fn()}
                    draftId="d1"
                    onFlushSave={async () => "d1"}
                />
            </MantineProvider>
        )
    const sheet = (over: Partial<Character> = {}): Character => ({
        ...getBasicTestCharacter(),
        sect: "Anarch",
        predatorType: { ...getBasicTestCharacter().predatorType, name: "" as never, pickedMeritsAndFlaws: [] },
        ...over,
    })

    it("shows the optional pick and never blocks submit, whatever it holds", async () => {
        const picks: Character["coterie_plan"][] = [
            undefined,
            { mode: "none", name: "", note: "" },
            { mode: "join", name: "Rose Court", note: "" },
            { mode: "join", name: "", note: "" },
            { mode: "form", name: "The Lamplighters", note: "n" },
        ]
        for (const coterie_plan of picks) {
            renderFinal(sheet({ coterie_plan }))
            await act(async () => {})
            expect(screen.getByTestId("coterie-choice")).toBeTruthy()
            expect(screen.getByTestId("final-submit-button")).not.toBeDisabled()
            cleanup()
        }
    })
})
