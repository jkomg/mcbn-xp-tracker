/**
 * What loresheet dots put on a character's sheet (#479).
 *
 * The book text in Loresheets.ts says what each dot does; loresheetRules.ts
 * adds, per dot, the parts the sheet can hold: backgrounds, merits, flaws and
 * specialties it grants, choices the player makes about them ("three dots
 * among Allies, Contacts and Mentor"), and short notes for bonuses that only
 * apply in play (+2 dice to Occult about the Nictuku). It also carries the
 * server's house rules: banned or restricted dots, bloodline sheets.
 *
 * Like predator-type grants, the creator never writes these into the sheet's
 * own backgrounds/merits/flaws lists. They are worked out from the dots the
 * character holds and the choices in `loresheet_choices`, every time, so a
 * dropped dot takes its grants with it. Each draft save also sends them as
 * `loresheet_grants` (with any choices still to make as
 * `loresheet_open_choices`) for reference, but the web app never trusts them:
 * it works the same grants out again from loresheet-catalog.json, which the
 * build writes from these effects (apps/web/app/cc_loresheet_effects.py), to
 * count granted backgrounds and flaws for background stories, refuse
 * submission while a choice is open, and add the backgrounds to the roster on
 * approval. Keep the two in step.
 */
import type { Character } from "./Character"
import type { Loresheet, LoresheetDot } from "./Loresheets"
import { maxRating, minRating } from "./meritRatings"
import type { SkillsKey } from "./Skills"

export type LoresheetEffect =
    /**
     * A background (including haven merits) at a fixed rating. `scoped`: it
     * only counts in one place or faction, so it isn't added to the roster's
     * single rating; staff place it by hand.
     */
    | { kind: "background"; name: string; level: number; note?: string; scoped?: boolean }
    | { kind: "merit"; name: string; level: number; note?: string }
    | { kind: "flaw"; name: string; level: number; note?: string }
    /**
     * `total` background dots the player splits among `options`. With
     * `optional`, they may use fewer (or none): "may spend an equal number".
     */
    | { kind: "split"; total: number; options: string[]; optional?: boolean; note?: string; scoped?: boolean }
    /** The player takes exactly one of the options and its effects. */
    | { kind: "pick"; prompt: string; options: { label: string; effects: LoresheetEffect[] }[] }
    /**
     * A specialty. Without `name` the player names it. `outsideLimit`: the
     * sheet says it doesn't count toward the skill's one-per-dot limit.
     */
    | { kind: "specialty"; skill: SkillsKey; name?: string; outsideLimit?: boolean }
    /** A bonus that only applies in play; listed on the sheet, never applied to a pool. */
    | { kind: "bonus"; text: string }
    /**
     * Disciplines the dot lets the character learn without a Mawla or teacher
     * (#478), bought at the in-clan or the out-of-clan price. Starting XP
     * flags the purchase for ST review. Which powers they must take is not
     * part of this effect: see requiresPower and staffPowerCheck.
     */
    | { kind: "discipline"; disciplines: string[]; price: DisciplinePrice; note?: string; noTeacher?: boolean }
    /**
     * A power the dot says the character must take (#478): once they know
     * `atRating` powers of `discipline`, `power` (a power of that Discipline,
     * by name) must be one of them. Only for a power the creator's own
     * Discipline data names. Checked in the creator (loresheetPowers.ts) and
     * on the server at submit (cc_loresheet_powers.py).
     */
    | { kind: "requiresPower"; discipline: string; atRating: number; power: string; note?: string }
    /**
     * A power rule the repo's Discipline data cannot check (which Oblivion
     * powers "gather information", which Protean power has Vicissitude as a
     * prerequisite). Nothing is enforced: the staff review page prints `text`
     * with the powers the sheet holds in `discipline`.
     */
    | { kind: "staffPowerCheck"; discipline: string; text: string }
    /**
     * Powers of `discipline` take the rating in `use` in place of the rating
     * in any of `instead` when they name it as an amalgam prerequisite
     * (Descendant of Baron Vollgirre 2: Presence for Dominate or Blood
     * Sorcery in Protean). Read by the Starting XP power check only.
     */
    | { kind: "amalgamSubstitute"; discipline: string; use: string; instead: string[] }

/**
 * How a loresheet dot is treated on this server.
 * - banned: can't be taken.
 * - restricted: may be taken, but needs ST approval (or is normally earned in play).
 * - pending / needs-review: may be taken; the ST team hasn't settled the ruling.
 */
export type LoresheetStatus = "banned" | "restricted" | "pending" | "needs-review"

