import { MantineProvider } from "@mantine/core"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { ReactNode, useState } from "react"
import { beforeAll, describe, expect, it, vi } from "vitest"
import { Character, characterSchema, MeritFlaw } from "~/data/Character"
import {
    linkOf, mainAdvantages, nicknameProblems, ownerNote, providers, withAttached, withNickname, withOwner,
} from "~/data/backgroundOwners"
import { listsWithPredatorTypeGrants } from "~/data/predatorTypeGrants"
import BackgroundOwnerField from "~/generator/components/BackgroundOwnerField"
import BackgroundStoriesPicker from "~/generator/components/BackgroundStoriesPicker"
import { listsWithGrants } from "~/data/loresheetGrants"
import { LORESHEETS } from "~/data/Loresheets"
import BackgroundOwnersPanel from "~/generator/components/BackgroundOwnersPanel"
import { addCcPurchase, revalidateCcPurchases } from "~/generator/ccPurchases"
import { getBasicTestCharacter } from "./testUtils"

const ashfinders = LORESHEETS.find((l) => l.name.includes("Ashfinders"))!
const entry = (name: string, level = 1, extra: Partial<MeritFlaw> = {}): MeritFlaw => ({
    name, level, type: "merit", summary: "", excludes: [], ...extra,
})
const flaw = (name: string, extra: Partial<MeritFlaw> = {}) => entry(name, 1, { type: "flaw", ...extra })
const sheet = (backgrounds: MeritFlaw[], extra: Partial<Character> = {}): Character => ({
    ...getBasicTestCharacter(), merits: [], flaws: [], backgrounds,
    // One that grants no background of its own.
    predatorType: { ...getBasicTestCharacter().predatorType, name: "", pickedMeritsAndFlaws: [] },
    ...extra,
})
const labels = (character: Character) => mainAdvantages(character).map((o) => `${o.name}, ${o.dots}`)

describe("nicknames", () => {
    it("make an Ally one thing, either half of which may be 0", () => {
        const both = sheet([entry("Allies: Effectiveness", 3), entry("Allies: Reliability", 2)], {
            background_nicknames: { Allies: "Capone" },
        })
        expect(labels(both)).toEqual(["Allies (Capone), Effectiveness 3, Reliability 2"])
        expect(both.backgrounds.map((b) => ownerNote(both, b))).toEqual(["(Capone)", "(Capone)"])
        for (const [i, dots] of ["Effectiveness 3, Reliability 0", "Effectiveness 0, Reliability 2"].entries()) {
            const one = { ...both, backgrounds: [both.backgrounds[i]] }
            expect(labels(one)).toEqual([`Allies (Capone), ${dots}`])
            expect(nicknameProblems(one)).toEqual([])
        }
    })

    it("are needed on every main advantage, whoever gave it, but not on one a loresheet names", () => {
        const character = sheet([entry("Haven", 2), entry("Resources")], { merits: [entry("Mask")] })
        expect(nicknameProblems(character)).toEqual([
            "Haven needs a nickname", "Resources needs a nickname", "Mask needs a nickname",
        ])
        const granted = sheet([], { predatorType: { ...character.predatorType, name: "Trapdoor" } })
        expect(nicknameProblems(granted)).toEqual(["Haven needs a nickname"])
        expect(nicknameProblems({ ...granted, ...withNickname(granted, "Haven", "Den") })).toEqual([])
        expect(nicknameProblems({ ...granted, ...withNickname(granted, "Haven", " <> ") })).toHaveLength(1)
    })
})

describe("an Influence", () => {
    it("is named by the sphere of its write-up, and picking its name picks that", () => {
        const character = sheet([entry("Influence", 2)], {
            background_stories: { Influence: { text: "A paper.", sphere: "Astrology" } },
        })
        expect(nicknameProblems(character)).toEqual(["Influence needs a sphere"])
        const named = { ...character, ...withNickname(character, "Influence", "Media") }
        expect(labels(named)).toEqual(["Influence (Media), 2 dots"])
        expect(named.background_stories).toEqual({ Influence: { text: "A paper.", sphere: "Media" } })
        // The web app says the write-up's sphere is used up.
        expect(labels({ ...named, background_nicknames: { Influence: "" } })).toEqual(["Influence, 2 dots"])
    })
})

