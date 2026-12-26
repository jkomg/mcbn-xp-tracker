/**
 * The Discipline powers the creator offers, as the web app reads them
 * (discipline-power-catalog.json, written next to loresheet-catalog.json by the
 * build, see src/vite/disciplinePowerCatalogPlugin.ts). The server checks an Ingrained
 * Discipline power (#530) is a real power of the flaw's Discipline at the stated
 * level, and fills the sheet entry from it. Custom powers are not listed.
 */
import { disciplines } from "./Disciplines"

export type DisciplinePowerCatalogEntry = {
    discipline: string
    name: string
    level: number
    summary: string
    dicePool: string
    rouseChecks: number
    amalgamPrerequisites: { discipline: string; level: number }[]
}

export const buildDisciplinePowerCatalog = (): DisciplinePowerCatalogEntry[] =>
    Object.entries(disciplines).flatMap(([key, discipline]) =>
        discipline.powers
            .filter((power) => !power.isCustom)
            .map((power) => ({
                discipline: key,
                name: power.name,
                level: power.level,
                summary: power.summary,
                dicePool: power.dicePool,
                rouseChecks: power.rouseChecks,
                amalgamPrerequisites: power.amalgamPrerequisites.map((a) => ({
                    discipline: a.discipline,
                    level: a.level
                }))
            }))
    )
