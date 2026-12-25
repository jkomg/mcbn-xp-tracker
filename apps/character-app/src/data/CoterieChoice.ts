/**
 * The optional coterie pick (#395, #429): which coterie a player plans to join, or
 * that they plan to form a new one, or neither. It is a note for staff, kept on the
 * sheet as `coterie_plan` and shown on the draft review page. Nothing acts on it:
 * no membership, dots or background donation. Staff link it themselves.
 *
 * It never blocks a submit. The server (apps/web/app/cc_coterie_plan.py) keeps the
 * same limits and drops anything malformed, so keep NAME_MAX and NOTE_MAX equal.
 */
import { Character } from "./Character"

export type CoterieMode = "join" | "form" | "none"
export type CoteriePlan = NonNullable<Character["coterie_plan"]>

export const COTERIE_NAME_MAX = 80
export const COTERIE_NOTE_MAX = 300

/** What the player picked, as the sheet stores it; "none" is "not now". */
export const coterieMode = (character: Pick<Character, "coterie_plan">): CoterieMode =>
    character.coterie_plan?.mode ?? "none"

/**
 * The sheet with its coterie pick set. "none" stores an explicit "not now" with no
 * name or note; a name or note is cut to the same length the server keeps.
 */
export const withCoteriePlan = (
    character: Character,
    mode: CoterieMode,
    name: string,
    note: string,
): Character => {
    if (mode === "none") {
        return { ...character, coterie_plan: { mode: "none", name: "", note: "" } }
    }
    return {
        ...character,
        coterie_plan: {
            mode,
            name: name.slice(0, COTERIE_NAME_MAX),
            note: note.slice(0, COTERIE_NOTE_MAX),
        },
    }
}
