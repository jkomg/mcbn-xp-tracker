import { MantineProvider } from "@mantine/core"
import { Notifications, notifications } from "@mantine/notifications"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { useState } from "react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { CcXpPurchase, Character, getEmptyCharacter, MeritFlaw, parseStoredDraft } from "~/data/Character"
import { clans } from "~/data/Clans"
import { getLoresheetById } from "~/data/Loresheets"
import { ClanName } from "~/data/NameSchemas"
import { addCcPurchase, withDerivedStats } from "~/generator/ccPurchases"
import { ccLoresheetSpent, computeCcXpSpent } from "~/generator/ccXp"
import Generator from "~/generator/Generator"
import { GeneratorStepId } from "~/generator/steps"

// Issue #476. Everything here goes through Generator, so a clan click takes the
// same path as in the wizard: ClanPicker sees the sheet without Starting XP
// purchases, and what it saves goes through earlierStepView's replay. The
// refunds are read back off the Freebies and Starting XP steps' own counters.

vi.mock("~/utils/api", () => ({
    cc: { getRestrictions: () => new Promise(() => {}) },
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

// Passes through to the real notifications, so the positive cases still find
// the rendered text. The negative cases check the calls: an absent notice can
// otherwise pass only because it has not rendered yet.
const shown = vi.spyOn(notifications, "show")

afterEach(() => {
    act(() => notifications.clean())
    shown.mockClear()
    cleanup()
})

/** A Freebies loresheet dot, stored as the Freebies step stores it. */
const lsMerit = (id: string, dot: number): MeritFlaw => {
    const sheet = getLoresheetById(id)!
    const d = sheet.dots.find((x) => x.dot === dot)!
    return { name: `${sheet.name}: ${d.name}`, level: dot, summary: "", excludes: [], type: "merit" }
}

// Carna is Tremere only. Hesha Ruhadze is open to all, but dots 4 and 5 are
// Ministry only. Theo Bell has no restriction.
const CARNA_1 = lsMerit("carna", 1)
const HESHA_1 = lsMerit("hesha-ruhadze", 1)
const HESHA_4 = lsMerit("hesha-ruhadze", 4)
const BELL_1 = lsMerit("theo-bell", 1)

/** Bought on the Starting XP step; replay has to carry it across a clan change. */
const XP_MERIT: CcXpPurchase = { kind: "merit", name: "Beautiful", dots: 2 }

const neonate = (
    clan: ClanName,
    merits: MeritFlaw[],
    loresheet_purchases: Character["loresheet_purchases"]
): Character =>
    addCcPurchase(
        withDerivedStats({
            ...getEmptyCharacter(),
            name: "Fiona Vale",
            age_category: "neonate",
            cc_xp_budget: 200,
            clan,
            availableDisciplineNames: clans[clan].nativeDisciplines,
            merits,
            loresheet_purchases,
            cc_xp_purchases: [],
        }),
        XP_MERIT
    )

/** Renders the wizard on one step and records what it last saved. */
function renderWizard(step: GeneratorStepId, initial: Character) {
    const saved = { current: initial, writes: 0 }
    const Harness = () => {
        const [character, setCharacter] = useState(initial)
        const [selected, setSelected] = useState(step)
        return (
            <Generator
                character={character}
                setCharacter={(next) => {
                    saved.current = next
                    saved.writes += 1
                    setCharacter(next)
                }}
                selectedStep={selected}
                setSelectedStep={setSelected}
            />
        )
    }
    const view = render(
        <MantineProvider>
            <Notifications />
            <Harness />
        </MantineProvider>
    )
    return { saved, ...view }
}

const pickClan = (clan: ClanName) =>
    fireEvent.click(screen.getByTestId(`clan-${clan.toLowerCase().replace(/\s+/g, "-")}-card`))

/** Change clan in the rendered wizard, and return what it saved. */
const changeClan = (from: Character, to: ClanName) => {
    const view = renderWizard("clan", from)
    pickClan(to)
    return view
}

/** Freebies "Advantage Points" counter: [remaining, total]. */
const advantagePoints = (character: Character): [number, number] => {
    const view = renderWizard("merits", character)
    const value = screen.getByText("Advantage Points").nextElementSibling!.textContent!
    view.unmount()
    const [remaining, total] = value.split("/").map(Number)
    return [remaining, total]
}

/** Starting XP step "Spent" counter, as a positive number. */
const startingXpSpent = (character: Character): number => {
    const view = renderWizard("loresheet", character)
    const text = screen.getByTestId("starting-xp-spent").textContent!
    view.unmount()
    return Math.abs(Number(text.replace(/[^\d-]/g, "")))
}

const notice = (title: string) => screen.findByText(title)
const noNotice = (title: string) => {
    expect(shown.mock.calls.map(([n]) => n.title)).not.toContain(title)
    expect(screen.queryByText(title)).toBeNull()
}

describe("changing clan in the wizard (#476)", () => {
    it("removes a sheet-restricted Freebies loresheet merit and frees its Advantage Points", async () => {
        const tremere = neonate("Tremere", [CARNA_1, BELL_1], [])
        const { saved } = changeClan(tremere, "Brujah")

        expect(saved.current.clan).toBe("Brujah")
        // The XP-bought merit was replayed onto the saved sheet, not lost.
        expect(saved.current.merits.map((m) => m.name)).toEqual([BELL_1.name, "Beautiful"])
        expect(saved.current.cc_xp_purchases).toEqual([{ ...XP_MERIT, from: 0 }])
        expect(saved.current.loresheet_purchases).toEqual([])

        const message = (await notice("Removed Loresheet Merits")).parentElement!
        expect(message).toHaveTextContent(`Not open to Brujah: ${CARNA_1.name}.`)
        expect(message).toHaveTextContent("1 Advantage Point can be spent again on the Freebies step.")
        noNotice("Removed Loresheets")
        expect(computeCcXpSpent(saved.current)).toBe(computeCcXpSpent(tremere))

        const [before, total] = advantagePoints(tremere)
        expect(advantagePoints(saved.current)).toEqual([before + 1, total])
    })

    it("removes a dot-restricted Starting XP loresheet and refunds its XP", async () => {
        const ministry = neonate("Ministry", [], [
            { loresheet_id: "hesha-ruhadze", dot: 1 },
            { loresheet_id: "hesha-ruhadze", dot: 4 },
            { loresheet_id: "theo-bell", dot: 1 },
        ])
        const { saved } = changeClan(ministry, "Tremere")

        expect(saved.current.loresheet_purchases).toEqual([
            { loresheet_id: "hesha-ruhadze", dot: 1 },
            { loresheet_id: "theo-bell", dot: 1 },
        ])
        expect(saved.current.merits).toEqual(ministry.merits)
        expect(saved.current.cc_xp_purchases).toEqual(ministry.cc_xp_purchases)
        expect(ccLoresheetSpent(ministry) - ccLoresheetSpent(saved.current)).toBe(12)
        expect(computeCcXpSpent(ministry) - computeCcXpSpent(saved.current)).toBe(12)

        const message = (await notice("Removed Loresheets")).parentElement!
        expect(message).toHaveTextContent(`Not open to Tremere: Hesha Ruhadze •••• ${HESHA_4.name.split(": ")[1]}.`)
        expect(message).toHaveTextContent("Their 12 Starting XP is available again.")
        noNotice("Removed Loresheet Merits")

        expect(startingXpSpent(ministry) - startingXpSpent(saved.current)).toBe(12)
    })

    it("removes from both lists at once, keeping the dots the new clan may take", async () => {
        const ministry = neonate("Ministry", [HESHA_1, HESHA_4, BELL_1], [
            { loresheet_id: "hesha-ruhadze", dot: 5 },
            { loresheet_id: "theo-bell", dot: 2 },
        ])
        const { saved } = changeClan(ministry, "Ventrue")

        expect(saved.current.merits.map((m) => m.name)).toEqual([HESHA_1.name, BELL_1.name, "Beautiful"])
        expect(saved.current.loresheet_purchases).toEqual([{ loresheet_id: "theo-bell", dot: 2 }])

        expect((await notice("Removed Loresheet Merits")).parentElement!).toHaveTextContent(
            "4 Advantage Points can be spent again"
        )
        expect((await notice("Removed Loresheets")).parentElement!).toHaveTextContent(
            "Their 15 Starting XP is available again."
        )
        noNotice("Reset (some) Merits")

        const [before, total] = advantagePoints(ministry)
        expect(advantagePoints(saved.current)).toEqual([before + 4, total])
        expect(startingXpSpent(ministry) - startingXpSpent(saved.current)).toBe(15)
    })

    it("survives a save and reload as the wizard stores drafts", () => {
        const ministry = neonate("Ministry", [HESHA_4, BELL_1], [
            { loresheet_id: "hesha-ruhadze", dot: 4 },
        ])
        const { saved } = changeClan(ministry, "Tremere")
        const reloaded = parseStoredDraft(JSON.parse(JSON.stringify(saved.current)))

        expect(reloaded.clan).toBe("Tremere")
        expect(reloaded.merits.map((m) => m.name)).toEqual([BELL_1.name, "Beautiful"])
        expect(reloaded.loresheet_purchases).toEqual([])
        expect(computeCcXpSpent(reloaded)).toBe(computeCcXpSpent(saved.current))
    })

    it("changes nothing and says nothing when the clan is picked again", () => {
        // A draft saved before these checks, already holding dots its own clan
        // cannot take. Re-picking that clan must not refund one list and not
        // the other; staff review flags them instead.
        const legacy = neonate("Tremere", [HESHA_4, CARNA_1], [
            { loresheet_id: "hesha-ruhadze", dot: 4 },
            { loresheet_id: "carna", dot: 1 },
        ])
        const { saved } = changeClan(legacy, "Tremere")

        expect(saved.writes).toBe(1)
        expect(saved.current.merits).toEqual(legacy.merits)
        expect(saved.current.loresheet_purchases).toEqual(legacy.loresheet_purchases)
        expect(computeCcXpSpent(saved.current)).toBe(computeCcXpSpent(legacy))
        noNotice("Removed Loresheet Merits")
        noNotice("Removed Loresheets")
        noNotice("Reset (some) Merits")
    })

    it("keeps unrestricted loresheets and says nothing when nothing is removed", () => {
        const brujah = neonate("Brujah", [BELL_1, HESHA_1], [
            { loresheet_id: "theo-bell", dot: 3 },
            { loresheet_id: "hesha-ruhadze", dot: 2 },
        ])
        const { saved } = changeClan(brujah, "Gangrel")

        expect(saved.current.clan).toBe("Gangrel")
        expect(saved.current.merits).toEqual(brujah.merits)
        expect(saved.current.loresheet_purchases).toEqual(brujah.loresheet_purchases)
        expect(computeCcXpSpent(saved.current)).toBe(computeCcXpSpent(brujah))
        noNotice("Removed Loresheet Merits")
        noNotice("Removed Loresheets")
        noNotice("Reset (some) Merits")
    })
})
