import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { Character, EraXpSpend, MeritFlaw } from "~/data/Character"
import { disciplines } from "~/data/Disciplines"
import { MYSTIC_OF_THE_VOID } from "~/data/MysticOfTheVoid"
import EraXpPicker, {
    disciplinesAfterEraSpends,
    eraXpCeremonyOptions,
    unmetCeremonySpends
} from "~/generator/components/EraXpPicker"
import { getBasicTestCharacter } from "./testUtils"

// Issue #572. The In-Memoriam era-XP picker must apply the same Ceremony
// prerequisite check as the creator's free-Ceremony step, and the same one the
// server applies at submit (cc_ceremonies, #545 item 2): a power counts when it
// is an Oblivion power in the draft's `disciplines` (era-XP discipline spends are
// written there on confirm) or Mystic of the Void names it.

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
    window.HTMLElement.prototype.scrollIntoView = vi.fn()
})

afterEach(cleanup)

const power = (name: string) => {
    const found = disciplines.oblivion.powers.find((p) => p.name === name)
    if (!found) throw new Error(`no Oblivion power ${name}`)
    return found
}

const ceremonySpend = (name: string, level = 1): EraXpSpend => ({
    pool: "sorcery",
    category: "ceremony",
    label: `Ceremony: ${name} (L${level})`,
    from_level: 0,
    to_level: level,
    xp_cost: level * 3,
    ceremony_name: name
})

const powerSpend = (powerName: string, level = 1): EraXpSpend => ({
    pool: "sorcery",
    category: "discipline",
    label: `Oblivion L${level} (${powerName})`,
    from_level: level - 1,
    to_level: level,
    xp_cost: 5,
    discipline_name: "oblivion",
    power_name: powerName
})

/** An In-Memoriam sheet holding the named Oblivion powers, with a Sorcery era for XP. */
const sheet = (known: string[], spends: EraXpSpend[] = [], extra: Partial<Character> = {}): Character => ({
    ...getBasicTestCharacter(),
    clan: "Hecata",
    disciplines: known.map(power),
    ceremonies: [],
    rituals: [],
    merits: [],
    in_memoriam: {
        use_standard: false,
        embrace_age: "",
        eras: [{ type: "sorcery", gambit_taken: true, xp_gained: 18, humanity_loss: 0 }],
        total_xp: 18,
        total_humanity_loss: 0,
        humanity_sacrifice: false,
        starting_touchstones: [],
        era_xp_spends: spends
    },
    ...extra
})

const option = (options: ReturnType<typeof eraXpCeremonyOptions>, name: string) => {
    const found = options.find((o) => o.value === name)
    if (!found) throw new Error(`${name} not offered`)
    return found
}

describe("eraXpCeremonyOptions", () => {
    it("disables a Ceremony whose prerequisite power is not held, and says what it needs", () => {
        const options = eraXpCeremonyOptions(sheet(["Ashes to Ashes"]), [], 1)
        expect(option(options, "Summon Spirit").disabled).toBe(true)
        expect(option(options, "Summon Spirit").label).toContain("needs The Binding Fetter")
    })

    it("enables a Ceremony when any one listed prerequisite is held", () => {
        const options = eraXpCeremonyOptions(sheet(["Ashes to Ashes"]), [], 1)
        expect(option(options, "The Gift of False Life").disabled).toBe(false)
        // Knowing Stone: Ashes to Ashes or The Binding Fetter.
        expect(option(options, "Knowing Stone").disabled).toBe(false)
    })

    it("counts a prerequisite power bought with era XP in the same session", () => {
        const c = sheet(["Ashes to Ashes"])
        expect(option(eraXpCeremonyOptions(c, [], 1), "Summon Spirit").disabled).toBe(true)
        const spends = [powerSpend("The Binding Fetter")]
        expect(option(eraXpCeremonyOptions(c, spends, 1), "Summon Spirit").disabled).toBe(false)
    })

    it("counts powers Mystic of the Void names, as the server does", () => {
        const merit = {
            name: MYSTIC_OF_THE_VOID,
            level: 1,
            type: "merit",
            summary: "",
            excludes: [],
            powers: ["The Binding Fetter"]
        } as unknown as MeritFlaw
        const c = sheet(["Ashes to Ashes"], [], { merits: [merit] })
        expect(option(eraXpCeremonyOptions(c, [], 1), "Summon Spirit").disabled).toBe(false)
    })

    it("does not treat a discipline spend as known power for another discipline", () => {
        const spend: EraXpSpend = { ...powerSpend("The Binding Fetter"), discipline_name: "auspex" }
        expect(
            disciplinesAfterEraSpends(sheet([]), [spend]).some((p) => p.discipline === "oblivion")
        ).toBe(false)
    })
})

