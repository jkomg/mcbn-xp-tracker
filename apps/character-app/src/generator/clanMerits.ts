import { Character, MeritFlaw } from "~/data/Character"
import { isThinbloodFlaw, isThinbloodMerit, loresheets } from "~/data/MeritsAndFlaws"
import { ClanName } from "~/data/NameSchemas"

const meritsWithoutInvalidLoreSheets = (newClan: ClanName, character: Character): MeritFlaw[] => {
    const loresheetMerits = loresheets.flatMap((loresheet) =>
        loresheet.merits.map((lsMerit) => ({ loresheet, meritName: lsMerit.name }))
    )
    return character.merits.filter((m) => {
        const loresheetMerit = loresheetMerits.find((lsMerit) => m.name === lsMerit.meritName)
        return (
            !loresheetMerit ||
            loresheetMerit.loresheet.requirementFunctions.every((fun) =>
                fun({ ...character, clan: newClan })
            )
        )
    })
}

/** The merits this character could keep as a member of `clan` ("" for none). */
export const meritsForClan = (clan: ClanName, character: Character): MeritFlaw[] => {
    const merits = meritsWithoutInvalidLoreSheets(clan, character)
    return clan === "Thin-blood" ? merits : merits.filter((m) => !isThinbloodMerit(m.name))
}

export const flawsForClan = (clan: ClanName, character: Character): MeritFlaw[] =>
    clan === "Thin-blood"
        ? character.flaws
        : character.flaws.filter((f) => !isThinbloodFlaw(f.name))
