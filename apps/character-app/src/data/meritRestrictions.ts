/**
 * Staff restrictions on merits and flaws at character creation (#485).
 *
 * Three kinds, set per item by name in CC Admin:
 *  - `ban`: not selectable; the server refuses a submission holding it.
 *  - `cap`: at most `cap` dots chosen; the server refuses a submission over it.
 *  - `flag`: allowed, shown to staff on the draft review page.
 *
 * A ban and a cap bound what the player CHOOSES: Freebies, Starting XP
 * purchases and predator-type picks. What a predator type or loresheet dot
 * grants outright is the rules' doing, so it is exempt (it counts for nothing
 * here, and a granted item is never offered for purchase again anyway).
 *
 * The defaults (packages/rules/merit_restrictions.json: Object of Power capped
 * at 2, every Cult item flagged) apply from the start and until the server
 * answers, so a failed request never lifts a cap. The server's answer is what
 * is in force (defaults with staff's changes over them) and replaces them.
 * apps/web/app/cc_merit_restrictions.py is the same check, server-side.
 */
import defaultRules from "~rules/merit_restrictions.json"
import type { Character } from "./Character"
import type { SelectableMeritsAndFlaws } from "./PredatorType"

export type MeritRestrictionKind = "ban" | "cap" | "flag"

export type MeritRestriction = {
    kind: MeritRestrictionKind
    /** Only for `cap`: the most dots a player may choose. */
    cap?: number
    reason: string
}

/** Rules in force, keyed by `restrictionKey(name)`. */
export type MeritRestrictions = Record<string, MeritRestriction>

/** Names compare trimmed, whitespace collapsed, case-insensitive (as the server does). */
export const restrictionKey = (name: string): string => name.trim().replace(/\s+/g, " ").toLowerCase()

/** What a ban says when staff gave no reason. */
export const DEFAULT_BAN_REASON = "Staff do not allow this at character creation."

const isWholeCap = (n: unknown): n is number => typeof n === "number" && Number.isInteger(n) && n >= 1

export const DEFAULT_MERIT_RESTRICTIONS: MeritRestrictions = Object.fromEntries(
    defaultRules.defaults.flatMap((group) =>
        group.names.map((name) => [
            restrictionKey(name),
            {
                kind: group.kind as MeritRestrictionKind,
                ...("cap" in group ? { cap: (group as { cap: number }).cap } : {}),
                reason: group.reason,
            },
        ])
    )
)

/**
 * The rules from GET /api/cc/restrictions' `merits`. An answer without `merits`
 * (an older server) leaves the defaults; entries that are malformed are skipped
 * rather than guessed at.
 */
export const parseMeritRestrictions = (response: unknown): MeritRestrictions => {
    const merits = (response as { merits?: unknown } | null | undefined)?.merits
    if (merits === undefined) return DEFAULT_MERIT_RESTRICTIONS
    if (!merits || typeof merits !== "object" || Array.isArray(merits)) return {}
    const rules: MeritRestrictions = {}
    for (const [name, raw] of Object.entries(merits as Record<string, unknown>)) {
        const entry = raw as { kind?: unknown; cap?: unknown; reason?: unknown } | null
        const reason = typeof entry?.reason === "string" ? entry.reason : ""
        if (entry?.kind === "ban" || entry?.kind === "flag") {
            rules[restrictionKey(name)] = { kind: entry.kind, reason }
        } else if (entry?.kind === "cap" && isWholeCap(entry.cap)) {
            rules[restrictionKey(name)] = { kind: "cap", cap: entry.cap, reason }
        }
    }
    return rules
}

export const restrictionFor = (rules: MeritRestrictions, name: string): MeritRestriction | undefined =>
    rules[restrictionKey(name)]

export const isBanned = (rules: MeritRestrictions, name: string): boolean =>
    restrictionFor(rules, name)?.kind === "ban"

/** The most dots a player may choose of this item, or null if uncapped. */
export const capFor = (rules: MeritRestrictions, name: string): number | null => {
    const rule = restrictionFor(rules, name)
    return rule?.kind === "cap" && rule.cap !== undefined ? rule.cap : null
}

export const isFlagged = (rules: MeritRestrictions, name: string): boolean =>
    restrictionFor(rules, name)?.kind === "flag"

/** Why a player can't take this now, or null: banned, or a rating over its cap. */
export const restrictionBlock = (rules: MeritRestrictions, name: string, rating = 0): string | null => {
    const rule = restrictionFor(rules, name)
    if (!rule) return null
    if (rule.kind === "ban") return `Not allowed at character creation. ${rule.reason || DEFAULT_BAN_REASON}`
    if (rule.kind === "cap" && rule.cap !== undefined && rating > rule.cap) {
        return `Limited to ${rule.cap} dot${rule.cap === 1 ? "" : "s"} at character creation.${rule.reason ? ` ${rule.reason}` : ""}`
    }
    return null
}


