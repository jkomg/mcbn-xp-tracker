import { countsTowardRating, disciplines } from "./Disciplines"
import { Character } from "./Character"
import { clans } from "./Clans"
import { advancedMeritsAndFlaws } from "./MeritsAndFlawsAdvanced"
import detailRules from "~rules/merit_flaw_details.json"

/**
 * The `detail` a merit or flaw carries on the saved entry, so it stays on the
 * sheet for later purchases. Two kinds:
 *  - Ingrained Discipline names a Discipline (#475), picked from a list.
 *  - The merits and flaws in packages/rules/merit_flaw_details.json (Folkloric
 *    Bane, Grief Phobia, ...) mean nothing without a short player-written
 *    subject (#482). The web app reads the same file and refuses a submission
 *    while one is empty.
 */
const DISCIPLINE_DETAIL_NAMES = new Set(["Ingrained Discipline"])

export const needsDisciplineDetail = (name: string): boolean => DISCIPLINE_DETAIL_NAMES.has(name)

// ─── Free-text details (#482) ────────────────────────────────────────────────

/** The longest detail the creator accepts, and the server. */
export const DETAIL_MAX_LENGTH: number = detailRules.max_length

const TEXT_DETAIL_PROMPTS = new Map<string, string>(detailRules.items.map((i) => [i.name, i.prompt]))
const STRIP_CHARACTERS = new Set(detailRules.strip_characters.split(""))
// Control, line and invisible characters; mirrors cc_merit_detail._CONTROL_OR_SPACE.
// oxlint-disable-next-line no-control-regex
const CONTROL_OR_SPACE = /[\s\x00-\x1f\x7f-\x9f\u2028\u2029\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]+/g

/**
 * Length is counted in code points, as Python's len() does on the server, so an
 * emoji is one character on both sides and a cap never splits a surrogate pair.
 */
export const detailLength = (text: string): number => Array.from(text).length

/** The first DETAIL_MAX_LENGTH code points of a string; the text boxes cap what is typed with it. */
export const capDetail = (text: string): string => Array.from(text).slice(0, DETAIL_MAX_LENGTH).join("")

/** Names of the merits and flaws that need a text detail (four of them are picked from a list, stored as text). */
export const textDetailNames = (): string[] => [...TEXT_DETAIL_PROMPTS.keys()]

/** Whether the creator keeps this item under the sheet's backgrounds, not merits. */
export const textDetailInBackgrounds = (name: string): boolean =>
    (detailRules.items as { name: string; background?: boolean }[]).some((i) => i.name === name && !!i.background)

export const needsTextDetail = (name: string): boolean => TEXT_DETAIL_PROMPTS.has(name)

/** The question to ask for a merit or flaw that needs a text detail. */
export const textDetailPrompt = (name: string): string => TEXT_DETAIL_PROMPTS.get(name) ?? ""

/**
 * A text detail (typed, or a list pick stored as text) as it is shown and
 * exported: markup, mention and marker characters and control/line characters
 * become spaces, whitespace runs one space, ends trimmed, capped at
 * DETAIL_MAX_LENGTH. The web app does the same (cc_merit_detail.clean_text_detail),
 * so every surface shows the same text.
 */
export const cleanTextDetail = (raw: unknown): string => {
    if (typeof raw !== "string") return ""
    const spaced = [...raw].map((c) => (STRIP_CHARACTERS.has(c) ? " " : c)).join("")
    return capDetail(spaced.replace(CONTROL_OR_SPACE, " ").trim()).trimEnd()
}

type DetailLists = Partial<Pick<Character, "backgrounds" | "merits" | "flaws" | "cc_xp_purchases">> & {
    predatorType?: Pick<Character["predatorType"], "pickedMeritsAndFlaws">
}

/**
 * Every entry on the sheet that needs a free-text detail: the sheet's own
 * merits, flaws and backgrounds, and what the player picked at the predator
 * type (a Folkloric Bane from Osiris). What a predator type grants outright
 * names its own subject and needs none.
 */
const textDetailItems = (character: DetailLists) =>
    [
        ...(character.backgrounds ?? []),
        ...(character.merits ?? []),
        ...(character.flaws ?? []),
        ...(character.predatorType?.pickedMeritsAndFlaws ?? [])
    ].filter((item) => needsTextDetail(item.name))

const detailProblem = (name: string, raw: unknown): string | null => {
    if (typeof raw !== "string" || !cleanTextDetail(raw)) {
        return `${name} needs an answer to "${textDetailPrompt(name)}"`
    }
    if (detailLength(raw.trim()) > DETAIL_MAX_LENGTH) {
        return `${name} has a detail over ${DETAIL_MAX_LENGTH} characters`
    }
    return null
}

