import { MantineProvider } from "@mantine/core"
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { useState } from "react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { CcXpPurchase, Character, parseStoredDraft } from "~/data/Character"
import { disciplines } from "~/data/Disciplines"
import { addCcPurchase, withDerivedStats } from "~/generator/ccPurchases"
import { computeCcXpSpent, resetStartingXp } from "~/generator/ccXp"
import LoresheetPicker from "~/generator/components/LoresheetPicker"
import { getBasicTestCharacter } from "./testUtils"

vi.mock("~/utils/api", () => ({
    cc: { getRestrictions: () => new Promise(() => {}) },
}))

beforeEach(() => {
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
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

const power = (discipline: string, name: string) =>
    disciplines[discipline].powers.find((p) => p.name === name)!

const item = (name: string, level: number) => ({
    name, level, summary: "", excludes: [], type: "merit" as const,
})

/** A neonate as the earlier steps left them. */
const earlier = (): Character =>
    withDerivedStats({
        ...getBasicTestCharacter(),
        clan: "Tremere",
        age_category: "neonate",
        cc_xp_budget: 200,
        inherited_xp: 7,
        predatorType: {
            name: "Osiris", pickedDiscipline: "presence", pickedSpecialties: [], pickedMeritsAndFlaws: [],
        },
        disciplines: [
            power("blood sorcery", "Corrosive Vitae"),
            power("oblivion", "Ashes to Ashes"),
        ],
        rituals: [],
        ceremonies: [],
        backgrounds: [item("Resources", 1)],
        merits: [item("Low Clan: Trade Among Equals", 4)],
        flaws: [{ ...item("Enemy", 1), type: "flaw" }],
        skillSpecialties: [{ skill: "intimidation", name: "threats" }],
        loresheet_purchases: [],
        cc_xp_purchases: [],
    })

const PURCHASES: CcXpPurchase[] = [
    { kind: "background", name: "Mawla", dots: 1 },
    { kind: "background", name: "Resources", dots: 1 },
    { kind: "background", name: "Resources", dots: 1 },
    { kind: "merit", name: "Beautiful", dots: 2 },
    { kind: "specialty", skill: "intimidation", name: "interrogation" },
    { kind: "discipline", discipline: "fortitude", name: "Resilience" },
    { kind: "ritual", name: "Blood Walk" },
    { kind: "ceremony", name: "Knowing Stone" },
]

const withPurchases = (): Character => ({
    ...PURCHASES.reduce(addCcPurchase, earlier()),
    loresheet_purchases: [{ loresheet_id: "low-clan", dot: 1 }],
})

/** Renders the step as the wizard does, and exposes what it last saved. */
function renderStep(initial: Character) {
    const saved = { current: initial, writes: 0 }
    const Harness = () => {
        const [character, setCharacter] = useState(initial)
        return (
            <LoresheetPicker
                character={character}
                setCharacter={(next) => {
                    saved.current = next
                    saved.writes += 1
                    setCharacter(next)
                }}
                nextStep={() => {}}
            />
        )
    }
    const view = render(
        <MantineProvider>
            <Harness />
        </MantineProvider>
    )
    return { saved, ...view }
}

/** Click a dot (1-based, from `min`) on an attribute or skill row. */
const clickDot = (trait: string, level: number, min: number) => {
    const row = screen.getByText(trait, { selector: "div" }).parentElement!
    fireEvent.click(within(row).getAllByRole("button")[level - min])
}

/** Raise Stamina and Composure and a skill through the dots, as a player would. */
const raiseTraits = () => {
    clickDot("stamina", 4, 1)
    clickDot("composure", 3, 1)
    fireEvent.click(screen.getByTestId("starting-xp-skills-tab"))
    clickDot("brawl", 3, 0)
}

const spent = () => screen.getByTestId("starting-xp-spent")

const openConfirmation = async () => {
    fireEvent.click(screen.getByTestId("starting-xp-reset-button"))
    return screen.findByRole("dialog")
}

const dialogClosed = () => waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())

const confirmReset = async () => {
    const dialog = await openConfirmation()
    fireEvent.click(within(dialog).getByRole("button", { name: "Reset" }))
    await dialogClosed()
}

describe("Reset Starting XP", () => {
    it("has every kind of purchase in the fixture", () => {
        const kinds = new Set(withPurchases().cc_xp_purchases?.map((p) => p.kind))
        expect(withPurchases().cc_xp_purchases).toHaveLength(PURCHASES.length)
        expect([...kinds].sort()).toEqual(
            ["background", "ceremony", "discipline", "merit", "ritual", "specialty"]
        )
    })

    it.each(["Cancel", "Escape"])("leaves the draft untouched on %s", async (how) => {
        const { saved } = renderStep(withPurchases())
        raiseTraits()
        const before = saved.current
        const writes = saved.writes
        const spentBefore = spent().textContent

        const dialog = await openConfirmation()
        expect(dialog).toHaveTextContent("Choices from earlier steps stay")
        if (how === "Cancel") {
            fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }))
        } else {
            fireEvent.keyDown(dialog, { key: "Escape" })
        }
        await dialogClosed()

        expect(saved.writes).toBe(writes)
        expect(saved.current).toBe(before)
        expect(spent()).toHaveTextContent(spentBefore!)
    })

    it("undoes every purchase on confirm and keeps earlier choices", async () => {
        const { saved } = renderStep(withPurchases())
        raiseTraits()
        const before = saved.current
        // Stamina +2 and Resilience on health, Composure +1 on willpower.
        expect(before.maxHealth).toBe(earlier().maxHealth + 3)
        expect(before.willpower).toBe(earlier().willpower + 1)
        expect(before.backgrounds).toMatchObject([{ name: "Resources", level: 3 }, { name: "Mawla" }])
        expect(computeCcXpSpent(before)).toBeGreaterThan(0)

        await confirmReset()

        expect(saved.current).toEqual({
            ...earlier(),
            cc_base_attributes: earlier().attributes,
            cc_base_skills: earlier().skills,
        })
        expect(computeCcXpSpent(saved.current)).toBe(0)
        expect(spent()).toHaveTextContent("0 XP")
        expect(screen.getByTestId("starting-xp-remaining")).toHaveTextContent("+200 XP")
    })

    it("is safe to repeat, survives a reload and still charges for new raises", async () => {
        const first = renderStep(withPurchases())
        raiseTraits()
        await confirmReset()
        const reset = first.saved.current
        await confirmReset()
        expect(first.saved.current).toEqual(reset)
        first.unmount()

        const loaded = parseStoredDraft(JSON.parse(JSON.stringify(reset)))
        expect(loaded.cc_xp_purchases).toEqual([])
        expect(loaded.loresheet_purchases).toEqual([])
        const second = renderStep(loaded)
        expect(spent()).toHaveTextContent("0 XP")
        clickDot("stamina", 3, 1)
        expect(computeCcXpSpent(second.saved.current)).toBe(15)
        expect(spent()).toHaveTextContent("-15 XP")
    })

    it("leaves a tab that the reset removes", async () => {
        const base: Character = { ...earlier(), disciplines: [] }
        renderStep(
            addCcPurchase(base, {
                kind: "discipline", discipline: "blood sorcery", name: "Corrosive Vitae",
            })
        )
        fireEvent.click(screen.getByTestId("starting-xp-rituals-tab"))
        await confirmReset()
        expect(screen.queryByTestId("starting-xp-rituals-tab")).toBeNull()
        expect(screen.getByTestId("starting-xp-attributes-tab")).toHaveAttribute("aria-selected", "true")
    })

    it("does not touch ratings that have no recorded baseline", () => {
        const old = { ...withPurchases(), cc_base_attributes: undefined, cc_base_skills: undefined }
        const reset = resetStartingXp(old)
        expect(reset.attributes).toEqual(old.attributes)
        expect(reset.skills).toEqual(old.skills)
        expect(computeCcXpSpent(reset)).toBe(0)
    })
})
