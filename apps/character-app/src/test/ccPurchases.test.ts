import { describe, expect, it } from "vitest"
import { CcXpPurchase, Character, parseStoredDraft } from "~/data/Character"
import { clans } from "~/data/Clans"
import { disciplines } from "~/data/Disciplines"
import {
    addCcPurchase,
    ccPurchaseRows,
    ccPurchasesSpent,
    disciplineProblem,
    earlierStepView,
    forgetMissingPurchases,
    isInClan,
    loresheetReview,
    outOfClanTeacher,
    removeCcPurchase,
    revalidateCcPurchases,
    specialtyProblem,
} from "~/generator/ccPurchases"
import { computeCcXpSpent } from "~/generator/ccXp"
import clanDisciplines from "~rules/clan_disciplines.json"
import { getBasicTestCharacter } from "./testUtils"

const power = (discipline: string, level: number, nth = 0) =>
    disciplines[discipline].powers.filter(
        (p) => p.level === level && p.amalgamPrerequisites.length === 0
    )[nth]

const buyPower = (discipline: string, level: number, nth = 0): CcXpPurchase => ({
    kind: "discipline", discipline, name: power(discipline, level, nth).name,
})

const mawla = { kind: "background", name: "Mawla", dots: 1 } as CcXpPurchase

/** Toreador, Osiris-style: Celerity 2, Presence 2, like the first tester's. */
const toreador = (overrides: Partial<Character> = {}): Character => ({
    ...getBasicTestCharacter(),
    clan: "Toreador",
    age_category: "neonate",
    cc_xp_budget: 15,
    predatorType: {
        name: "Osiris", pickedDiscipline: "presence", pickedSpecialties: [], pickedMeritsAndFlaws: [],
    },
    disciplines: [
        power("celerity", 1), power("celerity", 2), power("presence", 1), power("presence", 2),
    ],
    rituals: [],
    ceremonies: [],
    backgrounds: [],
    merits: [],
    flaws: [],
    skillSpecialties: [],
    loresheet_purchases: [],
    cc_xp_purchases: [],
    ...overrides,
})

