/**
 * A merit a loresheet dot grants clashes like a bought one (Courts of the
 * Damned review): Stunning from Child of the Angel Michael 2 or Descendant
 * of Marconius 3 can't sit beside Ugly or Repulsive, and a Nosferatu can't
 * have it. Checked both ways round, in both pickers. Beautiful is upgraded
 * instead (owner ruling 2026-12-20): what was paid for it counts toward
 * Stunning, and the sheet shows Stunning only.
 */
import { MantineProvider } from "@mantine/core"
import { fireEvent, render, screen, within } from "@testing-library/react"
import { useState } from "react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { Character, MeritFlaw } from "~/data/Character"
import { loresheetDotClash } from "~/data/loresheetClashes"
import { loresheetMeritName } from "~/data/loresheetEffects"
import { listsWithGrants, loresheetGrantLists } from "~/data/loresheetGrants"
import { computeCcXpSpent } from "~/generator/ccXp"
import { getLoresheetById } from "~/data/Loresheets"
import { addCcPurchase, advantageProblem, ccPurchasesSpent, forgetMissingPurchases, purchasableAdvantages, removeCcPurchase, revalidateCcPurchases, withoutCcPurchases } from "~/generator/ccPurchases"
import { getApplicableMeritFlawModifiers } from "~/character_sheet/utils/meritFlawMatcher"
import LoresheetPicker from "~/generator/components/LoresheetPicker"
import MeritsAndFlawsPicker from "~/generator/components/MeritsAndFlawsPicker"
import { getBasicTestCharacter } from "./testUtils"

vi.mock("~/utils/api", () => ({
    cc: { getRestrictions: () => new Promise(() => {}) },
}))
vi.mock("~/utils/analytics", () => ({ trackEvent: () => {} }))

beforeEach(() => {
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
        matches: false, media: query, onchange: null,
        addListener: vi.fn(), removeListener: vi.fn(),
        addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn(),
    }))
    window.ResizeObserver = class {
        observe() {}
        unobserve() {}
        disconnect() {}
    }
})

const ANGEL = "child-of-the-angel-michael"
const angel = () => getLoresheetById(ANGEL)!
const angelDot = (dot: number) => angel().dots.find((d) => d.dot === dot)!

const beautiful: MeritFlaw = { name: "Beautiful", level: 2, summary: "", excludes: ["Stunning", "Ugly", "Repulsive"], type: "merit" }
const ugly: MeritFlaw = { name: "Ugly", level: 1, summary: "", excludes: ["Beautiful", "Stunning", "Repulsive"], type: "flaw" }

const draft = (over: Partial<Character> = {}): Character => ({
    ...getBasicTestCharacter(),
    clan: "Toreador",
    age_category: "neonate",
    cc_xp_budget: 200,
    merits: [],
    flaws: [],
    loresheet_purchases: [],
    loresheet_choices: {},
    cc_xp_purchases: [],
    ...over,
})

