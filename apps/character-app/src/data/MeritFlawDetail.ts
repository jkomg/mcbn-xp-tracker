import { disciplines } from "./Disciplines"
import { Character } from "./Character"
import { clans } from "./Clans"

/**
 * Merits and flaws that name a Discipline (#475). The choice is stored on the
 * saved entry as `detail`, so it stays on the sheet for later purchases. A
 * general detail field for every merit that needs one is #482.
 */
const DISCIPLINE_DETAIL_NAMES = new Set(["Ingrained Discipline"])

export const needsDisciplineDetail = (name: string): boolean => DISCIPLINE_DETAIL_NAMES.has(name)

const titleCase = (key: string): string =>
  key.replace(/(^|[ -])([a-z])/g, (_m, sep: string, c: string) => sep + c.toUpperCase())

/** The Disciplines a player can pick, as shown on the sheet ("Blood Sorcery"). */
export const disciplineDetailOptions = (): string[] =>
  Object.keys(disciplines)
    .filter((key) => key !== "")
    .map(titleCase)

/**
 * The detail to show for a saved merit or flaw: only a known Discipline name
 * (the list a test ties to packages/rules/discipline_names.json), else "". A
 * saved sheet is client-authored, so nothing else is displayed; the web app
 * applies the same allow-list.
 */
export const displayDetail = (item: { detail?: string }): string =>
  item.detail && disciplineDetailOptions().includes(item.detail) ? item.detail : ""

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
    return character.disciplines.filter((p) => p.discipline === key).length >= INGRAINED_MIN_DOTS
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
