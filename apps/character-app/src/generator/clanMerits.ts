import { Character, MeritFlaw } from "~/data/Character"
import { LORESHEETS } from "~/data/Loresheets"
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

/** Loresheet dots another clan's members cannot take, by id and by merit name. */
const closedLoresheetDots = (clan: ClanName) => {
    const allows = (restriction?: string[]) => !restriction?.length || restriction.includes(clan)
    return LORESHEETS.flatMap((sheet) =>
        sheet.dots
            .filter((dot) => !allows(sheet.clanRestriction) || !allows(dot.clanRestriction))
            .map((dot) => ({
                id: sheet.id,
                dot: dot.dot,
                // How the Freebies step stores a loresheet dot.
                merit: `${sheet.name}: ${dot.name}`,
            }))
    )
}

/** The Starting XP loresheets this character could keep as a member of `clan`. */
export const loresheetPurchasesForClan = (clan: ClanName, character: Character) => {
    const closed = closedLoresheetDots(clan)
    return (character.loresheet_purchases ?? []).filter(
        (p) => !closed.some((c) => c.id === p.loresheet_id && c.dot === p.dot)
    )
}

/** The merits this character could keep as a member of `clan` ("" for none). */
export const meritsForClan = (clan: ClanName, character: Character): MeritFlaw[] => {
    const closed = new Set(closedLoresheetDots(clan).map((c) => c.merit))
    const merits = meritsWithoutInvalidLoreSheets(clan, character).filter(
        (m) => !closed.has(m.name)
    )
    return clan === "Thin-blood" ? merits : merits.filter((m) => !isThinbloodMerit(m.name))
}

export const flawsForClan = (clan: ClanName, character: Character): MeritFlaw[] =>
    clan === "Thin-blood"
        ? character.flaws
        : character.flaws.filter((f) => !isThinbloodFlaw(f.name))