describe("Disciplines", () => {
    it("charges new rating x5 in clan", () => {
        const c = addCcPurchase(toreador(), buyPower("celerity", 3))
        expect(c.disciplines).toHaveLength(5)
        expect(ccPurchasesSpent(c)).toBe(15)
        expect(computeCcXpSpent(c)).toBe(15)
    })

    it("allows the predator type's Discipline without a teacher, at x7 out of clan", () => {
        const base = toreador({ clan: "Brujah", disciplines: [] })
        const c = addCcPurchase(base, buyPower("presence", 1))
        expect(ccPurchasesSpent(c)).toBe(5) // Brujah have Presence
        const osirisVentrueFree = toreador({ clan: "Gangrel", disciplines: [power("presence", 1)] })
        expect(ccPurchasesSpent(addCcPurchase(osirisVentrueFree, buyPower("presence", 2)))).toBe(14)
    })

    it("refuses out-of-clan without a Mawla or Trade Among Equals", () => {
        const c = addCcPurchase(toreador(), buyPower("potence", 1))
        expect(c.cc_xp_purchases).toEqual([])
        expect(c.disciplines).toHaveLength(4)
    })

    it.each([
        ["a freebie Mawla", 7, { backgrounds: [{ name: "Mawla", level: 1, summary: "", excludes: [], type: "merit" as const }] }],
        ["a freebie loresheet dot", 5, { merits: [{ name: "Low Clan: Trade Among Equals", level: 4, summary: "", excludes: [], type: "merit" as const }] }],
        ["an XP loresheet dot", 5, { loresheet_purchases: [{ loresheet_id: "low-clan", dot: 4 }] }],
    ])("allows out-of-clan with %s at x%i", (_label, cost, overrides) => {
        const c = addCcPurchase(toreador(overrides), buyPower("potence", 1))
        expect(ccPurchasesSpent(c)).toBe(cost)
    })

    const trade = { loresheet_purchases: [{ loresheet_id: "low-clan", dot: 4 }] }
    const freeMawla = { name: "Mawla", level: 1, summary: "", excludes: [], type: "merit" as const }
    const costs = (c: Character) => ccPurchaseRows(c).map((r) => r.cost)

    it("lets Trade Among Equals cover one Low Clan Discipline only", () => {
        expect(addCcPurchase(toreador(trade), buyPower("oblivion", 1)).cc_xp_purchases).toEqual([])
        let c = addCcPurchase(toreador(trade), buyPower("potence", 1))
        c = addCcPurchase(c, buyPower("animalism", 1))
        expect(costs(c)).toEqual([5])
        c = addCcPurchase(c, buyPower("potence", 2))
        expect(costs(c)).toEqual([5, 10])
        // Undoing the pick frees it for another.
        c = removeCcPurchase(removeCcPurchase(c, 1), 0)
        expect(costs(addCcPurchase(c, buyPower("animalism", 1)))).toEqual([5])
    })

    it("charges x7 beyond the pick when there is also a Mawla", () => {
        let c = addCcPurchase(toreador({ ...trade, backgrounds: [freeMawla] }), buyPower("oblivion", 1))
        c = addCcPurchase(c, buyPower("potence", 1))
        c = addCcPurchase(c, buyPower("animalism", 1))
        expect(costs(c)).toEqual([7, 5, 7])
    })

    it("gives a Caitiff the in-clan price for the pick only", () => {
        let c = addCcPurchase(toreador({ ...trade, clan: "Caitiff", disciplines: [] }), buyPower("potence", 1))
        c = addCcPurchase(c, buyPower("animalism", 1))
        expect(costs(c)).toEqual([5, 6])
    })

    it("keeps the discount for a renamed tagged Trade Among Equals dot", () => {
        const merit = { name: "Low Clan: Equal Trade", level: 4, summary: "", excludes: [], type: "merit" as const, loresheet_id: "low-clan", loresheet_dot: 4 }
        expect(outOfClanTeacher(toreador({ merits: [merit] }), "potence")).not.toBeNull()
        // The tag wins over the name.
        const other = { ...merit, name: "Low Clan: Trade Among Equals", loresheet_dot: 3 }
        expect(outOfClanTeacher(toreador({ merits: [other] }), "potence")).toBeNull()
        // A non-string id (forged data) falls back to the name, as on the server.
        const forged = { ...other, loresheet_id: null as unknown as string, loresheet_dot: undefined }
        expect(outOfClanTeacher(toreador({ merits: [forged] }), "potence")).not.toBeNull()
    })

    it("counts a Mawla a loresheet dot grants as a teacher", () => {
        // Fiorenza Savona 3 grants Mawla (•••) (#479); no separate Mawla bought.
        expect(outOfClanTeacher(toreador({ loresheet_purchases: [{ loresheet_id: "fiorenza-savona", dot: 3 }] }), "potence")).toBe("Mawla")
        expect(outOfClanTeacher(toreador({ loresheet_purchases: [{ loresheet_id: "fiorenza-savona", dot: 2 }] }), "potence")).toBeNull()
    })

    it("does not count another Low Clan dot as Trade Among Equals", () => {
        expect(outOfClanTeacher(toreador({ loresheet_purchases: [{ loresheet_id: "low-clan", dot: 3 }] }), "potence")).toBeNull()
    })

    it("charges Caitiff x6", () => {
        const c = addCcPurchase(toreador({ clan: "Caitiff", disciplines: [] }), buyPower("potence", 1))
        expect(ccPurchasesSpent(c)).toBe(6)
    })

    it("refuses a power above the new rating", () => {
        const c = addCcPurchase(toreador({ disciplines: [] }), buyPower("celerity", 2))
        expect(c.cc_xp_purchases).toEqual([])
    })

    it("keeps Thin-bloods to alchemy even with a Mawla", () => {
        let c = toreador({ clan: "Thin-blood", disciplines: [] })
        c = addCcPurchase(c, mawla)
        expect(addCcPurchase(c, buyPower("potence", 1)).disciplines).toHaveLength(0)
    })

    it("refunds an out-of-clan buy when the Mawla behind it is undone", () => {
        let c = addCcPurchase(toreador(), mawla)
        c = addCcPurchase(c, buyPower("potence", 1))
        expect(ccPurchasesSpent(c)).toBe(10)
        c = removeCcPurchase(c, 0)
        expect(c.cc_xp_purchases).toEqual([])
        expect(c.disciplines).toHaveLength(4)
    })

    it("re-prices when a lower dot is undone", () => {
        let c = toreador({ disciplines: [power("celerity", 1)] })
        c = addCcPurchase(c, buyPower("celerity", 1, 1))
        c = addCcPurchase(c, buyPower("celerity", 2))
        expect(ccPurchasesSpent(c)).toBe(25)
        c = removeCcPurchase(c, 0)
        expect(ccPurchaseRows(c).map((r) => r.cost)).toEqual([10])
    })
})

