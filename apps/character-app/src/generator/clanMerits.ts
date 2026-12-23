import { Character, MeritFlaw } from "~/data/Character"
import { getLoresheetById, LORESHEETS } from "~/data/Loresheets"
import { legacyLoresheetDot } from "~/data/legacyLoresheetNames"
import { loresheetMeritNames } from "~/data/loresheetEffects"
import { isThinbloodFlaw, isThinbloodMerit, loresheets } from "~/data/MeritsAndFlaws"
import { ClanName } from "~/data/NameSchemas"
import { ccLoresheetSpent } from "./ccXp"

type LoresheetPurchase = NonNullable<Character["loresheet_purchases"]>[number]

const meritsWithoutInvalidLoreSheets = (newClan: ClanName, character: Character): MeritFlaw[] => {
    const loresheetMerits = loresheets.flatMap((loresheet) =>
        loresheet.merits.map((lsMerit) => ({ loresheet, meritName: lsMerit.name }))
    )
    return character.merits.filter((m) => {
        const loresheetMerit = loresheetMerits.find((lsMerit) => m.name === lsMerit.meritName)
        return (
            !loresheetMerit ||
            loresheetMerit.loresheet.requirementFunctions.every((fun) =>
                fun({ ...character, clan: newClan })
            )
        )
    })
}

/** Loresheet dots another clan's members cannot take, by id and by merit name. */
const closedLoresheetDots = (clan: ClanName) => {
    const allows = (restriction?: string[]) => !restriction?.length || restriction.includes(clan)
    return LORESHEETS.flatMap((sheet) =>
        sheet.dots
            .filter((dot) => !allows(sheet.clanRestriction) || !allows(dot.clanRestriction))
            .map((dot) => ({
                id: sheet.id,
                dot: dot.dot,
                // How the Freebies step stores a loresheet dot, including names from before a rename.
                merits: loresheetMeritNames(sheet, dot),
            }))
    )
}

/** The Starting XP loresheets this character could keep as a member of `clan`. */
export const loresheetPurchasesForClan = (clan: ClanName, character: Character) => {
    const closed = closedLoresheetDots(clan)
    return (character.loresheet_purchases ?? []).filter(
        (p) => !closed.some((c) => c.id === p.loresheet_id && c.dot === p.dot)
    )
}

/**
 * Whether a merit is a Freebies loresheet dot `clan` cannot take. A merit
 * naming its sheet and dot (#479) is judged by them, so a renamed sheet still
 * counts; an older one by its "Sheet: Dot" name, or by the older list's bare
 * dot name, judged by the current sheet's limits as staff review does.
 */
const isClosedLoresheetMerit = (clan: ClanName, m: MeritFlaw) => {
    const closed = closedLoresheetDots(clan)
    if (m.loresheet_id !== undefined) return closed.some((c) => c.id === m.loresheet_id && c.dot === m.loresheet_dot)
    if (closed.some((c) => c.merits.includes(m.name))) return true
    const legacy = legacyLoresheetDot(LORESHEETS, m.name)
    return legacy !== undefined && closed.some((c) => c.id === legacy.id && c.dot === legacy.dot)
}

/** The merits this character could keep as a member of `clan` ("" for none). */
export const meritsForClan = (clan: ClanName, character: Character): MeritFlaw[] => {
    const merits = meritsWithoutInvalidLoreSheets(clan, character).filter(
        (m) => !isClosedLoresheetMerit(clan, m)
    )
    return clan === "Thin-blood" ? merits : merits.filter((m) => !isThinbloodMerit(m.name))
}

export const flawsForClan = (clan: ClanName, character: Character): MeritFlaw[] =>
    clan === "Thin-blood"
        ? character.flaws
        : character.flaws.filter((f) => !isThinbloodFlaw(f.name))

/**
 * Every name a loresheet dot is stored under in `merits`: "Sheet: Dot" from the
 * Freebies step, and the bare dot names of the older loresheet list.
 */
const storedLoresheetMeritNames = new Set([
    ...LORESHEETS.flatMap((sheet) => sheet.dots.flatMap((dot) => loresheetMeritNames(sheet, dot))),
    ...loresheets.flatMap((sheet) => sheet.merits.map((m) => m.name)),
])

/** A loresheet dot stored in `merits`: tagged with its sheet, or known by name. */
const isLoresheetMerit = (m: MeritFlaw) => m.loresheet_id !== undefined || storedLoresheetMeritNames.has(m.name)

export type ClanChange = {
    merits: MeritFlaw[]
    flaws: MeritFlaw[]
    loresheet_purchases: LoresheetPurchase[]
    /** Freebies loresheet dots the new clan cannot take. */
    removedLoresheetMerits: MeritFlaw[]
    /** Any other merit dropped, such as a Thin-blood merit. */
    removedOtherMerits: MeritFlaw[]
    /** Starting XP loresheet dots the new clan cannot take. */
    removedPurchases: LoresheetPurchase[]
    /** Advantage points the removed loresheet merits were using. */
    freedAdvantagePoints: number
    /** Starting XP the removed loresheet purchases cost, by ccLoresheetSpent. */
    freedStartingXp: number
}

/**
 * What picking `clan` leaves of this character's merits, flaws and Starting XP
 * loresheets, and what it removed.
 *
 * Picking the clan the character already has removes nothing. A draft saved
 * before these checks can hold dots its own clan cannot take; dropping them on
 * a re-click would refund them with a notice about a clan change that did not
 * happen, and only from one of the two lists. Staff review flags them instead.
 */
export const clanChange = (clan: ClanName, character: Character): ClanChange => {
    const purchases = character.loresheet_purchases ?? []
    const flaws = flawsForClan(clan, character)
    if (clan === character.clan) {
        return {
            merits: character.merits,
            flaws,
            loresheet_purchases: purchases,
            removedLoresheetMerits: [],
            removedOtherMerits: [],
            removedPurchases: [],
            freedAdvantagePoints: 0,
            freedStartingXp: 0,
        }
    }
    const merits = meritsForClan(clan, character)
    const keptPurchases = loresheetPurchasesForClan(clan, character)
    const removedMerits = character.merits.filter((m) => !merits.includes(m))
    const removedLoresheetMerits = removedMerits.filter(isLoresheetMerit)
    return {
        merits,
        flaws,
        loresheet_purchases: keptPurchases,
        removedLoresheetMerits,
        removedOtherMerits: removedMerits.filter((m) => !isLoresheetMerit(m)),
        removedPurchases: purchases.filter((p) => !keptPurchases.includes(p)),
        freedAdvantagePoints: removedLoresheetMerits.reduce((sum, m) => sum + m.level, 0),
        freedStartingXp:
            ccLoresheetSpent(character) -
            ccLoresheetSpent({ ...character, loresheet_purchases: keptPurchases }),
    }
}

/** "Hesha Ruhadze •••• Blood Cult", for telling a player what was removed. */
export const describeLoresheetPurchase = (p: LoresheetPurchase): string => {
    const sheet = getLoresheetById(p.loresheet_id)
    const dot = sheet?.dots.find((d) => d.dot === p.dot)
    const label = `${sheet?.name ?? p.loresheet_id} ${"•".repeat(p.dot)}`
    return dot ? `${label} ${dot.name}` : label
}
