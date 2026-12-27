/**
 * Low Clan 4, Trade Among Equals (#480): the player names the Discipline, and
 * pricing follows it. The web app's twin of these cases is the "Trade Among
 * Equals" block at the end of apps/web/tests/test_cc_xp.py; keep them in step.
 */
import { MantineProvider } from "@mantine/core"
import { render, screen } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { CcXpPurchase, Character } from "~/data/Character"
import { clans } from "~/data/Clans"
import { disciplines } from "~/data/Disciplines"
import { getLoresheetById } from "~/data/Loresheets"
import { characterLoresheetEffects } from "~/data/loresheetGrants"
import { TRADE_AMONG_EQUALS_DISCIPLINES } from "~/data/loresheetRules"
import {
    addCcPurchase,
    ccPurchaseRows,
    isTradePick,
    loresheetReview,
    outOfClanTeacher,
    staleTradeChoice,
    staleTradeOpenChoice,
    tradeChoice,
} from "~/generator/ccPurchases"
import LoresheetDotEffects from "~/generator/components/LoresheetDotEffects"
import clanDisciplines from "~rules/clan_disciplines.json"
import { getBasicTestCharacter } from "./testUtils"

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

const power = (discipline: string, level: number) =>
    disciplines[discipline].powers.filter((p) => p.level === level && p.amalgamPrerequisites.length === 0)[0]
const buy = (discipline: string, level = 1): CcXpPurchase => ({ kind: "discipline", discipline, name: power(discipline, level).name })

/** A Brujah (Celerity, Potence, Presence) with the Low Clan dot 4. */
const brujah = (overrides: Partial<Character> = {}): Character => ({
    ...getBasicTestCharacter(),
    clan: "Brujah",
    age_category: "neonate",
    cc_xp_budget: 30,
    predatorType: { name: "Osiris", pickedDiscipline: "presence", pickedSpecialties: [], pickedMeritsAndFlaws: [] },
    disciplines: [],
    rituals: [],
    ceremonies: [],
    backgrounds: [],
    merits: [],
    flaws: [],
    skillSpecialties: [],
    loresheet_purchases: [{ loresheet_id: "low-clan", dot: 4 }],
    cc_xp_purchases: [],
    ...overrides,
})

/** loresheet_choices naming this Discipline: the pick is Low Clan 4's effect 1. */
const names = (discipline: string): Pick<Character, "loresheet_choices"> => ({
    loresheet_choices: { "low-clan:4:1": { pick: TRADE_AMONG_EQUALS_DISCIPLINES.indexOf(discipline) } },
})

/** A Mawla lets the creator accept a second out-of-clan purchase beside the pick. */
const withMawla = { backgrounds: [{ name: "Mawla", level: 1, summary: "", excludes: [], type: "merit" as const }] }
const buyAll = (c: Character, ...disciplineNames: string[]) => disciplineNames.reduce((acc, d) => addCcPurchase(acc, buy(d)), c)
const costs = (c: Character) => ccPurchaseRows(c).map((r) => r.cost)

