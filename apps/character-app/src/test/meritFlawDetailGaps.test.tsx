/**
 * Gaps left from #482 (#538): background rows show their detail, four merits and
 * flaws are picked from a list, the sheet's "add a merit or flaw" window asks for
 * a detail, and a saved Trade Among Equals pick is read as the server reads it.
 * The web app's twins are the "#538" block in apps/web/tests/test_cc_merit_detail.py.
 */
import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { Character, MeritFlaw } from "~/data/Character"
import { clans } from "~/data/Clans"
import {
    asksDetail,
    banefulBloodClans,
    clanDetailOptions,
    detailChoices,
    displayDetail,
    nameWithDetail,
    parseBanefulBloodClans
} from "~/data/MeritFlawDetail"
import { advancedMeritsAndFlaws } from "~/data/MeritsAndFlawsAdvanced"
import { savedPickIndex } from "~/data/loresheetEffects"
import { characterLoresheetEffects } from "~/data/loresheetGrants"
import { staleTradeChoice, tradeChoice } from "~/generator/ccPurchases"
import MeritFlawDetailInput from "~/components/MeritFlawDetailInput"
import MeritsAndFlaws from "~/character_sheet/sections/MeritsAndFlaws"
import MeritFlawSelectModal from "~/character_sheet/components/MeritFlawSelectModal"
import clanDisciplines from "~rules/clan_disciplines.json"
import { getBasicTestCharacter } from "./testUtils"

vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }))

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
    Element.prototype.scrollIntoView = vi.fn()
})

afterEach(cleanup)

const merit = (name: string, level = 1, detail?: string): MeritFlaw => ({
    name,
    level,
    summary: "s",
    excludes: [],
    type: "merit",
    ...(detail === undefined ? {} : { detail })
})
const flaw = (name: string, level = 1, detail?: string): MeritFlaw => ({
    ...merit(name, level, detail),
    type: "flaw"
})

// ── Item 1: background rows ──────────────────────────────────────────────────

describe("a background row shows its detail", () => {
    const options = (character: Character) => ({
        mode: "play" as const,
        primaryColor: "red",
        character,
        setCharacter: vi.fn(),
        diceModalOpened: false,
        preferences: {} as never,
        onUpdatePreferences: vi.fn()
    })

    it("reads 'Banned From... (Prague)' on the playable sheet", () => {
        const character = {
            ...getBasicTestCharacter(),
            backgrounds: [merit("Banned From...", 1, "Prague")]
        }
        render(
            <MantineProvider>
                <MeritsAndFlaws options={options(character)} />
            </MantineProvider>
        )
        expect(screen.getByText("Banned From... (Prague)")).toBeTruthy()
    })

    it("cleans the text and survives an odd detail", () => {
        expect(nameWithDetail(merit("Banned From...", 1, "**Pra**gue <b>"))).toBe("Banned From... (Pra gue b)")
        for (const bad of [undefined, 5, ["x"], null, { a: 1 }]) {
            const row = { name: "Banned From...", level: 1, detail: bad as never }
            expect(nameWithDetail(row)).toBe("Banned From...")
        }
    })
})

// ── Item 2: clan and Discipline pickers ──────────────────────────────────────