describe("what a predator type gave", () => {
    const trapdoor = sheet([], { predatorType: { ...getBasicTestCharacter().predatorType, name: "Trapdoor", pickedMeritsAndFlaws: [] } })
    it("is left out once it is lost in play, on the sheet too", () => {
        expect(labels(trapdoor)).toEqual(["Haven, 1 dot"])
        const lost = { ...trapdoor, lost_grants: ["predator:haven"] }
        expect(labels(lost)).toEqual([])
        expect(listsWithPredatorTypeGrants(trapdoor).backgrounds.map((b) => b.name)).toContain("Haven")
        expect(listsWithPredatorTypeGrants(lost).backgrounds.map((b) => b.name)).not.toContain("Haven")
        // A new sheet can't get out of a nickname by saying so.
        expect(nicknameProblems(lost)).toEqual(["Haven needs a nickname"])
    })
    it("is apart from one bought later under its own nickname", () => {
        const both = { ...trapdoor, merits: [entry("Haven", 1, { nickname: "Loft", uid: "1a2b3c4d" })] }
        expect(labels(both)).toEqual(["Haven (Loft), 1 dot", "Haven, 1 dot"])
    })
    it("counts an Ally's half at 0 as part of that Ally", () => {
        const ally = sheet([entry("Allies: Effectiveness", 0), entry("Allies: Reliability", 2)])
        expect(mainAdvantages(ally)).toHaveLength(1)
        expect(mainAdvantages(ally)[0].items).toHaveLength(2)
    })
})

describe("what belongs to them", () => {
    it("links all a Mask holds to the Mask, or cuts one loose", () => {
        const character = sheet([], {
            merits: [entry("Mask"), entry("Zeroed"), entry("Cobbler")],
            flaws: [flaw("Known Corpse"), flaw("Known Blankbody")],
            background_nicknames: { Mask: "Bob" },
        })
        const held = [...character.merits.slice(1), ...character.flaws]
        expect(held.map((item) => ownerNote(character, item))).toEqual(Array(4).fill("on Mask (Bob)"))
        const loose = { ...character, ...withOwner(character, "Zeroed", "disassociated") }
        expect(ownerNote(loose, held[0])).toBe("disassociated")
        expect(nicknameProblems(loose)).toEqual([])
    })

    it("asks who provides a background, and says so when they are gone", () => {
        let character = sheet([entry("Retainer"), entry("Resources", 1)], { background_nicknames: { Retainer: "Bob" } })
        character = { ...character, ...withAttached(character, "Resources", 3, providers(character)[0].key) }
        const provided = character.attached_backgrounds![0]
        expect(ownerNote(character, provided)).toBe("from Retainer (Bob)")
        // The character's own Resources stay theirs.
        expect(ownerNote(character, character.backgrounds[1])).toBe("")
        const gone = { ...character, backgrounds: [] }
        expect(linkOf(gone, provided).state).toBe("lost")
        expect(nicknameProblems(gone)).toEqual(["Say who provides Resources"])
    })

    it("keeps the answers when a background bought with Starting XP is rebuilt", () => {
        let character = sheet([entry("Haven")], { age_category: "neonate", background_nicknames: { Haven: "Loft" } })
        character = addCcPurchase(character, { kind: "background", name: "Haven", dots: 1 })
        character = revalidateCcPurchases({ ...character, ...withNickname(character, "Haven", "Crypt") })
        expect(mainAdvantages(character).map((o) => o.name)).toEqual(["Haven (Crypt)"])
    })

    it("reads what the web app recorded on the entries, after a load", () => {
        const loaded = characterSchema.parse(sheet([
            entry("Haven", 2, { nickname: "Loft" }), entry("Haven", 1, { uid: "b", nickname: "Crypt" }),
            entry("Library", 1, { belongs_to: "b", coterie: "donated" }),
        ], { attached_backgrounds: [entry("Resources", 2, { belongs_to: "x" })], coterie_assets: { Haven: "purchased" } }))
        expect(ownerNote(loaded, loaded.backgrounds[2])).toBe("on Haven (Crypt), coterie asset, donated")
        expect(ownerNote(loaded, loaded.backgrounds[0])).toBe("(Loft), coterie asset, purchased")
        expect(ownerNote(loaded, loaded.attached_backgrounds![0])).toBe("what this belonged to is no longer on the sheet")
        const unsaid = entry("Creepy", 1, { type: "flaw" })
        expect(ownerNote(loaded, unsaid)).toBe("which Haven? not recorded")
        expect(nicknameProblems({ ...loaded, flaws: [unsaid], attached_backgrounds: [] })).toEqual([
            "Say which Haven Creepy belongs to",
        ])
    })
})

