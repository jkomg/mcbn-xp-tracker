import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { useState } from "react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { MeritFlaw, Character } from "~/data/Character"
import { advancedMeritsAndFlaws } from "~/data/MeritsAndFlawsAdvanced"
import { essentialMeritsAndFlaws, thinbloodMeritsAndFlaws } from "~/data/MeritsAndFlawsEssentials"
import { MeritOrFlaw } from "~/data/MeritsAndFlaws"
import { PredatorTypes } from "~/data/PredatorType"
import {
    DETAIL_MAX_LENGTH,
    cleanTextDetail,
    displayDetail,
    nameWithDetail,
    needsTextDetail,
    textDetailNames,
    textDetailProblems,
    textDetailPrompt
} from "~/data/MeritFlawDetail"
import { CcXpPurchase } from "~/data/Character"
import detailRules from "~rules/merit_flaw_details.json"
import { MeritOrFlawCard } from "~/generator/components/MeritsAndFlawsPicker"
import PredatorTypeModal from "~/components/PredatorTypeModal"
import Final from "~/generator/components/Final"
import MeritsAndFlawsPicker from "~/generator/components/MeritsAndFlawsPicker"
import MeritsAndFlawsDisplay from "~/sidebar/components/MeritsAndFlawsDisplay"
import SheetMeritsAndFlaws from "~/character_sheet/sections/MeritsAndFlaws"
import type { SheetOptions } from "~/character_sheet/CharacterSheet"
import StartingXpPurchases from "~/generator/components/StartingXpPurchases"
import {
    addCcPurchase,
    earlierStepView,
    removeCcPurchase,
    revalidateCcPurchases,
    setCcPurchaseDetail
} from "~/generator/ccPurchases"
import { capDetail, detailLength, textDetailInBackgrounds } from "~/data/MeritFlawDetail"
import { getKnownBackgroundNames } from "~/data/MeritsAndFlaws"
import { getBasicTestCharacter } from "./testUtils"

// Issue #482. Some merits and flaws mean nothing without a subject (the bane,
// the object, the phobia); the creator asks for one and the server refuses a
// submission without it (tests/test_cc_merit_detail.py).

vi.mock("~/utils/api", () => ({
    cc: { getRestrictions: () => new Promise(() => {}), submitDraft: vi.fn() }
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
        dispatchEvent: vi.fn()
    }))
    window.ResizeObserver = class {
        observe() {}
        unobserve() {}
        disconnect() {}
    }
})

afterEach(cleanup)

const catalogue = [thinbloodMeritsAndFlaws, ...essentialMeritsAndFlaws, ...advancedMeritsAndFlaws].flatMap((c) => [
    ...c.merits.map((m) => ({ ...m, kind: "merit" as const })),
    ...c.flaws.map((f) => ({ ...f, kind: "flaw" as const }))
])
const find = (name: string) => catalogue.find((m) => m.name === name)!

const REPORTED = [
    "Grief Phobia",
    "Folkloric Bane",
    "Folkloric Block",
    "Remarkable Feature",
    "Object of Power",
    "Cursed Object"
]

describe("the shared list of merits and flaws that need a detail", () => {
    it("holds the six from the issue", () => {
        for (const name of REPORTED) expect(needsTextDetail(name)).toBe(true)
    })

    it("names real merits or flaws, or a predator type's selectable one", () => {
        const names = new Set([
            ...catalogue.map((m) => m.name),
            ...Object.values(PredatorTypes).flatMap((p) =>
                p.selectableMeritsAndFlaws.flatMap((s) => s.options.map((o) => o.name))
            )
        ])
        for (const { name } of detailRules.items) expect(names.has(name), name).toBe(true)
    })

    it("has one short prompt per name and no repeats", () => {
        const seen = new Set<string>()
        for (const { name, prompt } of detailRules.items) {
            expect(seen.has(name), name).toBe(false)
            seen.add(name)
            expect(prompt.trim().length, name).toBeGreaterThan(0)
            expect(prompt.length, name).toBeLessThan(100)
        }
        expect(textDetailNames()).toHaveLength(detailRules.items.length)
    })

    it("does not touch Ingrained Discipline, which has its own picker", () => {
        expect(needsTextDetail("Ingrained Discipline")).toBe(false)
    })

    it("leaves out what a predator type grants by name alone", () => {
        // Prey Exclusion is on the list, but a predator type that grants it
        // states the prey in its summary, so nothing is asked for.
        const fixed = Object.values(PredatorTypes).flatMap((p) => p.meritsAndFlaws)
        expect(fixed.some((m) => m.name === "Prey Exclusion")).toBe(true)
        const character = {
            ...getBasicTestCharacter(),
            predatorType: { ...getBasicTestCharacter().predatorType, name: "Consensualist" as const }
        }
        expect(textDetailProblems(character)).toEqual([])
    })
})

