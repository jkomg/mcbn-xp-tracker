import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { useState } from "react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { getEmptyCharacter, meritFlawSchema, MeritFlaw } from "~/data/Character"
import { advancedMeritsAndFlaws } from "~/data/MeritsAndFlawsAdvanced"
import { essentialMeritsAndFlaws } from "~/data/MeritsAndFlawsEssentials"
import {
    disciplineDetailOptions,
    displayDetail,
    eligibleIngrainedDisciplines,
    nameWithDetail,
    INGRAINED_NONE_ELIGIBLE,
    ingrainedDisciplineProblems
} from "~/data/MeritFlawDetail"
import { cc } from "~/utils/api"
import { MeritOrFlaw } from "~/data/MeritsAndFlaws"
import disciplineNames from "~rules/discipline_names.json"
import { MeritOrFlawCard } from "~/generator/components/MeritsAndFlawsPicker"
import SheetMeritsAndFlaws from "~/character_sheet/sections/MeritsAndFlaws"
import MeritsAndFlawsDisplay from "~/sidebar/components/MeritsAndFlawsDisplay"
import { getBasicTestCharacter } from "./testUtils"
import { Character } from "~/data/Character"
import type { SheetOptions } from "~/character_sheet/CharacterSheet"

// Issue #475. Ingrained Discipline costs 0 dots: the picker used to disable
// its only button because "not picked" is also level 0, and the saved-sheet
// schema demanded a level of at least 1.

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

afterEach(cleanup)

const ingrained: MeritOrFlaw = advancedMeritsAndFlaws
    .flatMap((c) => c.flaws)
    .find((f) => f.name === "Ingrained Discipline")!

let latest: MeritFlaw[] = []
let flawPoints = 2

const ALL = disciplineDetailOptions()

const Harness = ({
    initial = [],
    options = ALL,
    clan = "Toreador"
}: {
    initial?: MeritFlaw[]
    options?: string[]
    clan?: Character["clan"]
}) => {
    const [picked, setPicked] = useState<MeritFlaw[]>(initial)
    const [remainingFlaws, setRemainingFlaws] = useState(flawPoints)
    latest = picked
    return (
        <MantineProvider>
            <MeritOrFlawCard
                meritOrFlaw={ingrained}
                type="flaw"
                pickedByName={new Map(picked.map((m) => [m.name, m]))}
                exclusionMap={new Map()}
                predatorTypeMeritsByName={new Map()}
                remainingMerits={0}
                remainingFlaws={remainingFlaws}
                remainingThinbloodMeritPoints={0}
                phoneScreen={false}
                ingrainedOptions={options}
                clan={clan}
                setPickedMeritsAndFlaws={setPicked}
                setRemainingMerits={() => {}}
                setRemainingFlaws={setRemainingFlaws}
                setRemainingThinbloodMeritPoints={() => {}}
            />
            <output data-testid="remaining">{remainingFlaws}</output>
        </MantineProvider>
    )
}

const levelZeroButton = () => screen.getByTestId("flaw-ingrained-discipline-level-0-button")

describe("0-dot flaws in the picker", () => {
    it("has a 0-dot entry that is enabled when not picked", () => {
        render(<Harness />)
        expect(levelZeroButton()).not.toBeDisabled()
    })

    it("selects at level 0 without changing the flaw budget", () => {
        render(<Harness />)
        fireEvent.click(levelZeroButton())
        expect(latest).toHaveLength(1)
        expect(latest[0]).toMatchObject({ name: "Ingrained Discipline", level: 0, type: "flaw" })
        expect(screen.getByTestId("remaining").textContent).toBe("2")
        // Picked, so the button is now the selected state and cannot repeat.
        expect(levelZeroButton()).toBeDisabled()
    })

    it("deselects with the × button and leaves the budget alone", () => {
        render(<Harness />)
        fireEvent.click(levelZeroButton())
        fireEvent.click(screen.getByText("×"))
        expect(latest).toHaveLength(0)
        expect(screen.getByTestId("remaining").textContent).toBe("2")
        expect(levelZeroButton()).not.toBeDisabled()
    })

    it("only Ingrained Discipline costs 0 in the data", () => {
        const zero = [...essentialMeritsAndFlaws, ...advancedMeritsAndFlaws]
            .flatMap((c) => [...c.merits, ...c.flaws])
            .filter((m) => m.cost.includes(0))
            .map((m) => m.name)
        expect(zero).toEqual(["Ingrained Discipline"])
    })
})