/** One player choice, stored under its key in `loresheet_choices`. */
export type LoresheetChoice = {
    /** Split: dots per option name. */
    split?: Record<string, number>
    /** Pick: index into the options. */
    pick?: number
    /** Specialty: the name the player gave it. */
    specialty?: string
}

/** An effect with no choice to make, so it can apply once for a whole loresheet. */
export type FixedLoresheetEffect = Extract<LoresheetEffect, { kind: "background" | "merit" | "flaw" | "bonus" }>

export type DisciplinePrice = "in-clan" | "out-of-clan"

export type LoresheetGrantKind = "background" | "merit" | "flaw" | "specialty" | "bonus" | "discipline"

export type LoresheetGrant = {
    loresheet_id: string
    loresheet: string
    dot: number
    dot_name: string
    kind: LoresheetGrantKind
    /** Background/merit/flaw name, the specialty, or the bonus text. */
    name: string
    /** Dots for backgrounds, merits and flaws; 0 otherwise. */
    level: number
    /** Specialties: the skill. */
    skill?: string
    /** Specialties that don't count toward the skill's one-per-dot limit. */
    outside_limit?: boolean
    /** Disciplines (name is the Discipline): the Starting XP price it is bought at. */
    price?: DisciplinePrice
    /** Disciplines: the text says no teacher (Mawla or Kindred Blood) is needed. */
    no_teacher?: boolean
    note?: string
    /**
     * Backgrounds staff add to the roster by hand: scoped ones, and Status
     * and Domain, which the roster holds per faction or not at all.
     */
    by_hand?: boolean
}

/** Backgrounds the roster never takes from a loresheet automatically. */
export const BY_HAND_BACKGROUNDS = new Set(["Status", "Domain", "Mask"])

const byHand = (name: string, scopedEffect: boolean | undefined) =>
    scopedEffect === true || BY_HAND_BACKGROUNDS.has(name) ? { by_hand: true } : {}

export type OpenLoresheetChoice = {
    key: string
    loresheet_id: string
    dot: number
    /** What the player still has to do, for messages: "The Nictuku • Deathmark: …". */
    label: string
}

export type PickedLoresheetDot = {
    loresheet: Loresheet
    dot: LoresheetDot
    via: "freebies" | "starting-xp"
}

/**
 * A saved `pick` as an option index, or null when it is not one (#538). The web
 * app takes only a whole number that is not a boolean (`pick_index`
 * in cc_loresheet_effects.py) and treats anything else, 1.5 or "1" or true, as no
 * choice. Matching that here means the creator never reads a fractional or
 * negative index as a pick the server would refuse. A JSON `1.0` reads as `1`
 * once parsed, so it cannot be told from `1` here; the server reads an
 * integral float as the same pick (`pick_index`, #480).
 */
export const savedPickIndex = (picked: unknown): number | null =>
    typeof picked === "number" && Number.isInteger(picked) && picked >= 0 ? picked : null

/** Key for one effect's choice. `path` is the effect's index, nested through picks as "2/1/0". */
export const choiceKey = (loresheetId: string, dot: number, path: string) =>
    `${loresheetId}:${dot}:${path}`

/** Freebies store a loresheet dot as a merit named this. */
export const loresheetMeritName = (loresheet: Pick<Loresheet, "name">, dot: Pick<LoresheetDot, "name">) =>
    `${loresheet.name}: ${dot.name}`

/** Every Freebies merit name that stands for this dot: its own, then any from before a rename. */
export const loresheetMeritNames = (loresheet: Pick<Loresheet, "name">, dot: Pick<LoresheetDot, "name" | "formerNames">) => [
    loresheetMeritName(loresheet, dot),
    ...(dot.formerNames ?? []).map((name) => loresheetMeritName(loresheet, { name })),
]

export const dotStatus = (loresheet: Loresheet, dot: LoresheetDot): LoresheetStatus | undefined =>
    loresheet.status === "banned" ? "banned" : dot.status

export const isDotBanned = (loresheet: Loresheet, dot: LoresheetDot) => dotStatus(loresheet, dot) === "banned"

/** Badge text for a dot's status, or undefined when it follows the book. */
export const statusLabel = (status: LoresheetStatus | undefined): string | undefined => {
    switch (status) {
        case "banned":
            return "Banned on this server"
        case "restricted":
            return "Needs ST approval"
        case "pending":
            return "Ruling pending"
        case "needs-review":
            return "Under ST review"
        default:
            return undefined
    }
}

/**
 * Every loresheet dot the character holds, from both places one can live:
 * Freebies merits named "<Loresheet>: <Dot>" and Starting XP purchases.
 */
