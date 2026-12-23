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

type IngrainedInput = Pick<Character, "clan" | "disciplines">

/**
 * The Disciplines an Ingrained Discipline flaw may name now: three or more
 * dots, and a clan Discipline (the clan data's nativeDisciplines — Caitiff list
 * them all; Thin-blood list only Thin-blood Alchemy, used as written).
 */
export const eligibleIngrainedDisciplines = (character: IngrainedInput): string[] => {
  const native = clans[character.clan]?.nativeDisciplines ?? []
  return disciplineDetailOptions().filter(
    (label) =>
      native.includes(label.toLowerCase()) &&
      // A Discipline's dots are the powers held in it (as ccPurchases.disciplineRating).
      character.disciplines.filter((p) => p.discipline === label.toLowerCase()).length >=
        INGRAINED_MIN_DOTS,
  )
}

/** What still blocks a sheet that holds Ingrained Discipline; empty when fine. */
export const ingrainedDisciplineProblems = (character: Character): string[] => {
  const flaw = character.flaws.find((f) => f.name === INGRAINED_DISCIPLINE)
  if (!flaw) return []
  if (!flaw.detail) return ["Ingrained Discipline needs a Discipline chosen."]
  if (!eligibleIngrainedDisciplines(character).includes(flaw.detail)) {
    return [
      `Ingrained Discipline names ${flaw.detail}, which needs ${INGRAINED_MIN_DOTS}+ dots and to be a clan Discipline. Choose another or remove it.`,
    ]
  }
  return []
}
