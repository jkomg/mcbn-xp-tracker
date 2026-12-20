import { describe, expect, it } from "vitest"
import { Character } from "~/data/Character"
import { getAllKnownMeritsAndFlaws, getKnownBackgroundNames } from "~/data/MeritsAndFlaws"
import { getRequiredStories } from "~/data/backgroundStories"
import { getLoresheetById, Loresheet, LORESHEETS } from "~/data/Loresheets"
import {
    bloodlineConflict,
    choiceKey,
    LoresheetEffect,
    loresheetEffects,
    loresheetMeritName,
    isSheetClosed,
    pickedLoresheetDots,
    sheetClosedReason,
    showSheetInPicker,
    splitOptionMax,
} from "~/data/loresheetEffects"
import { listsWithGrants, loresheetSpecialties, withLoresheetGrants } from "~/data/loresheetGrants"
import { LORESHEET_RULES } from "~/data/loresheetRules"
import { clanChange } from "~/generator/clanMerits"
import { getBasicTestCharacter } from "./testUtils"

const sheet = (id: string): Loresheet => {
    const found = getLoresheetById(id)
    if (!found) throw new Error(`no loresheet ${id}`)
    return found
}

/** A character holding these dots: [id, dot, "xp" | "freebies"]. */
const withDots = (dots: [string, number, "xp" | "freebies"][], choices: Character["loresheet_choices"] = {}): Character => {
    const character = getBasicTestCharacter()
    character.merits = []
    character.loresheet_purchases = []
    for (const [id, number, via] of dots) {
        const ls = sheet(id)
        const dot = ls.dots.find((d) => d.dot === number)!
        if (via === "xp") character.loresheet_purchases.push({ loresheet_id: id, dot: number })
        else character.merits.push({ name: loresheetMeritName(ls, dot), level: number, summary: "", excludes: [], type: "merit" })
    }
    character.loresheet_choices = choices
    return character
}

const effectsOf = (character: Character) => loresheetEffects(character, LORESHEETS)

