import { countsTowardRating, disciplines } from "./Disciplines"
import type { Character } from "./Character"
import { cleanTextDetail } from "./MeritFlawDetail"

/**
 * Mystic of the Void (#481). Book text (owner-supplied):
 *
 *   • or •• Mystic of the Void: Choose one Oblivion Power you do not know with a
 *   level equal to or less than your current dots in Oblivion. You count as
 *   knowing that Power for the purpose of prerequisites to learning Oblivion
 *   Ceremonies. If you later learn a Power chosen for this Merit, you may select
 *   a new Power to replace it from among those you do not know. Hecata and
 *   Lasombra characters may select this merit at the two-dot level and choose
 *   three Oblivion Powers in lieu of one.
 *
 * The chosen powers are stored by name in `powers` on the merit's entry. The web
 * app (apps/web/app/cc_mystic_of_the_void.py) applies the same rules at submit;
 * a test keeps its table of Oblivion powers equal to Disciplines.ts. Replacing a
 * power after approval is the Storyteller's, by editing the sheet.
 */
export const MYSTIC_OF_THE_VOID = "Mystic of the Void"

/** The clans that may take the two-dot level. */
export const MYSTIC_TWO_DOT_CLANS: readonly string[] = ["Hecata", "Lasombra"]

/** Powers chosen at each rating the clan may take. */
export const MYSTIC_POWERS_ONE_DOT = 1
export const MYSTIC_POWERS_TWO_DOTS = 3

export const MYSTIC_TWO_DOT_REASON = "Two dots is for Hecata and Lasombra only"
export const MYSTIC_NO_OBLIVION_REASON =
    "No Oblivion dots, so no power can be chosen. You may still take it; staff will check it."
/** Chosen powers staff are told about (owner ruling): allowed, never refused. */
export const MYSTIC_STAFF_CHECK_POWERS: Record<string, string> = { "Umbrous Clutch": "Sabbat-restricted" }

type MysticSheet = Pick<Character, "clan" | "disciplines"> & { merits?: Character["merits"] }

export const isMysticOfTheVoid = (name: unknown): boolean => name === MYSTIC_OF_THE_VOID

// Case-insensitive and trimmed, as the web app reads the clan (the sheet is client-authored).
export const mysticClanMayTakeTwo = (clan: string): boolean =>
    typeof clan === "string" && MYSTIC_TWO_DOT_CLANS.some((c) => c.toLowerCase() === clan.trim().toLowerCase())

/** Why a rating is not open to this clan, or null. */
export const mysticLevelProblem = (clan: string, level: number): string | null =>
    level === 2 && !mysticClanMayTakeTwo(clan) ? MYSTIC_TWO_DOT_REASON : null

/** How many powers the merit names at a rating for a clan: 0 for a rating the clan may not take. */
export const mysticPowerCount = (level: number, clan: string): number => {
    if (level === 1) return MYSTIC_POWERS_ONE_DOT
    if (level === 2 && mysticClanMayTakeTwo(clan)) return MYSTIC_POWERS_TWO_DOTS
    return 0
}

/** Every Oblivion power the creator knows, with its level. */
export const oblivionPowerLevels = (): Map<string, number> =>
    new Map((disciplines.oblivion?.powers ?? []).map((p) => [p.name, p.level]))

/** Current dots in Oblivion: the Oblivion powers held (as ccPurchases.disciplineRating counts them). */
export const oblivionDots = (character: Pick<Character, "disciplines">): number =>
    character.disciplines.filter((p) => p.discipline === "oblivion" && countsTowardRating(p)).length

const knowsPower = (character: Pick<Character, "disciplines">, name: string): boolean =>
    character.disciplines.some((p) => p.discipline === "oblivion" && p.name === name)

/** Oblivion powers the character could choose now: not known, level at or under their Oblivion dots. */
export const eligibleMysticPowers = (character: Pick<Character, "disciplines">): { name: string; level: number }[] => {
    const dots = oblivionDots(character)
    return [...oblivionPowerLevels()]
        .filter(([name, level]) => level <= dots && !knowsPower(character, name))
        .map(([name, level]) => ({ name, level }))
}

/** The entry on the sheet. The sheet is client-authored, so nothing about it is trusted. */
export const mysticEntry = (character: { merits?: Character["merits"] }) =>
    (character.merits ?? []).find((m) => isMysticOfTheVoid(m?.name))

/** What `powers` holds: a non-list is nothing chosen; anything in a list is kept to be judged. */
export const mysticPicks = (entry: { powers?: unknown } | undefined): unknown[] =>
    entry && Array.isArray(entry.powers) ? entry.powers : []

