/**
 * Things bought with Starting XP, other than attribute/skill raises (measured
 * against a baseline) and loresheets (their own list).
 *
 * A purchase lives in two places: the item is on the sheet, so everything that
 * reads the sheet just works, and `cc_xp_purchases` records that XP paid for
 * it. Earlier steps rebuild whole parts of the sheet, so they are given the
 * sheet WITHOUT purchases and the purchases are replayed over what they save
 * (see Generator.tsx). A purchase that no longer fits is dropped, which refunds
 * it, because cost is always worked out from the list.
 *
 * Costs and the out-of-clan rule are mirrored in apps/web/app/cc_xp.py. Both
 * are held by the tests in ccPurchases.test.ts and apps/web/tests/test_cc_xp.py,
 * which spell out the same loresheet cases.
 */
import { CcXpPurchase, Character, MeritFlaw } from "~/data/Character"
import { Ceremonies, Ceremony, characterHasCeremonyPrerequisite } from "~/data/Ceremonies"
import {
    isMysticOfTheVoid,
    mysticLevelProblem
} from "~/data/MysticOfTheVoid"
import { clans } from "~/data/Clans"
import { countsTowardRating, disciplines, Power, Ritual } from "~/data/Disciplines"
import {
    advancedMeritsAndFlaws,
    essentialMeritsAndFlaws,
    getKnownBackgroundNames,
    MeritOrFlaw,
} from "~/data/MeritsAndFlaws"
import { GRANT_UPGRADES, loresheetGrantLists, supersededByGrants } from "~/data/loresheetGrants"
import { choiceKey, savedPickIndex, type OpenLoresheetChoice } from "~/data/loresheetEffects"
import { LORESHEETS } from "~/data/Loresheets"
import { bannedSpecialtySkills } from "~/data/loresheetClashes"
import { PredatorTypes } from "~/data/PredatorType"
import { characterLoresheetEffects, loresheetSpecialties } from "~/data/loresheetGrants"
import { amalgamSubstitutes } from "~/data/loresheetPowers"
import { Rituals } from "~/data/Rituals"
import { SkillsKey } from "~/data/Skills"
import clanDisciplines from "~rules/clan_disciplines.json"
import xpCosts from "~rules/xp_costs.json"
import { asksDetail } from "~/data/MeritFlawDetail"
import { updateHealthAndWillpowerAndBloodPotencyAndHumanity, upcase } from "./utils"

export type PurchaseKind = CcXpPurchase["kind"]

const ALL_KINDS: PurchaseKind[] = [
    "discipline", "specialty", "merit", "background", "ritual", "ceremony",
]
const XP_AGES = new Set(["neonate", "ancilla"])
const MAX_DISCIPLINE_RATING = 5

const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase()

// ─── Disciplines ─────────────────────────────────────────────────────────────

export const disciplineRating = (character: Character, discipline: string): number =>
    character.disciplines.filter((p) => p.discipline === discipline && countsTowardRating(p)).length

export const isInClan = (character: Character, discipline: string): boolean =>
    (clans[character.clan]?.nativeDisciplines ?? []).includes(discipline)

const lowClanDisciplines = new Set<string>(
    clanDisciplines.low_clans.flatMap((name) => clans[name as Character["clan"]].nativeDisciplines)
)

// Low Clan dot 4. A Freebies merit naming its sheet and dot (#479) counts by
// them, so a renamed sheet still counts; an older one by its name.
const hasTradeAmongEquals = (character: Character): boolean =>
    character.merits.some((m) =>
        typeof m.loresheet_id === "string"
            ? m.loresheet_id === "low-clan" && m.loresheet_dot === 4
            : m.name === "Low Clan: Trade Among Equals"
    ) ||
    (character.loresheet_purchases ?? []).some((p) => p.loresheet_id === "low-clan" && p.dot === 4)

/**
 * What a held loresheet dot lets this character learn the Discipline with, or
 * null (#478). The grants are worked out from the dots held. Where two dots
 * name the Discipline, the in-clan price wins.
 */