describe("loresheet grants", () => {
    it("grants fixed flaws and lists bonuses, from a Starting XP purchase", () => {
        const { grants, open } = effectsOf(withDots([["the-nictuku", 4, "xp"]]))
        expect(open).toEqual([])
        expect(grants.filter((g) => g.kind === "flaw")).toEqual([
            expect.objectContaining({ name: "Adversary", level: 4, loresheet_id: "the-nictuku", dot: 4, dot_name: "Deathmark" }),
        ])
        expect(grants.some((g) => g.kind === "bonus" && g.name.includes("give up to 3 Background dots"))).toBe(true)
    })

    it("grants Descendant of Al-Ashrad 5: Status by hand, an Adversary flaw and the free Ritual", () => {
        const { grants, open } = effectsOf(withDots([["descendant-of-al-ashrad", 5, "xp"]]))
        expect(open).toEqual([])
        expect(grants.filter((g) => g.kind !== "bonus")).toEqual([
            expect.objectContaining({ kind: "background", name: "Status", level: 5, by_hand: true }),
            expect.objectContaining({ kind: "flaw", name: "Adversary", level: 3 }),
        ])
        expect(grants.some((g) => g.kind === "bonus" && g.name.includes("free Ritual"))).toBe(true)
        expect(sheet("descendant-of-al-ashrad").bloodline).toBe(true)
    })

    it("flags the discussion batch Under ST review, as notes only (no backgrounds, merits or flaws)", () => {
        const flagged: [string, number][] = [
            ["anarch-revolt", 4], ["anarch-revolt", 5], ["descendant-of-helena", 5], ["bahari", 3], ["carna", 4],
            ["sect-war-veteran", 3], ["student-of-kirin-taunk", 3], ["veins-of-the-earth", 1], ["veins-of-the-earth", 3],
            ["veins-of-the-earth", 5], ["the-red-lady", 1], ["the-red-lady", 5], ["flesh-eaters", 3],
            ["harbingers-of-ashur", 5], ["the-gorgons", 5], ["descendant-of-kerwiya", 4], ["the-eternal-arena", 1],
            ["child-of-the-angel-michael", 5], ["promise-of-1528", 2], ["amaranthan", 5], ["one-true-way", 5],
            ["starfall-ranch", 5], ["gehenna-cults", 5], ["cult-of-shalim", 4],
        ]
        const relics = [1, 2, 3, 4, 5].map((n): [string, number] => ["relics-of-the-veil", n])
        const redLady = [2, 3, 4].map((n): [string, number] => ["the-red-lady", n])
        const expected = [...flagged, ...relics, ...redLady].map(([id, n]) => `${id} ${n}`).sort()
        const underReview = LORESHEETS.flatMap((ls) =>
            ls.dots.filter((d) => d.status === "needs-review").map((d): [string, number] => [ls.id, d.dot])
        )
        expect(underReview.map(([id, n]) => `${id} ${n}`).sort()).toEqual(expected)
        // Held through Starting XP or Freebies, a dot under review adds notes only:
        // no backgrounds, merits or flaws, and no choice to make.
        for (const [id, n] of underReview) {
            for (const via of ["xp", "freebies"] as const) {
                const { grants, open } = effectsOf(withDots([[id, n, via]]))
                expect(open, `${id} ${n} ${via}`).toEqual([])
                expect(grants.filter((g) => g.kind !== "bonus"), `${id} ${n} ${via}`).toEqual([])
            }
        }
        const revolt = effectsOf(withDots([["anarch-revolt", 4, "xp"]])).grants
        expect(revolt).toEqual([expect.objectContaining({ kind: "bonus", name: expect.stringContaining("Herd 2") })])
    })

    it("finds Freebies dots by their merit name", () => {
        const character = withDots([["the-nictuku", 5, "freebies"]])
        expect(pickedLoresheetDots(character, LORESHEETS).map((p) => [p.loresheet.id, p.dot.dot, p.via])).toEqual([
            ["the-nictuku", 5, "freebies"],
        ])
        expect(loresheetSpecialties(character)).toEqual([{ skill: "brawl", name: "kindred" }])
    })

    it("holds a split open until every dot is placed, then grants each part", () => {
        const key = choiceKey("wolves-in-sheeps-clothing", 5, "0")
        expect(effectsOf(withDots([["wolves-in-sheeps-clothing", 5, "xp"]])).open.map((o) => o.key)).toEqual([key])

        const partial = withDots([["wolves-in-sheeps-clothing", 5, "xp"]], { [key]: { split: { "Allies: Effectiveness": 3 } } })
        expect(effectsOf(partial).open.map((o) => o.key)).toEqual([key])

        const done = withDots([["wolves-in-sheeps-clothing", 5, "xp"]], {
            [key]: { split: { "Allies: Effectiveness": 3, "Allies: Reliability": 1 } },
        })
        const { grants, open } = effectsOf(done)
        expect(open).toEqual([])
        expect(grants.filter((g) => g.kind === "background").map((g) => [g.name, g.level])).toEqual([
            ["Allies: Effectiveness", 3],
            ["Allies: Reliability", 1],
        ])
    })

    it("refuses a split that places more dots than it has, or dots on other names", () => {
        const key = choiceKey("fatima-al-faqadi", 2, "0")
        const over = withDots([["fatima-al-faqadi", 2, "xp"]], { [key]: { split: { Contacts: 4 } } })
        expect(effectsOf(over).open).toHaveLength(1)
        const elsewhere = withDots([["fatima-al-faqadi", 2, "xp"]], { [key]: { split: { Contacts: 2, Resources: 1 } } })
        expect(effectsOf(elsewhere).open).toHaveLength(1)
    })

    it("lets an optional split use fewer dots", () => {
        const { open, grants } = effectsOf(withDots([["the-nictuku", 4, "xp"]], {
            [choiceKey("the-nictuku", 4, "1")]: { split: { Postern: 2 } },
        }))
        expect(open).toEqual([])
        expect(grants.find((g) => g.name === "Postern")).toMatchObject({ kind: "background", level: 2 })
    })

    it("applies the picked option of a choice, and only that one", () => {
        const key = choiceKey("anarch-revolt", 1, "0")
        expect(effectsOf(withDots([["anarch-revolt", 1, "xp"]])).open).toHaveLength(1)
        const { grants, open } = effectsOf(withDots([["anarch-revolt", 1, "xp"]], { [key]: { pick: 1 } }))
        expect(open).toEqual([])
        expect(grants.filter((g) => g.kind !== "bonus").map((g) => [g.kind, g.name, g.level, g.note])).toEqual([
            ["background", "Status", 1, "Camarilla"],
            ["flaw", "Suspect", 1, "Anarchs"],
        ])
    })

    it("asks for choices nested inside a picked option", () => {
        const pick = choiceKey("fiorenza-savona", 4, "0")
        const nested = choiceKey("fiorenza-savona", 4, "0/0/0")
        const accepted = withDots([["fiorenza-savona", 4, "xp"]], { [pick]: { pick: 0 } })
        expect(effectsOf(accepted).open.map((o) => o.key)).toEqual([nested])
        const placed = withDots([["fiorenza-savona", 4, "xp"]], {
            [pick]: { pick: 0 },
            [nested]: { split: { Contacts: 2, Mawla: 2, Resources: 2 } },
        })
        expect(effectsOf(placed).grants.filter((g) => g.kind === "background")).toHaveLength(3)
        // The other option has its own split, under its own key.
        const agent = withDots([["fiorenza-savona", 4, "xp"]], { [pick]: { pick: 1 } })
        expect(effectsOf(agent).open.map((o) => o.key)).toEqual([choiceKey("fiorenza-savona", 4, "0/1/0")])
    })

    it("grants nothing for banned dots or banned loresheets", () => {
        expect(effectsOf(withDots([["minneapolis", 2, "xp"]])).grants).toEqual([])
        expect(effectsOf(withDots([["st-paul", 2, "xp"]])).grants).toEqual([])
        expect(effectsOf(withDots([["the-pyramid", 4, "xp"]])).grants).toEqual([])
    })

    it("names a specialty the player chooses, and waits until they do", () => {
        const custom: Loresheet = {
            id: "test-sheet",
            name: "Test Sheet",
            source: "custom",
            requiresStPermission: false,
            dots: [{ dot: 1, name: "Picker", description: "", effects: [{ kind: "specialty", skill: "larceny" }] }],
        }
        const character = getBasicTestCharacter()
        character.merits = []
        character.loresheet_purchases = [{ loresheet_id: "test-sheet", dot: 1 }]
        expect(loresheetEffects(character, [custom]).open).toHaveLength(1)
        character.loresheet_choices = { [choiceKey("test-sheet", 1, "0")]: { specialty: "Safecracking" } }
        expect(loresheetEffects(character, [custom]).grants).toEqual([
            expect.objectContaining({ kind: "specialty", skill: "larceny", name: "safecracking" }),
        ])
    })

    it("keeps each split option within its own top rating", () => {
        const key = choiceKey("the-nictuku", 4, "1")
        expect(effectsOf(withDots([["the-nictuku", 4, "xp"]], { [key]: { split: { Cell: 4 } } })).open).toHaveLength(1)
        expect(effectsOf(withDots([["the-nictuku", 4, "xp"]], { [key]: { split: { Cell: 1 } } })).open).toEqual([])
        // Contacts tops out at three, even in Fiorenza's six-dot split.
        const fiorenza = (split: Record<string, number>) =>
            effectsOf(withDots([["fiorenza-savona", 4, "xp"]], {
                [choiceKey("fiorenza-savona", 4, "0")]: { pick: 0 },
                [choiceKey("fiorenza-savona", 4, "0/0/0")]: { split },
            })).open
        expect(fiorenza({ Contacts: 6 })).toHaveLength(1)
        expect(fiorenza({ Contacts: 3, Resources: 3 })).toEqual([])
        expect(splitOptionMax({ kind: "split", total: 6, options: ["Contacts"] }, "Contacts")).toBe(3)
        expect(splitOptionMax({ kind: "split", total: 2, options: ["Domain"] }, "Domain")).toBe(2)
    })

    it("lists closed sheets only while the character holds their dots", () => {
        const held = pickedLoresheetDots(withDots([["victoria-ash", 1, "xp"]]), LORESHEETS)
        const staffBanned = new Set(["victoria-ash", "hesha-ruhadze"])
        expect(isSheetClosed(sheet("victoria-ash"), staffBanned)).toBe(true)
        expect(showSheetInPicker(sheet("victoria-ash"), staffBanned, held)).toBe(true)
        expect(showSheetInPicker(sheet("hesha-ruhadze"), staffBanned, held)).toBe(false)
        expect(showSheetInPicker(sheet("minneapolis"), new Set(), held)).toBe(false)
        expect(showSheetInPicker(sheet("agata-starek"), staffBanned, held)).toBe(true)
    })

    it("marks scoped backgrounds, Status and Domain for staff to place by hand", () => {
        const { grants } = effectsOf(withDots([["salvador-garcia", 4, "xp"], ["descendant-of-xaviar", 1, "xp"]], {
            [choiceKey("salvador-garcia", 4, "0")]: { split: { "Allies: Effectiveness": 2, "Allies: Reliability": 1 } },
        }))
        const byHand = Object.fromEntries(grants.filter((g) => g.kind === "background").map((g) => [g.name, g.by_hand]))
        expect(byHand).toEqual({ "Allies: Effectiveness": true, "Allies: Reliability": true, Status: true })
        const herd = effectsOf(withDots([["victoria-ash", 4, "xp"]], {
            [choiceKey("victoria-ash", 4, "1")]: { pick: 0 },
        })).grants.find((g) => g.name === "Herd")
        expect(herd?.by_hand).toBeUndefined()
    })

    it("gives Fiorenza's six dots whether the player accepts or turns double agent", () => {
        for (const pick of [0, 1]) {
            const { open, grants } = effectsOf(withDots([["fiorenza-savona", 4, "xp"]], {
                [choiceKey("fiorenza-savona", 4, "0")]: { pick },
                [choiceKey("fiorenza-savona", 4, `0/${pick}/0`)]: { split: { Contacts: 3, Resources: 3 } },
            }))
            expect(open).toEqual([])
            expect(grants.filter((g) => g.kind === "background").map((g) => [g.name, g.level])).toEqual([
                ["Contacts", 3], ["Resources", 3],
            ])
        }
    })

    it("keeps a held sheet the clan can't take listed, and closed to new dots", () => {
        const held = pickedLoresheetDots(withDots([["descendant-of-xaviar", 1, "xp"]]), LORESHEETS)
        expect(sheetClosedReason(sheet("descendant-of-xaviar"), new Set(), "Toreador")).toBe("Gangrel only")
        expect(showSheetInPicker(sheet("descendant-of-xaviar"), new Set(), held, "Toreador")).toBe(true)
        expect(showSheetInPicker(sheet("descendant-of-kerwiya"), new Set(), held, "Toreador")).toBe(false)
        expect(isSheetClosed(sheet("descendant-of-xaviar"), new Set(), "Gangrel")).toBe(false)
    })

    it("places a Freebies dot by its sheet and dot, and tells two Books of Nod apart", () => {
        const character = withDots([])
        const chicago = sheet("the-book-of-nod")
        const dot = chicago.dots.find((d) => d.dot === 2)!
        character.merits = [{
            name: loresheetMeritName(chicago, dot), level: 2, summary: "", excludes: [], type: "merit",
            loresheet_id: "the-book-of-nod", loresheet_dot: 2,
        }]
        expect(pickedLoresheetDots(character, LORESHEETS).map((p) => [p.loresheet.id, p.dot.dot])).toEqual([
            ["the-book-of-nod", 2],
        ])
    })

    it("tags older name-only Freebies dots with their sheet on save", () => {
        const character = withDots([["victoria-ash", 1, "freebies"]])
        expect(character.merits[0].loresheet_id).toBeUndefined()
        const saved = withLoresheetGrants(character)
        expect(saved.merits[0]).toMatchObject({ loresheet_id: "victoria-ash", loresheet_dot: 1 })
    })

    it("tags an older Book of Nod pick only when its text says which sheet it is", () => {
        const nod = (id: string, dotName: string) => {
            const ls = sheet(id)
            const dot = ls.dots.find((d) => d.name === dotName)!
            return { name: loresheetMeritName(ls, dot), level: dot.dot, summary: dot.description, excludes: [], type: "merit" as const }
        }
        const character = withDots([])
        character.merits = [nod("book-of-nod", "Collector"), nod("book-of-nod", "Precis")]
        const [collector, precis] = withLoresheetGrants(character).merits
        expect(collector).toMatchObject({ loresheet_id: "book-of-nod", loresheet_dot: 4 })
        // Precis reads the same on both sheets: left untagged rather than guessed.
        expect(precis.loresheet_id).toBeUndefined()
    })

    it("removes and refunds a tagged Freebies dot on a clan change, even under an old name", () => {
        const character = withDots([])
        character.clan = "Gangrel"
        character.merits = [{
            name: "Some Earlier Title: Martyred Ancestor", level: 1, summary: "", excludes: [], type: "merit",
            loresheet_id: "descendant-of-xaviar", loresheet_dot: 1,
        }]
        const change = clanChange("Toreador", character)
        expect(change.merits).toEqual([])
        expect(change.removedLoresheetMerits).toHaveLength(1)
        expect(change.freedAdvantagePoints).toBe(1)
        expect(clanChange("Gangrel", { ...character, clan: "Nosferatu" }).merits).toHaveLength(1)
    })

    it("treats every Descendant-of sheet as a bloodline", () => {
        const picked = pickedLoresheetDots(withDots([["descendant-of-xaviar", 1, "xp"]]), LORESHEETS)
        expect(bloodlineConflict(sheet("descendant-of-kerwiya"), picked)).toMatch(/Descendant of Xaviar/)
        expect(LORESHEETS.filter((l) => l.id.startsWith("descendant-of-")).every((l) => l.bloodline)).toBe(true)
    })

    it("allows one bloodline per character", () => {
        const picked = pickedLoresheetDots(withDots([["descendant-of-xaviar", 1, "xp"]]), LORESHEETS)
        expect(bloodlineConflict(sheet("descendant-of-tyler"), picked)).toMatch(/Descendant of Xaviar/)
        expect(bloodlineConflict(sheet("descendant-of-xaviar"), picked)).toBeUndefined()
        expect(bloodlineConflict(sheet("victoria-ash"), picked)).toBeUndefined()
    })
})