describe("an Influence from a loresheet", () => {
    const given = sheet([], { loresheet_purchases: [{ loresheet_id: ashfinders.id, dot: 1 }] } as Partial<Character>)
    it("needs a sphere too, and is off the sheet once lost", () => {
        const [owner] = mainAdvantages(given)
        expect([owner.kind, owner.name]).toEqual(["Influence", "Influence"])
        expect(nicknameProblems(given)).toEqual(["Influence needs a sphere"])
        expect(nicknameProblems({ ...given, ...withNickname(given, owner.key, "My pals") })).toEqual([
            "Influence (My pals) needs a sphere",
        ])
        expect(nicknameProblems({ ...given, ...withNickname(given, owner.key, "Media") })).toEqual([])
        const written = { ...given, background_stories: { Influence: { text: "x", sphere: "Media" } } }
        expect(labels(written)).toEqual(["Influence (Media), 2 dots"])
        const names = (c: Character) => listsWithGrants(c).backgrounds.map((b) => b.name)
        expect(names(given)).toContain("Influence")
        expect(names({ ...given, lost_grants: [owner.id] })).not.toContain("Influence")
    })
})

describe("two Masks from one loresheet dot", () => {
    it("are two, each with its own nickname", () => {
        let both = sheet([], { loresheet_purchases: [{ loresheet_id: "ambrus-maropis", dot: 5 }] } as Partial<Character>)
        const masks = mainAdvantages(both)
        expect(masks.map((o) => o.name)).toEqual(["Mask (Ambrus Maropis) #1", "Mask (Ambrus Maropis) #2"])
        expect(masks[1].id).toBe(`${masks[0].id}:2`)
        both = { ...both, ...withNickname(both, masks[0].key, "Ann") }
        both = { ...both, ...withNickname(both, masks[1].key, "Bea") }
        expect(nicknameProblems(both)).toEqual([])
        const drawn = listsWithGrants(both).backgrounds.filter((b) => b.name === "Mask")
        expect(drawn.map((b) => ownerNote(both, b))).toEqual(["(Ann)", "(Bea)"])
        const left = { ...both, lost_grants: [masks[0].id] }
        expect(mainAdvantages(left).map((o) => o.name)).toEqual(["Mask (Bea)"])
    })
})