describe("the Discipline Ingrained Discipline applies to", () => {
    it("is chosen on the card and kept on the entry", () => {
        render(<Harness />)
        expect(screen.queryByTestId("discipline-detail-select")).toBeNull()
        fireEvent.click(levelZeroButton())
        fireEvent.mouseDown(screen.getByTestId("discipline-detail-select"))
        fireEvent.click(screen.getByText("Auspex"))
        expect(latest[0]?.detail).toBe("Auspex")
    })

    it("shows the Discipline already saved on the sheet", () => {
        const saved: MeritFlaw = {
            name: "Ingrained Discipline",
            level: 0,
            summary: ingrained.summary,
            excludes: [],
            type: "flaw",
            detail: "Potence",
        }
        render(<Harness initial={[saved]} />)
        expect((screen.getByTestId("discipline-detail-select") as HTMLInputElement).value).toBe("Potence")
    })
})

describe("saved-sheet schema", () => {
    const base = { name: "Ingrained Discipline", summary: "s", excludes: [], type: "flaw" as const }

    it("accepts level 0", () => {
        expect(meritFlawSchema.safeParse({ ...base, level: 0 }).success).toBe(true)
    })

    it("still rejects negative and fractional levels", () => {
        expect(meritFlawSchema.safeParse({ ...base, level: -1 }).success).toBe(false)
        expect(meritFlawSchema.safeParse({ ...base, level: 0.5 }).success).toBe(false)
    })

    it("persists the chosen Discipline through a parse", () => {
        const parsed = meritFlawSchema.parse({ ...base, level: 0, detail: "Auspex" })
        expect(parsed.detail).toBe("Auspex")
        expect(meritFlawSchema.parse({ ...base, level: 1 }).detail).toBeUndefined()
    })

    it("round-trips on a character", () => {
        const c = getEmptyCharacter()
        c.flaws = [{ ...base, level: 0, detail: "Obfuscate" }]
        const back = JSON.parse(JSON.stringify(c))
        expect(back.flaws[0]).toMatchObject({ level: 0, detail: "Obfuscate" })
    })
})

const savedFlaw: MeritFlaw = {
    name: "Ingrained Discipline",
    level: 0,
    summary: "s",
    excludes: [],
    type: "flaw",
    detail: "Auspex",
}

const sheetOptions = (character: Character, setCharacter: (c: Character) => void = () => {}): SheetOptions => ({
    mode: "play",
    primaryColor: "red",
    character,
    setCharacter,
    diceModalOpened: false,
    preferences: {} as SheetOptions["preferences"],
    onUpdatePreferences: () => {},
})

describe("where the chosen Discipline shows", () => {
    it("on the playable sheet and the sidebar", () => {
        const character: Character = { ...getBasicTestCharacter(), flaws: [savedFlaw], merits: [], backgrounds: [] }
        render(
            <MantineProvider>
                <SheetMeritsAndFlaws options={sheetOptions(character)} />
                <MeritsAndFlawsDisplay backgrounds={[]} merits={[]} flaws={[savedFlaw]} />
            </MantineProvider>
        )
        expect(screen.getByText("Ingrained Discipline (Auspex)")).toBeInTheDocument()
        expect(screen.getByText("Ingrained Discipline (Auspex):")).toBeInTheDocument()
    })
})

describe("the web app's list of Disciplines", () => {
    it("matches what the creator offers", () => {
        expect(disciplineNames.names).toEqual(disciplineDetailOptions())
    })
})

const powers = (discipline: string, n: number): Character["disciplines"] =>
    Array.from({ length: n }, (_, i) => ({
        name: `${discipline} ${i + 1}`,
        description: "",
        summary: "",
        dicePool: "",
        level: i + 1,
        discipline,
        rouseChecks: 0,
        amalgamPrerequisites: [],
    }))

const withClan = (clan: Character["clan"], disciplines: Character["disciplines"], flaws: MeritFlaw[] = []): Character => ({
    ...getBasicTestCharacter(),
    clan,
    disciplines,
    flaws,
})

