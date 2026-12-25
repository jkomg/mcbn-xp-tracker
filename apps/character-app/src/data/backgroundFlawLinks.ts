/**
 * Which background a flaw modifies (#264).
 *
 * The catalogue groups flaws by category, and a few categories are named for one
 * background: Haven (Haunted, Creepy, Compromised), Mask (Known Corpse, Known
 * Blankbody) and Fame (Banned From...). A flaw in such a category belongs to
 * that background, unless it excludes it (No Haven, Destitute, Disliked and
 * Despised stand for having none). Every draft save stamps that link onto the
 * flaw as `background`, and only while the sheet holds the background; a flaw
 * taken without one stays unlinked. Flaws picked at the predator type are
 * linked too.
 *
 * The web app reads the link back for coterie donations
 * (apps/web/app/cc_flaw_links.py) and treats it as untrusted: it is shown only
 * when it still names a background the sheet holds.
 */
import type { Character, MeritFlaw } from "./Character"
import { backgroundStoryGroups } from "./backgroundStories"
import { advancedMeritsAndFlaws, essentialMeritsAndFlaws } from "./MeritsAndFlaws"
import { loresheetGrantLists } from "./loresheetGrants"
import { listsWithPredatorTypeGrants } from "./predatorTypeGrants"

// Category titles lead with an emoji ("🏠 Haven"); the name is what follows.
const categoryName = (title: string): string => title.replace(/^[^\p{L}\p{N}]+/u, "").trim()

/** Background groups that name exactly one background, by group key. */
const singleBackgroundByKey = new Map<string, string>(
    backgroundStoryGroups
        .filter((group) => group.kind === "background" && group.names.length === 1)
        .map((group) => [group.key, group.names[0]])
)

const buildParents = (): Map<string, string> => {
    const parents = new Map<string, string>()
    // Essential first, advanced after, so a name in both takes the advanced link
    // as the picker does.
    for (const category of [...essentialMeritsAndFlaws, ...advancedMeritsAndFlaws]) {
        const background = singleBackgroundByKey.get(categoryName(category.title))
        if (!background) continue
        for (const flaw of category.flaws) {
            if (flaw.excludes.includes(background)) parents.delete(flaw.name)
            else parents.set(flaw.name, background)
        }
    }
    return parents
}

const PARENTS = buildParents()

/** A name as compared: case and runs of whitespace ignored (cc_flaw_links.py does the same). */
const nameKey = (name: string): string => name.toLowerCase().split(/\s+/).filter(Boolean).join(" ")

const PARENT_BY_KEY = new Map<string, string>([...new Set(PARENTS.values())].map((name) => [nameKey(name), name]))

/** The backgrounds flaws link to. apps/web/app/cc_flaw_links.py lists the same names. */
export const linkParentNames = (): string[] => [...PARENT_BY_KEY.values()].sort()

/** The background the catalogue ties a flaw to, if any. */
export const flawParentBackground = (flawName: string): string | undefined => PARENTS.get(flawName)

/** Every background name the sheet holds, grants included. */
export const heldBackgroundNames = (character: Character): Set<string> => {
    const names = new Set<string>()
    for (const list of [
        listsWithPredatorTypeGrants(character).backgrounds,
        loresheetGrantLists(character).backgrounds,
    ]) {
        for (const background of list) if (background.level > 0) names.add(background.name)
    }
    // The picker keeps some backgrounds in `merits`, not `backgrounds` (Mask: its
    // category is not one getKnownBackgroundNames() lists). A parent in the link
    // table counts wherever it is stored; no other merit does.
    for (const merit of character.merits ?? []) {
        const parent = PARENT_BY_KEY.get(nameKey(merit.name))
        if (parent !== undefined && merit.level > 0) names.add(parent)
    }
    return names
}

/**
 * One flaw with its link set to the catalogue's parent while the sheet holds
 * it, else cleared. Only the catalogue links a flaw: a link set any other way
 * is dropped, so it can never name something the creator did not choose.
 * Every other field, a #482 `detail` included, is kept.
 */
const linked = (flaw: MeritFlaw, held: Set<string>): MeritFlaw => {
    const parent = flawParentBackground(flaw.name)
    if (parent !== undefined && held.has(parent)) {
        return flaw.background === parent ? flaw : { ...flaw, background: parent }
    }
    if (flaw.background === undefined) return flaw
    const { background: _dropped, ...rest } = flaw
    return rest
}

const linkAll = (items: MeritFlaw[], held: Set<string>): MeritFlaw[] => {
    const next = items.map((item) => (item.type === "flaw" ? linked(item, held) : item))
    return next.every((item, i) => item === items[i]) ? items : next
}

/**
 * The character with `background` set on each flaw that belongs to a held
 * background: the sheet's flaws and the flaws picked at the predator type
 * (a Trapdoor's Creepy), which are kept under `predatorType`, not `flaws`.
 */
export const linkBackgroundFlaws = (character: Character): Character => {
    const picks = character.predatorType?.pickedMeritsAndFlaws
    const hasPicks = Array.isArray(picks) && picks.some((pick) => pick.type === "flaw")
    if (!Array.isArray(character.flaws) || (character.flaws.length === 0 && !hasPicks)) return character
    const held = heldBackgroundNames(character)
    const flaws = linkAll(character.flaws, held)
    const pickedMeritsAndFlaws = hasPicks ? linkAll(picks, held) : picks
    if (flaws === character.flaws && pickedMeritsAndFlaws === picks) return character
    return {
        ...character,
        flaws,
        ...(pickedMeritsAndFlaws !== picks
            ? { predatorType: { ...character.predatorType, pickedMeritsAndFlaws } }
            : {})
    }
}

/** Draft payload for the server: the sheet with its background flaws linked. */
export const withBackgroundFlawLinks = <T>(characterData: T): T => {
    if (!characterData || typeof characterData !== "object") return characterData
    const character = characterData as unknown as Character
    if (!Array.isArray(character.flaws)) return characterData
    return linkBackgroundFlaws(character) as unknown as T
}
