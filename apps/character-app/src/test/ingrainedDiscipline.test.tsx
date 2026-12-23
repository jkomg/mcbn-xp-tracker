import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { useState } from "react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { getEmptyCharacter, meritFlawSchema, MeritFlaw } from "~/data/Character"
import { advancedMeritsAndFlaws } from "~/data/MeritsAndFlawsAdvanced"
import { essentialMeritsAndFlaws } from "~/data/MeritsAndFlawsEssentials"
import { MeritOrFlaw } from "~/data/MeritsAndFlaws"
import { disciplineDetailOptions } from "~/data/MeritFlawDetail"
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

const Harness = ({ initial = [] }: { initial?: MeritFlaw[] }) => {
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