/**
 * One line per entry whose detail is missing, blank or too long; empty when
 * fine. Mirrors cc_merit_detail.detail_problems: a merit bought with Starting
 * XP is rebuilt from its purchase's own detail, so the purchase must carry a
 * valid one and the sheet's entry must say the same once cleaned. That holds for
 * every purchase of the item, a raise of one already held included (it carries a
 * copy of the held detail), and the purchase must be recorded under the kind
 * that matches the list replay keeps the item in, with an entry there. Then
 * whichever purchase or entry a replay uses, the detail is valid.
 */
export const textDetailProblems = (character: DetailLists): string[] => {
    const problems: string[] = []
    const add = (problem: string | null) => {
        if (problem && !problems.includes(problem)) problems.push(problem)
    }
    for (const item of textDetailItems(character)) add(detailProblem(item.name, item.detail))
    for (const purchase of character.cc_xp_purchases ?? []) {
        if (!["merit", "background"].includes(purchase.kind) || !needsTextDetail(purchase.name)) continue
        const key = textDetailInBackgrounds(purchase.name) ? "backgrounds" : "merits"
        const kind = key === "backgrounds" ? "background" : "merit"
        const entry = (character[key] ?? []).find((m) => m.name === purchase.name)
        if (purchase.kind !== kind) {
            add(`${purchase.name} was bought with Starting XP under the wrong kind (${kind} expected)`)
        } else if (!entry) {
            add(`${purchase.name} was bought with Starting XP but is not on the sheet`)
        } else {
            const own = detailProblem(purchase.name, purchase.detail)
            add(own)
            if (!own && cleanTextDetail(purchase.detail) !== cleanTextDetail(entry.detail)) {
                add(`${purchase.name} has a different detail on the sheet and in its Starting XP purchase`)
            }
        }
    }
    return problems
}

const titleCase = (key: string): string =>
  key.replace(/(^|[ -])([a-z])/g, (_m, sep: string, c: string) => sep + c.toUpperCase())

/** The Disciplines a player can pick, as shown on the sheet ("Blood Sorcery"). */
export const disciplineDetailOptions = (): string[] =>
  Object.keys(disciplines)
    .filter((key) => key !== "")
    .map(titleCase)

// ─── Clan and Discipline pickers (#538) ─────────────────────────────────────
// Four merits and flaws name a clan or a Discipline. They are picked from a
// list, not typed, and all four are on the free-text list in
// packages/rules/merit_flaw_details.json, so a detail is required and older
// free text still loads, shows and is accepted by the server.

const INHERITED_BANE = "Inherited Bane"
const BANEFUL_BLOOD = "Baneful Blood"
const CLAN_CURSE = "Clan Curse"

// Owner decision (#538): Caitiff and Thin-bloods have no clan bane of their own
// to inherit or suffer, so the clan pickers leave them out. A saved value naming
// one still loads and shows (see MeritFlawDetailInput).
const NO_CLAN_BANE = new Set(["Caitiff", "Thin-blood"])

/** The clans a clan picker offers: the clan list (Clans.ts) without Caitiff and Thin-blood. */
export const clanDetailOptions = (): string[] =>
  Object.keys(clans).filter((key) => key !== "" && !NO_CLAN_BANE.has(key))

/**
 * The clans Baneful Blood allows, read from its catalogue text ("domitor must
 * be Lasombra, Malkavian, ..., or Toreador;"), never listed again here. Empty
 * if the text no longer says, in which case the merit falls back to free text.
 */
export const parseBanefulBloodClans = (summary: string): string[] => {
  const listed = summary.match(/domitor must be ([^;]+);/)?.[1]
  if (!listed) return []
  const names = listed.split(/,\s*(?:or\s+)?/).map((c) => c.trim())
  const known = new Set(clanDetailOptions())
  // One name that is not a clan means the text was misread: offer none, so the
  // merit falls back to free text instead of a list that silently lacks a clan.
  return names.every((c) => known.has(c)) ? names : []
}

export const banefulBloodClans = (): string[] =>
  parseBanefulBloodClans(
    advancedMeritsAndFlaws.flatMap((c) => c.flaws).find((f) => f.name === BANEFUL_BLOOD)?.summary ?? ""
  )

/**
 * The list a merit or flaw's detail is picked from, or null when it is not a
 * pick-from-a-list detail. Discipline Affinity ("Pick a Discipline (lv1)") offers
 * every Discipline but Thin-Blood Alchemy, which the Thin-blood Alchemist merit
 * covers (Ingrained Discipline does not allow it either).
 */
export const detailChoices = (name: string): string[] | null => {
  if (name === INHERITED_BANE || name === CLAN_CURSE) return clanDetailOptions()
  if (name === BANEFUL_BLOOD) {
    const allowed = banefulBloodClans()
    return allowed.length > 0 ? allowed : null
  }
  if (name === THIN_BLOOD_AFFINITY_MERIT) return disciplineDetailOptions().filter((d) => d !== "Thin-Blood Alchemy")
  return null
}

/** Whether the creator asks for a detail on this item, typed or picked. */
export const asksDetail = (name: string): boolean => needsTextDetail(name) || detailChoices(name) !== null

