import * as fs from "fs"
import * as os from "os"
import * as path from "path"
import { MantineProvider } from "@mantine/core"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { ReactNode, useState } from "react"
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest"
import { Character, MeritFlaw } from "~/data/Character"
import { advancedMeritsAndFlaws } from "~/data/MeritsAndFlawsAdvanced"
import { essentialMeritsAndFlaws } from "~/data/MeritsAndFlawsEssentials"
import { MeritOrFlaw } from "~/data/MeritsAndFlaws"
import { buildMeritCatalog } from "~/data/meritCatalog"
import {
    DEFAULT_MERIT_RESTRICTIONS,
    MeritRestrictions,
    capFor,
    flaggedChoices,
    isBanned,
    isFlagged,
    meritRestrictionProblems,
    parseMeritRestrictions,
    restrictSelectables,
    restrictionKey,
} from "~/data/meritRestrictions"
import { PredatorTypes } from "~/data/PredatorType"
import { MeritRestrictionsContext, MeritRestrictionsProvider, useMeritRestrictions } from "~/hooks/useMeritRestrictions"
import { MeritOrFlawCard } from "~/generator/components/MeritsAndFlawsPicker"
import StartingXpPurchases from "~/generator/components/StartingXpPurchases"
import PredatorTypeModal from "~/components/PredatorTypeModal"
import Final from "~/generator/components/Final"
import defaults from "~rules/merit_restrictions.json"
import { MERIT_CATALOG_FILE, writeLoresheetCatalog } from "~/vite/loresheetCatalogPlugin"
import { getBasicTestCharacter } from "./testUtils"

// Issue #485. Staff ban, cap or flag a merit or flaw; the creator hides/limits/notes
// it and the server refuses a ban or an over-cap rating (tests/test_cc_merit_restrictions.py).