export const pickedLoresheetDots = (
    character: Pick<Character, "merits" | "loresheet_purchases">,
    loresheets: Loresheet[]
): PickedLoresheetDot[] => {
    const picked: PickedLoresheetDot[] = []
    const seen = new Set<string>()
    const add = (loresheet: Loresheet, dot: LoresheetDot, via: PickedLoresheetDot["via"]) => {
        const key = `${loresheet.id}:${dot.dot}`
        if (seen.has(key)) return
        seen.add(key)
        picked.push({ loresheet, dot, via })
    }
    const byId = new Map(loresheets.map((loresheet) => [loresheet.id, loresheet]))
    // Freebies merits name their sheet and dot; older ones only by name.
    const meritNames = new Set<string>()
    for (const merit of character.merits ?? []) {
        if (merit.loresheet_id !== undefined) {
            const loresheet = byId.get(merit.loresheet_id)
            const dot = loresheet?.dots.find((d) => d.dot === merit.loresheet_dot)
            if (loresheet && dot) add(loresheet, dot, "freebies")
        } else {
            meritNames.add(merit.name)
        }
    }
    for (const loresheet of loresheets) {
        for (const dot of loresheet.dots) {
            if (loresheetMeritNames(loresheet, dot).some((name) => meritNames.has(name))) add(loresheet, dot, "freebies")
        }
    }
    for (const purchase of character.loresheet_purchases ?? []) {
        const loresheet = byId.get(purchase.loresheet_id)
        const dot = loresheet?.dots.find((d) => d.dot === purchase.dot)
        if (loresheet && dot) add(loresheet, dot, "starting-xp")
    }
    return picked
}

const clanMayTake = (loresheet: Loresheet, clan: string | undefined) =>
    !loresheet.clanRestriction?.length || loresheet.clanRestriction.includes(clan ?? "")

/**
 * Why no new dots of a sheet may be taken, or undefined if they may: banned
 * here or by staff in CC Admin, or not open to the character's clan (with no
 * clan given, only bans count).
 */
export const sheetClosedReason = (
    loresheet: Loresheet,
    staffBannedIds: ReadonlySet<string>,
    clan?: string
): string | undefined => {
    if (loresheet.status === "banned" || staffBannedIds.has(loresheet.id)) return "Banned on this server"
    if (clan !== undefined && !clanMayTake(loresheet, clan)) {
        return `${loresheet.clanRestriction!.join(" / ")} only`
    }
    return undefined
}

export const isSheetClosed = (loresheet: Loresheet, staffBannedIds: ReadonlySet<string>, clan?: string) =>
    sheetClosedReason(loresheet, staffBannedIds, clan) !== undefined

/**
 * Whether a picker lists a sheet: every open one, and a closed one the
 * character still holds dots of (a legacy draft, a ban made later, a clan
 * the sheet isn't open to), so those dots can be dropped one by one.
 */
export const showSheetInPicker = (
    loresheet: Loresheet,
    staffBannedIds: ReadonlySet<string>,
    picked: PickedLoresheetDot[],
    clan?: string
) => !isSheetClosed(loresheet, staffBannedIds, clan) || picked.some((p) => p.loresheet.id === loresheet.id)

/** The bloodline sheet the character already holds a dot of, if any (one per character). */
export const heldBloodline = (picked: PickedLoresheetDot[]): Loresheet | undefined =>
    picked.find((p) => p.loresheet.bloodline)?.loresheet

/**
 * Why this character can't take dots of `loresheet` because of the one-bloodline
 * rule, or undefined if they can.
 */
export const bloodlineConflict = (
    loresheet: Loresheet,
    picked: PickedLoresheetDot[]
): string | undefined => {
    if (!loresheet.bloodline) return undefined
    const other = picked.find((p) => p.loresheet.bloodline && p.loresheet.id !== loresheet.id)
    return other ? `One bloodline per character: you already have ${other.loresheet.name}.` : undefined
}

/** Why a dot can't be bought again: it is held already, and a second payment gives nothing. */
export const heldDotReason = (
    loresheet: Loresheet,
    dot: LoresheetDot,
    picked: PickedLoresheetDot[]
): string | undefined => {
    const held = picked.find((p) => p.loresheet.id === loresheet.id && p.dot.dot === dot.dot)
    if (!held) return undefined
    return `You already have this dot, bought with ${held.via === "freebies" ? "Freebies" : "Starting XP"}.`
}

const splitTotal = (split: Record<string, number> | undefined, options: string[]) =>
    options.reduce((sum, option) => sum + Math.max(0, Math.floor(split?.[option] ?? 0)), 0)