describe("the pickers' lists come from repo data", () => {
    it("offers Baneful Blood the clans its catalogue text names, and no others", () => {
        const summary = advancedMeritsAndFlaws.flatMap((c) => c.flaws).find((f) => f.name === "Baneful Blood")!.summary
        expect(summary).toContain("domitor must be Lasombra, Malkavian, Ministry, Nosferatu, Ravnos, Salubri, or Toreador;")
        expect(banefulBloodClans()).toEqual([
            "Lasombra",
            "Malkavian",
            "Ministry",
            "Nosferatu",
            "Ravnos",
            "Salubri",
            "Toreador"
        ])
        expect(detailChoices("Baneful Blood")).toEqual(banefulBloodClans())
    })

    it("offers Inherited Bane and Clan Curse the 14 clans with a clan bane, not Caitiff or Thin-blood", () => {
        expect(clanDetailOptions()).toEqual(Object.keys(clans).filter((k) => k !== "" && k !== "Caitiff" && k !== "Thin-blood"))
        // The web app reads packages/rules/clan_disciplines.json: the same names, less those two.
        const rules = Object.keys(clanDisciplines.clans).filter((k) => k !== "Caitiff" && k !== "Thin-blood")
        expect([...clanDetailOptions()].sort()).toEqual([...rules].sort())
        expect(clanDetailOptions()).toHaveLength(14)
        expect(clanDetailOptions()).not.toContain("Caitiff")
        expect(clanDetailOptions()).not.toContain("Thin-blood")
        expect(detailChoices("Inherited Bane")).toEqual(clanDetailOptions())
        expect(detailChoices("Clan Curse")).toEqual(clanDetailOptions())
    })

    it("reads exactly the seven Baneful Blood clans from the real catalogue text", () => {
        const summary = advancedMeritsAndFlaws.flatMap((c) => c.flaws).find((f) => f.name === "Baneful Blood")!.summary
        expect(parseBanefulBloodClans(summary)).toEqual([
            "Lasombra",
            "Malkavian",
            "Ministry",
            "Nosferatu",
            "Ravnos",
            "Salubri",
            "Toreador"
        ])
    })

    it("offers no Baneful Blood list, so free text, when the text is misread", () => {
        // A partial match must never leave a list that silently lacks a clan.
        expect(parseBanefulBloodClans("domitor must be Lasombra, Malkavian, or Toreador-ish folk;")).toEqual([])
        expect(parseBanefulBloodClans("domitor must be Lasombra, Malkavian, Not A Clan;")).toEqual([])
        expect(parseBanefulBloodClans("domitor may be anyone")).toEqual([])
        expect(parseBanefulBloodClans("")).toEqual([])
        expect(parseBanefulBloodClans("domitor must be Lasombra or Malkavian;")).toEqual([])
    })

    it("offers Discipline Affinity a Discipline, as its catalogue text says", () => {
        const choices = detailChoices("Discipline Affinity")!
        expect(choices).toContain("Auspex")
        expect(choices).toContain("Blood Sorcery")
        expect(choices).not.toContain("Thin-Blood Alchemy")
    })

    it("asks nothing for an item with no detail", () => {
        expect(detailChoices("Resources")).toBeNull()
        expect(asksDetail("Resources")).toBe(false)
        expect(asksDetail("Clan Curse")).toBe(true)
        expect(asksDetail("Linguistics")).toBe(true)
    })
})

describe("the detail box", () => {
    const renderInput = (name: string, value: string | undefined, onChange = vi.fn()) => {
        render(
            <MantineProvider>
                <MeritFlawDetailInput name={name} value={value} onChange={onChange} data-testid="box" />
            </MantineProvider>
        )
        return onChange
    }

    it("is a list for a clan merit and a text box for the rest", () => {
        renderInput("Baneful Blood", "Salubri")
        expect((screen.getByTestId("box") as HTMLInputElement).value).toBe("Salubri")
        fireEvent.click(screen.getByTestId("box"))
        // Only the seven clans, not the sixteen.
        expect(screen.queryByRole("option", { name: "Brujah" })).toBeNull()
        expect(screen.getByRole("option", { name: "Toreador" })).toBeTruthy()
        cleanup()
        renderInput("Linguistics", "")
        expect(screen.getByTestId("box").tagName).toBe("INPUT")
        fireEvent.click(screen.getByTestId("box"))
        expect(screen.queryByRole("option")).toBeNull()
    })

    it("reports the picked clan", () => {
        const onChange = renderInput("Inherited Bane", "")
        fireEvent.click(screen.getByTestId("box"))
        fireEvent.click(screen.getByRole("option", { name: "Banu Haqim" }))
        expect(onChange).toHaveBeenCalledWith("Banu Haqim")
    })

    it("keeps a free-text value an older draft holds, and shows it", () => {
        renderInput("Inherited Bane", "my sire's clan, probably Tremere")
        expect((screen.getByTestId("box") as HTMLInputElement).value).toBe("my sire's clan, probably Tremere")
        expect(nameWithDetail(flaw("Inherited Bane", 1, "my sire's clan, probably Tremere"))).toBe(
            "Inherited Bane (my sire's clan, probably Tremere)"
        )
    })

    it("requires an answer for all four picked items, but not for an item with no detail", () => {
        for (const name of ["Baneful Blood", "Inherited Bane", "Clan Curse", "Discipline Affinity"]) {
            renderInput(name, "")
            expect(screen.getByText("Required: answer this to continue"), name).toBeTruthy()
            cleanup()
        }
        renderInput("Resources", "")
        expect(screen.queryByText("Required: answer this to continue")).toBeNull()
    })

    it("keeps a saved Thin-blood or Caitiff clan loading as a legacy option", () => {
        renderInput("Clan Curse", "Thin-blood")
        expect((screen.getByTestId("box") as HTMLInputElement).value).toBe("Thin-blood")
        fireEvent.click(screen.getByTestId("box"))
        expect(screen.getByRole("option", { name: "Thin-blood" })).toBeTruthy()
        expect(screen.queryByRole("option", { name: "Caitiff" })).toBeNull()
        expect(nameWithDetail(flaw("Clan Curse", 1, "Thin-blood"))).toBe("Clan Curse (Thin-blood)")
    })
})