/**
 * The detail to show for a saved merit or flaw: cleaned free text for one on the
 * detail list (a clan picked for Inherited Bane or Clan Curse is such text, and
 * so is any older free text), or a known Discipline name (the list
 * a test ties to packages/rules/discipline_names.json); else "". A saved sheet is
 * client-authored, so nothing else is displayed; the web app applies the same
 * rules.
 */
export const displayDetail = (item: { name?: string; detail?: string }): string => {
  if (item.name && needsTextDetail(item.name)) return cleanTextDetail(item.detail)
  return item.detail && disciplineDetailOptions().includes(item.detail) ? item.detail : ""
}

/** "Name (Detail)" for display, or just the name. */
export const nameWithDetail = (item: { name: string; detail?: string }): string => {
  const detail = displayDetail(item)
  return detail ? `${item.name} (${detail})` : item.name
}

// ─── Ingrained Discipline (#475) ─────────────────────────────────────────────
// Book text (owner-supplied, "New Mythic Flaw: Ingrained Discipline"): a
// character needs at least three levels in one Discipline and the Storyteller's
// consent; the flaw has no dot value. Characters are typically limited to
// their Clan Disciplines (Caitiff are not); a Storyteller may waive that. Only
// one may be taken. Consent and any waiver are the Storyteller's, at review: a
// player cannot waive the clan limit here. Buying the extra powers is not built.

export const INGRAINED_DISCIPLINE = "Ingrained Discipline"
export const INGRAINED_MIN_DOTS = 3
export const INGRAINED_NONE_ELIGIBLE = "Needs 3+ dots in a clan Discipline."
export const INGRAINED_NONE_ELIGIBLE_THIN_BLOOD =
  "Thin-bloods need Discipline Affinity and 3+ dots in that Discipline."

// A Thin-blood has no clan Disciplines, but may take the Thin-blood merit
// Discipline Affinity ("Pick a Discipline (lv1) that you can increase like a
// normal Vampire"). The owner ruled that, with it, they may take Ingrained
// Discipline in a Discipline they hold at 3+. The creator keeps that merit as a
// plain entry and does not record which Discipline it opens, so any non-Alchemy
// Discipline held at 3+ counts. Thin-Blood Alchemy never qualifies.
export const THIN_BLOOD_AFFINITY_MERIT = "Discipline Affinity"
const THIN_BLOOD_ALCHEMY = "thin-blood alchemy"

/** Why nothing qualifies, as shown under the flaw. */
export const ingrainedNoneEligibleMessage = (clan: Character["clan"]): string =>
  clan === "Thin-blood" ? INGRAINED_NONE_ELIGIBLE_THIN_BLOOD : INGRAINED_NONE_ELIGIBLE

type IngrainedInput = Pick<Character, "clan" | "disciplines"> & { merits?: Character["merits"] }

/**
 * The Disciplines an Ingrained Discipline flaw may name now: three or more
 * dots, and a clan Discipline (the clan data's nativeDisciplines; Caitiff list
 * them all). A Thin-blood qualifies only with Discipline Affinity, in any
 * Discipline but Thin-Blood Alchemy.
 */
export const eligibleIngrainedDisciplines = (character: IngrainedInput): string[] => {
  const thinBlood = character.clan === "Thin-blood"
  if (thinBlood && !(character.merits ?? []).some((m) => m.name === THIN_BLOOD_AFFINITY_MERIT)) return []
  const native = clans[character.clan]?.nativeDisciplines ?? []
  return disciplineDetailOptions().filter((label) => {
    const key = label.toLowerCase()
    if (thinBlood ? key === THIN_BLOOD_ALCHEMY : !native.includes(key)) return false
    // A Discipline's dots are the powers held in it (as ccPurchases.disciplineRating).
    return character.disciplines.filter((p) => p.discipline === key && countsTowardRating(p)).length >= INGRAINED_MIN_DOTS
  })
}

/** What still blocks a sheet that holds Ingrained Discipline; empty when fine. */
export const ingrainedDisciplineProblems = (character: Character): string[] => {
  const flaw = character.flaws.find((f) => f.name === INGRAINED_DISCIPLINE)
  if (!flaw) return []
  if (!flaw.detail) return ["Ingrained Discipline needs a Discipline chosen."]
  // A saved detail is client-authored: name it only if it is a known Discipline.
  const shown = displayDetail(flaw)
  if (!shown) return ["Ingrained Discipline names something that is not a Discipline. Choose another or remove it."]
  if (!eligibleIngrainedDisciplines(character).includes(shown)) {
    const needs =
      character.clan === "Thin-blood"
        ? "needs Discipline Affinity and 3+ dots (not Thin-Blood Alchemy)"
        : `needs ${INGRAINED_MIN_DOTS}+ dots and to be a clan Discipline`
    return [`Ingrained Discipline names ${shown}, which ${needs}. Choose another or remove it.`]
  }
  return []
}