describe("cleaning a detail for display", () => {
    it("keeps ordinary text", () => {
        expect(cleanTextDetail("Silver (and holy water)")).toBe("Silver (and holy water)")
    })

    it.each([
        ["**bold** and _italic_", "bold and italic"],
        ["[click](https://example.com)", "click (https://example.com)"],
        ["@everyone <@123456> look", "everyone 123456 look"],
        ["`code` ~~gone~~ | pipe # heading", "code gone pipe heading"],
        ["<!-- /CHARACTER_SHEET -->", "!-- /CHARACTER SHEET --"],
        ["line one\nline two\t\ttabbed", "line one line two tabbed"],
        ["  padded  ", "padded"],
        ["back\\slash", "back slash"]
    ])("%j shows as %j", (raw, shown) => {
        expect(cleanTextDetail(raw)).toBe(shown)
    })

    it("caps the length", () => {
        expect(cleanTextDetail("x".repeat(500))).toHaveLength(DETAIL_MAX_LENGTH)
    })

    it("shows nothing for a non-string", () => {
        for (const bad of [undefined, null, 5, {}, ["a"]]) expect(cleanTextDetail(bad)).toBe("")
    })
})

describe("showing the detail beside the name", () => {
    const bane: MeritFlaw = {
        name: "Folkloric Bane",
        level: 1,
        type: "flaw",
        summary: "",
        excludes: [],
        detail: "Silver **now**"
    }

    it("is Name (detail) with the text cleaned", () => {
        expect(displayDetail(bane)).toBe("Silver now")
        expect(nameWithDetail(bane)).toBe("Folkloric Bane (Silver now)")
    })

    it("is just the name without one", () => {
        expect(nameWithDetail({ ...bane, detail: undefined })).toBe("Folkloric Bane")
        expect(nameWithDetail({ ...bane, detail: "  " })).toBe("Folkloric Bane")
    })

    it("is shown only for a name on the list", () => {
        expect(nameWithDetail({ name: "Beautiful", detail: "anything at all" })).toBe("Beautiful")
    })

    it("shows on the sidebar", () => {
        render(
            <MantineProvider>
                <MeritsAndFlawsDisplay backgrounds={[]} merits={[]} flaws={[bane]} />
            </MantineProvider>
        )
        expect(screen.getByText("Folkloric Bane (Silver now):")).toBeInTheDocument()
    })
})

describe("what still needs a detail", () => {
    const mf = (name: string, extra: Partial<MeritFlaw> = {}): MeritFlaw => ({
        name,
        level: 1,
        type: "flaw",
        summary: "",
        excludes: [],
        ...extra
    })
    const sheet = (flaws: MeritFlaw[], merits: MeritFlaw[] = [], picked: MeritFlaw[] = []) => ({
        merits,
        flaws,
        backgrounds: [],
        predatorType: { ...getBasicTestCharacter().predatorType, pickedMeritsAndFlaws: picked }
    })

    it("is nothing for a sheet with none of them", () => {
        expect(textDetailProblems(sheet([mf("Beautiful")]))).toEqual([])
    })

    it.each([
        ["missing", undefined],
        ["empty", ""],
        ["blank", "   "],
        ["only removed characters", "***"]
    ])("flags a detail that is %s", (_label, detail) => {
        const problems = textDetailProblems(sheet([mf("Folkloric Bane", { detail })]))
        expect(problems).toEqual([`Folkloric Bane needs an answer to "${textDetailPrompt("Folkloric Bane")}"`])
    })

    it("flags one that is too long", () => {
        const long = mf("Cursed Object", { type: "merit", detail: "x".repeat(DETAIL_MAX_LENGTH + 1) })
        expect(textDetailProblems(sheet([], [long]))).toHaveLength(1)
        expect(textDetailProblems(sheet([], [{ ...long, detail: "x".repeat(DETAIL_MAX_LENGTH) }]))).toEqual([])
    })

    it("accepts an answered one, merit or flaw", () => {
        const flaw = mf("Grief Phobia", { detail: "Church bells" })
        const merit = mf("Object of Power", { type: "merit", detail: "Lucky dice" })
        expect(textDetailProblems(sheet([flaw], [merit]))).toEqual([])
    })

    it("covers what the player picked at the predator type", () => {
        const picked = mf("Folkloric Block")
        expect(textDetailProblems(sheet([], [], [picked]))).toHaveLength(1)
        expect(textDetailProblems(sheet([], [], [{ ...picked, detail: "Running water" }]))).toEqual([])
    })
})