export const loresheetDiscipline = (
    character: Character,
    discipline: string
): { loresheet: string; inClan: boolean } | null => {
    const grants = characterLoresheetEffects(character).grants.filter(
        (g) => g.kind === "discipline" && g.name === discipline
    )
    const best = grants.find((g) => g.price === "in-clan") ?? grants[0]
    return best ? { loresheet: best.loresheet, inClan: best.price === "in-clan" } : null
}

/** Whether a held loresheet dot opens this Discipline at the in-clan price (#478). */
export const loresheetInClan = (character: Character, discipline: string): boolean =>
    loresheetDiscipline(character, discipline)?.inClan === true

/**
 * The loresheet a Storyteller is told allowed this Discipline, or null. Any
 * held dot that grants it counts, whatever it does to the price, unless the
 * Discipline is natively in the character's own clan with no Trade Among
 * Equals pick involved: that is priced in-clan anyway. (Caitiff have every
 * Discipline open, but none is natively theirs.)
 */
export const loresheetReview = (character: Character, discipline: string): string | null => {
    const opened = loresheetDiscipline(character, discipline)
    if (!opened) return null
    const native = character.clan !== "Caitiff" && isInClan(character, discipline) && !isTradePick(character, discipline)
    return native ? null : opened.loresheet
}

/** Caitiff have every Discipline open, but pay more than the in-clan price. */
export const canBeTradePick = (character: Character, discipline: string): boolean =>
    lowClanDisciplines.has(discipline) &&
    (character.clan === "Caitiff" || !isInClan(character, discipline)) &&
    // A loresheet already prices it in-clan: the one pick is kept for another.
    !loresheetInClan(character, discipline)

/**
 * The Trade Among Equals pick as saved (#480): `recorded` is whether the draft
 * has an entry for it at all, `discipline` the option it names (eligible or
 * not), or null when the entry is malformed or out of range. Not recorded is a
 * draft saved before the choice existed.
 */
const savedTradeChoice = (character: Character): { recorded: boolean; discipline: string | null } => {
    const dot = LORESHEETS.find((l) => l.id === "low-clan")?.dots.find((d) => d.dot === 4)
    const index = (dot?.effects ?? []).findIndex((e) => e.kind === "pick")
    if (!dot || index < 0) return { recorded: false, discipline: null }
    const effect = dot.effects![index]
    const entry = character.loresheet_choices?.[choiceKey("low-clan", 4, String(index))]
    if (effect.kind !== "pick" || entry === undefined) return { recorded: false, discipline: null }
    const picked = savedPickIndex(entry?.pick)
    const label = picked === null ? undefined : effect.options[picked]?.label
    return { recorded: true, discipline: label ? label.toLowerCase() : null }
}

/**
 * The Discipline the player named for Trade Among Equals (#480), or null when
 * they haven't or the one they named no longer qualifies (see
 * `staleTradeChoice`). Read from `loresheet_choices`, the pick on Low Clan dot
 * 4; mirrored in cc_xp.py.
 */
export const tradeChoice = (character: Character): string | null => {
    const { discipline } = savedTradeChoice(character)
    return discipline && canBeTradePick(character, discipline) ? discipline : null
}

/**
 * A saved Trade Among Equals pick that is no longer valid: its Discipline no
 * longer qualifies (the clan changed, or another loresheet dot now prices it
 * in-clan), or the entry is malformed or out of range (`discipline` null). The
 * choice is open again and nothing gets the discount until the player picks
 * anew. Null when there is no entry at all, or it is fine.
 */
export const staleTradeChoice = (character: Character): { discipline: string | null } | null => {
    if (!hasTradeAmongEquals(character)) return null
    const saved = savedTradeChoice(character)
    if (!saved.recorded) return null
    return saved.discipline && canBeTradePick(character, saved.discipline) ? null : { discipline: saved.discipline }
}