describe("how a picked detail is shown", () => {
    it("shows a clan for Clan Curse, and older free text as cleaned text", () => {
        expect(displayDetail(flaw("Clan Curse", 1, "Banu Haqim"))).toBe("Banu Haqim")
        expect(displayDetail(flaw("Clan Curse", 1, "<b>nope</b>"))).toBe("b nope /b")
        expect(nameWithDetail(flaw("Clan Curse", 1, "Ventrue"))).toBe("Clan Curse (Ventrue)")
    })

    it("shows a Discipline for Discipline Affinity", () => {
        expect(nameWithDetail(merit("Discipline Affinity", 1, "Auspex"))).toBe("Discipline Affinity (Auspex)")
    })
})

// ── Item 3: merits and flaws added after approval ────────────────────────────

describe("the sheet's add-a-merit-or-flaw window asks for a detail", () => {
    const setup = (type: "merit" | "flaw", name: string, clan: Character["clan"] = "Toreador") => {
        const setCharacter = vi.fn()
        const character = { ...getBasicTestCharacter(), clan, merits: [], flaws: [] }
        render(
            <MantineProvider>
                <MeritFlawSelectModal
                    opened
                    onClose={vi.fn()}
                    type={type}
                    options={{
                        mode: "free",
                        primaryColor: "red",
                        character,
                        setCharacter,
                        diceModalOpened: false,
                        preferences: {} as never,
                        onUpdatePreferences: vi.fn()
                    }}
                />
            </MantineProvider>
        )
        fireEvent.click(screen.getAllByText(name)[0])
        return setCharacter
    }
    const add = () => screen.getByRole("button", { name: "Add" }) as HTMLButtonElement

    it("will not add a text-detail merit until it is answered, then stores the answer", () => {
        const setCharacter = setup("merit", "Linguistics")
        expect(add().disabled).toBe(true)
        fireEvent.change(screen.getByTestId("select-modal-detail"), { target: { value: "Latin" } })
        expect(add().disabled).toBe(false)
        fireEvent.click(add())
        const saved = setCharacter.mock.calls[0][0] as Character
        expect(saved.merits.find((m) => m.name === "Linguistics")?.detail).toBe("Latin")
    })

    it("requires a clan for Clan Curse and stores the pick", () => {
        const setCharacter = setup("flaw", "Clan Curse", "Thin-blood")
        expect(add().disabled).toBe(true)
        fireEvent.click(screen.getByTestId("select-modal-detail"))
        fireEvent.click(screen.getByRole("option", { name: "Nosferatu" }))
        expect(add().disabled).toBe(false)
        fireEvent.click(add())
        const saved = setCharacter.mock.calls[0][0] as Character
        expect(saved.flaws.find((f) => f.name === "Clan Curse")?.detail).toBe("Nosferatu")
    })

    it("lets a Discipline be picked for Discipline Affinity", () => {
        const setCharacter = setup("merit", "Discipline Affinity", "Thin-blood")
        fireEvent.click(screen.getByTestId("select-modal-detail"))
        expect(add().disabled).toBe(true)
        fireEvent.click(screen.getByRole("option", { name: "Auspex" }))
        fireEvent.click(add())
        const saved = setCharacter.mock.calls[0][0] as Character
        expect(saved.merits.find((m) => m.name === "Discipline Affinity")?.detail).toBe("Auspex")
    })

    it("shows a single rating as that rating, not a pip, and saves it", () => {
        // Hopeless Addiction costs [2]: one pip used to show while two dots were saved.
        const setCharacter = setup("flaw", "Hopeless Addiction")
        expect(screen.getByTestId("select-modal-fixed-rating").textContent).toBe("Rating: 2")
        expect(screen.queryByText("Select Level:")).toBeNull()
        expect(add().disabled).toBe(true)
        fireEvent.change(screen.getByTestId("select-modal-detail"), { target: { value: "Heroin" } })
        fireEvent.click(add())
        const saved = setCharacter.mock.calls[0][0] as Character
        const entry = saved.flaws.find((f) => f.name === "Hopeless Addiction")!
        expect(entry.level).toBe(2)
        expect(entry.detail).toBe("Heroin")
    })

    it("keeps the pips for an item with several ratings", () => {
        setup("merit", "Haven")
        expect(screen.queryByTestId("select-modal-fixed-rating")).toBeNull()
        expect(screen.getByText("Select Level:")).toBeTruthy()
    })

    it("adds an item that asks for nothing straight away", () => {
        const setCharacter = setup("merit", "Hidden Armory")
        expect(within(document.body).queryByTestId("select-modal-detail")).toBeNull()
        const saved = setCharacter.mock.calls[0][0] as Character
        expect(saved.merits.find((m) => m.name === "Hidden Armory")?.detail).toBeUndefined()
    })
})

