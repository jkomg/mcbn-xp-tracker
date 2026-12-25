import { MantineProvider } from "@mantine/core"
import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import type { Character, MeritFlaw } from "~/data/Character"
import {
    flawParentBackground,
    heldBackgroundNames,
    linkParentNames,
    linkBackgroundFlaws,
    withBackgroundFlawLinks
} from "~/data/backgroundFlawLinks"
import SheetMeritsAndFlaws from "~/character_sheet/sections/MeritsAndFlaws"
import type { SheetOptions } from "~/character_sheet/CharacterSheet"
import { getKnownBackgroundNames } from "~/data/MeritsAndFlaws"
import { getBasicTestCharacter } from "./testUtils"

// Issue #264. A flaw like Creepy modifies one background (Haven); the draft
// carries that link so a coterie donation can bring the flaw along.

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
    } as unknown as typeof ResizeObserver
})

afterEach(cleanup)

const entry = (name: string, level: number, type: "merit" | "flaw", extra: Partial<MeritFlaw> = {}): MeritFlaw => ({
    name,
    level,
    type,
    summary: "",
    excludes: [],
    ...extra
})

const sheet = (backgrounds: MeritFlaw[], flaws: MeritFlaw[]): Character => {
    const base = getBasicTestCharacter()
    return {
        ...base,
        age_category: "neonate",
        predatorType: { ...base.predatorType, name: "Alleycat", pickedMeritsAndFlaws: [] },
        backgrounds,
        merits: [],
        flaws
    }
}

describe("which background the catalogue ties a flaw to", () => {
    it.each([
        ["Creepy", "Haven"],
        ["Haunted", "Haven"],
        ["Compromised", "Haven"],
        ["Temperamental", "Haven"],
        ["Known Corpse", "Mask"],
        ["Known Blankbody", "Mask"],
        ["Banned From...", "Fame"]
    ])("%s belongs to %s", (flaw, background) => {
        expect(flawParentBackground(flaw)).toBe(background)
    })

    it.each(["No Haven", "Destitute", "Disliked", "Despised", "Enemy", "Adversary", "Bondslave", "Not a flaw"])(
        "%s belongs to no background",
        (flaw) => {
            expect(flawParentBackground(flaw)).toBeUndefined()
        }
    )
})