/** The open choice for a stale pick, in the shape the loresheet effects report, or null. */
export const staleTradeOpenChoice = (character: Character): OpenLoresheetChoice | null => {
    const stale = staleTradeChoice(character)
    if (!stale) return null
    const why = stale.discipline ? `${upcase(stale.discipline)} no longer qualifies` : "the saved choice is not valid"
    return {
        key: "low-clan:4:stale-trade-pick",
        loresheet_id: "low-clan",
        dot: 4,
        label: `Low Clan • Trade Among Equals: choose another Discipline for Trade Among Equals (${why})`,
    }
}

/**
 * Trade Among Equals makes ONE Low Clan Discipline count as in-clan. The pick
 * is the one the player named (#480). A named Discipline that no longer
 * qualifies gives nobody the discount until they pick again. Only a draft with
 * no choice at all (saved before the choice existed) keeps the old rule: the
 * first eligible Discipline bought.
 */
export const isTradePick = (character: Character, discipline: string): boolean => {
    if (!hasTradeAmongEquals(character) || !canBeTradePick(character, discipline)) return false
    const chosen = tradeChoice(character)
    if (chosen) return chosen === discipline
    if (staleTradeChoice(character)) return false
    const first = (character.cc_xp_purchases ?? []).find(
        (p) => p.kind === "discipline" && canBeTradePick(character, p.discipline ?? "")
    )
    return !first || first.discipline === discipline
}

/** What lets this character learn this out-of-clan Discipline, or null. */
export const outOfClanTeacher = (character: Character, discipline: string): string | null => {
    // A loresheet dot that opens the Discipline needs no Mawla or teacher (#478).
    const opened = loresheetReview(character, discipline)
    if (opened) return opened
    if (isTradePick(character, discipline)) return "Trade Among Equals"
    if ((character.backgrounds ?? []).some((b) => b.name === "Mawla")) return "Mawla"
    // A Mawla a loresheet dot grants (Fiorenza Savona 3) teaches as well (#479).
    const granted = characterLoresheetEffects(character).grants.some(
        (g) => g.kind === "background" && g.name === "Mawla" && g.level > 0
    )
    return granted ? "Mawla" : null
}

/** In-clan and the predator type's Discipline are open; others need a teacher. */
export const disciplineProblem = (character: Character, discipline: string): string | null => {
    if (isInClan(character, discipline)) return null
    if (character.clan === "Thin-blood" || discipline === "thin-blood alchemy") {
        return "Not available to this clan"
    }
    if (character.predatorType.pickedDiscipline === discipline) return null
    if (outOfClanTeacher(character, discipline)) return null
    return hasTradeAmongEquals(character)
        ? "Trade Among Equals covers one Low Clan Discipline: others need a Mawla"
        : "Out-of-clan: needs a Mawla or the Trade Among Equals loresheet"
}

export const disciplineDotCost = (
    character: Character,
    discipline: string,
    newRating: number
): number => {
    const row = isTradePick(character, discipline) || loresheetInClan(character, discipline)
        ? "Discipline (In-Clan)"
        : character.clan === "Caitiff"
          ? "Caitiff Discipline"
          : isInClan(character, discipline)
            ? "Discipline (In-Clan)"
            : "Discipline (Out-of-Clan)"
    return newRating * xpCosts[row].multiplier
}

export const powerProblem = (character: Character, power: Power): string | null => {
    const blocked = disciplineProblem(character, power.discipline)
    if (blocked) return blocked
    if (character.disciplines.some((p) => p.name === power.name)) return "Already known"
    const newRating = disciplineRating(character, power.discipline) + 1
    if (newRating > MAX_DISCIPLINE_RATING) return "Already at 5 dots"
    if (power.level > newRating) return `Needs ${upcase(power.discipline)} ${power.level}`
    // A held loresheet dot can let one Discipline stand in for another in this
    // Discipline's amalgams (Descendant of Baron Vollgirre 2: Presence for
    // Dominate or Blood Sorcery in Protean), #478.
    const substitutes = amalgamSubstitutes(character, power.discipline)
    const ratingFor = (discipline: string) =>
        Math.max(
            disciplineRating(character, discipline),
            ...substitutes.filter((s) => s.instead.includes(discipline)).map((s) => disciplineRating(character, s.use))
        )
    const missing = power.amalgamPrerequisites.find((req) => ratingFor(req.discipline) < req.level)
    return missing ? `Needs ${upcase(missing.discipline)} ${missing.level}` : null
}