// Loresheet dots that open a Discipline (#478). The same cases are in
// apps/web/tests/test_cc_xp.py: the two sides must price and flag alike.
describe("Disciplines a loresheet dot opens", () => {
    const brujah = (overrides: Partial<Character> = {}) => toreador({ clan: "Brujah", ...overrides })
    const costs = (c: Character) => ccPurchaseRows(c).map((r) => r.cost)
    const held = (id: string, dot: number) => ({ loresheet_purchases: [{ loresheet_id: id, dot }] })
    const mawlaBg = { name: "Mawla", level: 1, summary: "", excludes: [], type: "merit" as const }
    // [loresheet id, dot, loresheet name, Discipline, price of its first dot, not-held dot of the same sheet]
    const cases: [string, number, string, string, number, number][] = [
        ["descendant-of-the-ankou", 2, "Descendant of the Ankou", "oblivion", 5, 1],
        ["descendant-of-baron-vollgirre", 2, "Descendant of Baron Vollgirre", "protean", 5, 1],
        ["tegyrius-the-vizier", 4, "Tegyrius the Vizier", "auspex", 5, 3],
        ["descendant-of-kerwiya", 1, "Descendant of Kerwiya", "obfuscate", 7, 2],
        ["machinations-of-saulot", 5, "Machinations of Saulot", "blood sorcery", 5, 4],
        ["machinations-of-saulot", 5, "Machinations of Saulot", "fortitude", 5, 4],
    ]

    // A Brujah (Celerity, Potence, Presence): none of these Disciplines is in clan.
    it.each(cases)("%s dot %i opens %s without a Mawla", (id, dot, name, discipline, price) => {
        const c = brujah(held(id, dot))
        expect(isInClan(c, discipline)).toBe(false)
        expect(disciplineProblem(c, discipline)).toBeNull()
        // It is the loresheet that allows it: no Mawla is asked for.
        expect(outOfClanTeacher(c, discipline)).toBe(name)
        const bought = addCcPurchase(c, buyPower(discipline, 1))
        expect(bought.cc_xp_purchases).toHaveLength(1)
        expect(costs(bought)).toEqual([price])
        expect(ccPurchasesSpent(bought)).toBe(price)
    })

    it.each(cases)("%s dot %i: the second dot costs the new rating times the same multiplier", (id, dot, _n, discipline, price) => {
        const c = addCcPurchase(addCcPurchase(brujah(held(id, dot)), buyPower(discipline, 1)), buyPower(discipline, 2))
        expect(costs(c)).toEqual([price, price * 2])
    })

    it.each(cases)("%s dot %i: a Mawla changes neither the price nor who is named", (id, dot, name, discipline, price) => {
        const c = brujah({ ...held(id, dot), backgrounds: [mawlaBg] })
        expect(outOfClanTeacher(c, discipline)).toBe(name)
        expect(costs(addCcPurchase(c, buyPower(discipline, 1)))).toEqual([price])
    })

    it.each(cases)("%s dot %i: without the dot the price and the Mawla rule are the usual ones", (id, dot, _name, discipline, _price, other) => {
        for (const c of [brujah(), brujah(held(id, other))]) {
            expect(outOfClanTeacher(c, discipline)).toBeNull()
            expect(disciplineProblem(c, discipline)).toMatch(/needs a Mawla/)
            expect(addCcPurchase(c, buyPower(discipline, 1)).cc_xp_purchases).toEqual([])
            expect(costs(addCcPurchase({ ...c, backgrounds: [mawlaBg] }, buyPower(discipline, 1)))).toEqual([7])
            expect(outOfClanTeacher({ ...c, backgrounds: [mawlaBg] }, discipline)).toBe("Mawla")
        }
    })

    it("opens only the Disciplines the dot names", () => {
        const c = brujah(held("tegyrius-the-vizier", 4))
        expect(outOfClanTeacher(c, "oblivion")).toBeNull()
        expect(disciplineProblem(c, "oblivion")).toMatch(/needs a Mawla/)
    })

    it("never opens Thin-blood Alchemy or a Thin-blood's Disciplines", () => {
        const thin = brujah({ ...held("tegyrius-the-vizier", 4), clan: "Thin-blood" })
        expect(disciplineProblem(thin, "auspex")).toBe("Not available to this clan")
    })

    it("a Caitiff with a loresheet that prices it in-clan pays the in-clan price, and x6 for the rest", () => {
        const c = brujah({ ...held("tegyrius-the-vizier", 4), clan: "Caitiff", disciplines: [] })
        expect(costs(addCcPurchase(c, buyPower("auspex", 1)))).toEqual([5])
        // Kerwiya only removes the teacher: a Caitiff still pays x6.
        const k = brujah({ ...held("descendant-of-kerwiya", 1), clan: "Caitiff", disciplines: [] })
        expect(costs(addCcPurchase(k, buyPower("obfuscate", 1)))).toEqual([6])
    })

    it("keeps Trade Among Equals for another Discipline when a loresheet already prices one in-clan", () => {
        // Auspex is a Low Clan Discipline, so it would have used the one pick.
        const c = brujah({ loresheet_purchases: [{ loresheet_id: "low-clan", dot: 4 }, { loresheet_id: "tegyrius-the-vizier", dot: 4 }] })
        let d = addCcPurchase(c, buyPower("auspex", 1))
        d = addCcPurchase(d, buyPower("animalism", 1))
        expect(costs(d)).toEqual([5, 5])
        expect(outOfClanTeacher(d, "auspex")).toBe("Tegyrius the Vizier")
        expect(outOfClanTeacher(d, "animalism")).toBe("Trade Among Equals")
    })

    it("flags a loresheet's Discipline for review when the predator type's Discipline is the one it prices", () => {
        // A Consensualist-style pick of Auspex: not out-of-clan, but the in-clan price comes from Tegyrius.
        const c = brujah({
            ...held("tegyrius-the-vizier", 4),
            predatorType: { name: "Consensualist", pickedDiscipline: "auspex", pickedSpecialties: [], pickedMeritsAndFlaws: [] },
            disciplines: [power("auspex", 1)],
        })
        expect(loresheetReview(c, "auspex")).toBe("Tegyrius the Vizier")
        expect(outOfClanTeacher(c, "auspex")).toBe("Tegyrius the Vizier")
        const bought = addCcPurchase(c, buyPower("auspex", 2))
        expect(costs(bought)).toEqual([10])
    })

    it("names the loresheet, not Trade Among Equals, when the pick is a Discipline a loresheet grants", () => {
        // Kerwiya leaves Obfuscate at the out-of-clan price, so Trade Among Equals can still take it.
        const c = brujah({ loresheet_purchases: [{ loresheet_id: "low-clan", dot: 4 }, { loresheet_id: "descendant-of-kerwiya", dot: 1 }] })
        expect(loresheetReview(c, "obfuscate")).toBe("Descendant of Kerwiya")
        expect(outOfClanTeacher(c, "obfuscate")).toBe("Descendant of Kerwiya")
        expect(costs(addCcPurchase(c, buyPower("obfuscate", 1)))).toEqual([5])
    })

    it("flags a Caitiff's loresheet Discipline too, at the in-clan price", () => {
        const c = toreador({ ...held("tegyrius-the-vizier", 4), clan: "Caitiff", disciplines: [] })
        expect(loresheetReview(c, "auspex")).toBe("Tegyrius the Vizier")
        expect(outOfClanTeacher(c, "auspex")).toBe("Tegyrius the Vizier")
        expect(loresheetReview(c, "potence")).toBeNull()
    })

    it("does not flag a Discipline natively in the character's own clan", () => {
        // A Tremere has Blood Sorcery in clan; Saulot 5 changes nothing for it, but Fortitude is new.
        const c = toreador({ ...held("machinations-of-saulot", 5), clan: "Tremere", disciplines: [] })
        expect(loresheetReview(c, "blood sorcery")).toBeNull()
        expect(outOfClanTeacher(c, "blood sorcery")).toBeNull()
        expect(costs(addCcPurchase(c, buyPower("blood sorcery", 1)))).toEqual([5])
        expect(loresheetReview(c, "fortitude")).toBe("Machinations of Saulot")
    })

    it("prices each Discipline by the dot that opens it", () => {
        const c = brujah({ loresheet_purchases: [{ loresheet_id: "descendant-of-kerwiya", dot: 1 }, { loresheet_id: "machinations-of-saulot", dot: 5 }] })
        expect(costs(addCcPurchase(c, buyPower("obfuscate", 1)))).toEqual([7])
        expect(costs(addCcPurchase(c, buyPower("fortitude", 1)))).toEqual([5])
    })

    it("is dropped, with the purchase refunded, when the dot goes", () => {
        const c = addCcPurchase(brujah(held("tegyrius-the-vizier", 4)), buyPower("auspex", 1))
        const without = revalidateCcPurchases({ ...c, loresheet_purchases: [] })
        expect(without.cc_xp_purchases).toEqual([])
        expect(ccPurchasesSpent(without)).toBe(0)
    })
})

