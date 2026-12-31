import { MantineProvider } from "@mantine/core"
import { fireEvent, render, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { Character, characterSchema, MeritFlaw } from "~/data/Character"
import { backgroundOwnerNames, ownableBackgrounds, ownerNote, withBackgroundOwner } from "~/data/backgroundOwners"
import BackgroundOwnersPanel from "~/generator/components/BackgroundOwnersPanel"
import { addCcPurchase, revalidateCcPurchases } from "~/generator/ccPurchases"
import { getBasicTestCharacter } from "./testUtils"

const entry = (name: string, level: number, extra: Partial<MeritFlaw> = {}): MeritFlaw => ({
    name, level, type: "merit", summary: "", excludes: [], ...extra,
})
const sheet = (backgrounds: MeritFlaw[], extra: Partial<Character> = {}): Character => ({
    ...getBasicTestCharacter(), merits: [], flaws: [], backgrounds,
    // One that grants no background of its own.
    predatorType: { ...getBasicTestCharacter().predatorType, name: "", pickedMeritsAndFlaws: [] },
    ...extra,
})

describe("what a Mawla, Retainer or Allies came with", () => {
    it("offers backgrounds, not what is part of a Haven or an ally group", () => {
        const character = sheet([
            entry("Retainer", 1), entry("Haven", 2), entry("Library", 1), entry("Resources", 2),
            entry("Allies: Effectiveness", 2), entry("Allies: Reliability", 1),
        ])
        expect(backgroundOwnerNames(character)).toEqual(["Allies: Effectiveness", "Retainer"])
        expect(ownableBackgrounds(character).map((row) => row.name).sort()).toEqual([
            "Allies: Effectiveness", "Haven", "Resources", "Retainer",
        ])
        expect(ownableBackgrounds(sheet([entry("Resources", 2)]))).toEqual([])
    })

    it("does not offer a circle", () => {
        const character = withBackgroundOwner(sheet([entry("Mawla", 2), entry("Retainer", 1)]), "Retainer", "Mawla")
        expect(ownableBackgrounds(character).map((row) => [row.name, row.owner])).toEqual([["Retainer", "Mawla"]])
    })

    it("keeps the answer when a background bought with Starting XP is rebuilt", () => {
        let character = sheet([entry("Retainer", 1)], { age_category: "neonate" })
        character = addCcPurchase(character, { kind: "background", name: "Resources", dots: 1 })
        expect(character.backgrounds.some((b) => b.name === "Resources")).toBe(true)
        character = revalidateCcPurchases(withBackgroundOwner(character, "Resources", "Retainer"))
        const resources = character.backgrounds.find((b) => b.name === "Resources")!
        expect(ownerNote(character, resources)).toBe("with Retainer")
    })

    it("saves the pick, and clears it again", () => {
        window.matchMedia = vi.fn((query: string) => ({
            matches: false, media: query, onchange: null, addListener: () => {}, removeListener: () => {},
            addEventListener: () => {}, removeEventListener: () => {}, dispatchEvent: () => false,
        })) as unknown as typeof window.matchMedia
        global.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver
        const setCharacter = vi.fn()
        const character = sheet([entry("Retainer", 1), entry("Resources", 2)])
        render(
            <MantineProvider>
                <BackgroundOwnersPanel character={character} setCharacter={setCharacter} />
            </MantineProvider>
        )
        fireEvent.click(screen.getByTestId("background-owner-resources"))
        fireEvent.click(screen.getByRole("option", { name: "Retainer", hidden: true }))
        expect(setCharacter.mock.calls[0][0].background_owners).toEqual({ Resources: "Retainer" })
        expect(withBackgroundOwner(setCharacter.mock.calls[0][0], "Resources", null).background_owners).toEqual({})
    })
})

describe("links recorded by the web app", () => {
    it("survive a load and tell two Havens apart", () => {
        const loaded = characterSchema.parse(sheet([
            entry("Haven", 2), entry("Haven", 1, { uid: "b" }), entry("Library", 1, { belongs_to: "b" }),
        ]))
        expect(ownerNote(loaded, loaded.backgrounds[2])).toBe("on Haven #2")
        expect(loaded.backgrounds.slice(0, 2).map((haven) => ownerNote(loaded, haven))).toEqual(["#1", "#2"])
        expect(ownerNote(loaded, entry("Library", 1, { belongs_to: "gone" }))).toBe("")
        expect(ownerNote(loaded, entry("Creepy", 1, { background: "Haven" }))).toBe("which Haven? not recorded")
        expect(ownerNote(loaded, entry("Creepy", 1, { background: "Haven", belongs_to: "" }))).toBe("")
    })
})