/** The most dots one option of a split can take: its own top rating, and never more than the total. */
export const splitOptionMax = (effect: Extract<LoresheetEffect, { kind: "split" }>, option: string) =>
    Math.min(effect.total, maxRating(option))

/** The fewest dots an option of a split can take if it takes any: Spare Plates starts at two. */
export const splitOptionMin = (option: string) => minRating(option)

/**
 * Whether a split choice is complete: each option zero or between its lowest
 * and top rating, and adding up to the total. A saved allocation that breaks a limit counts as
 * not made, so the player is asked again.
 */
export const splitComplete = (
    effect: Extract<LoresheetEffect, { kind: "split" }>,
    choice: LoresheetChoice | undefined
): boolean => {
    for (const option of effect.options) {
        const value = choice?.split?.[option] ?? 0
        if (!Number.isInteger(value) || value < 0 || value > splitOptionMax(effect, option)) return false
        if (value > 0 && value < splitOptionMin(option)) return false
    }
    const used = splitTotal(choice?.split, effect.options)
    return effect.optional ? used <= effect.total : used === effect.total
}

/** Dots of a split still to place (never below zero). */
export const splitRemaining = (
    effect: Extract<LoresheetEffect, { kind: "split" }>,
    choice: LoresheetChoice | undefined
) => Math.max(0, effect.total - splitTotal(choice?.split, effect.options))

/** One-line description of an effect, for cards and the review page. */
export const describeEffect = (effect: LoresheetEffect): string => {
    const dots = (n: number) => "•".repeat(Math.max(0, n))
    const note = (text?: string) => (text ? ` (${text})` : "")
    switch (effect.kind) {
        case "background":
            return `${effect.name} ${dots(effect.level)}${note(effect.note)}`
        case "merit":
            return `Merit: ${effect.name} ${dots(effect.level)}${note(effect.note)}`
        case "flaw":
            return `Flaw: ${effect.name} ${dots(effect.level)}${note(effect.note)}`
        case "split":
            return `${effect.optional ? "Up to " : ""}${effect.total} dot${effect.total === 1 ? "" : "s"} among ${effect.options.join(", ")}${note(effect.note)}`
        case "pick":
            return `${effect.prompt}: ${effect.options.map((o) => o.label).join(" / ")}`
        case "specialty":
            return `Specialty: ${capitalize(effect.skill)}${effect.name ? ` (${effect.name})` : " (your choice)"}`
        case "bonus":
            return effect.text
        case "discipline":
            return `Learn ${effect.disciplines.map(capitalize).join(" or ")} at the ${effect.price} price${effect.noTeacher ? ", no teacher" : ""}${note(effect.note)}`
        case "requiresPower":
            return `Must take ${effect.power} by ${capitalize(effect.discipline)} ${effect.atRating}${note(effect.note)}`
        case "staffPowerCheck":
            return `${effect.text} (staff check)`
        case "amalgamSubstitute":
            return `${capitalize(effect.use)} counts for ${effect.instead.map(capitalize).join(" or ")} in ${capitalize(effect.discipline)} amalgams`
    }
}

/** What holding any dot of the sheet gives, once ("Any dot: Retainer •, …"), for the pickers; undefined when nothing. */
export const anyDotSummary = (loresheet: Loresheet): string | undefined =>
    loresheet.anyDotEffects?.length ? `Any dot: ${loresheet.anyDotEffects.map(describeEffect).join("; ")} (once per sheet)` : undefined

const capitalize = (s: string) => s.replace(/\b\w/g, (c) => c.toUpperCase())

/**
 * The grants of every loresheet dot the character holds, and the choices still
 * open. Banned dots grant nothing (staff review flags them).
 */