const getRestrictions = vi.fn()
vi.mock("~/utils/api", () => ({
    cc: {
        getRestrictions: (...args: unknown[]) => getRestrictions(...args),
        submitDraft: vi.fn(),
    },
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

beforeEach(() => {
    getRestrictions.mockReset()
    getRestrictions.mockReturnValue(new Promise(() => {}))
})
afterEach(cleanup)

const categories = [...essentialMeritsAndFlaws, ...advancedMeritsAndFlaws]
const catalogue = categories.flatMap((c) => [
    ...c.merits.map((m) => ({ ...m, kind: "merit" as const, category: c.title })),
    ...c.flaws.map((f) => ({ ...f, kind: "flaw" as const, category: c.title })),
])
const find = (name: string) => catalogue.find((m) => m.name === name)!

const rules = (entries: Record<string, { kind: "ban" | "cap" | "flag"; cap?: number; reason?: string }>): MeritRestrictions =>
    parseMeritRestrictions({
        merits: Object.fromEntries(Object.entries(entries).map(([n, e]) => [n, { reason: "", ...e }])),
    })

const withRules = (value: MeritRestrictions, children: ReactNode) => (
    <MantineProvider>
        <MeritRestrictionsContext.Provider value={value}>{children}</MeritRestrictionsContext.Provider>
    </MantineProvider>
)

describe("the default restrictions (packages/rules/merit_restrictions.json)", () => {
    it("cap Object of Power at 2, below its printed 3", () => {
        expect(capFor(DEFAULT_MERIT_RESTRICTIONS, "Object of Power")).toBe(2)
        expect(Math.max(...find("Object of Power").cost)).toBe(3)
    })

    it("leave Cursed Object as printed", () => {
        expect(DEFAULT_MERIT_RESTRICTIONS[restrictionKey("Cursed Object")]).toBeUndefined()
    })

    it("flag every item in the catalogue's Cult category, merits and flaws", () => {
        const cult = advancedMeritsAndFlaws.find((c) => c.title === "Cult")!
        const names = [...cult.merits, ...cult.flaws].map((m) => m.name)
        expect(names.length).toBeGreaterThan(20)
        for (const name of names) expect(isFlagged(DEFAULT_MERIT_RESTRICTIONS, name), name).toBe(true)
    })

    it("flag nothing outside the Cult category", () => {
        const cult = new Set(
            advancedMeritsAndFlaws.find((c) => c.title === "Cult")!.merits.concat(
                advancedMeritsAndFlaws.find((c) => c.title === "Cult")!.flaws
            ).map((m) => m.name)
        )
        const flagged = Object.keys(DEFAULT_MERIT_RESTRICTIONS).filter(
            (k) => DEFAULT_MERIT_RESTRICTIONS[k].kind === "flag"
        )
        expect(flagged).toHaveLength(cult.size)
    })

    it("name only merits and flaws the creator really has, spelled as there", () => {
        const names = new Set(catalogue.map((m) => m.name))
        for (const group of defaults.defaults) {
            for (const name of group.names) expect(names.has(name), name).toBe(true)
        }
    })

    it("cap no item above its own maximum rating", () => {
        for (const group of defaults.defaults.filter((g) => g.kind === "cap")) {
            for (const name of group.names) {
                expect((group as { cap: number }).cap).toBeLessThanOrEqual(Math.max(...find(name).cost))
                expect((group as { cap: number }).cap).toBeGreaterThanOrEqual(1)
            }
        }
    })

    it("have one rule per name, with the cap only on a cap", () => {
        const seen = new Set<string>()
        for (const group of defaults.defaults) {
            expect(["ban", "cap", "flag"]).toContain(group.kind)
            expect("cap" in group).toBe(group.kind === "cap")
            for (const name of group.names) {
                expect(seen.has(restrictionKey(name)), name).toBe(false)
                seen.add(restrictionKey(name))
            }
        }
    })
})

describe("the merit and flaw catalogue the staff form reads", () => {
    it("has every merit and flaw once, with its highest rating", () => {
        const built = buildMeritCatalog()
        const names = new Set(catalogue.map((m) => m.name))
        // Everything in the essential and advanced lists, plus the thin-blood extras.
        for (const name of names) expect(built.some((e) => e.name === name), name).toBe(true)
        expect(new Set(built.map((e) => e.name)).size).toBe(built.length)
        expect(built.find((e) => e.name === "Object of Power")).toMatchObject({ kind: "merit", category: "Mythic", max: 3 })
        expect(built.find((e) => e.name === "Gardener")).toMatchObject({ category: "Cult", max: 5 })
        for (const e of built) expect(e.max).toBeGreaterThanOrEqual(1)
    })
})

describe("the build", () => {
    it("writes the merit and flaw catalogue beside the loresheet one", () => {
        const dir = fs.mkdtempSync(path.join(os.tmpdir(), "merit-catalog-"))
        try {
            writeLoresheetCatalog(path.join(dir, "loresheet-catalog.json"))
            const written = JSON.parse(fs.readFileSync(path.join(dir, MERIT_CATALOG_FILE), "utf8"))
            expect(written).toEqual(buildMeritCatalog())
        } finally {
            fs.rmSync(dir, { recursive: true, force: true })
        }
    })
})

describe("reading the server's rules", () => {
    it("keeps the defaults when the server sends no merit rules", () => {
        expect(parseMeritRestrictions({ loresheets: [] })).toBe(DEFAULT_MERIT_RESTRICTIONS)
        expect(parseMeritRestrictions(undefined)).toBe(DEFAULT_MERIT_RESTRICTIONS)
    })

    it("uses exactly what the server sends once it sends any, so a lifted default stays lifted", () => {
        const parsed = parseMeritRestrictions({ merits: {} })
        expect(capFor(parsed, "Object of Power")).toBeNull()
    })

    it("reads each kind, matching names loosely", () => {
        const parsed = parseMeritRestrictions({
            merits: {
                "Object of Power": { kind: "cap", cap: 1, reason: "r" },
                "Folkloric Bane": { kind: "ban", reason: "no" },
                Gardener: { kind: "flag", reason: "" },
            },
        })
        expect(capFor(parsed, " object  of POWER ")).toBe(1)
        expect(isBanned(parsed, "Folkloric Bane")).toBe(true)
        expect(isFlagged(parsed, "Gardener")).toBe(true)
    })

    it.each([
        [{ kind: "cap" }],
        [{ kind: "cap", cap: 0 }],
        [{ kind: "cap", cap: 1.5 }],
        [{ kind: "cap", cap: "2" }],
        [{ kind: "wat" }],
        [null],
        ["ban"],
    ])("skips a malformed entry %j rather than guessing", (entry) => {
        expect(parseMeritRestrictions({ merits: { X: entry } })).toEqual({})
    })
})

describe("the picker card", () => {
    const Harness = ({ name, value, initial = [] }: { name: string; value: MeritRestrictions; initial?: MeritFlaw[] }) => {
        const [picked, setPicked] = useState<MeritFlaw[]>(initial)
        const item = find(name)
        return withRules(
            value,
            <MeritOrFlawCard
                meritOrFlaw={item as MeritOrFlaw}
                type={item.kind}
                pickedByName={new Map(picked.map((m) => [m.name, m]))}
                exclusionMap={new Map()}
                predatorTypeMeritsByName={new Map()}
                remainingMerits={9}
                remainingFlaws={9}
                remainingThinbloodMeritPoints={0}
                phoneScreen={false}
                ingrainedOptions={[]}
                clan="Toreador"
                setPickedMeritsAndFlaws={setPicked}
                setRemainingMerits={() => {}}
                setRemainingFlaws={() => {}}
                setRemainingThinbloodMeritPoints={() => {}}
            />
        )
    }
    const button = (name: string, level: number) =>
        screen.getByTestId(`${find(name).kind}-${name.toLowerCase().replace(/\s+/g, "-")}-level-${level}-button`)
    const note = (kind: string, name: string) =>
        screen.queryByTestId(`merit-restriction-${kind}-${name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`)

    it("caps Object of Power at 2 by default: the third dot cannot be taken, the first two can", () => {
        render(<Harness name="Object of Power" value={DEFAULT_MERIT_RESTRICTIONS} />)
        expect(button("Object of Power", 1)).not.toBeDisabled()
        expect(button("Object of Power", 2)).not.toBeDisabled()
        expect(button("Object of Power", 3)).toBeDisabled()
        expect(note("cap", "Object of Power")).toHaveTextContent("Limited to 2 dots at character creation.")
    })

    it("leaves Cursed Object as printed", () => {
        render(<Harness name="Cursed Object" value={DEFAULT_MERIT_RESTRICTIONS} />)
        expect(button("Cursed Object", 1)).not.toBeDisabled()
        expect(screen.queryByTestId(/merit-restriction-/)).toBeNull()
    })

    it("follows a cap staff change, and no cap once the default is lifted", () => {
        const { unmount } = render(<Harness name="Object of Power" value={rules({ "Object of Power": { kind: "cap", cap: 1 } })} />)
        expect(button("Object of Power", 2)).toBeDisabled()
        unmount()
        render(<Harness name="Object of Power" value={{}} />)
        expect(button("Object of Power", 3)).not.toBeDisabled()
    })

    it("disables every rating of a banned item and says why, with the staff's reason", () => {
        render(<Harness name="Beautiful" value={rules({ Beautiful: { kind: "ban", reason: "Not in this chronicle" } })} />)
        for (const level of find("Beautiful").cost) expect(button("Beautiful", level)).toBeDisabled()
        expect(note("ban", "Beautiful")).toHaveTextContent("Not allowed at character creation. Not in this chronicle")
    })

    it("falls back to a stock reason when a ban has none", () => {
        render(<Harness name="Beautiful" value={rules({ Beautiful: { kind: "ban" } })} />)
        expect(note("ban", "Beautiful")).toHaveTextContent("Staff do not allow this at character creation.")
    })

    it("does not stop a banned item already picked from being removed, and says to remove it", () => {
        const picked: MeritFlaw = { name: "Beautiful", level: 2, type: "merit", summary: "", excludes: [] }
        render(<Harness name="Beautiful" value={rules({ Beautiful: { kind: "ban" } })} initial={[picked]} />)
        expect(note("ban", "Beautiful")).toHaveTextContent("Remove it to continue.")
        fireEvent.click(screen.getByText("×"))
        expect(note("ban", "Beautiful")).toHaveTextContent("Not allowed")
        expect(note("ban", "Beautiful")).not.toHaveTextContent("Remove it")
    })

    it("tells a player whose pick is over a new cap to lower it", () => {
        const picked: MeritFlaw = { name: "Object of Power", level: 3, type: "merit", summary: "", excludes: [], detail: "Dice" }
        render(<Harness name="Object of Power" value={DEFAULT_MERIT_RESTRICTIONS} initial={[picked]} />)
        expect(note("cap", "Object of Power")).toHaveTextContent("Lower it to continue.")
    })

    it("only notes a flagged item, leaving every rating open", () => {
        render(<Harness name="Gardener" value={DEFAULT_MERIT_RESTRICTIONS} />)
        for (const level of find("Gardener").cost) expect(button("Gardener", level)).not.toBeDisabled()
        expect(note("flag", "Gardener")).toHaveTextContent("Staff will review this")
    })
})

describe("Starting XP purchases", () => {
    const neonate = (): Character => ({
        ...getBasicTestCharacter(),
        clan: "Toreador",
        age_category: "neonate",
        cc_xp_budget: 15,
        predatorType: { name: "Osiris", pickedDiscipline: "presence", pickedSpecialties: [], pickedMeritsAndFlaws: [] },
        rituals: [],
        ceremonies: [],
        backgrounds: [],
        merits: [],
        flaws: [],
        skillSpecialties: [],
        loresheet_purchases: [],
        cc_xp_purchases: [],
    })
    const renderXp = (value: MeritRestrictions, character = neonate()) =>
        render(withRules(value, <StartingXpPurchases tab="advantages" character={character} remaining={15} onChange={() => {}} />))

    it("offers Object of Power only up to 2 dots by default", () => {
        renderXp(DEFAULT_MERIT_RESTRICTIONS)
        screen.getByTestId("starting-xp-advantage-search")
        fireEvent.change(screen.getByTestId("starting-xp-advantage-search"), { target: { value: "Object of Power" } })
        expect(screen.queryByTestId("starting-xp-buy-object-of-power-1")).not.toBeNull()
        expect(screen.queryByTestId("starting-xp-buy-object-of-power-2")).not.toBeNull()
        expect(screen.queryByTestId("starting-xp-buy-object-of-power-3")).toBeNull()
    })

    it("stops a raise at the cap: at 2 dots nothing is left to buy, and it says why", () => {
        const held: MeritFlaw = { name: "Object of Power", level: 2, type: "merit", summary: "", excludes: [], detail: "Dice" }
        renderXp(DEFAULT_MERIT_RESTRICTIONS, { ...neonate(), merits: [held] })
        fireEvent.change(screen.getByTestId("starting-xp-advantage-search"), { target: { value: "Object of Power" } })
        expect(screen.queryByTestId("starting-xp-buy-object-of-power-1")).toBeNull()
        expect(screen.getByText(/Limited to 2 dots at character creation/)).toBeInTheDocument()
    })

    it("offers nothing of a banned merit, and shows the reason in its place", () => {
        renderXp(rules({ Beautiful: { kind: "ban", reason: "Closed for now" } }))
        fireEvent.change(screen.getByTestId("starting-xp-advantage-search"), { target: { value: "Beautiful" } })
        expect(screen.queryByTestId(/starting-xp-buy-beautiful/)).toBeNull()
        expect(screen.getByText(/Closed for now/)).toBeInTheDocument()
    })

    it("buys a flagged merit as usual, with a note", () => {
        renderXp(DEFAULT_MERIT_RESTRICTIONS)
        fireEvent.change(screen.getByTestId("starting-xp-advantage-search"), { target: { value: "Vigilant" } })
        expect(screen.getByTestId("starting-xp-buy-vigilant-2")).not.toBeDisabled()
        expect(screen.getByText(/Staff will review this/)).toBeInTheDocument()
    })
})

describe("what a predator type lets the player pick", () => {
    const osiris = PredatorTypes.Osiris.selectableMeritsAndFlaws

    it("takes a banned option out, and the group with it when it was the only one", () => {
        const { selectables, removed } = restrictSelectables(osiris, rules({ "Folkloric Bane": { kind: "ban", reason: "No" } }))
        expect(selectables.flatMap((g) => g.options.map((o) => o.name))).not.toContain("Folkloric Bane")
        expect(removed).toEqual([{ name: "Folkloric Bane", reason: "No" }])
        const lone = restrictSelectables(
            [{ options: [osiris[0].options[0]], totalPoints: 1 }],
            rules({ [osiris[0].options[0].name]: { kind: "ban" } })
        )
        expect(lone.selectables).toEqual([])
    })

    it("lowers a capped option's top level, never raising it", () => {
        const fame = osiris[0].options.find((o) => o.name === "Fame")!
        expect(fame.maxLevel).toBe(3)
        const out = restrictSelectables(osiris, rules({ Fame: { kind: "cap", cap: 1 } }))
        expect(out.selectables[0].options.find((o) => o.name === "Fame")!.maxLevel).toBe(1)
        const roomy = restrictSelectables(osiris, rules({ Fame: { kind: "cap", cap: 5 } }))
        expect(roomy.selectables[0].options.find((o) => o.name === "Fame")!.maxLevel).toBe(3)
    })

    it("leaves a flagged option alone", () => {
        expect(restrictSelectables(osiris, rules({ Fame: { kind: "flag" } })).selectables).toEqual(osiris)
    })

    it("takes an exclusive option out when the group's whole total is over its cap", () => {
        const extortionist = PredatorTypes.Extortionist.selectableMeritsAndFlaws
        const group = extortionist.find((g) => g.exclusive)!
        expect(group.options.map((o) => o.name)).toEqual(["Enemy", "Enemy"])
        expect(group.totalPoints).toBe(2)
        const out = restrictSelectables(extortionist, rules({ Enemy: { kind: "cap", cap: 1, reason: "Too many" } }))
        expect(out.selectables.some((g) => g.exclusive)).toBe(false)
        expect(out.removed).toEqual([
            { name: "Enemy", reason: "limited to 1 dot at character creation, and this choice is 2. Too many" },
        ])
        // At the group's total the options stay.
        const fine = restrictSelectables(extortionist, rules({ Enemy: { kind: "cap", cap: 2 } }))
        expect(fine.selectables.find((g) => g.exclusive)!.options).toHaveLength(2)
    })

    it("offers no Police/Victim radio in the modal when Enemy is capped at 1, and says why", () => {
        render(
            withRules(
                rules({ Enemy: { kind: "cap", cap: 1 } }),
                <PredatorTypeModal
                    modalOpened
                    closeModal={() => {}}
                    character={{
                        ...getBasicTestCharacter(),
                        predatorType: { ...getBasicTestCharacter().predatorType, name: "Extortionist", pickedMeritsAndFlaws: [] },
                    }}
                    pickedPredatorType="Extortionist"
                    setCharacter={() => {}}
                    nextStep={() => {}}
                    specialty="intimidation_Coercion"
                    setSpecialty={() => {}}
                    discipline="dominate"
                    setDiscipline={() => {}}
                />
            )
        )
        expect(screen.queryByText("Police")).toBeNull()
        expect(screen.queryByText("Victim")).toBeNull()
        expect(screen.getByTestId("predator-restricted-picks")).toHaveTextContent("Enemy (limited to 1 dot")
    })

    it("hides a banned option in the modal and lists it as unavailable", () => {
        render(
            withRules(
                rules({ "Folkloric Bane": { kind: "ban", reason: "Too fiddly" } }),
                <PredatorTypeModal
                    modalOpened
                    closeModal={() => {}}
                    character={{
                        ...getBasicTestCharacter(),
                        predatorType: { ...getBasicTestCharacter().predatorType, name: "Osiris", pickedMeritsAndFlaws: [] },
                    }}
                    pickedPredatorType="Osiris"
                    setCharacter={() => {}}
                    nextStep={() => {}}
                    specialty="occult_Tradition"
                    setSpecialty={() => {}}
                    discipline="presence"
                    setDiscipline={() => {}}
                />
            )
        )
        expect(screen.getByTestId("predator-restricted-picks")).toHaveTextContent("Folkloric Bane (Too fiddly)")
        expect(screen.queryByText("Folkloric Block")).not.toBeNull()
        expect(screen.queryAllByText("Folkloric Bane")).toHaveLength(0)
    })
})

describe("what counts, and what is exempt", () => {
    const mf = (name: string, level: number, type: "merit" | "flaw" = "merit"): MeritFlaw => ({
        name,
        level,
        type,
        summary: "",
        excludes: [],
    })
    const base = (): Character => ({
        ...getBasicTestCharacter(),
        predatorType: { ...getBasicTestCharacter().predatorType, name: "" as never, pickedMeritsAndFlaws: [] },
        backgrounds: [],
        merits: [],
        flaws: [],
        cc_xp_purchases: [],
    })

    it("holds a sheet's own merits over the cap and a banned one, naming each once", () => {
        const problems = meritRestrictionProblems(
            { ...base(), merits: [mf("Object of Power", 3), mf("Beautiful", 1)] },
            { ...DEFAULT_MERIT_RESTRICTIONS, ...rules({ Beautiful: { kind: "ban", reason: "no" } }) }
        )
        expect(problems).toHaveLength(2)
        expect(problems[0]).toContain("Object of Power is limited to 2 dots at character creation, and you have 3")
        expect(problems[1]).toContain("Beautiful is not allowed at character creation. no")
    })

    it("passes a rating at or under the cap", () => {
        expect(meritRestrictionProblems({ ...base(), merits: [mf("Object of Power", 2)] }, DEFAULT_MERIT_RESTRICTIONS)).toEqual([])
    })

    it("counts a predator-type pick and a Starting XP purchase, not only the sheet", () => {
        const c = base()
        const picks = meritRestrictionProblems(
            { ...c, predatorType: { ...c.predatorType, pickedMeritsAndFlaws: [mf("Object of Power", 3)] } },
            DEFAULT_MERIT_RESTRICTIONS
        )
        expect(picks).toHaveLength(1)
        const bought = meritRestrictionProblems(
            { ...c, cc_xp_purchases: [{ kind: "merit", name: "Object of Power", dots: 2, from: 1 }] },
            DEFAULT_MERIT_RESTRICTIONS
        )
        expect(bought).toHaveLength(1)
    })

    it("exempts what a predator type grants outright, because it is not a choice", () => {
        const grantsBanned = rules({ Resources: { kind: "ban" }, Haven: { kind: "cap", cap: 1 } })
        // Sandman grants Resources outright; it is nowhere on the sheet's own lists.
        const sandman = { ...base(), predatorType: { ...getBasicTestCharacter().predatorType, pickedMeritsAndFlaws: [] } }
        expect(meritRestrictionProblems(sandman, grantsBanned)).toEqual([])
    })

    it("lists flagged choices once each", () => {
        expect(flaggedChoices({ ...base(), merits: [mf("Gardener", 1), mf("Beautiful", 1)], flaws: [mf("Empty", 1, "flaw")] }, DEFAULT_MERIT_RESTRICTIONS)).toEqual(["Gardener", "Empty"])
    })
})

describe("Review & Submit", () => {
    const sheet = (over: Partial<Character>): Character => ({
        ...getBasicTestCharacter(),
        sect: "Camarilla",
        predatorType: { ...getBasicTestCharacter().predatorType, name: "" as never, pickedMeritsAndFlaws: [] },
        ...over,
    })
    const renderFinal = (character: Character, value = DEFAULT_MERIT_RESTRICTIONS) =>
        render(
            withRules(
                value,
                <Final character={character} setCharacter={() => {}} setSelectedStep={() => {}} draftId="d1" onFlushSave={async () => "d1"} />
            )
        )
    const oop = (level: number): MeritFlaw => ({
        name: "Object of Power", level, type: "merit", summary: "", excludes: [], detail: "Dice",
    })

    it("blocks submission over a cap, saying which", () => {
        renderFinal(sheet({ merits: [oop(3)] }))
        expect(screen.getByTestId("final-merit-restriction-problems")).toHaveTextContent("Object of Power is limited to 2 dots")
        expect(screen.getByTestId("final-submit-button")).toBeDisabled()
    })

    it("lets a rating at the cap through", () => {
        renderFinal(sheet({ merits: [oop(2)] }))
        expect(screen.queryByTestId("final-merit-restriction-problems")).toBeNull()
        expect(screen.getByTestId("final-submit-button")).not.toBeDisabled()
    })

    it("blocks a banned item taken before the ban", () => {
        renderFinal(sheet({ merits: [{ name: "Beautiful", level: 1, type: "merit", summary: "", excludes: [] }] }), rules({ Beautiful: { kind: "ban" } }))
        expect(screen.getByTestId("final-merit-restriction-problems")).toHaveTextContent("Beautiful is not allowed")
        expect(screen.getByTestId("final-submit-button")).toBeDisabled()
    })

    it("shows a flagged item without blocking", () => {
        renderFinal(sheet({ merits: [{ name: "Gardener", level: 1, type: "merit", summary: "", excludes: [] }] }))
        expect(screen.getByTestId("final-merit-flags")).toHaveTextContent("Gardener")
        expect(screen.getByTestId("final-submit-button")).not.toBeDisabled()
    })
})

describe("fetching the rules", () => {
    const Probe = () => {
        const r = useMeritRestrictions()
        return <div data-testid="probe">{JSON.stringify(Object.keys(r).sort())}</div>
    }

    it("applies what the server sends in place of the defaults", async () => {
        getRestrictions.mockResolvedValue({ loresheets: [], merits: { Beautiful: { kind: "ban", reason: "" } } })
        render(<MeritRestrictionsProvider><Probe /></MeritRestrictionsProvider>)
        await waitFor(() => expect(screen.getByTestId("probe")).toHaveTextContent('["beautiful"]'))
    })

    it("keeps the defaults when the request fails, so a failure never lifts a cap", async () => {
        getRestrictions.mockRejectedValue(new Error("offline"))
        render(<MeritRestrictionsProvider><Probe /></MeritRestrictionsProvider>)
        await act(async () => {})
        expect(screen.getByTestId("probe")).toHaveTextContent("object of power")
    })

    it("keeps the defaults when the client has no such call", async () => {
        getRestrictions.mockImplementation(() => {
            throw new TypeError("not a function")
        })
        render(<MeritRestrictionsProvider><Probe /></MeritRestrictionsProvider>)
        await act(async () => {})
        expect(screen.getByTestId("probe")).toHaveTextContent("object of power")
    })
})