describe("loresheet grants on the sheet and in the save", () => {
    const wolves = () =>
        withDots([["wolves-in-sheeps-clothing", 5, "xp"], ["the-nictuku", 4, "xp"]], {
            [choiceKey("wolves-in-sheeps-clothing", 5, "0")]: { split: { "Allies: Effectiveness": 2, "Allies: Reliability": 2 } },
        })

    it("lists granted backgrounds and flaws as their own entries", () => {
        const character = wolves()
        character.backgrounds = [{ name: "Allies: Effectiveness", level: 1, summary: "", excludes: [], type: "merit" }]
        const lists = listsWithGrants(character)
        expect(lists.backgrounds.filter((b) => b.name === "Allies: Effectiveness").map((b) => b.level)).toEqual([1, 2])
        expect(lists.flaws.find((f) => f.name === "Adversary")?.summary).toMatch(/From The Nictuku • Deathmark/)
    })

    it("rates a story by the background's total with loresheet dots added", () => {
        const character = withDots([["wolves-in-sheeps-clothing", 5, "xp"]], {
            [choiceKey("wolves-in-sheeps-clothing", 5, "0")]: { split: { "Allies: Effectiveness": 3, "Allies: Reliability": 1 } },
        })
        character.backgrounds = [{ name: "Allies: Effectiveness", level: 1, summary: "", excludes: [], type: "merit" }]
        const allies = getRequiredStories(character).find((r) => r.group.key === "Allies")!
        expect(allies.picks).toEqual([
            { name: "Allies: Effectiveness", level: 4 },
            { name: "Allies: Reliability", level: 1 },
        ])
        expect(allies.level).toBe(4)
    })

    it("rates a story the same whatever order scoped and ordinary grants were taken in", () => {
        const levels = (dots: [string, number, "xp" | "freebies"][]) => {
            const character = withDots(dots)
            character.backgrounds = [{ name: "Mawla", level: 1, summary: "", excludes: [], type: "merit" }]
            return getRequiredStories(character).find((r) => r.group.names.includes("Mawla"))?.picks
        }
        const salvador: [string, number, "xp"] = ["salvador-garcia", 2, "xp"]
        const fiorenza: [string, number, "xp"] = ["fiorenza-savona", 3, "xp"]
        expect(levels([salvador, fiorenza])).toEqual([{ name: "Mawla", level: 4 }])
        expect(levels([fiorenza, salvador])).toEqual([{ name: "Mawla", level: 4 }])
    })

    it("needs background stories for what loresheets grant", () => {
        const keys = getRequiredStories(wolves()).map((r) => r.group.key)
        expect(keys).toEqual(expect.arrayContaining(["Allies", "Adversary"]))
    })

    it("sends grants and open choices with every save", () => {
        const payload = withLoresheetGrants(withDots([["fatima-al-faqadi", 2, "xp"], ["the-nictuku", 4, "xp"]])) as Character & {
            loresheet_grants: unknown[]
            loresheet_open_choices: string[]
        }
        expect(payload.loresheet_grants).toEqual(expect.arrayContaining([expect.objectContaining({ kind: "flaw", name: "Adversary" })]))
        expect(payload.loresheet_open_choices).toEqual([
            "Fatima al-Faqadi • Extended Web: place 3 dots among Allies: Effectiveness, Allies: Reliability, Contacts, Mawla",
        ])
    })
})