describe("the Trade Among Equals pick", () => {
    it("offers the Low Clans' own Disciplines, in the order saved choices index", () => {
        const fromClans = new Set(
            clanDisciplines.low_clans.flatMap((name) => clans[name as Character["clan"]].nativeDisciplines)
        )
        expect([...TRADE_AMONG_EQUALS_DISCIPLINES].sort()).toEqual([...fromClans].sort())
        expect(TRADE_AMONG_EQUALS_DISCIPLINES).toEqual([...TRADE_AMONG_EQUALS_DISCIPLINES].sort())
        const dot = getLoresheetById("low-clan")!.dots.find((d) => d.dot === 4)!
        expect(dot.effects?.[1]).toMatchObject({ kind: "pick" })
    })

    it("prices the named Discipline in-clan, not the first one bought", () => {
        const c = brujah({ ...withMawla, ...names("animalism") })
        const bought = buyAll(c, "obfuscate", "animalism")
        expect(costs(bought)).toEqual([7, 5])
        expect(isTradePick(bought, "animalism")).toBe(true)
        expect(isTradePick(bought, "obfuscate")).toBe(false)
        expect(outOfClanTeacher(bought, "animalism")).toBe("Trade Among Equals")
    })

    it("reads a pick the server saved as the JSON number 1.0 as the same pick (#480)", () => {
        // The web app keeps the pick as written, 1.0 as a float, and prices it as
        // pick 1; the browser parses it to 1. Both must name Auspex here.
        const parsed = JSON.parse('{"low-clan:4:1": {"pick": 1.0}}') as Character["loresheet_choices"]
        const c = brujah({ ...withMawla, loresheet_choices: parsed })
        expect(tradeChoice(c)).toBe("auspex")
        expect(staleTradeChoice(c)).toBeNull()
        expect(costs(buyAll(c, "obfuscate", "auspex"))).toEqual([7, 5])
    })

    it("lets the player change the pick until submission, and the price follows", () => {
        const base = buyAll(brujah({ ...withMawla, ...names("obfuscate") }), "obfuscate", "animalism")
        expect(costs(base)).toEqual([5, 7])
        const changed = { ...base, ...names("animalism") }
        expect(costs(changed)).toEqual([7, 5])
    })

    it("blocks a Low Clan Discipline that is not the named one, with no Mawla", () => {
        const c = brujah({ ...names("animalism") })
        expect(addCcPurchase(c, buy("obfuscate")).cc_xp_purchases).toEqual([])
        expect(addCcPurchase(c, buy("animalism")).cc_xp_purchases).toHaveLength(1)
    })

    it("falls back to the first bought only when no usable choice was saved at all", () => {
        // A pick on another key or an empty record: no entry for the choice at all.
        const unusable: Pick<Character, "loresheet_choices">[] = [
            { loresheet_choices: { "low-clan:4:0": { pick: 6 } } },
            { loresheet_choices: {} },
        ]
        for (const choices of unusable) {
            const c = brujah(choices)
            expect(tradeChoice(c)).toBeNull()
            expect(staleTradeChoice(c)).toBeNull()
            expect(costs(buyAll({ ...c, ...withMawla }, "obfuscate", "animalism"))).toEqual([5, 7])
        }
    })

    it("treats a malformed or out-of-range entry as an open choice that gets no discount", () => {
        for (const entry of [{ pick: 99 }, {}, { specialty: "x" }]) {
            const c = brujah({ ...withMawla, loresheet_choices: { "low-clan:4:1": entry } })
            expect(tradeChoice(c)).toBeNull()
            expect(staleTradeChoice(c)).toEqual({ discipline: null })
            expect(staleTradeOpenChoice(c)?.label).toMatch(/saved choice is not valid/)
            const bought = buyAll(c, "obfuscate")
            expect(costs(bought)).toEqual([7]) // Mawla price, not the first-bought discount
            expect(outOfClanTeacher(bought, "obfuscate")).toBe("Mawla")
        }
    })

    it("gives nobody the discount once the saved pick stops qualifying, and re-opens the choice", () => {
        // The reviewer's sequence: Brujah names Animalism, then becomes a Gangrel (Animalism is in clan).
        const named = brujah({ ...withMawla, ...names("animalism") })
        expect(characterLoresheetEffects(named).open).toEqual([])
        expect(staleTradeOpenChoice(named)).toBeNull()
        const gangrel = { ...named, clan: "Gangrel" as const }
        expect(tradeChoice(gangrel)).toBeNull()
        expect(staleTradeChoice(gangrel)).toEqual({ discipline: "animalism" })
        expect(staleTradeOpenChoice(gangrel)?.label).toMatch(/Animalism no longer qualifies/)
        // Obfuscate was never chosen: no discount, so the Mawla price x7.
        const bought = buyAll({ ...gangrel, disciplines: [] }, "obfuscate")
        expect(costs(bought)).toEqual([7])
        expect(isTradePick(bought, "obfuscate")).toBe(false)
        expect(outOfClanTeacher(bought, "obfuscate")).toBe("Mawla")
        // With no Mawla it is simply refused, not discounted.
        expect(addCcPurchase({ ...gangrel, disciplines: [], backgrounds: [] }, buy("obfuscate")).cc_xp_purchases).toEqual([])
        // Re-picking a valid Discipline restores the discount and closes the choice.
        const repicked = { ...gangrel, disciplines: [], ...names("obfuscate") }
        expect(staleTradeOpenChoice(repicked)).toBeNull()
        expect(costs(buyAll(repicked, "obfuscate"))).toEqual([5])
    })

    it("treats a pick another loresheet dot now prices in-clan as stale", () => {
        // Tegyrius 4 makes Auspex in-clan, so a saved Auspex pick stops qualifying.
        const c = brujah({
            ...withMawla,
            loresheet_purchases: [{ loresheet_id: "low-clan", dot: 4 }, { loresheet_id: "tegyrius-the-vizier", dot: 4 }],
            ...names("auspex"),
        })
        expect(tradeChoice(c)).toBeNull()
        expect(staleTradeChoice(c)).toEqual({ discipline: "auspex" })
        const bought = buyAll(c, "auspex", "animalism")
        expect(costs(bought)).toEqual([5, 7]) // Auspex by Tegyrius; Animalism gets nothing
        expect(outOfClanTeacher(bought, "animalism")).toBe("Mawla")
    })

    it("keeps a legacy draft with no pick at today's first-bought price", () => {
        const legacy = brujah()
        expect(legacy.loresheet_choices).toEqual({})
        const bought = buyAll({ ...legacy, ...withMawla }, "obfuscate", "animalism")
        expect(costs(bought)).toEqual([5, 7])
        // As a Freebies merit too.
        const merit = brujah({
            loresheet_purchases: [],
            merits: [{ name: "Low Clan: Trade Among Equals", level: 4, summary: "", excludes: [], type: "merit" as const }],
            ...withMawla,
        })
        expect(costs(buyAll(merit, "obfuscate", "animalism"))).toEqual([5, 7])
    })

    it("treats the pick as an open choice until it is made", () => {
        expect(characterLoresheetEffects(brujah()).open.map((o) => o.label).join()).toMatch(/Trade Among Equals/)
        const made = characterLoresheetEffects(brujah({ ...names("animalism") }))
        expect(made.open).toEqual([])
        expect(made.grants.some((g) => g.kind === "bonus" && g.name.endsWith(": Animalism"))).toBe(true)
    })

    it("keeps the Storyteller flag rules for loresheet Disciplines (#478)", () => {
        // Kerwiya opens Obfuscate at the out-of-clan price. Naming Obfuscate for Trade
        // Among Equals makes it in-clan; the Storyteller is still told Kerwiya allowed it.
        const c = brujah({
            loresheet_purchases: [{ loresheet_id: "low-clan", dot: 4 }, { loresheet_id: "descendant-of-kerwiya", dot: 1 }],
            ...names("obfuscate"),
        })
        expect(loresheetReview(c, "obfuscate")).toBe("Descendant of Kerwiya")
        expect(outOfClanTeacher(c, "obfuscate")).toBe("Descendant of Kerwiya")
        expect(costs(addCcPurchase(c, buy("obfuscate")))).toEqual([5])
        // Named something else: Obfuscate stays at the Kerwiya price.
        const other = { ...c, ...names("animalism") }
        expect(costs(buyAll(other, "obfuscate"))).toEqual([7])
        // A Tremere's own Blood Sorcery is not flagged by Saulot 5, with a pick naming another.
        const tremere = brujah({
            clan: "Tremere",
            loresheet_purchases: [{ loresheet_id: "low-clan", dot: 4 }, { loresheet_id: "machinations-of-saulot", dot: 5 }],
            ...names("animalism"),
        })
        expect(loresheetReview(tremere, "blood sorcery")).toBeNull()
        expect(loresheetReview(tremere, "fortitude")).toBe("Machinations of Saulot")
    })
})