describe("unmetCeremonySpends", () => {
    it("names a picked Ceremony whose prerequisite is not held", () => {
        const spends = [ceremonySpend("Summon Spirit")]
        expect(unmetCeremonySpends(sheet(["Ashes to Ashes"]), spends)).toEqual(["Summon Spirit"])
    })

    it("is empty once the prerequisite is held, however it was gained", () => {
        const spends = [ceremonySpend("Summon Spirit")]
        expect(unmetCeremonySpends(sheet(["The Binding Fetter"]), spends)).toEqual([])
        expect(unmetCeremonySpends(sheet(["Ashes to Ashes"]), [powerSpend("The Binding Fetter"), ...spends])).toEqual([])
    })
})

const renderPicker = (character: Character) => {
    const nextStep = vi.fn()
    render(
        <MantineProvider>
            <EraXpPicker character={character} setCharacter={vi.fn()} nextStep={nextStep} />
        </MantineProvider>
    )
    return nextStep
}

describe("EraXpPicker", () => {
    it("shows a Ceremony without its prerequisite as disabled, with the reason", () => {
        renderPicker(sheet(["Ashes to Ashes"]))
        const [category] = screen.getAllByPlaceholderText("Category")
        fireEvent.click(category)
        fireEvent.click(screen.getByRole("option", { name: "Oblivion Ceremony" }))
        fireEvent.click(screen.getByPlaceholderText("Select…"))
        const blocked = screen.getByRole("option", { name: /Summon Spirit.*needs The Binding Fetter/ })
        expect(blocked.getAttribute("data-combobox-disabled") ?? blocked.getAttribute("aria-disabled")).toBeTruthy()
        const allowed = screen.getByRole("option", { name: "The Gift of False Life (L1)" })
        expect(allowed.getAttribute("data-combobox-disabled")).toBeNull()
    })

    it("blocks Confirm while a picked Ceremony lacks its prerequisite", () => {
        const nextStep = renderPicker(sheet(["Ashes to Ashes"], [ceremonySpend("Summon Spirit")]))
        expect(screen.getByRole("alert").textContent).toContain("Summon Spirit")
        const confirm = screen.getByRole("button", { name: /Confirm Era XP/i })
        expect((confirm as HTMLButtonElement).disabled).toBe(true)
        fireEvent.click(confirm)
        expect(nextStep).not.toHaveBeenCalled()
    })

    it("lets a qualified Ceremony through Confirm and saves the power it needs", () => {
        const spends = [powerSpend("The Binding Fetter"), ceremonySpend("Summon Spirit")]
        const nextStep = renderPicker(sheet(["Ashes to Ashes"], spends))
        expect(screen.queryByRole("alert")).toBeNull()
        fireEvent.click(screen.getByRole("button", { name: /Confirm Era XP/i }))
        expect(nextStep).toHaveBeenCalledTimes(1)
        const saved = nextStep.mock.calls[0][0] as Character
        expect(saved.disciplines.map((p) => p.name)).toContain("The Binding Fetter")
        expect(saved.ceremonies.map((c) => c.name)).toContain("Summon Spirit")
    })
})