describe("the picker card", () => {
    let latest: MeritFlaw[] = []
    const Harness = ({ name, initial = [] }: { name: string; initial?: MeritFlaw[] }) => {
        const [picked, setPicked] = useState<MeritFlaw[]>(initial)
        latest = picked
        const item = find(name)
        const type = item.kind
        return (
            <MantineProvider>
                <MeritOrFlawCard
                    meritOrFlaw={item as MeritOrFlaw}
                    type={type}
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
            </MantineProvider>
        )
    }

    const slug = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-")
    const input = (name: string) => screen.getByTestId(`merit-flaw-detail-${slug(name)}`)

    it.each(REPORTED)("%s asks for its detail once taken, not before", (name) => {
        render(<Harness name={name} />)
        expect(screen.queryByTestId(`merit-flaw-detail-${slug(name)}`)).toBeNull()
        const level = find(name).cost[0]
        fireEvent.click(screen.getByTestId(`${find(name).kind}-${name.toLowerCase().replace(/\s+/g, "-")}-level-${level}-button`))
        expect(input(name)).toBeInTheDocument()
        expect(input(name)).toHaveAttribute("placeholder", textDetailPrompt(name))
    })

    it("does not ask for one on an ordinary merit", () => {
        render(<Harness name="Beautiful" />)
        fireEvent.click(screen.getByTestId("merit-beautiful-level-2-button"))
        expect(screen.queryByTestId(/merit-flaw-detail-/)).toBeNull()
    })

    it("keeps what is typed on the entry and trims it when the field is left", () => {
        render(<Harness name="Folkloric Bane" />)
        fireEvent.click(screen.getByTestId("flaw-folkloric-bane-level-1-button"))
        fireEvent.change(input("Folkloric Bane"), { target: { value: "  Silver " } })
        expect(latest[0].detail).toBe("  Silver ")
        fireEvent.blur(input("Folkloric Bane"))
        expect(latest[0].detail).toBe("Silver")
    })

    it("marks the empty field as required", () => {
        render(<Harness name="Folkloric Bane" />)
        fireEvent.click(screen.getByTestId("flaw-folkloric-bane-level-1-button"))
        expect(screen.getByText(/Required/)).toBeInTheDocument()
        fireEvent.change(input("Folkloric Bane"), { target: { value: "Silver" } })
        expect(screen.queryByText(/Required/)).toBeNull()
    })

    it("keeps the detail when the rating is changed", () => {
        render(<Harness name="Object of Power" />)
        fireEvent.click(screen.getByTestId("merit-object-of-power-level-1-button"))
        fireEvent.change(input("Object of Power"), { target: { value: "Lucky dice" } })
        fireEvent.click(screen.getByTestId("merit-object-of-power-level-2-button"))
        expect(latest[0]).toMatchObject({ level: 2, detail: "Lucky dice" })
    })

    it("shows a detail saved on the sheet", () => {
        const saved: MeritFlaw = { name: "Grief Phobia", level: 1, type: "flaw", summary: "", excludes: [], detail: "Roses" }
        render(<Harness name="Grief Phobia" initial={[saved]} />)
        expect(input("Grief Phobia")).toHaveValue("Roses")
    })
})

describe("what a predator type lets the player pick", () => {
    const osirisCharacter = (): Character => ({
        ...getBasicTestCharacter(),
        predatorType: { ...getBasicTestCharacter().predatorType, name: "Osiris", pickedMeritsAndFlaws: [] }
    })
    let saved: Character | undefined

    const renderModal = () => {
        saved = undefined
        render(
            <MantineProvider>
                <PredatorTypeModal
                    modalOpened
                    closeModal={() => {}}
                    character={osirisCharacter()}
                    pickedPredatorType="Osiris"
                    setCharacter={(c) => (saved = c)}
                    nextStep={() => {}}
                    specialty="occult_Tradition"
                    setSpecialty={() => {}}
                    discipline="presence"
                    setDiscipline={() => {}}
                />
            </MantineProvider>
        )
    }

    // The Osiris flaw group offers Folkloric Bane: its row holds the name and a
    // PointPicker whose single clickable droplet takes the one dot.
    const pickBane = () => {
        const row = screen.getByText("Folkloric Bane").parentElement!
        fireEvent.click(row.querySelector("span[style*='cursor: pointer']")!)
    }

    it("asks for the bane once Folkloric Bane is picked, and holds Confirm until it is given", () => {
        renderModal()
        expect(screen.queryByTestId("predator-pick-detail-folkloric-bane")).toBeNull()
        pickBane()
        const field = screen.getByTestId("predator-pick-detail-folkloric-bane")
        expect(screen.getByTestId("predator-type-confirm-button")).toBeDisabled()
        fireEvent.change(field, { target: { value: "Silver" } })
        expect(screen.getByTestId("predator-type-confirm-button")).not.toBeDisabled()
    })

    it("saves the detail on the pick", async () => {
        renderModal()
        pickBane()
        fireEvent.change(screen.getByTestId("predator-pick-detail-folkloric-bane"), {
            target: { value: "  Silver  " }
        })
        fireEvent.click(screen.getByTestId("predator-type-confirm-button"))
        await vi.waitFor(() => expect(saved).toBeDefined())
        const bane = saved!.predatorType.pickedMeritsAndFlaws.find((m) => m.name === "Folkloric Bane")
        expect(bane).toMatchObject({ level: 1, detail: "Silver" })
    })
})