describe("the creator's fields", () => {
    beforeAll(() => {
        window.matchMedia = vi.fn((query: string) => ({
            matches: false, media: query, onchange: null, addListener: () => {}, removeListener: () => {},
            addEventListener: () => {}, removeEventListener: () => {}, dispatchEvent: () => false,
        })) as unknown as typeof window.matchMedia
        global.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver
    })
    let latest: Character
    const Live = ({ start, children }: { start: Character; children: (c: Character, set: (a: Partial<Character>) => void) => ReactNode }) => {
        const [character, setCharacter] = useState(start)
        latest = character
        return <MantineProvider>{children(character, (a) => setCharacter({ ...character, ...a }))}</MantineProvider>
    }
    const pick = (testId: string, option: string | RegExp) => {
        fireEvent.click(screen.getByTestId(testId))
        const found = screen.getAllByRole("option", { name: option, hidden: true })
        fireEvent.click(found[found.length - 1])
    }

    it("ask for the nickname by the pick, then offer it for the addition", () => {
        render(
            <Live start={sheet([entry("Haven", 2)], { merits: [], flaws: [flaw("Creepy")] })}>
                {(character, set) => (
                    <>
                        <BackgroundOwnerField character={character} name="Haven" onAnswer={set} />
                        <BackgroundOwnerField character={character} name="Creepy" onAnswer={set} />
                        <BackgroundOwnerField character={character} name="Resources" onAnswer={set} />
                    </>
                )}
            </Live>
        )
        const input = screen.getByTestId("nickname-haven")
        fireEvent.change(input, { target: { value: "The Loft" } })
        fireEvent.blur(input)
        expect(latest.background_nicknames).toEqual({ Haven: "The Loft" })
        // The only one it can be is already chosen.
        expect((screen.getByTestId("owner-creepy") as HTMLInputElement).value).toBe("Haven (The Loft)")
        pick("owner-creepy", /Disassociated/)
        expect(latest.background_owners).toEqual({ Creepy: "disassociated" })
        expect(screen.queryByTestId("owner-resources")).toBeNull()
    })

    it("offer the spheres for any Influence, and keep the pick when the write-up is saved", () => {
        render(
            <Live start={sheet([entry("Influence")])}>
                {(character, set) => <BackgroundStoriesPicker character={character} setCharacter={set} nextStep={() => {}} />}
            </Live>
        )
        // The first list on the page is the nickname's, not the write-up's own.
        fireEvent.click(screen.getByTestId("nickname-influence"))
        fireEvent.click(screen.getAllByRole("option", { name: "Media", hidden: true })[0])
        const text = screen.getByTestId("background-story-Influence-text")
        fireEvent.change(text, { target: { value: "A paper." } })
        fireEvent.blur(text)
        expect(latest.background_stories).toEqual({ Influence: { text: "A paper.", sphere: "Media" } })
        cleanup()
        render(
            <Live start={sheet([], { loresheet_purchases: [{ loresheet_id: ashfinders.id, dot: 1 }] } as Partial<Character>)}>
                {(character, set) => <BackgroundOwnersPanel character={character} onAnswer={set} />}
            </Live>
        )
        fireEvent.click(screen.getByTestId("background-owners").querySelector("input")!)
        expect(screen.getAllByRole("option", { name: "Underworld", hidden: true }).length).toBeGreaterThan(0)
    })

    it("record what an Ally provides and a coterie asset", () => {
        render(
            <Live start={sheet([entry("Allies: Reliability"), entry("Resources")], { background_nicknames: { Allies: "DMV" } })}>
                {(character, set) => <BackgroundOwnersPanel character={character} onAnswer={set} />}
            </Live>
        )
        pick("provided-name", "Resources")
        pick("provided-dots", "3")
        fireEvent.click(screen.getByTestId("provided-add"))
        expect(latest.attached_backgrounds).toMatchObject([{ name: "Resources", level: 3, belongs_to: "Allies" }])
        expect(latest.backgrounds).toHaveLength(2)
        fireEvent.click(screen.getByLabelText("Resources •"))
        expect(latest.coterie_assets).toEqual({ Resources: "donated" })
        fireEvent.click(screen.getByLabelText("Resources •"))
        expect(latest.coterie_assets).toEqual({})
        fireEvent.click(screen.getByLabelText("Remove Resources"))
        expect(latest.attached_backgrounds).toEqual([])
    })
})