export const loresheetEffects = (
    character: Pick<Character, "merits" | "loresheet_purchases" | "loresheet_choices">,
    loresheets: Loresheet[]
): { grants: LoresheetGrant[]; open: OpenLoresheetChoice[] } => {
    const grants: LoresheetGrant[] = []
    const open: OpenLoresheetChoice[] = []
    const choices = character.loresheet_choices ?? {}

    // The lowest held dot of each sheet, for its once-per-sheet effects.
    const firstHeld = new Map<string, { loresheet: Loresheet; dot: LoresheetDot }>()

    for (const { loresheet, dot } of pickedLoresheetDots(character, loresheets)) {
        if (isDotBanned(loresheet, dot)) continue
        const held = firstHeld.get(loresheet.id)
        if (!held || dot.dot < held.dot.dot) firstHeld.set(loresheet.id, { loresheet, dot })
        const base = { loresheet_id: loresheet.id, loresheet: loresheet.name, dot: dot.dot, dot_name: dot.name }
        const label = `${loresheet.name} • ${dot.name}`

        const walk = (effects: LoresheetEffect[], prefix: string) => {
            effects.forEach((effect, index) => {
                const path = prefix ? `${prefix}/${index}` : String(index)
                const key = choiceKey(loresheet.id, dot.dot, path)
                const choice = choices[key]
                switch (effect.kind) {
                    case "background":
                        grants.push({ ...base, kind: "background", name: effect.name, level: effect.level, note: effect.note, ...byHand(effect.name, effect.scoped) })
                        break
                    case "merit":
                    case "flaw":
                        grants.push({ ...base, kind: effect.kind, name: effect.name, level: effect.level, note: effect.note })
                        break
                    case "bonus":
                        grants.push({ ...base, kind: "bonus", name: effect.text, level: 0 })
                        break
                    case "discipline":
                        for (const name of effect.disciplines) {
                            grants.push({ ...base, kind: "discipline", name, level: 0, price: effect.price, note: effect.note, ...(effect.noTeacher ? { no_teacher: true } : {}) })
                        }
                        break
                    case "specialty": {
                        const name = (effect.name ?? choice?.specialty ?? "").trim()
                        if (!name) {
                            open.push({ key, loresheet_id: loresheet.id, dot: dot.dot, label: `${label}: name your ${capitalize(effect.skill)} specialty` })
                            break
                        }
                        grants.push({ ...base, kind: "specialty", name: name.toLowerCase(), level: 0, skill: effect.skill, ...(effect.outsideLimit ? { outside_limit: true } : {}) })
                        break
                    }
                    case "split": {
                        if (!splitComplete(effect, choice)) {
                            open.push({ key, loresheet_id: loresheet.id, dot: dot.dot, label: `${label}: place ${effect.total} dot${effect.total === 1 ? "" : "s"} among ${effect.options.join(", ")}` })
                            break
                        }
                        for (const option of effect.options) {
                            const level = Math.max(0, Math.floor(choice?.split?.[option] ?? 0))
                            if (level > 0) grants.push({ ...base, kind: "background", name: option, level, note: effect.note, ...byHand(option, effect.scoped) })
                        }
                        break
                    }
                    case "pick": {
                        const picked = savedPickIndex(choice?.pick)
                        if (picked === null || !effect.options[picked]) {
                            open.push({ key, loresheet_id: loresheet.id, dot: dot.dot, label: `${label}: choose ${effect.prompt.toLowerCase()}` })
                            break
                        }
                        const option = effect.options[picked]
                        grants.push({ ...base, kind: "bonus", name: `${effect.prompt}: ${option.label}`, level: 0 })
                        walk(option.effects, `${path}/${picked}`)
                        break
                    }
                }
            })
        }
        walk(dot.effects ?? [], "")
    }

    for (const { loresheet, dot } of firstHeld.values()) {
        const base = { loresheet_id: loresheet.id, loresheet: loresheet.name, dot: dot.dot, dot_name: dot.name }
        for (const effect of loresheet.anyDotEffects ?? []) {
            if (effect.kind === "bonus") grants.push({ ...base, kind: "bonus", name: effect.text, level: 0 })
            else if (effect.kind === "background") grants.push({ ...base, kind: "background", name: effect.name, level: effect.level, note: effect.note, ...byHand(effect.name, effect.scoped) })
            else grants.push({ ...base, kind: effect.kind, name: effect.name, level: effect.level, note: effect.note })
        }
    }
    return { grants, open }
}

/** One line for a grant on the summary and review pages. */
export const describeGrant = (grant: LoresheetGrant): string => {
    const source = `${grant.loresheet} • ${grant.dot_name}`
    const note = grant.note ? ` (${grant.note})` : ""
    switch (grant.kind) {
        case "background":
            return `${grant.name} ${"•".repeat(grant.level)}${note}${grant.by_hand ? " [staff add by hand]" : ""} — ${source}`
        case "merit":
            return `Merit: ${grant.name} ${"•".repeat(grant.level)}${note} — ${source}`
        case "flaw":
            return `Flaw: ${grant.name} ${"•".repeat(grant.level)}${note} — ${source}`
        case "specialty":
            return `Specialty: ${capitalize(grant.skill ?? "")} (${grant.name}) — ${source}`
        case "bonus":
            return `${grant.name} — ${source}`
        case "discipline":
            return `Learn ${capitalize(grant.name)} at the ${grant.price} price${grant.no_teacher ? ", no teacher" : ""}${note} — ${source}`
    }
}