describe("the pick in the creator", () => {
    const renderDot = (character: Character) => {
        const loresheet = getLoresheetById("low-clan")!
        const dot = loresheet.dots.find((d) => d.dot === 4)!
        render(
            <MantineProvider>
                <LoresheetDotEffects loresheet={loresheet} dot={dot} selected choices={character.loresheet_choices ?? {}} onChoicesChange={() => {}} character={character} />
            </MantineProvider>
        )
    }

    it("lists the Low Clan Disciplines and greys out the ones the character can't use", () => {
        renderDot(brujah())
        expect(screen.getByLabelText("Animalism")).toBeEnabled()
        expect(screen.getByLabelText(/^Celerity/)).toBeDisabled() // the Brujah's own
        expect(screen.getByLabelText(/^Potence/)).toBeDisabled()
        expect(screen.getByLabelText("Blood Sorcery")).toBeEnabled()
    })

    it("greys out a Discipline another loresheet dot already prices in-clan", () => {
        renderDot(brujah({ loresheet_purchases: [{ loresheet_id: "low-clan", dot: 4 }, { loresheet_id: "tegyrius-the-vizier", dot: 4 }] }))
        expect(screen.getByLabelText(/^Auspex/)).toBeDisabled()
        expect(screen.getByLabelText("Animalism")).toBeEnabled()
    })

    it("shows the saved pick as chosen", () => {
        renderDot(brujah({ ...names("dominate") }))
        expect(screen.getByLabelText("Dominate")).toBeChecked()
    })

    it("says so when the saved pick no longer qualifies", () => {
        renderDot(brujah({ clan: "Gangrel", ...names("animalism") }))
        expect(screen.getByTestId("ls-trade-pick-stale")).toHaveTextContent(/Animalism no longer qualifies/)
    })

    it("shows no warning for a valid pick", () => {
        renderDot(brujah({ ...names("animalism") }))
        expect(screen.queryByTestId("ls-trade-pick-stale")).toBeNull()
    })
})