// ─── Merits and backgrounds ──────────────────────────────────────────────────

const isBackground = (name: string) => getKnownBackgroundNames().has(name)

/** Merits and backgrounds this character could buy. Never flaws or loresheets. */
export const purchasableAdvantages = (character: Character): MeritOrFlaw[] => {
    const byName = new Map<string, MeritOrFlaw>()
    for (const category of [...essentialMeritsAndFlaws, ...advancedMeritsAndFlaws]) {
        if (category.restriction === "caitiff" && character.clan !== "Caitiff") continue
        if (category.restriction === "ghoul" && character.age_category !== "ghoul") continue
        for (const merit of category.merits) byName.set(merit.name, merit)
    }
    return [...byName.values()].sort((a, b) => a.name.localeCompare(b.name))
}

const predatorItems = (character: Character): MeritFlaw[] => [
    ...(PredatorTypes[character.predatorType.name]?.meritsAndFlaws ?? []),
    ...character.predatorType.pickedMeritsAndFlaws,
]

const sheetLevel = (character: Character, name: string): number =>
    [...(character.backgrounds ?? []), ...character.merits].find((m) => m.name === name)?.level ?? 0

/**
 * The lesser merit buying this one would replace: Beautiful, for a Stunning not yet held.
 * Its dots count toward the new one (ruling of 2027-01-01).
 */
export const replacedByBuying = (character: Character, name: string): string | undefined =>
    sheetLevel(character, name) > 0
        ? undefined
        : GRANT_UPGRADES[name]?.find((lesser) => advantageLevel(character, lesser) > 0)

/** Current rating, counting what the predator type grants and a lesser merit this one replaces. */
export const advantageLevel = (character: Character, name: string): number => {
    const lesser = replacedByBuying(character, name)
    return Math.max(
        sheetLevel(character, name),
        lesser ? advantageLevel(character, lesser) : 0,
        ...predatorItems(character)
            .filter((m) => m.type === "merit" && m.name === name)
            .map((m) => m.level)
    )
}

/**
 * Why an advantage can't be bought, or null. `replay` is for purchases already
 * made being put back on the sheet: a Beautiful bought before a loresheet
 * granted Stunning stays bought (its XP counts toward Stunning, owner ruling
 * 2026-12-20), though a new one can't be bought once Stunning is granted.
 */
export const advantageProblem = (
    character: Character,
    merit: MeritOrFlaw,
    dots: number,
    { replay = false }: { replay?: boolean } = {}
): string | null => {
    const granted = loresheetGrantLists(character)
    const upgradedByGrant = replay && supersededByGrants(granted.merits).has(merit.name)
    const owned = [
        ...(character.backgrounds ?? []),
        ...character.merits,
        ...character.flaws,
        ...predatorItems(character),
        // A loresheet's granted Stunning excludes Ugly (and a new Beautiful) like a bought one.
        ...(upgradedByGrant ? [] : granted.merits),
        ...granted.flaws,
    ]
    const upgrades = GRANT_UPGRADES[merit.name] ?? []
    const clash = owned.find(
        (o) => o.name !== merit.name && !upgrades.includes(o.name) &&
            (o.excludes.includes(merit.name) || merit.excludes.includes(o.name))
    )
    if (clash) return `Excluded by ${clash.name}`
    if (!replay && granted.merits.some((g) => g.name === merit.name)) return "A loresheet you hold already gives this"
    if (clans[character.clan]?.excludedMeritsAndFlaws?.includes(merit.name)) {
        return `Excluded by ${character.clan} clan`
    }
    const target = advantageLevel(character, merit.name) + dots
    // Mystic of the Void (#481): two dots for Hecata and Lasombra only.
    if (isMysticOfTheVoid(merit.name)) {
        const levelProblem = mysticLevelProblem(character.clan, target)
        if (levelProblem) return levelProblem
    }
    return merit.cost.includes(target) ? null : "Not available at that rating"
}