describe("loresheet rules data", () => {
    const backgroundNames = getKnownBackgroundNames()
    const known = getAllKnownMeritsAndFlaws()
    // Book backgrounds the creator has no entry for; staff place them.
    const EXTRA_BACKGROUNDS = new Set(["Domain", "Mask"])

    const walk = (effects: LoresheetEffect[], visit: (e: LoresheetEffect) => void) => {
        for (const effect of effects) {
            visit(effect)
            if (effect.kind === "pick") effect.options.forEach((o) => walk(o.effects, visit))
        }
    }

    it("names only loresheets and dots that exist", () => {
        for (const [id, rule] of Object.entries(LORESHEET_RULES)) {
            const ls = getLoresheetById(id)
            expect(ls, id).toBeDefined()
            for (const number of Object.keys(rule.dots ?? {})) {
                expect(ls!.dots.some((d) => d.dot === Number(number)), `${id} dot ${number}`).toBe(true)
            }
        }
    })

    it("grants only backgrounds and flaws the creator knows", () => {
        for (const ls of LORESHEETS) {
            for (const dot of ls.dots) {
                walk(dot.effects ?? [], (effect) => {
                    const where = `${ls.id} dot ${dot.dot}`
                    if (effect.kind === "background") {
                        expect(backgroundNames.has(effect.name) || EXTRA_BACKGROUNDS.has(effect.name), `${where}: ${effect.name}`).toBe(true)
                    }
                    if (effect.kind === "split") {
                        for (const option of effect.options) {
                            expect(backgroundNames.has(option) || EXTRA_BACKGROUNDS.has(option), `${where}: ${option}`).toBe(true)
                        }
                        expect(effect.total).toBeGreaterThan(0)
                    }
                    if (effect.kind === "flaw" || effect.kind === "merit") {
                        expect(known.has(effect.name), `${where}: ${effect.name}`).toBe(true)
                    }
                    if (effect.kind === "pick") expect(effect.options.length).toBeGreaterThan(1)
                })
            }
        }
    })

    it("adds the St. Paul loresheet, banned with Minneapolis and the Ruby Throat", () => {
        expect(sheet("st-paul").dots.map((d) => d.name)).toEqual([
            "Dirty Boot", "The Caves", "Criminal History", "Courtier", "Dual Citizenship",
        ])
        for (const id of ["minneapolis", "st-paul", "ruby-throat"]) expect(sheet(id).status).toBe("banned")
    })
})