describe("other purchases", () => {
    it("raises a background and undoes back to the freebie rating", () => {
        const owned = { name: "Mawla", level: 1, summary: "", excludes: [], type: "merit" as const }
        let c = addCcPurchase(toreador({ backgrounds: [owned] }), { ...mawla, dots: 2 })
        expect(c.backgrounds).toMatchObject([{ name: "Mawla", level: 3 }])
        c = addCcPurchase(c, mawla)
        expect(c.backgrounds).toMatchObject([{ name: "Mawla", level: 4 }])
        expect(ccPurchasesSpent(c)).toBe(9)
        c = removeCcPurchase(removeCcPurchase(c, 0), 0)
        expect(c.backgrounds).toEqual([owned])
    })

    it("files merits and backgrounds in the right list", () => {
        const c = addCcPurchase(toreador(), { kind: "merit", name: "Mawla", dots: 1 })
        expect(c.backgrounds).toHaveLength(1)
        expect(c.merits).toHaveLength(0)
        expect(c.cc_xp_purchases?.[0].kind).toBe("background")
    })

    it("limits specialties to the skill's dots and drops them when it falls", () => {
        let c = toreador({ skills: { ...getBasicTestCharacter().skills, brawl: 1 } })
        c = addCcPurchase(c, { kind: "specialty", skill: "brawl", name: "grappling" })
        expect(ccPurchasesSpent(c)).toBe(3)
        c = addCcPurchase(c, { kind: "specialty", skill: "brawl", name: "biting" })
        expect(c.skillSpecialties).toHaveLength(1)
        c = revalidateCcPurchases({ ...c, skills: { ...c.skills, brawl: 0 } })
        expect(c.skillSpecialties).toHaveLength(0)
        expect(ccPurchasesSpent(c)).toBe(0)
    })

    it("won't sell a specialty a loresheet already grants, and counts it toward the limit", () => {
        const nictuku = (brawl: number) =>
            toreador({
                clan: "Nosferatu",
                skills: { ...getBasicTestCharacter().skills, brawl },
                loresheet_purchases: [{ loresheet_id: "the-nictuku", dot: 5 }],
            })
        expect(specialtyProblem(nictuku(2), "brawl", "Kindred")).toBe("Already known")
        const dup = addCcPurchase(nictuku(2), { kind: "specialty", skill: "brawl", name: "Kindred" })
        expect(ccPurchasesSpent(dup)).toBe(0)
        // Brawl 1 holds only the granted one; Brawl 2 has room for one more.
        expect(specialtyProblem(nictuku(1), "brawl", "grappling")).toBe("A skill cannot have more specialties than dots")
        expect(specialtyProblem(nictuku(2), "brawl", "grappling")).toBeNull()
    })

    it("counts the same specialty from the predator type and a loresheet once toward the limit", () => {
        // A Blood Leech who picked Brawl (Kindred), then takes The Nictuku 5, which grants it too.
        const leech = (loresheet: boolean): Character => {
            const c = toreador({ clan: "Nosferatu", skills: { ...getBasicTestCharacter().skills, brawl: 2 } })
            c.predatorType = { ...c.predatorType, name: "Blood Leech", pickedSpecialties: [{ skill: "brawl", name: "Kindred" }] }
            c.loresheet_purchases = loresheet ? [{ loresheet_id: "the-nictuku", dot: 5 }] : []
            return c
        }
        expect(specialtyProblem(leech(true), "brawl", "grappling")).toBeNull()
        // Bought before the loresheet, it survives the replay that taking the dot causes.
        const bought = addCcPurchase(leech(false), { kind: "specialty", skill: "brawl", name: "grappling" })
        expect(ccPurchasesSpent(bought)).toBe(3)
        const replayed = revalidateCcPurchases({ ...bought, loresheet_purchases: [{ loresheet_id: "the-nictuku", dot: 5 }] })
        expect(replayed.skillSpecialties).toEqual([{ skill: "brawl", name: "grappling" }])
        expect(ccPurchasesSpent(replayed)).toBe(3)
    })

    it("doesn't count specialties a sheet says are outside the limit (Ankou 1, Baron Vollgirre 1)", () => {
        // Ankou 1, leaving out Brawl: Melee (blades), Occult (blood), Science (hematology).
        const ankou = toreador({
            clan: "Malkavian",
            skills: { ...getBasicTestCharacter().skills, melee: 1 },
            loresheet_purchases: [{ loresheet_id: "descendant-of-the-ankou", dot: 1 }],
            loresheet_choices: { "descendant-of-the-ankou:1:1": { pick: 0 } },
        })
        expect(specialtyProblem(ankou, "melee", "knives")).toBeNull()
        expect(specialtyProblem(ankou, "melee", "Blades")).toBe("Already known")

        // Baron Vollgirre 1 with its first pick on Academics (grammar); the
        // other two picks are still open, which doesn't matter here.
        const vollgirre = (c: Character): Character => ({
            ...c,
            loresheet_purchases: [{ loresheet_id: "descendant-of-baron-vollgirre", dot: 1 }],
            loresheet_choices: {
                "descendant-of-baron-vollgirre:1:1": { pick: 0 },
                "descendant-of-baron-vollgirre:1:1/0/0": { specialty: "grammar" },
            },
        })
        const academics1 = toreador({ skills: { ...getBasicTestCharacter().skills, academics: 1 } })
        expect(specialtyProblem(vollgirre(academics1), "academics", "history")).toBeNull()
        // Bought first, it survives the replay that taking the dot causes.
        const bought = addCcPurchase(academics1, { kind: "specialty", skill: "academics", name: "history" })
        const replayed = revalidateCcPurchases(vollgirre(bought))
        expect(replayed.skillSpecialties).toEqual([{ skill: "academics", name: "history" }])
        expect(ccPurchasesSpent(replayed)).toBe(3)
    })

    it("needs the Blood Sorcery rating for a ritual", () => {
        const ritual = { kind: "ritual", name: "Blood Walk" } as CcXpPurchase
        const tremere = toreador({ clan: "Tremere", disciplines: [power("blood sorcery", 1)] })
        expect(ccPurchasesSpent(addCcPurchase(tremere, ritual))).toBe(3)
        const none = addCcPurchase(toreador(), ritual)
        expect(none.rituals).toHaveLength(0)
    })

    it("drops everything for an age with no Starting XP", () => {
        const c = addCcPurchase(toreador(), buyPower("celerity", 3))
        expect(revalidateCcPurchases({ ...c, age_category: "ghoul" }).disciplines).toHaveLength(4)
    })
})