// ─── Specialties, rituals, ceremonies ────────────────────────────────────────

export const specialtyProblem = (
    character: Character,
    skill: string,
    name: string
): string | null => {
    if (!name.trim()) return "Name the specialty"
    const dots = character.skills[skill as SkillsKey] ?? 0
    if (dots < 1) return "Needs at least one dot in the skill"
    if (bannedSpecialtySkills(character).includes(skill as SkillsKey)) return "A loresheet you hold forbids specialties in this skill"
    // Loresheet specialties count like predator-type ones: one already granted
    // can't be bought again, and they take up the skill's specialty slots,
    // except those their sheet says don't (Baron Vollgirre 1, the Ankou 1).
    const existing = [
        ...character.skillSpecialties,
        ...character.predatorType.pickedSpecialties,
        ...loresheetSpecialties(character),
    ].filter((s) => s.skill === skill)
    if (existing.some((s) => same(s.name, name))) return "Already known"
    // The same specialty from two sources (two loresheets, or a loresheet and
    // the predator type) takes one slot.
    const distinct = new Set(
        existing
            .filter((s) => !("outsideLimit" in s && s.outsideLimit))
            .map((s) => s.name.trim().toLowerCase())
    )
    if (distinct.size >= dots) return "A skill cannot have more specialties than dots"
    return null
}

export const ritualProblem = (character: Character, ritual: Ritual): string | null => {
    if (character.rituals.some((r) => r.name === ritual.name)) return "Already known"
    return disciplineRating(character, "blood sorcery") < ritual.level
        ? `Needs Blood Sorcery ${ritual.level}`
        : null
}

export const ceremonyProblem = (character: Character, ceremony: Ceremony): string | null => {
    if ((character.ceremonies ?? []).some((c) => c.name === ceremony.name)) return "Already known"
    if (disciplineRating(character, "oblivion") < ceremony.level) {
        return `Needs Oblivion ${ceremony.level}`
    }
    return characterHasCeremonyPrerequisite(character, ceremony)
        ? null
        : `Needs ${ceremony.prerequisitePowers.join(" or ")}`
}

// ─── Replay ──────────────────────────────────────────────────────────────────

type Bought = { character: Character; purchase: CcXpPurchase; cost: number }

