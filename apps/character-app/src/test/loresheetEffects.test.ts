import { describe, expect, it } from "vitest"
import { Character } from "~/data/Character"
import { getAllKnownMeritsAndFlaws, getKnownBackgroundNames } from "~/data/MeritsAndFlaws"
import { getRequiredStories } from "~/data/backgroundStories"
import { getLoresheetById, Loresheet, LORESHEETS } from "~/data/Loresheets"
import {
    anyDotSummary,
    bloodlineConflict,
    describeEffect,
    describeGrant,
    isDotBanned,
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
import { disciplines } from "~/data/Disciplines"
import { HAVEN_MERITS, LORESHEET_RULES } from "~/data/loresheetRules"
import { LEGACY_TITLE_IDS, legacyMeritNames } from "~/data/legacyLoresheetNames"
import { loresheets as legacyLoresheets } from "~/data/MeritsAndFlawsEssentials"
import { Rituals } from "~/data/Rituals"
import { clanChange } from "~/generator/clanMerits"
import { advantageProblem, specialtyProblem } from "~/generator/ccPurchases"
import { heldSpecialtyConflicts, loresheetDotClash, loresheetGrantProblems } from "~/data/loresheetClashes"
import { getBasicTestCharacter } from "./testUtils"
import { calculateDicePoolValues } from "~/character_sheet/components/DisciplinePowerCard"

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

    it("applies the owner's 2026-12-22 rulings: nothing is left Under ST review", () => {
        const underReview = LORESHEETS.flatMap((ls) => ls.dots.filter((d) => d.status === "needs-review").map((d) => `${ls.id} ${d.dot}`))
        expect(underReview).toEqual([])
        // Banned: the Red Lady (tied to Prague), Kerwiya 4 and Promise of 1528 2.
        expect(sheet("the-red-lady").status).toBe("banned")
        const dotOf = (id: string, n: number) => sheet(id).dots.find((d) => d.dot === n)!
        expect(dotOf("descendant-of-kerwiya", 4).status).toBe("banned")
        expect(dotOf("promise-of-1528", 2).status).toBe("banned")
        expect(dotOf("promise-of-1528", 3).status).toBeUndefined()
        // One per server, for staff to check.
        expect(dotOf("descendant-of-helena", 5).houseRule).toMatch(/One per server/)
        expect(sheet("succubus-club-copycat").houseRule).toMatch(/One Copycat club per server, separate from Helena/)
        expect(dotOf("relics-of-the-veil", 4).houseRule).toMatch(/at most three/)
        expect(dotOf("veins-of-the-earth", 3).houseRule).toMatch(/warding can block it/)
        // The catalogue had Beckett's dot 1 under the Eternal Arena; it's Champion's Aura.
        expect(dotOf("the-eternal-arena", 1).name).toBe("Champion's Aura")
        expect(dotOf("beckett", 1).name).toBe("Bloody Ancestry")
        // A draft that saved the old name, untagged, still holds the dot.
        const oldPick = withDots([])
        oldPick.merits = [{ name: "The Eternal Arena: Bloody Ancestry", level: 1, summary: "", excludes: [], type: "merit" }]
        expect(pickedLoresheetDots(oldPick, LORESHEETS).map((p) => [p.loresheet.id, p.dot.dot])).toEqual([["the-eternal-arena", 1]])
        expect(effectsOf(oldPick).grants.some((g) => g.name.includes("Intimidation"))).toBe(true)
        // Staff see each cap among the dot's grants (the catalogue has no house rules).
        const notes = (id: string, n: number) => effectsOf(withDots([[id, n, "xp"]])).grants.map((g) => g.name).join(" | ")
        expect(notes("succubus-club-copycat", 3)).toMatch(/One Copycat club per server/)
        expect(notes("descendant-of-helena", 5)).toMatch(/One per server/)
        expect(notes("relics-of-the-veil", 4)).toMatch(/three Nails/)
        // Anarch Revolt 4: Status, Herd and Resources, placed by staff since a misstep loses them.
        const revolt = effectsOf(withDots([["anarch-revolt", 4, "xp"]])).grants.filter((g) => g.kind !== "bonus")
        expect(revolt.map((g) => [g.name, g.level, g.by_hand])).toEqual([["Status", 2, true], ["Herd", 2, true], ["Resources", 2, true]])
        // Helena 5: four dots among Resources, Fame and Status, chosen by the player.
        expect(effectsOf(withDots([["descendant-of-helena", 5, "xp"]])).open).toHaveLength(1)
        // The rest of the batch is allowed as printed, as notes.
        const notesOnly: [string, number][] = [
            ["anarch-revolt", 5], ["amaranthan", 5], ["bahari", 3], ["carna", 4], ["cult-of-shalim", 4], ["the-eternal-arena", 1],
            ["flesh-eaters", 3], ["gehenna-cults", 5], ["the-gorgons", 5], ["harbingers-of-ashur", 5], ["student-of-kirin-taunk", 3],
            ["one-true-way", 5], ["sect-war-veteran", 3], ["starfall-ranch", 5], ["child-of-the-angel-michael", 5],
            ["veins-of-the-earth", 1], ["veins-of-the-earth", 3], ["veins-of-the-earth", 5], ["descendant-of-marconius", 5],
            ...[1, 2, 3, 4, 5].flatMap((n): [string, number][] => [["relics-of-the-veil", n], ["occult-artifacts", n], ["succubus-club-copycat", n]]),
        ]
        for (const [id, n] of notesOnly) {
            const { grants, open } = effectsOf(withDots([[id, n, "xp"]]))
            expect(open, `${id} ${n}`).toEqual([])
            expect(grants.filter((g) => g.kind !== "bonus"), `${id} ${n}`).toEqual([])
            expect(grants.length, `${id} ${n}`).toBeGreaterThan(0)
        }
    })

    it("applies part 2 of the review: backgrounds, merits, flaws and by-hand Masks", () => {
        const grants = (id: string, n: number) => effectsOf(withDots([[id, n, "xp"]])).grants.filter((g) => g.kind !== "bonus")
        expect(grants("bankers-of-dunsirn", 4)).toEqual([expect.objectContaining({ kind: "background", name: "Resources", level: 3 })])
        expect(grants("meneleans", 5)).toEqual([expect.objectContaining({ kind: "merit", name: "Unbondable", level: 5 })])
        expect(grants("tegyrius-the-vizier", 2).map((g) => [g.kind, g.name, g.level])).toEqual([
            ["background", "Haven", 2], ["background", "Library", 2], ["flaw", "Adversary", 2],
        ])
        // A Mask is a cover identity, so staff place it, like Status and Domain.
        const masks = grants("ambrus-maropis", 5).filter((g) => g.name === "Mask")
        expect(masks).toHaveLength(2)
        expect(masks.every((g) => g.by_hand)).toBe(true)
        // Limited-use Mawla is placed by hand too.
        expect(grants("voerman-twins", 3)).toEqual([expect.objectContaining({ name: "Mawla", level: 4, by_hand: true })])
    })

    it("bans the part-2 sheets tied to another city and the dots the review bans", () => {
        for (const id of [
            "cultivar", "eletria", "fires-and-floods", "juggler", "kevin-jackson", "the-labyrinth", "descendant-of-lodin",
            "lost-secrets-milwaukee-chantry", "mark-decker", "maxwell", "milwaukee-null-zone", "modius", "nathaniel-bordruff",
            "the-painted-lady", "talley", "wauneka", "vienna-zero",
        ]) {
            expect(sheet(id).status, id).toBe("banned")
        }
        const dot = (id: string, n: number) => sheet(id).dots.find((d) => d.dot === n)!
        expect(dot("book-of-nod", 4).status).toBe("banned")
        // The same loresheet printed in Chicago by Night carries the same ban.
        expect(dot("the-book-of-nod", 4).status).toBe("banned")
        expect(dot("the-book-of-nod", 5).status).toBe("banned")
        expect(dot("circulatory-system", 3).status).toBe("restricted")
        expect(dot("the-vanderbilt-ventrue", 1).status).toBe("banned")
        expect(dot("the-vanderbilt-ventrue", 2).houseRule).toMatch(/^Changed/)
    })

    it("gives every loresheet a rule, the unreviewed ones from their book text", () => {
        expect(LORESHEETS.filter((ls) => !LORESHEET_RULES[ls.id]).map((ls) => ls.id)).toEqual([])
        const grants = (id: string, n: number, choices: Character["loresheet_choices"] = {}) =>
            effectsOf(withDots([[id, n, "xp"]], choices)).grants.filter((g) => g.kind !== "bonus").map((g) => [g.kind, g.name, g.level, !!g.by_hand])
        expect(grants("nashville-sewers", 3)).toEqual([["merit", "Side Hustler", 2, false], ["background", "Contacts", 1, false]])
        expect(grants("malkavian-family", 5)).toEqual([["background", "Mawla", 5, false]])
        expect(grants("parthenon-troupe", 2)).toEqual([["background", "Fame", 1, false], ["flaw", "Enemy", 1, false]])
        // Once-per-story dots and narrow Influence are for staff to place.
        expect(grants("plagues-of-gehenna", 2)).toEqual([["background", "Herd", 3, true]])
        expect(grants("plagues-of-gehenna", 4)).toEqual([["background", "Influence", 5, true]])
        // Once-per-story favours stay notes.
        expect(grants("road-courier", 4)).toEqual([])
        expect(grants("court-of-shadows", 5)).toEqual([])
    })

    it("bans the unreviewed sheets on the server's banned-content list", () => {
        const banned = [
            "annabelle", "ballard-industries", "blacksite-24", "the-blue-velvet", "capone-gang", "archons", "convention-of-chicago",
            "goblin-roads", "justicar-lucinde", "khalid-al-rashid", "sheriff-damien", "court-of-shadows", "hunt-club",
            "london-under-london", "operation-antigen", "oskar-anasov", "temple-of-boom-contract", "amanda-chastain", "sheriff-qui",
        ]
        for (const id of banned) {
            expect(sheet(id).status, id).toBe("banned")
            expect(sheet(id).houseRule, id).toMatch(/banned-content list/)
            // Its book effects are kept for if the ban is lifted, but grant nothing.
            for (const dot of sheet(id).dots) {
                const { grants, open } = effectsOf(withDots([[id, dot.dot, "xp"]]))
                expect(grants, `${id} ${dot.dot}`).toEqual([])
                expect(open, `${id} ${dot.dot}`).toEqual([])
            }
        }
        // Chicago sheets left off the list follow the book.
        for (const id of ["malkavian-family", "wolf-pack", "descendant-of-menele", "kindred-dueling"]) {
            expect(sheet(id).status, id).toBeUndefined()
            expect(sheet(id).houseRule, id).toBeUndefined()
        }
    })

    it("keeps Phaedyme's and the Fallen Lord's specialties outside the limit", () => {
        const phaedyme = withDots([["descendant-of-phaedyme", 1, "xp"]], {
            [choiceKey("descendant-of-phaedyme", 1, "0")]: { pick: 2 },
            [choiceKey("descendant-of-phaedyme", 1, "0/2/0")]: { specialty: "Knives" },
            [choiceKey("descendant-of-phaedyme", 1, "1")]: { pick: 0 },
            [choiceKey("descendant-of-phaedyme", 1, "1/0/0")]: { specialty: "Motorcycles" },
        })
        expect(effectsOf(phaedyme).open).toEqual([])
        expect(loresheetSpecialties(phaedyme).map((s) => [s.skill, s.outsideLimit])).toEqual([["melee", true], ["drive", true]])
        expect(effectsOf(withDots([["descendant-of-the-fallen-lord", 1, "xp"]])).open).toHaveLength(2)
        // "Or gain the first dot if you lack a rating": that pick grants no
        // specialty and is listed for staff to add the dot.
        const firstDot = withDots([["descendant-of-phaedyme", 1, "xp"]], {
            [choiceKey("descendant-of-phaedyme", 1, "0")]: { pick: 5 },
            [choiceKey("descendant-of-phaedyme", 1, "1")]: { pick: 0 },
            [choiceKey("descendant-of-phaedyme", 1, "1/0/0")]: { specialty: "Motorcycles" },
        })
        expect(effectsOf(firstDot).open).toEqual([])
        expect(loresheetSpecialties(firstDot).map((s) => s.skill)).toEqual(["drive"])
        expect(effectsOf(firstDot).grants.map((g) => g.name)).toContainEqual(expect.stringMatching(/Melee •, if you have no dots/))
    })

    it("grants Descendant of Count Jocalo's dots from the book text", () => {
        const jocalo = sheet("descendant-of-count-jocalo")
        expect(jocalo.clanRestriction).toEqual(["Ministry"])
        expect(jocalo.bloodline).toBe(true)
        expect(effectsOf(withDots([["descendant-of-count-jocalo", 1, "xp"]])).grants).toContainEqual(
            expect.objectContaining({ kind: "background", name: "Status", level: 1, by_hand: true })
        )
        expect(effectsOf(withDots([["descendant-of-count-jocalo", 3, "xp"]])).grants).toContainEqual(
            expect.objectContaining({ kind: "merit", name: "Enduring Bond", level: 1 })
        )
        // Tools of the Trade: three different Skills, each a specialty or its first dot.
        const tools = jocalo.dots.find((d) => d.dot === 2)!.effects![0]
        expect(tools.kind === "pick" && tools.options.map((o) => o.label)).toHaveLength(10)
        expect(tools.kind === "pick" && tools.options[8].label).toBe("Larceny, Streetwise, Subterfuge")
        const id = "descendant-of-count-jocalo"
        expect(effectsOf(withDots([[id, 2, "xp"]])).open).toHaveLength(1)
        const picked = withDots([[id, 2, "xp"]], {
            [choiceKey(id, 2, "0")]: { pick: 8 },
            [choiceKey(id, 2, "0/8/0")]: { pick: 0 },
            [choiceKey(id, 2, "0/8/0/0/0")]: { specialty: "Locks" },
            [choiceKey(id, 2, "0/8/1")]: { pick: 1 },
            [choiceKey(id, 2, "0/8/2")]: { pick: 0 },
            [choiceKey(id, 2, "0/8/2/0/0")]: { specialty: "Lies" },
        })
        expect(effectsOf(picked).open).toEqual([])
        // "A free specialty": outside the usual limit (owner ruling 2026-12-21).
        expect(loresheetSpecialties(picked).map((s) => [s.skill, s.name, s.outsideLimit])).toEqual([["larceny", "locks", true], ["subterfuge", "lies", true]])
        expect(effectsOf(picked).grants.map((g) => g.name)).toContainEqual(expect.stringMatching(/Streetwise •, if you have no dots/))
    })

    it("keeps loresheet specialties within the limit, and Tools of the Trade off Skills with no dots", () => {
        const id = "descendant-of-count-jocalo"
        const insight = {
            [choiceKey(id, 2, "0")]: { pick: 0 },
            [choiceKey(id, 2, "0/0/0")]: { pick: 0 },
            [choiceKey(id, 2, "0/0/0/0/0")]: { specialty: "Motives" },
            [choiceKey(id, 2, "0/0/1")]: { pick: 1 },
            [choiceKey(id, 2, "0/0/2")]: { pick: 1 },
        }
        const holder = withDots([[id, 2, "xp"]], insight)
        holder.skillSpecialties = []
        holder.predatorType = { ...holder.predatorType, pickedSpecialties: [] }
        holder.skills = { ...holder.skills, insight: 1 }
        expect(loresheetGrantProblems(holder)).toEqual([])
        // Jocalo's specialties sit outside the limit: a second at Insight 1 is fine.
        expect(loresheetGrantProblems({ ...holder, skillSpecialties: [{ skill: "insight", name: "lies" }] })).toEqual([])
        // Dracula 3's "free specialty" sits outside it too (owner ruling 2026-12-21).
        const dracula = withDots([["descendant-of-dracula", 3, "xp"]], { [choiceKey("descendant-of-dracula", 3, "0")]: { specialty: "Seduction" } })
        dracula.predatorType = { ...dracula.predatorType, pickedSpecialties: [] }
        dracula.skills = { ...dracula.skills, persuasion: 1 }
        dracula.skillSpecialties = [{ skill: "persuasion", name: "bargaining" }]
        expect(loresheetSpecialties(dracula).map((s) => s.outsideLimit)).toEqual([true])
        expect(loresheetGrantProblems(dracula)).toEqual([])
        // Meerlinda 3's count toward it.
        const meerlinda = withDots([["descendant-of-meerlinda", 3, "xp"]], {
            [choiceKey("descendant-of-meerlinda", 3, "0")]: { specialty: "Elysium" },
            [choiceKey("descendant-of-meerlinda", 3, "1")]: { specialty: "Primogen" },
        })
        meerlinda.predatorType = { ...meerlinda.predatorType, pickedSpecialties: [] }
        meerlinda.skills = { ...meerlinda.skills, etiquette: 1, politics: 2 }
        meerlinda.skillSpecialties = [{ skill: "etiquette", name: "court" }]
        expect(loresheetGrantProblems(meerlinda)).toEqual(["Etiquette has 2 specialties and 1 dot, counting your loresheet's."])
        // No Insight dots: the sheet offered the first dot instead.
        expect(loresheetGrantProblems({ ...holder, skills: { ...holder.skills, insight: 0 } })).toEqual([
            expect.stringMatching(/no Insight dots: choose its first dot instead/),
        ])
    })

    it("doesn't let a merit be both bought and granted", () => {
        const id = "descendant-of-count-jocalo"
        const enduring = getAllKnownMeritsAndFlaws().get("Enduring Bond")!
        const holder = withDots([[id, 3, "xp"]])
        expect(advantageProblem(holder, enduring, 1)).toBe("A loresheet you hold already gives this")
        const buyer = withDots([])
        buyer.clan = "Ministry"
        buyer.merits = [{ name: "Enduring Bond", level: 1, summary: "", excludes: ["Short Bond"], type: "merit" }]
        const dot3 = sheet(id).dots.find((d) => d.dot === 3)!
        expect(loresheetDotClash(sheet(id), dot3, buyer)).toBe("This dot grants Enduring Bond, which you already have. Remove yours first.")
        // An older draft holding both.
        const both = withDots([[id, 3, "xp"]])
        both.merits = [...both.merits, { name: "Enduring Bond", level: 1, summary: "", excludes: [], type: "merit" }]
        expect(loresheetGrantProblems(both)).toContainEqual(expect.stringMatching(/You bought Enduring Bond/))
        // Side Hustler is stored with the backgrounds (Nashville Sewers 3 grants it).
        const hustler = withDots([])
        hustler.backgrounds = [{ name: "Side Hustler", level: 2, summary: "", excludes: [], type: "merit" }]
        const sewers3 = sheet("nashville-sewers").dots.find((d) => d.dot === 3)!
        expect(loresheetDotClash(sheet("nashville-sewers"), sewers3, hustler)).toBe("This dot grants Side Hustler, which you already have. Remove yours first.")
        const sewersBoth = withDots([["nashville-sewers", 3, "xp"]])
        sewersBoth.backgrounds = [{ name: "Side Hustler", level: 2, summary: "", excludes: [], type: "merit" }]
        expect(loresheetGrantProblems(sewersBoth)).toContainEqual(expect.stringMatching(/You bought Side Hustler/))
        expect(advantageProblem(withDots([["nashville-sewers", 3, "xp"]]), getAllKnownMeritsAndFlaws().get("Side Hustler")!, 2)).toBe(
            "A loresheet you hold already gives this"
        )
    })

    it("keeps a Phaedyme 1 holder out of Academics, Science and Medicine specialties", () => {
        const phaedyme = sheet("descendant-of-phaedyme")
        const dot1 = phaedyme.dots.find((d) => d.dot === 1)!
        const scholar = withDots([])
        scholar.skills = { ...scholar.skills, academics: 2, medicine: 2 }
        scholar.skillSpecialties = [{ skill: "academics", name: "history" }]
        scholar.predatorType = { ...scholar.predatorType, pickedSpecialties: [] }
        expect(loresheetDotClash(phaedyme, dot1, scholar)).toBe("This dot forbids Academics specialties, and you have Academics (history).")
        expect(loresheetDotClash(phaedyme, dot1, { ...scholar, skillSpecialties: [] })).toBeUndefined()
        // A predator type's specialty counts too.
        const predator = { ...scholar, skillSpecialties: [], predatorType: { ...scholar.predatorType, pickedSpecialties: [{ skill: "medicine" as const, name: "phlebotomy" }] } }
        expect(loresheetDotClash(phaedyme, dot1, predator)).toMatch(/Medicine \(phlebotomy\)/)
        const holder = withDots([["descendant-of-phaedyme", 1, "xp"]])
        holder.skills = { ...holder.skills, medicine: 2, occult: 2 }
        expect(specialtyProblem(holder, "medicine", "Surgery")).toBe("A loresheet you hold forbids specialties in this skill")
        expect(specialtyProblem(holder, "occult", "Ghosts")).toBeNull()
        // Held already (an older draft, or a specialty added on an earlier step): the final step blocks.
        holder.skillSpecialties = [{ skill: "science", name: "chemistry" }]
        holder.predatorType = { ...holder.predatorType, pickedSpecialties: [] }
        expect(heldSpecialtyConflicts(holder)).toEqual(["Science (chemistry)"])
        expect(heldSpecialtyConflicts({ ...holder, loresheet_purchases: [] })).toEqual([])
    })

    it("keeps banned Ballard Industries 5's choice to two different Backgrounds", () => {
        const ballard = LORESHEET_RULES["ballard-industries"].dots![5]!.effects![0]
        if (ballard.kind !== "pick") throw new Error("expected a pick")
        expect(ballard.options).toHaveLength(20)
        expect(ballard.options.every((o) => new Set(o.effects.map((e) => (e.kind === "background" ? e.name : ""))).size === 2)).toBe(true)
        expect(LORESHEET_RULES["sheriff-damien"].dots![1]!.effects).toEqual([expect.objectContaining({ kind: "background", scoped: true })])
    })

    it("leaves the Society of St. Leopold's diocese Influence for staff, and imports its Haven", () => {
        const grants = effectsOf(withDots([["society-of-st-leopold", 4, "xp"]])).grants
        expect(grants.find((g) => g.name === "Influence")).toEqual(expect.objectContaining({ level: 3, by_hand: true }))
        expect(grants.find((g) => g.name === "Haven")?.by_hand).toBeUndefined()
    })

    it("splits Blood Sommelier's dots among real Haven merits, not the Haven rating", () => {
        expect(HAVEN_MERITS).not.toContain("Haven")
        for (const name of ["Furcus", "Location", "Business Establishment", "Machine Shop", "Postern"]) expect(HAVEN_MERITS).toContain(name)
        const key = choiceKey("circulatory-system", 5, "1")
        const held = (split: Record<string, number>) => effectsOf(withDots([["circulatory-system", 5, "xp"]], { [key]: { split } }))
        expect(held({ Haven: 3 }).open).toHaveLength(1)
        expect(held({ Furcus: 1, Contacts: 2 }).grants.filter((g) => g.kind === "background").map((g) => [g.name, g.level]))
            .toEqual([["Contacts", 2], ["Furcus", 1]])
    })

    it("won't put one dot in a split option that starts at two", () => {
        const key = choiceKey("circulatory-system", 5, "1")
        const held = (split: Record<string, number>) => effectsOf(withDots([["circulatory-system", 5, "xp"]], { [key]: { split } }))
        expect(held({ "Spare Plates": 1, Contacts: 2 }).open).toHaveLength(1)
        expect(held({ "Business Establishment": 1, Contacts: 2 }).open).toHaveLength(1)
        expect(held({ "Spare Plates": 2, Contacts: 1 }).open).toEqual([])
        expect(held({ "Business Establishment": 3 }).open).toEqual([])
    })

    it("gives Vollgirre 1 and Ankou 1 three real specialties, even in Skills with no dots", () => {
        const vollgirre = (n: number) => choiceKey("descendant-of-baron-vollgirre", 1, String(n))
        const art = (n: number, path: string) => choiceKey("descendant-of-baron-vollgirre", 1, `${n}/${path}`)
        const open = effectsOf(withDots([["descendant-of-baron-vollgirre", 1, "xp"]])).open
        expect(open).toHaveLength(3)
        const character = withDots([["descendant-of-baron-vollgirre", 1, "xp"]], {
            [vollgirre(1)]: { pick: 0 }, [art(1, "0/0")]: { specialty: "Rhetoric" },
            [vollgirre(2)]: { pick: 5 }, [art(2, "5/0")]: { specialty: "Astronomy" },
            [vollgirre(3)]: { pick: 6 }, [art(3, "6/0")]: { specialty: "Logic" },
        })
        expect(effectsOf(character).open).toEqual([])
        expect(loresheetSpecialties(character).map((s) => [s.skill, s.name])).toEqual([
            ["academics", "rhetoric"], ["science", "astronomy"], ["subterfuge", "logic"],
        ])
        // Ankou: one choice, the specialty left out, so the other three are always different.
        const ankou = choiceKey("descendant-of-the-ankou", 1, "1")
        expect(effectsOf(withDots([["descendant-of-the-ankou", 1, "xp"]])).open).toHaveLength(1)
        const bleeder = withDots([["descendant-of-the-ankou", 1, "xp"]], { [ankou]: { pick: 1 } })
        expect(effectsOf(bleeder).open).toEqual([])
        expect(loresheetSpecialties(bleeder).map((s) => [s.skill, s.name])).toEqual([["brawl", "fangs"], ["occult", "blood"], ["science", "hematology"]])
    })

    it("leaves Ankou 2's Folkloric Flaw for when the first Oblivion dot is learned", () => {
        const { grants, open } = effectsOf(withDots([["descendant-of-the-ankou", 2, "xp"]]))
        expect(open).toEqual([])
        // Only the Oblivion access (#478): no Flaw is granted yet.
        expect(grants.filter((g) => g.kind !== "bonus" && g.kind !== "discipline")).toEqual([])
    })

    it("gives Ducheski's Retainer once for any dot", () => {
        const retainers = (dots: number[]) =>
            effectsOf(withDots(dots.map((n): [string, number, "xp"] => ["revenant-family-ducheski", n, "xp"]))).grants.filter((g) => g.name === "Retainer")
        expect(retainers([2]).map((g) => [g.level, g.dot])).toEqual([[1, 2]])
        expect(retainers([5, 2, 4]).map((g) => [g.level, g.dot])).toEqual([[1, 2]])
        // Dot 3's own Retainer comes on top of the once-per-sheet one.
        expect(retainers([3, 1]).map((g) => [g.level, g.dot]).sort()).toEqual([[1, 1], [2, 3]])
        expect(anyDotSummary(LORESHEETS.find((l) => l.id === "revenant-family-ducheski")!)).toMatch(/^Any dot: Retainer •/)
        expect(anyDotSummary(LORESHEETS.find((l) => l.id === "the-book-of-nod")!)).toBeUndefined()
    })

    it("pairs every older-list loresheet, and every dot it lists, with a current sheet", () => {
        for (const category of legacyLoresheets) {
            const sheet = LORESHEETS.find((l) => l.name === category.title || LEGACY_TITLE_IDS[category.title] === l.id)
            expect(sheet, category.title).toBeDefined()
            expect(Object.keys(legacyMeritNames(sheet!)).sort(), category.title).toEqual(category.merits.map((m) => m.name).sort())
        }
    })

    it("holds older bare-name dots to the current sheet's clan, as staff review does", () => {
        const bare = (name: string, level: number) => ({ name, level, summary: "", excludes: [], type: "merit" as const })
        const tremere = { ...getBasicTestCharacter(), clan: "Tremere" as const, merits: [bare("Embrace the Vision", 1)], loresheet_purchases: [] }
        // The older list let anyone keep Carna; the sheet is Tremere only.
        expect(clanChange("Brujah", tremere).removedLoresheetMerits.map((m) => m.name)).toEqual(["Embrace the Vision"])
        const hecata = { ...tremere, clan: "Hecata" as const, merits: [bare("Viscus", 1), bare("CSI Shit", 1)] }
        expect(clanChange("Gangrel", hecata).merits).toEqual([])
        expect(clanChange("Hecata", { ...hecata, clan: "Tremere" }).merits).toHaveLength(2)
    })

    it("adds the Courts of the Damned bloodlines: Meerlinda (Tremere) and Marconius (Lasombra)", () => {
        const meerlinda = getLoresheetById("descendant-of-meerlinda")!
        const marconius = getLoresheetById("descendant-of-marconius")!
        expect([meerlinda.clanRestriction, meerlinda.bloodline, meerlinda.source]).toEqual([["Tremere"], true, "courts-of-the-damned"])
        expect([marconius.clanRestriction, marconius.bloodline]).toEqual([["Lasombra"], true])
        expect(isDotBanned(meerlinda, meerlinda.dots[1])).toBe(true)
        const grants = (id: string, dot: number) => effectsOf(withDots([[id, dot, "xp"]])).grants.filter((g) => g.kind !== "bonus")
        expect(grants("descendant-of-meerlinda", 4)).toEqual([expect.objectContaining({ kind: "background", name: "Status", level: 1, by_hand: true })])
        expect(grants("descendant-of-marconius", 3)).toEqual([expect.objectContaining({ kind: "merit", name: "Stunning", level: 4 })])
        expect(effectsOf(withDots([["descendant-of-meerlinda", 3, "xp"]])).open).toHaveLength(2)
    })

    it("applies the new clan limits to older drafts' bare merit names too", () => {
        const sway = { name: "Sway the Low", level: 2, summary: "", excludes: [], type: "merit" as const }
        const toreador = { ...getBasicTestCharacter(), clan: "Toreador" as const, merits: [sway], loresheet_purchases: [] }
        expect(clanChange("Gangrel", toreador).merits).toEqual([])
        expect(clanChange("Ventrue", toreador).merits).toEqual([sway])
        const hide = { ...sway, name: "Thick Hide", level: 1 }
        expect(clanChange("Toreador", { ...toreador, clan: "Gangrel", merits: [hide] }).merits).toEqual([])
    })

    it("restricts High Clan, Low Clan and the review's bloodlines to their clans", () => {
        expect(isSheetClosed(sheet("high-clan"), new Set(), "Gangrel")).toBe(true)
        expect(isSheetClosed(sheet("low-clan"), new Set(), "Toreador")).toBe(true)
        expect(isSheetClosed(sheet("low-clan"), new Set(), "Gangrel")).toBe(false)
        expect(isSheetClosed(sheet("high-clan"), new Set(), "Toreador")).toBe(false)
        expect(isSheetClosed(sheet("child-of-the-angel-michael"), new Set(), "Nosferatu")).toBe(true)
        expect(isSheetClosed(sheet("child-of-the-angel-michael"), new Set(), "Thin-blood")).toBe(false)
        expect(sheet("descendant-of-dracula").clanRestriction).toEqual(["Tzimisce"])
        expect(sheet("descendant-of-vasantasena").clanRestriction).toEqual(["Malkavian"])
        for (const id of [
            "bankers-of-dunsirn", "children-of-tenochtitlan", "criminal-puttanesca", "flesh-eaters", "the-gorgons",
            "grudge-masters", "harbingers-of-ashur", "la-famiglia-giovanni", "little-siblings", "nasyon-san-an",
        ]) expect(sheet(id).bloodline, id).toBe(true)
    })

    it("shows the Sabbat powers' rules text, Sabbat restricted", () => {
        const powers = Object.values(disciplines).flatMap((d) => d.powers)
        for (const name of ["Scent of Prey", "Unerring Pursuit", "Transitive Bond", "Reclamation of Vitae", "Tabula Rasa", "Mask of Isolation", "Umbrous Clutch", "Visceral Absorption"]) {
            const power = powers.find((p) => p.name === name)
            expect(power?.description, name).toMatch(/^Sabbat restricted: .+ Sabbat, p\. \d+\. ./)
        }
        for (const name of ["Beelzebeatit", "Communal Vigor", "Galvanic Ruination", "Simulacrum Gate"]) {
            expect(Rituals.find((r) => r.name === name)?.summary, name).toMatch(/^Sabbat restricted: /)
        }
    })

    it("adds Reveal the Invisible Leash to Auspex 3", () => {
        const power = disciplines.auspex.powers.find((p) => p.name === "Reveal the Invisible Leash")
        expect(power).toMatchObject({ level: 3, rouseChecks: 1, amalgamPrerequisites: [], dicePool: "Intelligence + Auspex vs. Composure + Resolve" })
        expect(power?.description).toMatch(/^Courts of the Damned, p\. 214\. /)
        // The sheet's pool tooltip counts only the acting side of an opposed pool.
        const seer = getBasicTestCharacter()
        seer.attributes = { ...seer.attributes, intelligence: 4, resolve: 1, composure: 2 }
        seer.disciplines = disciplines.auspex.powers.filter((p) => p.level <= 3).slice(0, 3)
        expect(calculateDicePoolValues(power!.dicePool, seer)).toBe("4 + 3")
        expect(calculateDicePoolValues("Manipulation + Dominate vs Intelligence + Resolve", { ...seer, attributes: { ...seer.attributes, manipulation: 2 } })).toBe("2 + 0")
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

describe("loresheet dots that open a Discipline (#478)", () => {
    const opened = (id: string, dot: number) =>
        effectsOf(withDots([[id, dot, "xp"]])).grants
            .filter((g) => g.kind === "discipline")
            .map((g) => [g.name, g.price])

    it("grants each Discipline at the price its text gives", () => {
        expect(opened("descendant-of-the-ankou", 2)).toEqual([["oblivion", "in-clan"]])
        expect(opened("descendant-of-baron-vollgirre", 2)).toEqual([["protean", "in-clan"]])
        expect(opened("tegyrius-the-vizier", 4)).toEqual([["auspex", "in-clan"]])
        expect(opened("descendant-of-kerwiya", 1)).toEqual([["obfuscate", "out-of-clan"]])
        expect(opened("machinations-of-saulot", 5)).toEqual([["blood sorcery", "in-clan"], ["fortitude", "in-clan"]])
    })

    it("grants nothing from the other dots of those sheets, or from a Freebies dot's absence", () => {
        expect(opened("descendant-of-the-ankou", 1)).toEqual([])
        expect(opened("descendant-of-baron-vollgirre", 3)).toEqual([])
        expect(opened("tegyrius-the-vizier", 3)).toEqual([])
        expect(opened("descendant-of-kerwiya", 2)).toEqual([])
        expect(opened("machinations-of-saulot", 4)).toEqual([])
    })

    it("counts a Freebies dot the same as a Starting XP one", () => {
        const c = withDots([["tegyrius-the-vizier", 4, "freebies"]])
        expect(effectsOf(c).grants.filter((g) => g.kind === "discipline").map((g) => g.name)).toEqual(["auspex"])
    })

    it("names real Disciplines, and only the ones the book text names", () => {
        for (const [id, dot] of [["descendant-of-the-ankou", 2], ["descendant-of-baron-vollgirre", 2], ["tegyrius-the-vizier", 4], ["descendant-of-kerwiya", 1], ["machinations-of-saulot", 5]] as const) {
            for (const [name] of opened(id, dot)) expect(disciplines[name as string], `${id}: ${name}`).toBeDefined()
        }
        // Every dot that opens a Discipline is one of these five; a new one needs its text read and a test.
        const all = LORESHEETS.flatMap((s) => s.dots.flatMap((d) => (LORESHEET_RULES[s.id]?.dots?.[d.dot as 1]?.effects ?? []).some((e) => e.kind === "discipline") ? [`${s.id}:${d.dot}`] : []))
        expect(all.sort()).toEqual(["descendant-of-baron-vollgirre:2", "descendant-of-kerwiya:1", "descendant-of-the-ankou:2", "machinations-of-saulot:5", "tegyrius-the-vizier:4"])
    })

    it("describes the effect and the grant", () => {
        const c = withDots([["descendant-of-kerwiya", 1, "xp"]])
        const grant = effectsOf(c).grants.find((g) => g.kind === "discipline")!
        expect(describeGrant(grant)).toContain("Learn Obfuscate at the out-of-clan price, no teacher")
        expect(describeEffect({ kind: "discipline", disciplines: ["blood sorcery", "fortitude"], price: "in-clan" })).toBe("Learn Blood Sorcery or Fortitude at the in-clan price")
        // "no teacher" is printed only where the book text drops the teacher.
        const text = (id: string, dot: number) => effectsOf(withDots([[id, dot, "xp"]])).grants.filter((g) => g.kind === "discipline").map(describeGrant)[0]
        expect(text("descendant-of-the-ankou", 2)).toContain("no teacher")
        expect(text("descendant-of-baron-vollgirre", 2)).toContain("no teacher")
        expect(text("tegyrius-the-vizier", 4)).not.toContain("no teacher")
        expect(text("machinations-of-saulot", 5)).not.toContain("no teacher")
    })
})