// Repair round 1: the server compares names trimmed and case-insensitively, so
// the picker must too (cc_ceremonies._key).
describe("names are compared as the server does", () => {
    const sloppy = (name: string) => ({ ...power(name), name: ` ${name.toUpperCase()} `, discipline: " Oblivion " as never })

    it("counts a held power whose name or discipline differs only in case and spacing", () => {
        const c = { ...sheet([]), disciplines: [sloppy("The Binding Fetter")] }
        expect(option(eraXpCeremonyOptions(c, [], 1), "Summon Spirit").disabled).toBe(false)
        expect(unmetCeremonySpends(c, [ceremonySpend("Summon Spirit")])).toEqual([])
    })

    it("finds a saved Ceremony spend by its trimmed, case-folded name", () => {
        const spends = [ceremonySpend(" summon spirit ")]
        expect(unmetCeremonySpends(sheet(["Ashes to Ashes"]), spends)).toEqual(["Summon Spirit"])
    })

    it("blocks Confirm for a mis-spelt saved Ceremony spend, and allows a qualified sloppy power", () => {
        renderPicker(sheet(["Ashes to Ashes"], [ceremonySpend(" summon spirit ")]))
        expect((screen.getByRole("button", { name: /Confirm Era XP/i }) as HTMLButtonElement).disabled).toBe(true)
        cleanup()
        const c = { ...sheet([], [ceremonySpend("Summon Spirit")]), disciplines: [sloppy("The Binding Fetter")] }
        renderPicker(c)
        expect(screen.queryByRole("alert")).toBeNull()
        expect((screen.getByRole("button", { name: /Confirm Era XP/i }) as HTMLButtonElement).disabled).toBe(false)
    })
})

describe("the unrestricted (free) pool", () => {
    const freeSheet = (spends: EraXpSpend[] = []) =>
        sheet(["Ashes to Ashes"], spends, {
            in_memoriam: {
                ...sheet([]).in_memoriam!,
                eras: [{ type: "calm", gambit_taken: true, xp_gained: 9, humanity_loss: 0 }],
                era_xp_spends: spends
            }
        })

    it("disables a Ceremony without its prerequisite, with the reason", () => {
        renderPicker(freeSheet())
        const categories = screen.getAllByPlaceholderText("Category")
        fireEvent.click(categories[categories.length - 1])
        fireEvent.click(screen.getByRole("option", { name: "Oblivion Ceremony" }))
        fireEvent.click(screen.getByPlaceholderText("Ceremony"))
        const blocked = screen.getByRole("option", { name: /Summon Spirit.*needs The Binding Fetter/ })
        expect(blocked.getAttribute("data-combobox-disabled")).not.toBeNull()
    })

    it("drops a selected Ceremony when its prerequisite is undone, so Add is off", () => {
        const fetter = { ...powerSpend("The Binding Fetter"), pool: "free" as const, xp_cost: 1 }
        renderPicker(freeSheet([fetter]))
        const categories = screen.getAllByPlaceholderText("Category")
        fireEvent.click(categories[categories.length - 1])
        fireEvent.click(screen.getByRole("option", { name: "Oblivion Ceremony" }))
        fireEvent.click(screen.getByPlaceholderText("Ceremony"))
        fireEvent.click(screen.getByRole("option", { name: "Summon Spirit (L1)" }))
        expect((screen.getByPlaceholderText("Ceremony") as HTMLInputElement).value).toContain("Summon Spirit")
        fireEvent.click(screen.getByRole("button", { name: "undo" }))
        expect((screen.getByPlaceholderText("Ceremony") as HTMLInputElement).value).toBe("")
        expect(screen.queryByText("Ceremony: Summon Spirit (L1)")).toBeNull()
    })
})

describe("a Ceremony picked in the Sorcery pool whose prerequisite is then undone", () => {
    it("is dropped from the selection and cannot be added", () => {
        renderPicker(sheet(["Ashes to Ashes"], [powerSpend("The Binding Fetter")]))
        fireEvent.click(screen.getAllByPlaceholderText("Category")[0])
        fireEvent.click(screen.getByRole("option", { name: "Oblivion Ceremony" }))
        fireEvent.click(screen.getByPlaceholderText("Select…"))
        fireEvent.click(screen.getByRole("option", { name: "Summon Spirit (L1)" }))
        const add = () => screen.getByRole("button", { name: "Add" }) as HTMLButtonElement
        expect(add().disabled).toBe(false)
        fireEvent.click(screen.getByRole("button", { name: "undo" }))
        expect((screen.getByPlaceholderText("Select…") as HTMLInputElement).value).toBe("")
        expect(add().disabled).toBe(true)
        fireEvent.click(add())
        expect(screen.queryByText("Ceremony: Summon Spirit (L1)")).toBeNull()
    })
})