/** Put one purchase on the sheet, or null if it is not allowed there. */
function buyOne(character: Character, p: CcXpPurchase): Bought | null {
    switch (p.kind) {
        case "discipline": {
            const power = disciplines[p.discipline ?? ""]?.powers.find((x) => x.name === p.name)
            if (!power || powerProblem(character, power)) return null
            const newRating = disciplineRating(character, power.discipline) + 1
            return {
                character: { ...character, disciplines: [...character.disciplines, power] },
                purchase: p,
                cost: disciplineDotCost(character, power.discipline, newRating),
            }
        }
        case "specialty": {
            const skill = (p.skill ?? "") as SkillsKey
            if (specialtyProblem(character, skill, p.name)) return null
            return {
                character: {
                    ...character,
                    skillSpecialties: [...character.skillSpecialties, { skill, name: p.name }],
                },
                purchase: p,
                cost: xpCosts["Skill Specialty"].flat_cost,
            }
        }
        case "merit":
        case "background": {
            const merit = purchasableAdvantages(character).find((m) => m.name === p.name)
            const dots = p.dots ?? 0
            if (!merit || dots < 1 || advantageProblem(character, merit, dots, { replay: true })) return null
            const key = isBackground(merit.name) ? "backgrounds" : "merits"
            // What a merit that needs a detail was bought for stays with the purchase,
            // so a replay puts it back on the rebuilt item (#482).
            const boughtDetail = asksDetail(merit.name) && p.detail ? p.detail : undefined
            // Likewise the Oblivion powers Mystic of the Void was bought with (#481).
            const boughtPowers = isMysticOfTheVoid(merit.name) && Array.isArray(p.powers) ? p.powers : undefined
            const item: MeritFlaw = {
                name: merit.name,
                level: advantageLevel(character, merit.name) + dots,
                summary: merit.summary,
                excludes: merit.excludes,
                type: "merit",
                ...(boughtDetail ? { detail: boughtDetail } : {}),
                ...(boughtPowers ? { powers: boughtPowers } : {}),
            }
            const list = character[key] ?? []
            // Stunning takes the place of the Beautiful it raises, where the sheet lists one.
            const replaced = replacedByBuying(character, merit.name)
            const owned = list.some((m) => m.name === merit.name)
            // A merit that needs a detail has one detail, on the sheet and on every
            // purchase of it (the server checks they agree). A purchase that raises
            // an item already held carries the held entry's, so nobody is asked twice.
            const heldDetail = list.find((m) => m.name === merit.name)?.detail
            const finalDetail =
                asksDetail(merit.name) ? (owned && heldDetail ? heldDetail : boughtDetail) : undefined
            // Same for the powers: one choice, on the sheet and on every purchase of it. A
            // held entry that names none yet takes the purchase's.
            const heldPowers = list.find((m) => m.name === merit.name)?.powers
            const finalPowers = isMysticOfTheVoid(merit.name)
                ? (owned && heldPowers && heldPowers.length > 0 ? heldPowers : boughtPowers)
                : undefined
            return {
                character: {
                    ...character,
                    [key]: owned
                        ? list.map((m) =>
                              m.name === merit.name
                                  ? {
                                        ...m,
                                        level: item.level,
                                        ...(boughtDetail && !m.detail ? { detail: boughtDetail } : {}),
                                        ...(boughtPowers && !(m.powers && m.powers.length > 0) ? { powers: boughtPowers } : {}),
                                    }
                                  : m
                          )
                        : [...list.filter((m) => m.name !== replaced), item],
                },
                purchase: {
                    ...p,
                    kind: key === "backgrounds" ? "background" : "merit",
                    from: sheetLevel(character, replaced ?? merit.name),
                    ...(finalDetail ? { detail: finalDetail } : {}),
                    ...(finalPowers ? { powers: finalPowers } : {}),
                },
                cost: dots * xpCosts["Advantage (Merit/Background)"].flat_per_dot,
            }
        }
        case "ritual": {
            const ritual = Rituals.find((r) => r.name === p.name)
            if (!ritual || ritualProblem(character, ritual)) return null
            return {
                character: { ...character, rituals: [...character.rituals, ritual] },
                purchase: { ...p, level: ritual.level },
                cost: ritual.level * xpCosts["Blood Sorcery Ritual"].level_multiplier,
            }
        }
        case "ceremony": {
            const ceremony = Ceremonies.find((c) => c.name === p.name)
            if (!ceremony || ceremonyProblem(character, ceremony)) return null
            return {
                character: {
                    ...character,
                    ceremonies: [...(character.ceremonies ?? []), ceremony],
                },
                purchase: { ...p, level: ceremony.level },
                // Ceremonies cost the same as rituals; the table has one row.
                cost: ceremony.level * xpCosts["Blood Sorcery Ritual"].level_multiplier,
            }
        }
    }
}

/** The merit this one replaced when it was bought, as the merit lists have it. */
function lesserMerit(name: string): Pick<MeritFlaw, "name" | "summary" | "excludes"> | undefined {
    const lesser = GRANT_UPGRADES[name]?.[0]
    const merit = essentialMeritsAndFlaws.flatMap((category) => category.merits).find((m) => m.name === lesser)
    return merit && { name: merit.name, summary: merit.summary, excludes: merit.excludes }
}

