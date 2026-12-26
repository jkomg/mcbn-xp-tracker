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
    nameWithDetail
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

    it("offers Inherited Bane and Clan Curse every clan in the clan list", () => {
        expect(clanDetailOptions()).toEqual(Object.keys(clans).filter((key) => key !== ""))
        // The web app reads packages/rules/clan_disciplines.json: the same sixteen.
        expect([...clanDetailOptions()].sort()).toEqual(Object.keys(clanDisciplines.clans).sort())
        expect(clanDetailOptions()).toHaveLength(16)
        expect(detailChoices("Inherited Bane")).toEqual(clanDetailOptions())
        expect(detailChoices("Clan Curse")).toEqual(clanDetailOptions())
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

    it("still requires an answer for a required item and not for an optional one", () => {
        renderInput("Baneful Blood", "")
        expect(screen.getByText("Required: answer this to continue")).toBeTruthy()
        cleanup()
        renderInput("Clan Curse", "")
        expect(screen.queryByText("Required: answer this to continue")).toBeNull()
    })
})

describe("how a picked detail is shown", () => {
    it("shows a clan for Clan Curse only when it is a clan", () => {
        expect(displayDetail(flaw("Clan Curse", 1, "Banu Haqim"))).toBe("Banu Haqim")
        expect(displayDetail(flaw("Clan Curse", 1, "<b>nope</b>"))).toBe("")
        expect(nameWithDetail(flaw("Clan Curse", 1, "Ventrue"))).toBe("Clan Curse (Ventrue)")
    })

    it("shows a Discipline for Discipline Affinity", () => {
        expect(nameWithDetail(merit("Discipline Affinity", 1, "Auspex"))).toBe("Discipline Affinity (Auspex)")
        expect(nameWithDetail(merit("Discipline Affinity", 1, "Not a discipline"))).toBe("Discipline Affinity")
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

    it("lets a clan be picked for Clan Curse, which does not require one", () => {
        const setCharacter = setup("flaw", "Clan Curse", "Thin-blood")
        expect(add().disabled).toBe(false)
        fireEvent.click(screen.getByTestId("select-modal-detail"))
        fireEvent.click(screen.getByRole("option", { name: "Nosferatu" }))
        fireEvent.click(add())
        const saved = setCharacter.mock.calls[0][0] as Character
        expect(saved.flaws.find((f) => f.name === "Clan Curse")?.detail).toBe("Nosferatu")
    })

    it("lets a Discipline be picked for Discipline Affinity", () => {
        const setCharacter = setup("merit", "Discipline Affinity", "Thin-blood")
        fireEvent.click(screen.getByTestId("select-modal-detail"))
        fireEvent.click(screen.getByRole("option", { name: "Auspex" }))
        fireEvent.click(add())
        const saved = setCharacter.mock.calls[0][0] as Character
        expect(saved.merits.find((m) => m.name === "Discipline Affinity")?.detail).toBe("Auspex")
    })

    it("adds an item that asks for nothing straight away", () => {
        const setCharacter = setup("merit", "Hidden Armory")
        expect(within(document.body).queryByTestId("select-modal-detail")).toBeNull()
        const saved = setCharacter.mock.calls[0][0] as Character
        expect(saved.merits.find((m) => m.name === "Hidden Armory")?.detail).toBeUndefined()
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
