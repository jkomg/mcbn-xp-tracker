/**
 * Loresheet grants for a character, against the canonical LORESHEETS (#479).
 * The rules and the maths are in loresheetEffects.ts; this module binds them
 * to the data and folds the grants into what the creator shows and sends.
 */
import type { Character, MeritFlaw } from "./Character"
import { LORESHEETS } from "./Loresheets"
import {
    LoresheetGrant,
    loresheetEffects,
    loresheetMeritNames,
    OpenLoresheetChoice,
    pickedLoresheetDots,
} from "./loresheetEffects"
import { getAllKnownMeritsAndFlaws } from "./MeritsAndFlaws"
import { listsWithPredatorTypeGrants } from "./predatorTypeGrants"
import type { Specialty } from "./Specialties"
import type { SkillsKey } from "./Skills"

type EffectsInput = Pick<Character, "merits" | "loresheet_purchases" | "loresheet_choices">

export const characterLoresheetEffects = (
    character: EffectsInput
): { grants: LoresheetGrant[]; open: OpenLoresheetChoice[] } => loresheetEffects(character, LORESHEETS)

export const characterLoresheetDots = (character: Pick<Character, "merits" | "loresheet_purchases">) =>
    pickedLoresheetDots(character, LORESHEETS)

/** Draft payload for the server: the character plus its loresheet grants and open choices. */
/**
 * Freebies loresheet merits saved before they carried their sheet and dot get
 * them from their name on the next save, so the web app can place them even
 * if a sheet is later renamed.
 */
const tagLoresheetMerits = (merits: MeritFlaw[]): MeritFlaw[] =>
    merits.map((merit) => {
        if (merit.loresheet_id !== undefined || merit.type !== "merit") return merit
        const matches = LORESHEETS.flatMap((loresheet) =>
            loresheet.dots
                .filter((d) => loresheetMeritNames(loresheet, d).includes(merit.name))
                .map((dot) => ({ loresheet, dot }))
        )
        // Two sheets can share a dot's full name (The Book of Nod). The
        // Freebies step saved the dot's text as the summary, which can tell
        // them apart; if it can't, the merit stays untagged rather than guess.
        const narrowed = matches.length > 1 ? matches.filter((m) => m.dot.description === merit.summary) : matches
        if (narrowed.length !== 1) return merit
        const [{ loresheet, dot }] = narrowed
        return { ...merit, loresheet_id: loresheet.id, loresheet_dot: dot.dot }
    })

export const withLoresheetGrants = <T>(characterData: T): T => {
    if (!characterData || typeof characterData !== "object") return characterData
    const character = characterData as unknown as Character
    if (!Array.isArray(character.merits)) return characterData
    const { grants, open } = characterLoresheetEffects(character)
    return {
        ...characterData,
        merits: tagLoresheetMerits(character.merits),
        loresheet_grants: grants,
        loresheet_open_choices: open.map((choice) => choice.label),
    }
}

/** Specialties loresheet dots grant. */
/** A loresheet specialty; `outsideLimit` when its sheet says it doesn't take a slot. */
export type LoresheetSpecialty = Specialty & { outsideLimit?: boolean }

export const loresheetSpecialties = (character: EffectsInput): LoresheetSpecialty[] =>
    characterLoresheetEffects(character)
        .grants.filter((grant) => grant.kind === "specialty" && grant.skill)
        .map((grant) => ({
            skill: grant.skill as SkillsKey,
            name: grant.name,
            ...(grant.outside_limit ? { outsideLimit: true } : {}),
        }))

let knownMeritsAndFlaws: Map<string, { excludes: string[] }> | undefined

/** What a merit or flaw excludes, by name, from the creator's merit lists. */
export const excludesOf = (name: string): string[] => {
    knownMeritsAndFlaws ??= getAllKnownMeritsAndFlaws()
    return knownMeritsAndFlaws.get(name)?.excludes ?? []
}

/**
 * A merit a loresheet grants that takes the place of a lesser one of the same
 * kind: a character with Beautiful who gains Stunning from a loresheet keeps
 * paying for Beautiful (its dots count toward Stunning, no refund) and the
 * sheet shows Stunning only (owner ruling, 2026-12-20). The lesser one stays
 * in the saved merits so its cost still counts; displays hide it.
 */
