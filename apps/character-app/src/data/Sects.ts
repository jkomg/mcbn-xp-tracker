import { Character } from "./Character"

/**
 * The sects a character can be filed under (#483). These are the roster's own:
 * apps/web/app/models.py SECTS, which the bot's approve and edit wizards and the
 * wiki sync's faction map already use. A web test keeps this list equal to it, so
 * add to both or neither.
 */
export type SectOption = { value: string; label: string }

export const sects: SectOption[] = [
    { value: "Camarilla", label: "Camarilla" },
    { value: "Anarch", label: "Anarch" },
    { value: "Hecata", label: "Hecata" },
    { value: "Autarkis", label: "Autarkis" },
    { value: "NA", label: "None (NA)" },
]

const sectValues = new Set(sects.map((s) => s.value))

/** A sect staff must agree to: allowed to pick, never silently accepted. */
export const sectNeedsStaffApproval = (sect: string | undefined): boolean => sect === "Autarkis"

export const AUTARKIS_NOTE =
    "Autarkis needs staff approval. You can submit with it, and staff decide at review."

export const UNALIGNED_NOTE = "None (NA) leaves your character with no sect. Staff will check that with you."

export const sectIsUnaligned = (sect: string | undefined): boolean => sect === "NA"

/** Mortals are not asked: they have no clan, and the roster files them with no sect. */
export const sectIsAsked = (character: Character): boolean => character.age_category !== "mortal"

/**
 * Why the sheet cannot be submitted for its sect, or undefined. The server refuses
 * the same (sect_missing / sect_invalid).
 */
export const sectProblem = (character: Character): string | undefined => {
    if (!sectIsAsked(character)) return undefined
    const sect = (character.sect ?? "").trim()
    if (!sect) return "Choose your character's sect."
    if (!sectValues.has(sect)) return `"${sect}" is not a sect we recognise. Choose one.`
    return undefined
}