describe("Review & Submit", () => {
    const withBane = (detail?: string): Character => ({
        ...getBasicTestCharacter(),
        sect: "Camarilla",
        // No predator type, so nothing it grants needs a background story first.
        predatorType: { ...getBasicTestCharacter().predatorType, name: "" as never, pickedMeritsAndFlaws: [] },
        flaws: [{ name: "Folkloric Bane", level: 1, type: "flaw", summary: "", excludes: [], ...(detail ? { detail } : {}) }]
    })
    const renderFinal = (character: Character) =>
        render(
            <MantineProvider>
                <Final
                    character={character}
                    setCharacter={() => {}}
                    setSelectedStep={() => {}}
                    draftId="d1"
                    onFlushSave={async () => "d1"}
                />
            </MantineProvider>
        )

    it("blocks submission, saying which, while a detail is empty", () => {
        renderFinal(withBane())
        expect(screen.getByTestId("final-merit-detail-problems")).toHaveTextContent("Folkloric Bane")
        expect(screen.getByTestId("final-submit-button")).toBeDisabled()
    })

    it("lets it through once the detail is given", () => {
        renderFinal(withBane("Silver"))
        expect(screen.queryByTestId("final-merit-detail-problems")).toBeNull()
        expect(screen.getByTestId("final-submit-button")).not.toBeDisabled()
    })
})

describe("the Freebies step", () => {
    // A neonate owes two flaw dots, so these two meet the budget and only the
    // detail can hold Confirm.
    const flaw = (name: string, detail?: string): MeritFlaw => ({
        name,
        level: 1,
        type: "flaw",
        summary: "s",
        excludes: [],
        ...(detail ? { detail } : {})
    })
    const withFlaws = (flaws: MeritFlaw[]): Character => ({
        ...getBasicTestCharacter(),
        age_category: "neonate",
        predatorType: { ...getBasicTestCharacter().predatorType, name: "Osiris", pickedMeritsAndFlaws: [] },
        backgrounds: [],
        merits: [],
        flaws
    })
    const renderFreebies = (character: Character) =>
        render(
            <MantineProvider>
                <MeritsAndFlawsPicker character={character} setCharacter={() => {}} nextStep={() => {}} />
            </MantineProvider>
        )

    it("holds Confirm, saying which, until the detail is given", () => {
        renderFreebies(withFlaws([flaw("Folkloric Bane"), flaw("Folkloric Block", "Running water")]))
        expect(screen.getByTestId("merit-detail-problem")).toHaveTextContent("Folkloric Bane")
        expect(screen.getByTestId("merits-confirm-button")).toBeDisabled()
    })

    it("lets Confirm through once every detail is given", () => {
        renderFreebies(withFlaws([flaw("Folkloric Bane", "Silver"), flaw("Folkloric Block", "Running water")]))
        expect(screen.queryByTestId("merit-detail-problem")).toBeNull()
        expect(screen.getByTestId("merits-confirm-button")).not.toBeDisabled()
    })
})