describe("going back to an earlier step", () => {
    const bought = () =>
        addCcPurchase(addCcPurchase(toreador({ cc_xp_budget: 35 }), mawla), buyPower("potence", 1))

    it("hides purchases from Freebies and keeps them when it saves", () => {
        const { view, save } = earlierStepView("merits", bought())
        expect(view.backgrounds).toHaveLength(0)
        const saved = save({ ...view, backgrounds: [], merits: [], flaws: [] })
        expect(saved.backgrounds).toMatchObject([{ name: "Mawla", level: 1 }])
        expect(ccPurchasesSpent(saved)).toBe(10)
    })

    it("replays bought powers over a fresh set of Disciplines", () => {
        const { view, save } = earlierStepView("disciplines", bought())
        expect(view.disciplines).toHaveLength(4)
        const saved = save({ ...view, disciplines: [power("celerity", 1)] })
        expect(saved.disciplines.map((p) => p.discipline)).toEqual(["celerity", "potence"])
    })

    it("refunds a bought power the player now takes for free", () => {
        const c = addCcPurchase(toreador(), buyPower("celerity", 3))
        const { view, save } = earlierStepView("disciplines", c)
        const saved = save({ ...view, disciplines: [...view.disciplines, power("celerity", 3)] })
        expect(saved.disciplines).toHaveLength(5)
        expect(ccPurchasesSpent(saved)).toBe(0)
    })

    it("leaves bought Disciplines visible on the Rituals step", () => {
        const c = addCcPurchase(
            toreador({ clan: "Tremere", disciplines: [] }), buyPower("blood sorcery", 1)
        )
        const { view, save } = earlierStepView("rituals", c)
        expect(view.disciplines).toHaveLength(1)
        expect(save(view).disciplines).toHaveLength(1)
    })

    it("drops the old baseline when attributes are picked again", () => {
        const c = toreador({ cc_base_attributes: { strength: 1 } })
        const { view, save } = earlierStepView("attributes", c)
        const saved = save({ ...view, attributes: { ...view.attributes, strength: 4 } })
        expect(saved.cc_base_attributes).toBeUndefined()
        expect(computeCcXpSpent(saved)).toBe(0)
    })
})

it("does not bring back a power a Storyteller took off the sheet", () => {
    const c = addCcPurchase(toreador(), buyPower("celerity", 3))
    const edited = forgetMissingPurchases({ ...c, disciplines: c.disciplines.slice(0, 4) })
    expect(computeCcXpSpent(edited)).toBe(0)
    expect(revalidateCcPurchases(edited).disciplines).toHaveLength(4)
})

it("survives a save and reload", () => {
    const c = addCcPurchase(toreador(), buyPower("celerity", 3))
    const loaded = parseStoredDraft(JSON.parse(JSON.stringify(c)))
    expect(computeCcXpSpent(loaded)).toBe(15)
})

it("gives an older draft an empty purchase list", () => {
    const old = JSON.parse(JSON.stringify({ ...toreador(), version: 8 }))
    delete old.cc_xp_purchases
    expect(parseStoredDraft(old).cc_xp_purchases).toEqual([])
})

it("shares the clan table with the server", () => {
    const fromClans = Object.fromEntries(
        Object.values(clans).filter((c) => c.name).map((c) => [c.name, c.nativeDisciplines])
    )
    expect(clanDisciplines.clans).toEqual(fromClans)
})