describe("a Custom name that matches a catalogued item needing a detail", () => {
    const customSetup = (type: "merit" | "flaw", typed: string) => {
        const setCharacter = vi.fn()
        const character = { ...getBasicTestCharacter(), merits: [], flaws: [] }
        render(
            <MantineProvider>
                <MeritFlawSelectModal
                    opened
                    onClose={vi.fn()}
                    type={type}
                    options={{
                        mode: "free",
                        primaryColor: "red",
                        character,
                        setCharacter,
                        diceModalOpened: false,
                        preferences: {} as never,
                        onUpdatePreferences: vi.fn()
                    }}
                />
            </MantineProvider>
        )
        fireEvent.click(screen.getByRole("tab", { name: "Custom" }))
        fireEvent.change(screen.getByPlaceholderText(`Enter ${type} name`), { target: { value: typed } })
        return setCharacter
    }
    const add = () => screen.getByRole("button", { name: "Add" }) as HTMLButtonElement

    it("requires the detail, whatever the case, and stores it under the catalogue's name", () => {
        const setCharacter = customSetup("merit", "  linguistics ")
        expect(add().disabled).toBe(true)
        fireEvent.change(screen.getByTestId("select-modal-custom-detail"), { target: { value: "Greek" } })
        expect(add().disabled).toBe(false)
        fireEvent.click(add())
        const saved = setCharacter.mock.calls[0][0] as Character
        expect(saved.merits).toHaveLength(1)
        expect(saved.merits[0].name).toBe("Linguistics")
        expect(saved.merits[0].detail).toBe("Greek")
    })

    it("asks for a clan for a Custom Clan Curse", () => {
        const setCharacter = customSetup("flaw", "CLAN CURSE")
        expect(add().disabled).toBe(true)
        fireEvent.click(screen.getByTestId("select-modal-custom-detail"))
        fireEvent.click(screen.getByRole("option", { name: "Toreador" }))
        fireEvent.click(add())
        const saved = setCharacter.mock.calls[0][0] as Character
        expect(saved.flaws[0]).toMatchObject({ name: "Clan Curse", detail: "Toreador" })
    })

    it("adds a name that is not catalogued as before, with no detail", () => {
        const setCharacter = customSetup("merit", "Homebrew Boon")
        expect(screen.queryByTestId("select-modal-custom-detail")).toBeNull()
        fireEvent.click(add())
        const saved = setCharacter.mock.calls[0][0] as Character
        expect(saved.merits[0]).toMatchObject({ name: "Homebrew Boon" })
        expect(saved.merits[0].detail).toBeUndefined()
    })
})