describe("the list is pinned", () => {
    it("holds exactly these 23 merits and flaws, with these prompts", () => {
        expect(detailRules.items).toEqual([
            { name: "Grief Phobia", prompt: "What is the phobic stimulus?" },
            { name: "Folkloric Bane", prompt: "What is the bane?" },
            { name: "Folkloric Block", prompt: "What is the block?" },
            { name: "Remarkable Feature", prompt: "What is the feature?" },
            { name: "Object of Power", prompt: "What is the object?" },
            { name: "Cursed Object", prompt: "What is the cursed object?" },
            { name: "Prey Exclusion", prompt: "Which prey can't you feed on?" },
            { name: "Prey Exclusion (another scene)", prompt: "Which prey can't you feed on?" },
            { name: "Outdated Preference", prompt: "What is your preferred vessel?" },
            { name: "Addiction", prompt: "What is the drug?" },
            { name: "Hopeless Addiction", prompt: "What is the drug?" },
            { name: "High-functioning addict", prompt: "Which drug, and which category of pool?" },
            { name: "Knowledge Hungry", prompt: "What is the subject?" },
            {
                name: "Soothed Beast",
                prompt: "Which Storyteller character? (staff will confirm or create them)"
            },
            {
                name: "False Love",
                prompt: "Which Storyteller character? (staff will confirm or create them)"
            },
            { name: "Custodian of History", prompt: "Which subject?" },
            { name: "Bull-Slayer", prompt: "Who or what is the target?" },
            { name: "Linguistics", prompt: "Which language?" },
            { name: "Banned From...", prompt: "Which city?", background: true },
            { name: "Inherited Bane", prompt: "Which other clan's bane?" },
            {
                name: "Baneful Blood",
                prompt: "Which domitor's clan? (Lasombra, Malkavian, Ministry, Nosferatu, Ravnos, Salubri or Toreador)"
            },
            { name: "Clan Curse", prompt: "Which clan's bane?" },
            { name: "Discipline Affinity", prompt: "Which Discipline?" }
        ])
    })

    it("names the clans Baneful Blood allows, as its catalogue text does", () => {
        const allowed = find("Baneful Blood").summary.match(/domitor must be ([^;]+);/)![1]
        const clans = allowed.split(/,\s*(?:or\s+)?/)
        for (const clan of clans) expect(textDetailPrompt("Baneful Blood")).toContain(clan)
        expect(clans).toHaveLength(7)
    })

    it("asks a Storyteller-character question for the two obsession merits", () => {
        for (const name of ["Soothed Beast", "False Love"]) {
            expect(textDetailPrompt(name)).toContain("staff will confirm or create")
        }
    })
})

describe("which predator types grant Prey Exclusion outright", () => {
    it("is Roadside Killer, Consensualist, Grim Reaper and Blood Leech, and they ask nothing", () => {
        const granting = Object.values(PredatorTypes)
            .filter((p) => p.meritsAndFlaws.some((m) => m.name === "Prey Exclusion"))
            .map((p) => p.name)
        expect(granting.sort()).toEqual(["Blood Leech", "Consensualist", "Grim Reaper", "Roadside Killer"])
        for (const name of granting) {
            const base = getBasicTestCharacter()
            const character = {
                ...base,
                flaws: [],
                predatorType: { ...base.predatorType, name, pickedMeritsAndFlaws: [] }
            } as Character
            expect(textDetailProblems(character), name).toEqual([])
        }
    })

    it("does not include the types that only offer a Prey Exclusion pick, or none", () => {
        for (const name of ["Extortionist", "Sandman", "Farmer", "Scene Queen"] as const) {
            expect(PredatorTypes[name].meritsAndFlaws.some((m) => m.name === "Prey Exclusion"), name).toBe(false)
        }
    })
})

describe("length is counted in code points, as on the server", () => {
    const flawWith = (detail: string): MeritFlaw => ({
        name: "Folkloric Bane", level: 1, type: "flaw", summary: "", excludes: [], detail
    })
    const sheet = (detail: string) => ({ merits: [], flaws: [flawWith(detail)], backgrounds: [], predatorType: getBasicTestCharacter().predatorType })

    it("61 emoji are 61 characters (122 UTF-16 units) and are accepted whole", () => {
        const emoji = "\u{1F980}".repeat(61)
        expect(emoji.length).toBe(122)
        expect(detailLength(emoji)).toBe(61)
        expect(textDetailProblems(sheet(emoji))).toEqual([])
        expect(cleanTextDetail(emoji)).toBe(emoji)
    })

    it("119 ASCII and one emoji are exactly 120 and are accepted whole", () => {
        const text = "a".repeat(119) + "\u{1F980}"
        expect(textDetailProblems(sheet(text))).toEqual([])
        expect(cleanTextDetail(text)).toBe(text)
    })

    it("121 code points are refused, and a cap never splits a surrogate pair", () => {
        const text = "a".repeat(120) + "\u{1F980}"
        expect(textDetailProblems(sheet(text))).toHaveLength(1)
        const capped = capDetail("a".repeat(119) + "\u{1F980}\u{1F980}")
        expect(detailLength(capped)).toBe(120)
        expect(capped.endsWith("\u{1F980}")).toBe(true)
        expect(cleanTextDetail("\u{1F980}".repeat(200))).toBe("\u{1F980}".repeat(120))
    })
})