/** The sheet as it stood before purchases of these kinds. The list is kept. */
export function withoutCcPurchases(
    character: Character,
    kinds: PurchaseKind[] = ALL_KINDS
): Character {
    const result = { ...character }
    // Newest first, so a twice-raised background unwinds to its original rating.
    for (const p of [...(character.cc_xp_purchases ?? [])].reverse()) {
        if (!kinds.includes(p.kind)) continue
        if (p.kind === "discipline") {
            result.disciplines = result.disciplines.filter((x) => x.name !== p.name)
        } else if (p.kind === "specialty") {
            result.skillSpecialties = result.skillSpecialties.filter(
                (s) => !(s.skill === p.skill && s.name === p.name)
            )
        } else if (p.kind === "ritual") {
            result.rituals = result.rituals.filter((r) => r.name !== p.name)
        } else if (p.kind === "ceremony") {
            result.ceremonies = (result.ceremonies ?? []).filter((c) => c.name !== p.name)
        } else {
            const key = p.kind === "background" ? "backgrounds" : "merits"
            const from = p.from ?? 0
            // A Stunning bought from a rating of its own was Beautiful: it has no lower one.
            const lesser = from > 0 ? lesserMerit(p.name) : undefined
            result[key] = (result[key] ?? [])
                .map((m) => (m.name === p.name ? { ...m, ...lesser, level: from } : m))
                .filter((m) => m.level > 0)
        }
    }
    return result
}

function replay(base: Character): { character: Character; rows: PurchaseRow[] } {
    const ledger = XP_AGES.has(base.age_category ?? "") ? (base.cc_xp_purchases ?? []) : []
    // The list grows as purchases are accepted, so one that is dropped cannot
    // use up the Trade Among Equals pick.
    let character: Character = { ...base, cc_xp_purchases: [] }
    const rows: PurchaseRow[] = []
    const accept = (bought: Bought) => {
        rows.push({ purchase: bought.purchase, cost: bought.cost })
        character = { ...bought.character, cc_xp_purchases: rows.map((r) => r.purchase) }
    }
    // A Ceremony whose prerequisite is a power bought later in the list (the list is
    // replayed after a Mystic of the Void pick changes, and the Ceremony then rested on
    // the pick) is tried again once the rest are in. Only Ceremonies wait: buyOne still
    // judges them against the final state, so one with a prerequisite nobody holds is
    // dropped as before, and everything else is judged where it stands.
    let waiting: CcXpPurchase[] = []
    for (const p of ledger) {
        const bought = buyOne(character, p)
        if (bought) accept(bought)
        else if (p.kind === "ceremony") waiting.push(p)
    }
    for (let progress = true; progress && waiting.length > 0; ) {
        progress = false
        const still: CcXpPurchase[] = []
        for (const p of waiting) {
            const bought = buyOne(character, p)
            if (bought) {
                accept(bought)
                progress = true
            } else still.push(p)
        }
        waiting = still
    }
    return { character, rows }
}

export type PurchaseRow = { purchase: CcXpPurchase; cost: number }

/** Replay the list over a sheet without purchases, dropping what no longer fits. */
export function applyCcPurchases(base: Character): Character {
    const { character } = replay(base)
    if ((base.cc_xp_purchases ?? []).length === 0) return character
    return withDerivedStats(character)
}

/** Health and willpower follow stamina, resolve, composure and Resilience. */
export function withDerivedStats(character: Character): Character {
    const copy = { ...character }
    updateHealthAndWillpowerAndBloodPotencyAndHumanity(copy)
    return { ...character, maxHealth: copy.maxHealth, willpower: copy.willpower }
}

/** Re-check every purchase after something they depend on changed. */
export const revalidateCcPurchases = (character: Character): Character =>
    applyCcPurchases(withoutCcPurchases(character))

export const addCcPurchase = (character: Character, purchase: CcXpPurchase): Character =>
    applyCcPurchases({
        ...withoutCcPurchases(character),
        cc_xp_purchases: [...(character.cc_xp_purchases ?? []), purchase],
    })

/**
 * Change what a purchased merit was bought for (a language, say) (#482). The
 * answer is one: it goes on the sheet's entry and on every purchase of that
 * item, so they never differ (the server refuses a submission where they do).
 */