export const GRANT_UPGRADES: Readonly<Record<string, readonly string[]>> = { Stunning: ["Beautiful"] }

/**
 * Names a greater merit has replaced, for displays to hide. Starting XP and XP
 * requests upgrade the same way: the Stunning they buy takes Beautiful's place
 * (ruling of 2027-01-01), which for a Siren's Beautiful only a display can do.
 */
export const supersededByGrants = (granted: readonly { name: string }[]): Set<string> =>
    new Set(granted.flatMap((g) => GRANT_UPGRADES[g.name] ?? []))

const grantSummary = (grant: LoresheetGrant) =>
    `From ${grant.loresheet} • ${grant.dot_name}${grant.note ? ` (${grant.note})` : ""}`

/** The backgrounds, merits and flaws loresheet dots grant, as sheet entries. */
/** A sheet entry for display, with where it came from when a loresheet granted it. */
export type GrantedMeritFlaw = MeritFlaw & { source?: string; grant_id?: string }

export type GrantedLists = { backgrounds: GrantedMeritFlaw[]; merits: GrantedMeritFlaw[]; flaws: GrantedMeritFlaw[] }

/**
 * Each grant with its id, as background_owners.loresheet_ids has it: a dot that gives two of
 * one name ends the second's in ":2".
 */
export const withGrantIds = <G extends { loresheet_id: string; dot: number; name: string }>(grants: G[]) => {
    const seen: Record<string, number> = {}
    return grants.map((grant) => {
        const id = `loresheet:${grant.loresheet_id}:${grant.dot}:${grant.name.trim().toLowerCase()}`
        seen[id] = (seen[id] ?? 0) + 1
        return { grant, id: seen[id] === 1 ? id : `${id}:${seen[id]}` }
    })
}

export const loresheetGrantLists = (character: EffectsInput & Pick<Character, "lost_grants">): GrantedLists => {
    const lists: GrantedLists = { backgrounds: [], merits: [], flaws: [] }
    for (const { grant, id } of withGrantIds(characterLoresheetEffects(character).grants)) {
        if (grant.kind !== "background" && grant.kind !== "merit" && grant.kind !== "flaw") continue
        // Staff took it off (background_owners.py records it by this id).
        if (character.lost_grants?.includes(id)) continue
        const entry: GrantedMeritFlaw = {
            name: grant.name,
            level: grant.level,
            summary: grantSummary(grant),
            // A granted Stunning excludes Beautiful like a bought one (loresheetClashes.ts).
            excludes: grant.kind === "background" ? [] : excludesOf(grant.name),
            type: grant.kind === "flaw" ? "flaw" : "merit",
            grant_id: id,
            source: `${grant.loresheet} • ${grant.dot_name}${grant.by_hand ? " (staff add by hand)" : ""}`,
        }
        const list = grant.kind === "flaw" ? lists.flaws : grant.kind === "background" ? lists.backgrounds : lists.merits
        list.push(entry)
    }
    return lists
}

/**
 * The sheet's backgrounds, merits and flaws with predator-type and loresheet
 * grants folded in, for display. Loresheet grants are listed as their own
 * entries (an Allies group from a loresheet is not the Allies the player
 * bought), with where they came from in the summary.
 */
export const listsWithGrants = (
    character: Pick<
        Character,
        "predatorType" | "age_category" | "backgrounds" | "merits" | "flaws" | "loresheet_purchases" | "loresheet_choices" | "lost_grants"
    >
): GrantedLists => {
    const lists = listsWithPredatorTypeGrants(character)
    const granted = loresheetGrantLists(character)
    const replaced = supersededByGrants([...lists.merits, ...granted.merits])
    return {
        backgrounds: [...lists.backgrounds, ...granted.backgrounds],
        merits: [...lists.merits.filter((m) => !replaced.has(m.name)), ...granted.merits],
        flaws: [...lists.flaws, ...granted.flaws],
    }
}