describe("a merit bought with Starting XP", () => {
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
        cc_xp_purchases: []
    })
    const linguistics = (detail?: string): CcXpPurchase => ({
        kind: "merit", name: "Linguistics", dots: 1, ...(detail ? { detail } : {})
    })
    const lang = (c: Character) => c.merits.find((m) => m.name === "Linguistics")

    it("puts the detail it was bought with on the sheet's merit", () => {
        expect(lang(addCcPurchase(neonate(), linguistics("Latin")))?.detail).toBe("Latin")
    })

    it("without one, Review & Submit blocks on it", () => {
        const bought = addCcPurchase(neonate(), linguistics())
        expect(textDetailProblems(bought)).toHaveLength(1)
        expect(textDetailProblems(addCcPurchase(neonate(), linguistics("Latin")))).toEqual([])
    })

    it("keeps it through revalidation and replay", () => {
        const bought = addCcPurchase(neonate(), linguistics("Latin"))
        expect(lang(revalidateCcPurchases(bought))?.detail).toBe("Latin")
        expect(lang(addCcPurchase(bought, { kind: "specialty", name: "x", skill: "brawl" }))?.detail).toBe("Latin")
    })

    it("keeps it when Freebies saves, which replays the purchases over the sheet it saw", () => {
        const bought = addCcPurchase(neonate(), linguistics("Latin"))
        const { view, save } = earlierStepView("merits", bought)
        expect(lang(view)).toBeUndefined()
        expect(lang(save(view))?.detail).toBe("Latin")
    })

    describe("the server's rule, mirrored: the purchase and the sheet entry must agree", () => {
        const held = (detail?: string) =>
            ({
                name: "Linguistics", level: 1, summary: "s", excludes: [], type: "merit",
                ...(detail ? { detail } : {})
            }) as MeritFlaw
        const withBoth = (sheet?: string, bought?: string, extra: Partial<CcXpPurchase> = {}): Character => ({
            ...neonate(),
            merits: [held(sheet)],
            cc_xp_purchases: [{ ...linguistics(bought), from: 0, ...extra } as CcXpPurchase]
        })

        it("a matching pair is fine", () => {
            expect(textDetailProblems(withBoth("Latin", "Latin"))).toEqual([])
            // Cleaned the same way on both sides.
            expect(textDetailProblems(withBoth("Latin", " **Latin** "))).toEqual([])
        })
        it("a purchase detail that cleans to nothing is refused, whatever the sheet says", () => {
            expect(textDetailProblems(withBoth("Latin", "***"))).toHaveLength(1)
        })
        it("a purchase with no detail is refused, whatever the sheet says", () => {
            expect(textDetailProblems(withBoth("Latin", undefined))).toHaveLength(1)
        })
        it("a purchase with no sheet entry is refused", () => {
            const c = { ...withBoth("Latin", "Latin"), merits: [] }
            expect(textDetailProblems(c)).toHaveLength(1)
        })
        it("a sheet entry that disagrees with the purchase is refused", () => {
            expect(textDetailProblems(withBoth("Greek", "Latin"))).toHaveLength(1)
        })
        const oop = (over: Partial<Character>, purchase: Record<string, unknown>): Character => ({
            ...neonate(),
            merits: [],
            backgrounds: [],
            ...over,
            cc_xp_purchases: [{ kind: "merit", name: "Object of Power", dots: 1, from: 1, ...purchase } as CcXpPurchase]
        })
        const sword = (detail?: string) =>
            ({ name: "Object of Power", level: 2, summary: "s", excludes: [], type: "merit", ...(detail ? { detail } : {}) }) as MeritFlaw

        it("the reported repro (a raise recorded as a background, detail ***) is refused", () => {
            const c = oop({ backgrounds: [{ ...sword("A sword"), level: 1 }] }, { kind: "background", detail: "***" })
            expect(textDetailProblems(c)).not.toEqual([])
        })
        it("a genuine raise carrying the held detail is fine", () => {
            expect(textDetailProblems(oop({ merits: [sword("A sword")] }, { detail: "A sword" }))).toEqual([])
        })
        it("a raise with no detail, a bad one or a different one is refused: no exemption for `from`", () => {
            for (const detail of [undefined, "***", "", "A shield"]) {
                expect(textDetailProblems(oop({ merits: [sword("A sword")] }, { detail }))).not.toEqual([])
            }
        })
        it("a raise is refused when replay would not keep the entry", () => {
            const d = { detail: "A sword" }
            expect(textDetailProblems(oop({ backgrounds: [sword("A sword")] }, d))).not.toEqual([])
            expect(textDetailProblems(oop({ merits: [sword("A sword")] }, { ...d, kind: "background" }))).not.toEqual([])
            expect(textDetailProblems(oop({ merits: [sword()] }, d))).not.toEqual([])
        })
        it("the reviewer's two-purchase repro is refused", () => {
            const c: Character = {
                ...neonate(),
                merits: [sword("A sword")],
                cc_xp_purchases: [
                    { kind: "merit", name: "Object of Power", dots: 1, from: 1, detail: "***" },
                    { kind: "merit", name: "Object of Power", dots: 1, from: 0, detail: "A sword" }
                ] as CcXpPurchase[]
            }
            expect(textDetailProblems(c)).not.toEqual([])
        })
        it.each([-1, 0, 1, 1.5, "1", true, undefined])("from %s changes nothing: the purchase is checked", (from) => {
            const mk = (detail: string) => oop({ merits: [sword("A sword")] }, { from, detail })
            expect(textDetailProblems(mk("***"))).not.toEqual([])
            expect(textDetailProblems(mk("A sword"))).toEqual([])
        })
        it("Banned From... is a background: kept there, bought as one", () => {
            const banned = { name: "Banned From...", level: 1, summary: "s", excludes: [], type: "merit", detail: "Prague" } as MeritFlaw
            const buy = (kind: string) => [{ kind, name: "Banned From...", dots: 1, from: 0, detail: "Prague" } as CcXpPurchase]
            const base = neonate()
            expect(textDetailProblems({ ...base, backgrounds: [banned], cc_xp_purchases: buy("background") })).toEqual([])
            expect(textDetailProblems({ ...base, merits: [banned], cc_xp_purchases: buy("background") })).not.toEqual([])
            expect(textDetailProblems({ ...base, backgrounds: [banned], cc_xp_purchases: buy("merit") })).not.toEqual([])
        })
        it("the list's background flag matches the catalogue, so the two sides can't drift", () => {
            const known = getKnownBackgroundNames()
            for (const item of detailRules.items) {
                expect(textDetailInBackgrounds(item.name), item.name).toBe(known.has(item.name))
            }
        })
    })

    describe("one detail, on the sheet and on every purchase of the item", () => {
        const oopBuy = (dots: number, detail?: string): CcXpPurchase => ({
            kind: "merit", name: "Object of Power", dots, ...(detail ? { detail } : {})
        })
        const entry = (c: Character) => c.merits.find((m) => m.name === "Object of Power")
        const details = (c: Character) => (c.cc_xp_purchases ?? []).map((p) => p.detail)
        const heldAtFreebies = (): Character => ({
            ...neonate(),
            merits: [{ name: "Object of Power", level: 1, summary: "s", excludes: [], type: "merit", detail: "A sword" }]
        })

        it("a raise of a Freebies-held item copies the held detail and asks nothing", () => {
            const c = addCcPurchase(heldAtFreebies(), oopBuy(1))
            expect(entry(c)?.level).toBe(2)
            expect(details(c)).toEqual(["A sword"])
            expect(textDetailProblems(c)).toEqual([])
        })
        it("a later raise copies the first purchase's detail", () => {
            const c = addCcPurchase(addCcPurchase(neonate(), oopBuy(1, "A sword")), oopBuy(1))
            expect(entry(c)?.level).toBe(2)
            expect(details(c)).toEqual(["A sword", "A sword"])
            expect(textDetailProblems(c)).toEqual([])
        })
        it("editing the detail syncs the entry and every purchase, through a revalidation too", () => {
            const bought = addCcPurchase(addCcPurchase(neonate(), oopBuy(1, "A sword")), oopBuy(1))
            const edited = setCcPurchaseDetail(bought, 0, "A shield")
            for (const c of [edited, revalidateCcPurchases(edited)]) {
                expect(entry(c)?.detail).toBe("A shield")
                expect(details(c)).toEqual(["A shield", "A shield"])
                expect(textDetailProblems(c)).toEqual([])
            }
        })
        it("editing a raise's detail changes the Freebies-held entry as well", () => {
            const raised = addCcPurchase(heldAtFreebies(), oopBuy(1))
            const edited = setCcPurchaseDetail(raised, 0, "A shield")
            for (const c of [edited, revalidateCcPurchases(edited)]) {
                expect(entry(c)?.detail).toBe("A shield")
                expect(details(c)).toEqual(["A shield"])
                expect(textDetailProblems(c)).toEqual([])
            }
        })
        it("changing the detail at Freebies and saving keeps every purchase in step", () => {
            const raised = addCcPurchase(heldAtFreebies(), oopBuy(1))
            const { view, save } = earlierStepView("merits", raised)
            const changed = { ...view, merits: view.merits.map((m) => ({ ...m, detail: "A shield" })) }
            const saved = save(changed)
            expect(entry(saved)?.detail).toBe("A shield")
            expect(details(saved)).toEqual(["A shield"])
            expect(textDetailProblems(saved)).toEqual([])
        })
    })

    it("can be written or changed afterwards, and goes with an undo", () => {
        const bare = addCcPurchase(neonate(), linguistics())
        const written = setCcPurchaseDetail(bare, 0, "Greek")
        expect(lang(written)?.detail).toBe("Greek")
        expect(written.cc_xp_purchases?.[0].detail).toBe("Greek")
        expect(lang(removeCcPurchase(written, 0))).toBeUndefined()
    })

    it("is asked for on the Starting XP step before it can be bought", () => {
        let next: Character | undefined
        render(
            <MantineProvider>
                <StartingXpPurchases
                    tab="advantages"
                    character={neonate()}
                    remaining={15}
                    onChange={(c) => (next = c)}
                />
            </MantineProvider>
        )
        const buy = screen.getByTestId("starting-xp-buy-linguistics-1")
        expect(buy).toBeDisabled()
        fireEvent.change(screen.getByTestId("starting-xp-detail-input-linguistics"), {
            target: { value: "Latin" }
        })
        expect(screen.getByTestId("starting-xp-buy-linguistics-1")).not.toBeDisabled()
        fireEvent.click(screen.getByTestId("starting-xp-buy-linguistics-1"))
        expect(lang(next!)?.detail).toBe("Latin")
    })

    it("can have its detail filled in from the bought list, for one bought without", () => {
        let next: Character | undefined
        render(
            <MantineProvider>
                <StartingXpPurchases
                    tab="advantages"
                    character={addCcPurchase(neonate(), linguistics())}
                    remaining={14}
                    onChange={(c) => (next = c)}
                />
            </MantineProvider>
        )
        fireEvent.change(screen.getByTestId("starting-xp-detail-linguistics"), { target: { value: "Greek" } })
        expect(lang(next!)?.detail).toBe("Greek")
    })

    it("does not ask for one on an ordinary merit", () => {
        render(
            <MantineProvider>
                <StartingXpPurchases tab="advantages" character={neonate()} remaining={15} onChange={() => {}} />
            </MantineProvider>
        )
        expect(screen.queryByTestId("starting-xp-detail-input-beautiful")).toBeNull()
    })
})

