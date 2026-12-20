import type { Character } from "~/data/Character"
import { loresheetSpecialties } from "~/data/loresheetGrants"
import type { Specialty } from "~/data/Specialties"

export type RollSpecialty = Specialty & { fromPredatorType?: boolean; fromLoresheet?: boolean }

/**
 * The specialties a dice roll can use for a skill: bought, from the predator
 * type, and from loresheets (#479). Each counts once: a loresheet granting a
 * specialty the player already has (in any case) doesn't add a second
 * checkbox, so it can't add a second die. The bought one is kept.
 */
export const rollSpecialties = (character: Character, skill: string): RollSpecialty[] =>
    [
        ...character.skillSpecialties,
        ...character.predatorType.pickedSpecialties.map((specialty) => ({ ...specialty, fromPredatorType: true })),
        ...loresheetSpecialties(character).map((specialty) => ({ ...specialty, fromLoresheet: true })),
    ]
        .filter((s) => s.skill === skill && s.name.trim() !== "")
        .filter(
            (s, index, all) =>
                all.findIndex((o) => o.name.trim().toLowerCase() === s.name.trim().toLowerCase()) === index
        )