describe("which Disciplines Ingrained Discipline may name", () => {
    it("takes a clan Discipline with 3 or more dots", () => {
        // Toreador: auspex, celerity, presence.
        expect(eligibleIngrainedDisciplines(withClan("Toreador", powers("auspex", 3)))).toEqual(["Auspex"])
        expect(eligibleIngrainedDisciplines(withClan("Toreador", powers("auspex", 4)))).toEqual(["Auspex"])
    })

    it("needs the third dot", () => {
        expect(eligibleIngrainedDisciplines(withClan("Toreador", powers("auspex", 2)))).toEqual([])
    })

    it("leaves out a Discipline outside the clan, however many dots", () => {
        expect(eligibleIngrainedDisciplines(withClan("Toreador", powers("potence", 5)))).toEqual([])
    })

    it("offers each qualifying one", () => {
        const held = [...powers("auspex", 3), ...powers("celerity", 3), ...powers("presence", 1)]
        expect(eligibleIngrainedDisciplines(withClan("Toreador", held))).toEqual(["Auspex", "Celerity"])
    })

    it("lets a Caitiff name any Discipline they hold 3 dots in", () => {
        const held = [...powers("potence", 3), ...powers("oblivion", 3), ...powers("dominate", 2)]
        expect(eligibleIngrainedDisciplines(withClan("Caitiff", held))).toEqual(["Potence", "Oblivion"])
    })

    const affinity: MeritFlaw = { name: "Discipline Affinity", level: 1, summary: "", excludes: [], type: "merit" }
    const thinBlood = (merits: MeritFlaw[], held: Character["disciplines"]): Character => ({
        ...withClan("Thin-blood", held),
        merits,
    })

    it("gives a Thin-blood nothing without Discipline Affinity, however many dots", () => {
        expect(eligibleIngrainedDisciplines(thinBlood([], powers("auspex", 3)))).toEqual([])
    })

    it("lets a Thin-blood with Discipline Affinity name a Discipline held at 3+", () => {
        const held = [...powers("auspex", 3), ...powers("potence", 2)]
        expect(eligibleIngrainedDisciplines(thinBlood([affinity], held))).toEqual(["Auspex"])
    })

    it("never lets a Thin-blood name Thin-Blood Alchemy", () => {
        expect(eligibleIngrainedDisciplines(thinBlood([affinity], powers("thin-blood alchemy", 3)))).toEqual([])
    })

    it("offers nothing to a character with no Disciplines", () => {
        expect(eligibleIngrainedDisciplines(withClan("Toreador", []))).toEqual([])
    })
})

describe("the choice is required and must still qualify", () => {
    const flaw = (detail?: string): MeritFlaw => ({ ...savedFlaw, detail })

    it("has no problem without the flaw", () => {
        expect(ingrainedDisciplineProblems(withClan("Toreador", []))).toEqual([])
    })

    it("flags the flaw taken with no Discipline", () => {
        expect(ingrainedDisciplineProblems(withClan("Toreador", powers("auspex", 3), [flaw(undefined)]))).toEqual([
            "Ingrained Discipline needs a Discipline chosen.",
        ])
    })

    it("flags a Thin-blood's choice that needs Discipline Affinity", () => {
        const c = { ...withClan("Thin-blood", powers("auspex", 3), [flaw("Auspex")]), merits: [] }
        expect(ingrainedDisciplineProblems(c)).toEqual([expect.stringContaining("Discipline Affinity")])
        const aff: MeritFlaw = { name: "Discipline Affinity", level: 1, summary: "", excludes: [], type: "merit" }
        expect(ingrainedDisciplineProblems({ ...c, merits: [aff] })).toEqual([])
    })

    it("does not echo a detail that is not a Discipline", () => {
        const problems = ingrainedDisciplineProblems(
            withClan("Toreador", powers("auspex", 3), [flaw("<b>Not a Discipline</b>")])
        )
        expect(problems).toHaveLength(1)
        expect(problems[0]).not.toContain("Not a Discipline")
        expect(problems[0]).toContain("not a Discipline")
    })

    it("accepts a qualifying Discipline", () => {
        expect(ingrainedDisciplineProblems(withClan("Toreador", powers("auspex", 3), [flaw("Auspex")]))).toEqual([])
    })

    it("flags a choice the Disciplines have since invalidated", () => {
        // A power was dropped (2 dots left) or the clan changed.
        expect(ingrainedDisciplineProblems(withClan("Toreador", powers("auspex", 2), [flaw("Auspex")]))).toHaveLength(1)
        expect(ingrainedDisciplineProblems(withClan("Brujah", powers("auspex", 3), [flaw("Auspex")]))).toHaveLength(1)
    })
})