describe("the playable sheet's predator picks", () => {
    const options = (character: Character): SheetOptions => ({
        mode: "play",
        primaryColor: "red",
        character,
        setCharacter: () => {},
        diceModalOpened: false,
        preferences: {} as SheetOptions["preferences"],
        onUpdatePreferences: () => {}
    })

    it("lists a flaw picked at the predator type with its answer", () => {
        const base = getBasicTestCharacter()
        const character: Character = {
            ...base,
            flaws: [],
            merits: [],
            backgrounds: [],
            predatorType: {
                ...base.predatorType,
                name: "Osiris",
                pickedMeritsAndFlaws: [
                    { name: "Folkloric Block", level: 1, type: "flaw", summary: "s", excludes: [], detail: "Running water" }
                ]
            }
        }
        render(
            <MantineProvider>
                <SheetMeritsAndFlaws options={options(character)} />
            </MantineProvider>
        )
        expect(screen.getByText("Folkloric Block (Running water)")).toBeInTheDocument()
    })

    it("lists a picked merit with its answer, and a pick the sheet also holds only once", () => {
        const base = getBasicTestCharacter()
        const bane = { name: "Cursed Object", level: 1, type: "merit" as const, summary: "s", excludes: [], detail: "A ring" }
        const character: Character = {
            ...base,
            flaws: [],
            merits: [],
            backgrounds: [],
            predatorType: { ...base.predatorType, name: "Osiris", pickedMeritsAndFlaws: [bane] }
        }
        const { unmount } = render(
            <MantineProvider>
                <SheetMeritsAndFlaws options={options(character)} />
            </MantineProvider>
        )
        expect(screen.getAllByText("Cursed Object (A ring)")).toHaveLength(1)
        unmount()
        render(
            <MantineProvider>
                <SheetMeritsAndFlaws options={options({ ...character, merits: [bane] })} />
            </MantineProvider>
        )
        expect(screen.getAllByText("Cursed Object (A ring)")).toHaveLength(1)
    })

    it("lists a picked merit once when the sheet holds it as a background (raised with Starting XP)", () => {
        const base = getBasicTestCharacter()
        const pick = { name: "Resources", level: 1, type: "merit" as const, summary: "s", excludes: [] }
        const character: Character = {
            ...base,
            flaws: [],
            merits: [],
            backgrounds: [{ name: "Resources", level: 2, summary: "s", excludes: [], type: "merit" } as MeritFlaw],
            predatorType: { ...base.predatorType, name: "Extortionist", pickedMeritsAndFlaws: [pick] }
        }
        render(
            <MantineProvider>
                <SheetMeritsAndFlaws options={options(character)} />
            </MantineProvider>
        )
        expect(screen.getAllByText(/^Resources\b/)).toHaveLength(1)
    })
})