export const setCcPurchaseDetail = (character: Character, index: number, detail: string): Character => {
    const name = (character.cc_xp_purchases ?? [])[index]?.name
    const base = withoutCcPurchases(character)
    const withDetail = (list: MeritFlaw[]) => list.map((m) => (m.name === name ? { ...m, detail } : m))
    return applyCcPurchases({
        ...base,
        merits: withDetail(base.merits ?? []),
        backgrounds: withDetail(base.backgrounds ?? []),
        cc_xp_purchases: (character.cc_xp_purchases ?? []).map((p) =>
            p.name === name && (p.kind === "merit" || p.kind === "background") ? { ...p, detail } : p
        ),
    })
}

/**
 * Change the Oblivion powers Mystic of the Void names (#481). The choice is one:
 * it goes on the sheet's entry and on every purchase of the merit, so they never
 * differ (the server refuses a submission where they do).
 */
export const setCcPurchasePowers = (character: Character, powers: string[]): Character => {
    const base = withoutCcPurchases(character)
    const withPowers = (list: MeritFlaw[]) =>
        list.map((m) => (isMysticOfTheVoid(m.name) ? { ...m, powers } : m))
    return applyCcPurchases({
        ...base,
        merits: withPowers(base.merits ?? []),
        cc_xp_purchases: (character.cc_xp_purchases ?? []).map((p) =>
            isMysticOfTheVoid(p.name) && p.kind === "merit" ? { ...p, powers } : p
        ),
    })
}

/** Undo one purchase, and any that only stood because of it. */
export const removeCcPurchase = (character: Character, index: number): Character =>
    withDerivedStats(
        applyCcPurchases({
            ...withoutCcPurchases(character),
            cc_xp_purchases: (character.cc_xp_purchases ?? []).filter((_, i) => i !== index),
        })
    )

/**
 * Forget purchases whose item is no longer on the sheet. For the Storyteller's
 * sheet editor, which deletes items directly: otherwise the next replay would
 * put back what the Storyteller took off.
 */
export function forgetMissingPurchases(character: Character): Character {
    const onSheet = (p: CcXpPurchase): boolean => {
        if (p.kind === "discipline") return character.disciplines.some((x) => x.name === p.name)
        if (p.kind === "specialty") {
            return character.skillSpecialties.some((s) => s.skill === p.skill && s.name === p.name)
        }
        if (p.kind === "ritual") return character.rituals.some((r) => r.name === p.name)
        if (p.kind === "ceremony") return (character.ceremonies ?? []).some((c) => c.name === p.name)
        // A Beautiful raised to Stunning is on the sheet as that.
        return [p.name, ...Object.keys(GRANT_UPGRADES).filter((greater) => GRANT_UPGRADES[greater].includes(p.name))]
            .some((name) => sheetLevel(character, name) > 0)
    }
    return { ...character, cc_xp_purchases: (character.cc_xp_purchases ?? []).filter(onSheet) }
}

export const ccPurchaseRows = (character: Character): PurchaseRow[] =>
    (character.cc_xp_purchases ?? []).length === 0 ? [] : replay(withoutCcPurchases(character)).rows

export const ccPurchasesSpent = (character: Character): number =>
    ccPurchaseRows(character).reduce((sum, row) => sum + row.cost, 0)

/**
 * What an earlier step should see, and how to save what it returns.
 *
 * Rituals and Ceremonies keep bought Disciplines in view: Blood Sorcery bought
 * with XP is a legitimate reason to be on that step.
 */
export function earlierStepView(stepId: string, character: Character) {
    const hidden: PurchaseKind[] =
        stepId === "rituals" || stepId === "ceremonies" ? ["ritual", "ceremony"] : ALL_KINDS
    const stillApplied = ALL_KINDS.filter((k) => !hidden.includes(k))
    return {
        view: withoutCcPurchases(character, hidden),
        save: (saved: Character): Character => {
            const base = withoutCcPurchases(saved, stillApplied)
            // These steps start from scratch, so raises measured against the old
            // ratings mean nothing. Starting XP captures a new baseline.
            if (stepId === "attributes") base.cc_base_attributes = undefined
            if (stepId === "skills") base.cc_base_skills = undefined
            return applyCcPurchases(base)
        },
    }
}