describe("the card for Ingrained Discipline", () => {
    it("is blocked, with the reason, when nothing qualifies", () => {
        render(<Harness options={[]} />)
        expect(levelZeroButton()).toBeDisabled()
        expect(screen.getByTestId("ingrained-none-eligible")).toHaveTextContent(INGRAINED_NONE_ELIGIBLE)
    })

    it("says what a Thin-blood needs when nothing qualifies", () => {
        render(<Harness options={[]} clan="Thin-blood" />)
        expect(screen.getByTestId("ingrained-none-eligible")).toHaveTextContent(
            "Thin-bloods need Discipline Affinity and 3+ dots in that Discipline."
        )
    })

    it("offers only the qualifying Disciplines", () => {
        render(<Harness options={["Auspex"]} />)
        fireEvent.click(levelZeroButton())
        fireEvent.mouseDown(screen.getByTestId("discipline-detail-select"))
        expect(screen.getByText("Auspex")).toBeInTheDocument()
        expect(screen.queryByText("Celerity")).toBeNull()
    })

    it("can be held only once", () => {
        render(<Harness />)
        fireEvent.click(levelZeroButton())
        expect(levelZeroButton()).toBeDisabled()
        fireEvent.click(levelZeroButton())
        expect(latest.filter((m) => m.name === "Ingrained Discipline")).toHaveLength(1)
    })
})

describe("the creator shows the server's refusal for each code", () => {
    afterEach(() => vi.unstubAllGlobals())

    it.each([
        ["missing_ingrained_discipline", "Ingrained Discipline needs a Discipline chosen."],
        ["multiple_ingrained_disciplines", "You can only take one Ingrained Discipline flaw."],
        ["ingrained_discipline_too_low", "Ingrained Discipline names Auspex, but you have 2 dots in it and need 3 or more."],
        ["ingrained_discipline_not_clan", "Ingrained Discipline names Potence, which is not a clan Discipline for your clan."],
    ])("%s", async (code, error) => {
        vi.stubGlobal(
            "fetch",
            vi.fn().mockResolvedValue({ ok: false, status: 422, json: async () => ({ error, code }) })
        )
        // Final shows the thrown error's message as the submit error.
        await expect(cc.submitDraft("d1")).rejects.toThrow(error)
    })
})

describe("only a known Discipline is ever displayed as a detail", () => {
    const bogus: MeritFlaw = { ...savedFlaw, detail: "Not a Discipline" }

    it("displayDetail and nameWithDetail drop anything else", () => {
        expect(displayDetail(savedFlaw)).toBe("Auspex")
        expect(displayDetail(bogus)).toBe("")
        expect(displayDetail({ detail: "" })).toBe("")
        expect(displayDetail({})).toBe("")
        expect(nameWithDetail(bogus)).toBe("Ingrained Discipline")
        expect(nameWithDetail(savedFlaw)).toBe("Ingrained Discipline (Auspex)")
    })

    it("the playable sheet and the sidebar show just the name", () => {
        const character: Character = { ...getBasicTestCharacter(), flaws: [bogus], merits: [], backgrounds: [] }
        render(
            <MantineProvider>
                <SheetMeritsAndFlaws options={sheetOptions(character)} />
                <MeritsAndFlawsDisplay backgrounds={[]} merits={[]} flaws={[bogus]} />
            </MantineProvider>
        )
        expect(screen.getByText("Ingrained Discipline")).toBeInTheDocument()
        expect(screen.getByText("Ingrained Discipline:")).toBeInTheDocument()
        expect(screen.queryByText(/Not a Discipline/)).toBeNull()
    })
})