describe("linking flaws on a sheet", () => {
    it("links a Haven flaw to the Haven the sheet holds", () => {
        const character = sheet([entry("Haven", 2, "merit")], [entry("Creepy", 1, "flaw")])
        expect(linkBackgroundFlaws(character).flaws[0].background).toBe("Haven")
    })

    it("leaves a flaw unlinked when the sheet has no such background", () => {
        const character = sheet([entry("Resources", 2, "merit")], [entry("Creepy", 1, "flaw")])
        expect(linkBackgroundFlaws(character).flaws[0].background).toBeUndefined()
    })

    it("drops a link whose background has since gone", () => {
        const character = sheet([], [entry("Creepy", 1, "flaw", { background: "Haven" })])
        const result = linkBackgroundFlaws(character)
        expect("background" in result.flaws[0]).toBe(false)
    })

    it("re-links Creepy from Mask to Haven, and links Known Corpse to Mask, from the catalogue alone", () => {
        const character = sheet(
            [entry("Haven", 1, "merit"), entry("Mask", 1, "merit")],
            [entry("Creepy", 1, "flaw", { background: "Mask" }), entry("Known Corpse", 1, "flaw")]
        )
        const flaws = linkBackgroundFlaws(character).flaws
        expect(flaws.map((f) => f.background)).toEqual(["Haven", "Mask"])
    })

    it("drops a link set by hand: only the catalogue links a flaw", () => {
        const held = sheet([entry("Herd", 2, "merit")], [entry("Stalkers", 1, "flaw", { background: "Herd" })])
        expect("background" in linkBackgroundFlaws(held).flaws[0]).toBe(false)
    })

    it("never links Disliked or Despised, even to an Influence the sheet holds", () => {
        const character = sheet(
            [entry("Influence", 2, "merit")],
            [entry("Disliked", 1, "flaw", { background: "Influence" }), entry("Despised", 2, "flaw")]
        )
        expect(linkBackgroundFlaws(character).flaws.map((f) => f.background)).toEqual([undefined, undefined])
    })

    it("links a flaw picked at the predator type (Trapdoor's Creepy) to the Haven it grants", () => {
        const base = getBasicTestCharacter()
        const pick = entry("Creepy", 1, "flaw", { detail: "kept", summary: "People are wary" })
        const character: Character = {
            ...sheet([], []),
            predatorType: { ...base.predatorType, name: "Trapdoor", pickedMeritsAndFlaws: [entry("Retainer", 1, "merit"), pick] }
        }
        const picks = linkBackgroundFlaws(character).predatorType.pickedMeritsAndFlaws
        expect(picks[1]).toEqual({ ...pick, background: "Haven" })
        expect(picks[0]).toBe(character.predatorType.pickedMeritsAndFlaws[0])
        expect(withBackgroundFlawLinks(character).predatorType.pickedMeritsAndFlaws[1].background).toBe("Haven")
    })

    it("clears a predator pick's link when the background is not held", () => {
        const base = getBasicTestCharacter()
        const character: Character = {
            ...sheet([], []),
            predatorType: {
                ...base.predatorType,
                name: "Alleycat",
                pickedMeritsAndFlaws: [entry("Creepy", 1, "flaw", { background: "Haven" })]
            }
        }
        expect("background" in linkBackgroundFlaws(character).predatorType.pickedMeritsAndFlaws[0]).toBe(false)
    })

    it("links Known Corpse and Known Blankbody to a Mask the picker keeps in merits", () => {
        // MeritsAndFlawsPicker.withPicks() files a pick under backgrounds only when
        // getKnownBackgroundNames() lists it, and Mask's category is not one.
        expect(getKnownBackgroundNames().has("Mask")).toBe(false)
        const character: Character = {
            ...sheet([], [entry("Known Corpse", 1, "flaw"), entry("Known Blankbody", 1, "flaw")]),
            merits: [entry("Mask", 2, "merit"), entry("Beautiful", 1, "merit")]
        }
        expect(linkBackgroundFlaws(character).flaws.map((f) => f.background)).toEqual(["Mask", "Mask"])
    })

    it("counts only the link table's parents when they sit in merits, and only with dots", () => {
        const character: Character = {
            ...sheet([], [entry("Known Corpse", 1, "flaw", { background: "Mask" })]),
            merits: [entry("Mask", 0, "merit"), entry("Herd", 2, "merit")]
        }
        expect(heldBackgroundNames(character).has("Mask")).toBe(false)
        expect(heldBackgroundNames(character).has("Herd")).toBe(false)
        expect(heldBackgroundNames({ ...character, merits: [entry(" mask ", 1, "merit")] }).has("Mask")).toBe(true)
    })

    it("links the same parents the server accepts (cc_flaw_links.LINK_PARENTS)", () => {
        expect(linkParentNames()).toEqual(["Fame", "Haven", "Mask"])
    })

    it("counts a background a predator type grants as held", () => {
        const base = getBasicTestCharacter()
        const character: Character = {
            ...sheet([], [entry("Destitute", 1, "flaw"), entry("Compromised", 2, "flaw")]),
            predatorType: { ...base.predatorType, name: "Sandman", pickedMeritsAndFlaws: [] }
        }
        expect(heldBackgroundNames(character).has("Resources")).toBe(true)
    })

    it("returns the same object when nothing changes", () => {
        const character = sheet([entry("Haven", 1, "merit")], [entry("Enemy", 1, "flaw")])
        expect(linkBackgroundFlaws(character)).toBe(character)
    })

    it("stamps the draft payload and passes anything else through", () => {
        const character = sheet([entry("Haven", 1, "merit")], [entry("Haunted", 1, "flaw")])
        expect(withBackgroundFlawLinks(character).flaws[0].background).toBe("Haven")
        expect(withBackgroundFlawLinks(null)).toBeNull()
        expect(withBackgroundFlawLinks({ name: "x" })).toEqual({ name: "x" })
    })
})

describe("the sheet's flaw list", () => {
    const options = (character: Character): SheetOptions => ({
        mode: "play",
        primaryColor: "red",
        character,
        setCharacter: () => {},
        diceModalOpened: false,
        preferences: {} as SheetOptions["preferences"],
        onUpdatePreferences: () => {}
    })

    it("shows a linked flaw under the background it modifies", () => {
        const character = sheet(
            [entry("Haven", 2, "merit")],
            [entry("Creepy", 1, "flaw", { background: "Haven" })]
        )
        render(
            <MantineProvider>
                <SheetMeritsAndFlaws options={options(character)} />
            </MantineProvider>
        )
        expect(screen.getByTestId("flaw-background")).toHaveTextContent("on Haven")
    })

    it("shows a flaw picked at the predator type under its background too", () => {
        const base = getBasicTestCharacter()
        const character: Character = {
            ...sheet([], []),
            predatorType: {
                ...base.predatorType,
                name: "Trapdoor",
                pickedMeritsAndFlaws: [entry("Creepy", 1, "flaw", { background: "Haven" })]
            }
        }
        render(
            <MantineProvider>
                <SheetMeritsAndFlaws options={options(character)} />
            </MantineProvider>
        )
        expect(screen.getByText("Creepy")).toBeInTheDocument()
        expect(screen.getByTestId("flaw-background")).toHaveTextContent("on Haven")
    })

    it("shows nothing extra for an unlinked flaw or a link to a background the sheet lacks", () => {
        const character = sheet(
            [entry("Resources", 2, "merit")],
            [entry("Creepy", 1, "flaw"), entry("Haunted", 1, "flaw", { background: "Haven" })]
        )
        render(
            <MantineProvider>
                <SheetMeritsAndFlaws options={options(character)} />
            </MantineProvider>
        )
        expect(screen.queryByTestId("flaw-background")).toBeNull()
    })
})