/** Why one pick cannot stand, or null. `earlier` are the picks before it in the list. */
export const mysticPickProblem = (character: MysticSheet, pick: unknown, earlier: unknown[] = []): string | null => {
    if (typeof pick !== "string") return "A chosen power is not a power name"
    const level = oblivionPowerLevels().get(pick)
    if (level === undefined) return `${pick} is not an Oblivion power`
    if (earlier.includes(pick)) return `${pick} is chosen twice`
    if (knowsPower(character, pick)) return `You already know ${pick}`
    if (level > oblivionDots(character)) {
        return `${pick} is level ${level} and you have ${oblivionDots(character)} dot${oblivionDots(character) === 1 ? "" : "s"} of Oblivion`
    }
    return null
}

/**
 * What is wrong with the merit as the sheet stands; [] when fine or not taken.
 * A power the player has since learned (or can no longer reach after a clan or
 * Discipline change) is a problem, so it has to be chosen again.
 */
export const mysticProblems = (character: MysticSheet): string[] => {
    const entry = mysticEntry(character)
    if (!entry) return []
    const problems: string[] = []
    const name = MYSTIC_OF_THE_VOID
    const levelProblem = Number.isInteger(entry.level) && entry.level >= 1 && entry.level <= 2
        ? mysticLevelProblem(character.clan, entry.level)
        : `${name} is a one or two dot merit`
    if (levelProblem) problems.push(`${name}: ${levelProblem}.`)
    const need = mysticPowerCount(entry.level, character.clan)
    const picks = mysticPicks(entry)
    // With no Oblivion dots nothing can be chosen, and the merit is allowed (staff are
    // told, owner ruling): the count rule applies once there is a dot to choose from.
    if (need > 0 && oblivionDots(character) > 0 && picks.length !== need) {
        problems.push(
            `${name} at ${entry.level} dot${entry.level === 1 ? "" : "s"} needs exactly ${need} Oblivion power${need === 1 ? "" : "s"} chosen (you have ${picks.length}).`
        )
    }
    picks.forEach((pick, i) => {
        const problem = mysticPickProblem(character, pick, picks.slice(0, i))
        if (problem) problems.push(`${name}: ${problem}.`)
    })
    return problems
}

/**
 * The powers the merit makes count as known for Oblivion Ceremony
 * prerequisites: the distinct chosen Oblivion powers the character could
 * choose, up to the number the rating and clan allow. A power already known
 * counts through the Discipline itself.
 */
export const mysticKnownPowers = (character: MysticSheet): string[] => {
    const entry = mysticEntry(character)
    if (!entry) return []
    const room = mysticPowerCount(entry.level, character.clan)
    const out: string[] = []
    for (const pick of mysticPicks(entry)) {
        if (out.length >= room) break
        if (typeof pick === "string" && !out.includes(pick) && mysticPickProblem(character, pick) === null) out.push(pick)
    }
    return out
}

/**
 * The merits as the whole sheet will hold them, for judging the merit from an
 * earlier step. Freebies sees the rating before Starting XP raised it, but the
 * powers are one choice kept for the final rating (setCcPurchasePowers), so a
 * one-dot Freebies entry raised to two dots with XP is judged, and picked, at two.
 */
export const withFinalMysticLevel = <T extends { name: string; level: number }>(
    merits: T[],
    finalLevel: number | undefined
): T[] =>
    finalLevel === undefined
        ? merits
        : merits.map((m) => (isMysticOfTheVoid(m.name) ? { ...m, level: Math.max(m.level, finalLevel) } : m))

// A surrogate pair (a real emoji) is kept; any other surrogate code unit is lone and becomes
// U+FFFD. No lookbehind and no toWellFormed: both need Safari 16.4.
const SURROGATE_OR_PAIR = /([\ud800-\udbff][\udc00-\udfff])|[\ud800-\udfff]/g
const scrubLoneSurrogates = (text: string): string => text.replace(SURROGATE_OR_PAIR, (m, pair) => pair ?? "\ufffd")

/**
 * The chosen powers as the PDF lists them beside the merit (#545): each name cleaned like
 * any displayed free text, with a lone surrogate (a draft stored before the server refused
 * them) replaced by U+FFFD as the server's pages do (#570), and anything that is not a
 * non-blank string left out (the sheets and the wiki show those as "(not a power name)").
 * The sheet is client-authored, so nothing about it is trusted.
 */
export const mysticPickLabels = (entry: { powers?: unknown } | undefined): string[] =>
    mysticPicks(entry)
        .map((pick) => (typeof pick === "string" ? scrubLoneSurrogates(cleanTextDetail(pick)) : ""))
        .filter((label) => label !== "")
