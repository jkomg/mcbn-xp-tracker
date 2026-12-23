import { disciplines } from "./Disciplines"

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
