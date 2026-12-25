import { MantineProvider } from "@mantine/core"
import { Notifications, notifications } from "@mantine/notifications"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { Character, getEmptyCharacter } from "~/data/Character"
import { AUTARKIS_NOTE, UNALIGNED_NOTE, sectIsAsked, sectNeedsStaffApproval, sectProblem, sects } from "~/data/Sects"
import ClanPicker from "~/generator/components/ClanPicker"
import Final from "~/generator/components/Final"
import { getBasicTestCharacter } from "./testUtils"

// Issue #483. The player chooses a sect; approval saves it (tests/test_cc_sect.py).
// The server's own list is kept equal to this one by a test there.

vi.mock("~/utils/api", () => ({
    cc: { getRestrictions: () => new Promise(() => {}), submitDraft: vi.fn() },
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
})

const shown = vi.spyOn(notifications, "show")

afterEach(() => {
    act(() => notifications.clean())
    shown.mockClear()
    cleanup()
})

const neonate = (over: Partial<Character> = {}): Character => ({
    ...getEmptyCharacter(),
    age_category: "neonate",
    ...over,
})

describe("the sects on offer", () => {
    it("are the roster's, with Autarkis the only one that needs staff", () => {
        expect(sects.map((s) => s.value)).toEqual(["Camarilla", "Anarch", "Hecata", "Autarkis", "NA"])
        expect(sects.filter((s) => sectNeedsStaffApproval(s.value)).map((s) => s.value)).toEqual(["Autarkis"])
    })
})

describe("sectProblem", () => {
    it("is required for everyone but a mortal", () => {
        expect(sectProblem(neonate())).toMatch(/Choose your character's sect/)
        expect(sectProblem(neonate({ sect: "   " }))).toMatch(/Choose/)
        expect(sectProblem(neonate({ age_category: "ghoul" }))).toMatch(/Choose/)
        expect(sectProblem(neonate({ age_category: "mortal" }))).toBeUndefined()
        expect(sectIsAsked(neonate({ age_category: "mortal" }))).toBe(false)
    })

    it("refuses a value the roster does not know", () => {
        expect(sectProblem(neonate({ sect: "Sabbat" }))).toMatch(/not a sect we recognise/)
        expect(sectProblem(neonate({ sect: "anarch" }))).toMatch(/not a sect we recognise/)
    })

    it("accepts every sect on offer, Autarkis included", () => {
        for (const s of sects) expect(sectProblem(neonate({ sect: s.value }))).toBeUndefined()
    })
})

describe("the Clan step", () => {
    const renderPicker = (character: Character, setCharacter = vi.fn(), nextStep = vi.fn()) => {
        render(
            <MantineProvider>
                <Notifications />
                <ClanPicker character={character} setCharacter={setCharacter} nextStep={nextStep} />
            </MantineProvider>
        )
        return { setCharacter, nextStep }
    }

    it("words the clan groups as where each clan is usually found", () => {
        renderPicker(neonate())
        expect(screen.getByText("Usually found in the Camarilla")).toBeInTheDocument()
        expect(screen.getByText("Usually found among the Anarchs")).toBeInTheDocument()
        expect(screen.getByText("Usually independent / Thin-Blood")).toBeInTheDocument()
        // The bare headings read as a rule, which is what testers took them for.
        for (const bare of ["Camarilla", "Anarch", "Independent / Thin-Blood"]) {
            expect(screen.queryByText(bare, { selector: "p" })).toBeNull()
        }
        expect(screen.getByText(/You choose your sect/)).toBeInTheDocument()
    })

    it("offers every sect and saves the one clicked", () => {
        const { setCharacter } = renderPicker(neonate())
        for (const s of sects) expect(screen.getByTestId(`sect-${s.value.toLowerCase()}-card`)).toBeInTheDocument()
        fireEvent.click(screen.getByTestId("sect-anarch-card"))
        expect(setCharacter).toHaveBeenCalledWith(expect.objectContaining({ sect: "Anarch" }))
    })

    it("keeps the sect when a clan is chosen, rather than deriving one from it", () => {
        const { setCharacter, nextStep } = renderPicker(neonate({ sect: "Camarilla" }))
        fireEvent.click(screen.getByTestId("clan-brujah-card"))
        expect(setCharacter).toHaveBeenCalledWith(expect.objectContaining({ clan: "Brujah", sect: "Camarilla" }))
        expect(nextStep).toHaveBeenCalled()
        expect(shown).not.toHaveBeenCalled()
    })

    it("reminds a player who picks a clan with no sect, and still moves on", () => {
        const { nextStep } = renderPicker(neonate())
        fireEvent.click(screen.getByTestId("clan-brujah-card"))
        expect(shown).toHaveBeenCalledWith(expect.objectContaining({ title: "Choose your sect" }))
        expect(nextStep).toHaveBeenCalled()
    })

    it("marks the chosen sect", () => {
        renderPicker(neonate({ sect: "Hecata" }))
        expect(screen.getByTestId("sect-hecata-card")).toHaveAttribute("aria-pressed", "true")
        expect(screen.getByTestId("sect-anarch-card")).toHaveAttribute("aria-pressed", "false")
    })

    it("says Autarkis needs staff approval, and only for Autarkis", () => {
        const { unmount } = render(
            <MantineProvider>
                <ClanPicker character={neonate({ sect: "Autarkis" })} setCharacter={vi.fn()} nextStep={vi.fn()} />
            </MantineProvider>
        )
        expect(screen.getByTestId("sect-autarkis-note")).toHaveTextContent(AUTARKIS_NOTE)
        unmount()
        renderPicker(neonate({ sect: "Anarch" }))
        expect(screen.queryByTestId("sect-autarkis-note")).toBeNull()
    })

    it("labels None as the bot's wizard does, and says staff will check it", () => {
        expect(sects.find((s) => s.value === "NA")?.label).toBe("None (NA)")
        renderPicker(neonate({ sect: "NA" }))
        expect(screen.getByTestId("sect-unaligned-note")).toHaveTextContent(UNALIGNED_NOTE)
        expect(screen.queryByTestId("sect-autarkis-note")).toBeNull()
    })

    it("does not ask a mortal", () => {
        renderPicker(neonate({ age_category: "mortal" }))
        expect(screen.queryByTestId("sect-chooser")).toBeNull()
    })
})

describe("Review & Submit", () => {
    const renderFinal = (character: Character, setSelectedStep = vi.fn()) => {
        render(
            <MantineProvider>
                <Final
                    character={character}
                    setCharacter={() => {}}
                    setSelectedStep={setSelectedStep}
                    draftId="d1"
                    onFlushSave={async () => "d1"}
                />
            </MantineProvider>
        )
        return setSelectedStep
    }
    const sheet = (over: Partial<Character> = {}): Character => ({
        ...getBasicTestCharacter(),
        predatorType: { ...getBasicTestCharacter().predatorType, name: "" as never, pickedMeritsAndFlaws: [] },
        ...over,
    })

    it("blocks submission while the sect is missing, and sends the player to the Clan step", () => {
        const setSelectedStep = renderFinal(sheet({ sect: "" }))
        expect(screen.getByTestId("final-sect-problem")).toHaveTextContent("Choose your character's sect")
        expect(screen.getByTestId("final-submit-button")).toBeDisabled()
        fireEvent.click(screen.getByTestId("final-go-to-clan"))
        expect(setSelectedStep).toHaveBeenCalledWith("clan")
    })

    it("lets a chosen sect through", () => {
        renderFinal(sheet({ sect: "Anarch" }))
        expect(screen.queryByTestId("final-sect-problem")).toBeNull()
        expect(screen.queryByTestId("final-sect-needs-approval")).toBeNull()
        expect(screen.getByTestId("final-submit-button")).not.toBeDisabled()
    })

    it("lets Autarkis through, with the note that staff decide", () => {
        renderFinal(sheet({ sect: "Autarkis" }))
        expect(screen.getByTestId("final-sect-needs-approval")).toHaveTextContent(AUTARKIS_NOTE)
        expect(screen.getByTestId("final-submit-button")).not.toBeDisabled()
    })

    it("lets None through, with the note that staff will check it", () => {
        renderFinal(sheet({ sect: "NA" }))
        expect(screen.getByTestId("final-sect-unaligned")).toHaveTextContent(UNALIGNED_NOTE)
        expect(screen.queryByTestId("final-sect-needs-approval")).toBeNull()
        expect(screen.getByTestId("final-submit-button")).not.toBeDisabled()
    })

    it("does not hold a mortal to it", () => {
        renderFinal(sheet({ sect: "", age_category: "mortal" }))
        expect(screen.queryByTestId("final-sect-problem")).toBeNull()
        expect(screen.getByTestId("final-submit-button")).not.toBeDisabled()
    })
})