/** A short note to show under an item staff restrict, or null when nothing applies to it. */
export const restrictionNote = (rules: MeritRestrictions, name: string): string | null => {
    const rule = restrictionFor(rules, name)
    if (!rule) return null
    if (rule.kind === "ban") return `Not allowed at character creation. ${rule.reason || DEFAULT_BAN_REASON}`
    if (rule.kind === "cap" && rule.cap !== undefined) {
        return `Limited to ${rule.cap} dot${rule.cap === 1 ? "" : "s"} at character creation.${rule.reason ? ` ${rule.reason}` : ""}`
    }
    return "Staff will review this when they look at your character."
}

type Chosen = { name: string; level: number | null }

type ChosenInput = Partial<Pick<Character, "backgrounds" | "merits" | "flaws" | "cc_xp_purchases">> & {
    predatorType?: Pick<Character["predatorType"], "pickedMeritsAndFlaws">
}

/** What the player chose, as the server counts it (cc_merit_restrictions._chosen). */
const chosen = (character: ChosenInput): Chosen[] => [
    ...[
        ...(character.backgrounds ?? []),
        ...(character.merits ?? []),
        ...(character.flaws ?? []),
        ...(character.predatorType?.pickedMeritsAndFlaws ?? []),
    ].map((m) => ({ name: m.name, level: m.level })),
    ...(character.cc_xp_purchases ?? [])
        .filter((p) => p.kind === "merit" || p.kind === "background")
        .map((p) => ({ name: p.name, level: (p.dots ?? 0) + (p.from ?? 0) })),
]

/**
 * One line per chosen item that breaks a ban or cap; empty when fine. Mirrors
 * the server, which refuses the submission with the same lines.
 */
export const meritRestrictionProblems = (character: ChosenInput, rules: MeritRestrictions): string[] => {
    const problems: string[] = []
    for (const { name, level } of chosen(character)) {
        const rule = restrictionFor(rules, name)
        if (!rule) continue
        let line: string | null = null
        if (rule.kind === "ban") line = `${name} is not allowed at character creation. ${rule.reason || DEFAULT_BAN_REASON}`
        else if (rule.kind === "cap" && rule.cap !== undefined && (level ?? Infinity) > rule.cap) {
            line = `${name} is limited to ${rule.cap} dot${rule.cap === 1 ? "" : "s"} at character creation, and you have ${level}.${rule.reason ? ` ${rule.reason}` : ""}`
        }
        if (line && !problems.includes(line)) problems.push(line)
    }
    return problems
}

/** Names of chosen items staff flagged, for a note on the final step. */
export const flaggedChoices = (character: ChosenInput, rules: MeritRestrictions): string[] => {
    const names: string[] = []
    for (const { name } of chosen(character)) {
        if (isFlagged(rules, name) && !names.includes(name)) names.push(name)
    }
    return names
}

/**
 * A predator type's pickable merits and flaws with staff's rules applied: a banned
 * option is taken out (and a group left empty with it), a capped one's top level is
 * lowered to its cap. An exclusive option (a radio choice) always takes the group's
 * whole total as its rating, so one whose total is over its cap is taken out too.
 * `removed` says what was taken out and why, for a note.
 */
export const restrictSelectables = (
    selectables: SelectableMeritsAndFlaws[],
    rules: MeritRestrictions
): { selectables: SelectableMeritsAndFlaws[]; removed: { name: string; reason: string }[] } => {
    const removed: { name: string; reason: string }[] = []
    const take = (name: string, reason: string) => {
        if (!removed.some((r) => r.name === name && r.reason === reason)) removed.push({ name, reason })
    }
    const kept = selectables.flatMap((group) => {
        const options = group.options.flatMap((option) => {
            if (isBanned(rules, option.name)) {
                take(option.name, restrictionFor(rules, option.name)?.reason || DEFAULT_BAN_REASON)
                return []
            }
            const cap = capFor(rules, option.name)
            if (group.exclusive && cap !== null && cap < group.totalPoints) {
                const reason = restrictionFor(rules, option.name)?.reason
                take(
                    option.name,
                    `limited to ${cap} dot${cap === 1 ? "" : "s"} at character creation, and this choice is ${group.totalPoints}${reason ? `. ${reason}` : ""}`
                )
                return []
            }
            return [cap === null ? option : { ...option, maxLevel: Math.min(option.maxLevel, cap) }]
        })
        return options.length > 0 ? [{ ...group, options }] : []
    })
    return { selectables: kept, removed }
}
