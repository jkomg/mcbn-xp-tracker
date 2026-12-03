import { Character } from "~/data/Character"
import { disciplines, getAvailableDisciplines, Power } from "~/data/Disciplines"

type SavedPowers = { clanPowers: Power[]; predatorPower: Power | undefined }
const NONE: SavedPowers = { clanPowers: [], predatorPower: undefined }

/**
 * The free powers to show as picked when the Disciplines step is reopened.
 *
 * The sheet stores one list, with the predator type's power last. Anything that
 * does not fit that shape (an edited or older sheet) starts empty, as the step
 * always used to.
 */
export function savedFreePowers(character: Character): SavedPowers {
    // The step compares powers by identity, and a saved sheet holds copies.
    const powers = character.disciplines.flatMap(
        (saved) => disciplines[saved.discipline]?.powers.find((p) => p.name === saved.name) ?? []
    )
    if (powers.length !== character.disciplines.length) return NONE

    const open = getAvailableDisciplines(character)
    const inClan = (list: Power[]) => list.every((p) => open[p.discipline] !== undefined)

    if (character.age_category === "ghoul") {
        return powers.length === 1 && powers[0].level === 1 && inClan(powers)
            ? { clanPowers: powers, predatorPower: undefined }
            : NONE
    }
    if (powers.length !== 4) return NONE
    const clanPowers = powers.slice(0, 3)
    const predatorPower = powers[3]
    const perDiscipline = clanPowers.map(
        (p) => clanPowers.filter((q) => q.discipline === p.discipline).length
    )
    return predatorPower.discipline === character.predatorType.pickedDiscipline &&
        inClan(clanPowers) &&
        Math.max(...perDiscipline) === 2
        ? { clanPowers, predatorPower }
        : NONE
}