describe("a Custom Ingrained Discipline asks for a Discipline from a list (#575)", () => {
    // The advanced list is not offered in this window, but a typed name that matches
    // "Ingrained Discipline" is that flaw, so the Custom form is the way to its Discipline select.
    const held = (discipline: string, n: number): Character["disciplines"] =>
        Array.from({ length: n }, (_, i) => ({
            name: `${discipline} ${i + 1}`,
            description: "",
            summary: "",
            dicePool: "",
            level: i + 1,
            discipline,
            rouseChecks: 0,
            amalgamPrerequisites: []
        }))
    const customSetup = (disciplines: Character["disciplines"], typed = "Ingrained Discipline") => {
        const setCharacter = vi.fn()
        const character = { ...getBasicTestCharacter(), clan: "Toreador" as const, disciplines, merits: [], flaws: [] }
        render(
            <MantineProvider>
                <MeritFlawSelectModal
                    opened
                    onClose={vi.fn()}
                    type="flaw"
                    options={{
                        mode: "free",
                        primaryColor: "red",
                        character,
                        setCharacter,
                        diceModalOpened: false,
                        preferences: {} as never,
                        onUpdatePreferences: vi.fn()
                    }}
                />
            </MantineProvider>
        )
        fireEvent.click(screen.getByRole("tab", { name: "Custom" }))
        fireEvent.change(screen.getByPlaceholderText("Enter flaw name"), { target: { value: typed } })
        return setCharacter
    }
    const add = () => screen.getByRole("button", { name: "Add" }) as HTMLButtonElement

    it("offers only the Disciplines the sheet qualifies for, and stores the pick", () => {
        // Toreador: auspex, celerity, presence. Only auspex has the 3 dots; potence is not a clan Discipline.
        const disciplines = [...held("auspex", 3), ...held("celerity", 2), ...held("potence", 4)]
        const setCharacter = customSetup(disciplines, "  ingrained DISCIPLINE ")
        expect(screen.queryByTestId("select-modal-custom-detail")).toBeNull()
        expect(add().disabled).toBe(true)
        fireEvent.click(screen.getByTestId("select-modal-custom-discipline-detail"))
        const offered = screen.getAllByRole("option").map((o) => o.textContent)
        expect(offered).toEqual(["Auspex"])
        fireEvent.click(screen.getByRole("option", { name: "Auspex" }))
        expect(add().disabled).toBe(false)
        fireEvent.click(add())
        const saved = setCharacter.mock.calls[0][0] as Character
        expect(saved.flaws).toHaveLength(1)
        expect(saved.flaws[0]).toMatchObject({ name: "Ingrained Discipline", detail: "Auspex" })
    })

    it("says so, and will not add, when no Discipline qualifies", () => {
        const setCharacter = customSetup(held("auspex", 2))
        const select = screen.getByTestId("select-modal-custom-discipline-detail") as HTMLInputElement
        expect(select.placeholder).toBe("No Discipline qualifies yet (needs 3+ dots)")
        expect(add().disabled).toBe(true)
        fireEvent.click(add())
        expect(setCharacter).not.toHaveBeenCalled()
    })
})

// ── Item 5: Trade Among Equals parity ────────────────────────────────────────

describe("a saved pick is read as the server reads it", () => {
    it("takes only a whole, non-negative number", () => {
        expect(savedPickIndex(0)).toBe(0)
        expect(savedPickIndex(3)).toBe(3)
        for (const bad of [1.5, -1, NaN, Infinity, "1", true, null, undefined, {}, []]) {
            expect(savedPickIndex(bad)).toBeNull()
        }
    })

    it("leaves a fractional pick as an open choice with no discount", () => {
        const base = {
            ...getBasicTestCharacter(),
            clan: "Brujah" as const,
            age_category: "neonate" as const,
            merits: [
                {
                    name: "Low Clan: Trade Among Equals",
                    level: 4,
                    summary: "",
                    excludes: [],
                    type: "merit" as const,
                    loresheet_id: "low-clan",
                    loresheet_dot: 4
                }
            ]
        } as Character
        for (const pick of [1.5, -1, 0.1]) {
            const c = { ...base, loresheet_choices: { "low-clan:4:1": { pick } } } as Character
            expect(tradeChoice(c)).toBeNull()
            expect(staleTradeChoice(c)).toEqual({ discipline: null })
            expect(characterLoresheetEffects(c).open.some((o) => o.key === "low-clan:4:1")).toBe(true)
        }
    })
})