describe("loresheetDotClash", () => {
    it("lets a plain sheet take the Stunning dot", () => {
        expect(loresheetDotClash(angel(), angelDot(2), draft())).toBeUndefined()
        expect(loresheetDotClash(angel(), angelDot(1), draft({ merits: [beautiful] }))).toBeUndefined()
    })

    it("blocks it beside Ugly or Repulsive, or for a Nosferatu", () => {
        expect(loresheetDotClash(angel(), angelDot(2), draft({ flaws: [ugly] }))).toMatch(/Stunning.*Ugly/)
        const repulsive: MeritFlaw = { ...ugly, name: "Repulsive", level: 2 }
        expect(loresheetDotClash(angel(), angelDot(2), draft({ flaws: [repulsive] }))).toMatch(/Stunning.*Repulsive/)
        expect(loresheetDotClash(angel(), angelDot(2), draft({ clan: "Nosferatu" }))).toMatch(/Nosferatu can't have Stunning/)
    })

    it("lets it upgrade a bought or Siren Beautiful", () => {
        expect(loresheetDotClash(angel(), angelDot(2), draft({ merits: [beautiful] }))).toBeUndefined()
        const siren = draft()
        siren.predatorType = { ...siren.predatorType, name: "Siren", pickedMeritsAndFlaws: [] }
        expect(loresheetDotClash(angel(), angelDot(2), siren)).toBeUndefined()
    })

    it("doesn't count two loresheets granting the same Stunning as a clash", () => {
        const holdsMarconius = draft({ clan: "Lasombra", loresheet_purchases: [{ loresheet_id: "descendant-of-marconius", dot: 3 }] })
        expect(loresheetDotClash(angel(), angelDot(2), holdsMarconius)).toBeUndefined()
    })

    it("gives a granted Stunning its real excludes", () => {
        const holdsAngel = draft({ loresheet_purchases: [{ loresheet_id: ANGEL, dot: 2 }] })
        expect(loresheetGrantLists(holdsAngel).merits).toEqual([
            expect.objectContaining({ name: "Stunning", excludes: ["Beautiful", "Ugly", "Repulsive"] }),
        ])
    })
})

describe("a granted Stunning upgrading Beautiful", () => {
    it("shows Stunning, not Beautiful, and keeps what was paid for Beautiful", () => {
        const before = draft({ merits: [beautiful] })
        const after = draft({ merits: [beautiful], loresheet_purchases: [{ loresheet_id: ANGEL, dot: 2 }] })
        const names = listsWithGrants(after).merits.map((m) => m.name)
        expect(names).toContain("Stunning")
        expect(names).not.toContain("Beautiful")
        // Beautiful stays saved and paid for: no refund.
        expect(after.merits).toContainEqual(beautiful)
        expect(listsWithGrants(before).merits.map((m) => m.name)).toEqual(["Beautiful"])
        expect(loresheetGrantLists(after).merits[0].summary).toMatch(/if you have Beautiful, this replaces it/)
    })

    it("hides a Siren's Beautiful too", () => {
        const siren = draft({ loresheet_purchases: [{ loresheet_id: ANGEL, dot: 2 }] })
        siren.predatorType = { ...siren.predatorType, name: "Siren", pickedMeritsAndFlaws: [] }
        const names = listsWithGrants(siren).merits.map((m) => m.name)
        expect(names).toContain("Stunning")
        expect(names).not.toContain("Beautiful")
    })

    it("keeps a Beautiful bought with Starting XP, and its XP, when Starting XP then takes the dot", () => {
        const bought = addCcPurchase(draft({ clan: "Lasombra" }), { kind: "merit", name: "Beautiful", dots: 2 })
        expect(ccPurchasesSpent(bought)).toBe(6)
        const saved = renderPicker(bought, LoresheetPicker)
        const header = screen.getByText("Descendant of Marconius").closest("button")!
        fireEvent.click(header)
        const dot3 = getLoresheetById("descendant-of-marconius")!.dots.find((d) => d.dot === 3)!
        const button = within(header.parentElement!).getByText(dot3.name).closest("button")!
        expect(button).toBeEnabled()
        fireEvent.click(button)
        expect(saved.current.loresheet_purchases).toEqual([{ loresheet_id: "descendant-of-marconius", dot: 3 }])
        expect(saved.current.merits.map((m) => m.name)).toEqual(["Beautiful"])
        expect(saved.current.cc_xp_purchases).toEqual([expect.objectContaining({ name: "Beautiful" })])
        expect(ccPurchasesSpent(saved.current)).toBe(6)
        // A new Beautiful still can't be bought.
        const merit = purchasableAdvantages(saved.current).find((m) => m.name === "Beautiful")!
        expect(advantageProblem(saved.current, merit, 2)).toBe("Excluded by Stunning")
    })

    it("rolls Stunning (+2), not Beautiful, and Beautiful again once the dot goes", () => {
        const upgraded = draft({ merits: [beautiful], loresheet_purchases: [{ loresheet_id: ANGEL, dot: 2 }] })
        const mods = (c: Character) =>
            getApplicableMeritFlawModifiers(c, "charisma", "persuasion").map((m) => [m.meritFlaw.name, m.bonusDice])
        expect(mods(upgraded)).toEqual([["Stunning", 2]])
        expect(mods({ ...upgraded, loresheet_purchases: [] })).toEqual([["Beautiful", 1]])
    })

    it("charges the dot as usual on top of a Freebies Beautiful", () => {
        const withBeautiful = draft({ merits: [beautiful] })
        const spent = computeCcXpSpent({ ...withBeautiful, loresheet_purchases: [{ loresheet_id: ANGEL, dot: 2 }] })
        expect(spent).toBe(computeCcXpSpent(withBeautiful) + computeCcXpSpent(draft({ loresheet_purchases: [{ loresheet_id: ANGEL, dot: 2 }] })))
    })
})

describe("buying Beautiful after a loresheet granted Stunning", () => {
    it("Starting XP refuses it", () => {
        const character = draft({ loresheet_purchases: [{ loresheet_id: ANGEL, dot: 2 }] })
        const merit = purchasableAdvantages(character).find((m) => m.name === "Beautiful")!
        expect(advantageProblem(character, merit, 2)).toBe("Excluded by Stunning")
        expect(advantageProblem(draft(), merit, 2)).toBeNull()
    })

    it("Freebies disables it", () => {
        const dot = angelDot(2)
        const merit = { name: loresheetMeritName(angel(), dot), level: 2, summary: "", excludes: [], type: "merit" as const, loresheet_id: ANGEL, loresheet_dot: 2 }
        renderPicker(draft({ merits: [merit] }), MeritsAndFlawsPicker, false)
        expect(screen.getByTestId("merit-beautiful-level-2-button")).toBeDisabled()
    })
})

function renderPicker(initial: Character, Picker: typeof LoresheetPicker, openLoresheets = true) {
    const saved = { current: initial }
    const Harness = () => {
        const [character, setCharacter] = useState(initial)
        return (
            <Picker
                character={character}
                setCharacter={(next) => {
                    saved.current = next
                    setCharacter(next)
                }}
                nextStep={() => {}}
            />
        )
    }
    render(
        <MantineProvider>
            <Harness />
        </MantineProvider>
    )
    if (openLoresheets) {
        if (Picker === LoresheetPicker) fireEvent.click(screen.getByTestId("starting-xp-loresheets-tab"))
        else fireEvent.click(screen.getByRole("tab", { name: "Loresheets" }))
    }
    return saved
}

describe("taking the Stunning dot", () => {
    for (const Picker of [LoresheetPicker, MeritsAndFlawsPicker]) {
        const where = Picker === LoresheetPicker ? "Starting XP" : "Freebies"
        const openAngel = () => {
            const header = screen.getByText("Child of the Angel Michael").closest("button")!
            fireEvent.click(header)
            const card = header.parentElement!
            return { card, dot: (n: number) => within(card).getByText(angelDot(n).name).closest("button")! }
        }
        it(`${where}: disabled beside Ugly, saying why`, () => {
            const saved = renderPicker(draft({ flaws: [ugly] }), Picker)
            const { card, dot } = openAngel()
            expect(dot(2)).toBeDisabled()
            expect(card).toHaveTextContent("This dot grants Stunning, which clashes with Ugly.")
            fireEvent.click(dot(2))
            expect(saved.current.loresheet_purchases).toEqual([])
            // The first dot grants nothing that clashes.
            expect(dot(1)).toBeEnabled()
        })
        it(`${where}: open beside Beautiful, which stays bought`, () => {
            renderPicker(draft({ merits: [beautiful] }), Picker)
            const { card, dot } = openAngel()
            expect(dot(2)).toBeEnabled()
            expect(card).not.toHaveTextContent("clashes with")
        })
        it(`${where}: a dot bought on the other step can't be bought again`, () => {
            const inFreebies = { name: loresheetMeritName(angel(), angelDot(1)), level: 1, summary: "", excludes: [], type: "merit" as const, loresheet_id: ANGEL, loresheet_dot: 1 }
            const inXp = { loresheet_id: ANGEL, dot: 1 }
            const other = Picker === LoresheetPicker ? { merits: [inFreebies] } : { loresheet_purchases: [inXp] }
            const saved = renderPicker(draft(other), Picker)
            const { card, dot } = openAngel()
            expect(dot(1)).toBeDisabled()
            expect(card).toHaveTextContent(`You already have this dot, bought with ${Picker === LoresheetPicker ? "Freebies" : "Starting XP"}.`)
            fireEvent.click(dot(1))
            expect(saved.current).toMatchObject(other)
            expect(dot(2)).toBeEnabled()
        })
        it(`${where}: a draft that bought a dot on both steps can drop it here`, () => {
            const inFreebies = { name: loresheetMeritName(angel(), angelDot(1)), level: 1, summary: "", excludes: [], type: "merit" as const, loresheet_id: ANGEL, loresheet_dot: 1 }
            renderPicker(draft({ merits: [inFreebies], loresheet_purchases: [{ loresheet_id: ANGEL, dot: 1 }] }), Picker)
            const { dot } = openAngel()
            expect(dot(1)).toBeEnabled()
            fireEvent.click(dot(1))
            expect(dot(1)).toBeDisabled()
        })
    }
})

describe("raising Beautiful to Stunning with Starting XP", () => {
    const names = (c: Character) => c.merits.map((m) => [m.name, m.level])
    const stunning = { kind: "merit" as const, name: "Stunning", dots: 2 }

    it("replaces the Freebies Beautiful for 6 XP, and undoing gives it back", () => {
        const start = draft({ merits: [beautiful] })
        const raised = addCcPurchase(start, stunning)
        expect(names(raised)).toEqual([["Stunning", 4]])
        expect(raised.cc_xp_purchases).toEqual([{ ...stunning, from: 2 }])
        expect(ccPurchasesSpent(raised)).toBe(6)
        // The Freebies step still sees what was picked there.
        expect(withoutCcPurchases(raised).merits).toEqual([expect.objectContaining({ name: "Beautiful", level: 2, excludes: beautiful.excludes })])
        expect(names(removeCcPurchase(raised, 0))).toEqual([["Beautiful", 2]])
        // Without the Beautiful, 2 dots no longer buy a Stunning.
        expect(revalidateCcPurchases({ ...withoutCcPurchases(raised), merits: [] }).cc_xp_purchases).toEqual([])
    })

    it("works on a Beautiful bought with Starting XP too, 12 XP in all", () => {
        const both = addCcPurchase(addCcPurchase(draft(), { kind: "merit", name: "Beautiful", dots: 2 }), stunning)
        expect(names(both)).toEqual([["Stunning", 4]])
        expect(ccPurchasesSpent(both)).toBe(12)
        expect(forgetMissingPurchases(both).cc_xp_purchases).toHaveLength(2)
        expect(names(removeCcPurchase(both, 1))).toEqual([["Beautiful", 2]])
        expect(names(removeCcPurchase(both, 0))).toEqual([])
    })

    it("counts a Siren's Beautiful, and shows only Stunning", () => {
        const siren = draft({ predatorType: { ...draft().predatorType, name: "Siren" } })
        const raised = addCcPurchase(siren, stunning)
        expect(names(raised)).toEqual([["Stunning", 4]])
        expect(ccPurchasesSpent(raised)).toBe(6)
        expect(listsWithGrants(raised).merits.map((m) => m.name)).toEqual(["Stunning"])
        expect(listsWithGrants(removeCcPurchase(raised, 0)).merits.map((m) => m.name)).toEqual(["Beautiful"])
    })

    it("still can't be bought beside Ugly, or for 4 dots on top of Beautiful", () => {
        const merit = purchasableAdvantages(draft()).find((m) => m.name === "Stunning")!
        expect(advantageProblem(draft({ flaws: [ugly] }), merit, 4)).toBe("Excluded by Ugly")
        expect(advantageProblem(draft({ merits: [beautiful] }), merit, 4)).toBe("Not available at that rating")
        expect(advantageProblem(draft(), merit, 4)).toBeNull()
    })

    it("is offered for 6 XP on the Starting XP step", () => {
        const saved = renderPicker(draft({ merits: [beautiful] }), LoresheetPicker, false)
        fireEvent.click(screen.getByRole("tab", { name: /Merits|Advantages/ }))
        expect(screen.getByText("Stunning (replaces Beautiful 2)")).toBeInTheDocument()
        fireEvent.click(screen.getByTestId("starting-xp-buy-stunning-2"))
        expect(names(saved.current)).toEqual([["Stunning", 4]])
    })
})
