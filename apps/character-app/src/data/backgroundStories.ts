/**
 * Background and flaw write-ups (#494).
 *
 * The prompts, which merit/flaw names they cover and which need an influence
 * sphere come from packages/rules/background_stories.json; the spheres from
 * influence_spheres.json. apps/web/app/cc_background_stories.py reads the same
 * files and refuses a submission with anything missing, so keep the logic here
 * in step with it.
 */
import storyRules from "~rules/background_stories.json"
import sphereRules from "~rules/influence_spheres.json"
import { BackgroundStory, Character } from "./Character"
import { characterLoresheetEffects } from "./loresheetGrants"
import { predatorTypeGrants } from "./predatorTypeGrants"

export type BackgroundStoryGroup = {
    key: string
    names: string[]
    kind: "background" | "flaw"
    sphere?: boolean
    questions: string[]
    level_questions?: Record<string, string[]>
}

export type InfluenceSphere = { name: string; levels: string[] }

export const backgroundStoryGroups = storyRules.groups as BackgroundStoryGroup[]
export const influenceSpheres = sphereRules.spheres as InfluenceSphere[]

const groupByName = new Map<string, BackgroundStoryGroup>(
    backgroundStoryGroups.flatMap((group) => group.names.map((name) => [name, group] as const))
)
const sphereByName = new Map(influenceSpheres.map((sphere) => [sphere.name, sphere]))

export type RequiredStory = {
    group: BackgroundStoryGroup
    picks: { name: string; level: number }[]
    /** Highest rating among the picks in this group. */
    level: number
    questions: string[]
}

// A background on the roster never goes above this (cc_background_stories.py).
const MAX_BACKGROUND_DOTS = 5

/**
 * Every story-relevant pick with the rating approval gives it. Sheet and
 * predator picks of one name take the highest rating; loresheet backgrounds
 * add to that (the Wolves are not the Allies you bought), up to five, as
 * roster_backgrounds() does on approval. Backgrounds staff place by hand
 * (scoped ones, Status, Domain) aren't added to the roster, so they don't add
 * here either: the write-up takes the higher of that total and the highest
 * by-hand rating, whatever order the dots were taken in. Keep in step with
 * _pick_levels() in cc_background_stories.py.
 */
const allPicks = (character: Character): { name: string; level: number }[] => {
    const base = new Map<string, number>()
    const added = new Map<string, number>()
    const byHand = new Map<string, number>()
    const max = (map: Map<string, number>, name: string, level: number) =>
        map.set(name, Math.max(map.get(name) ?? 0, level))
    for (const pick of [
        ...(character.backgrounds ?? []),
        ...character.merits,
        ...character.flaws,
        ...character.predatorType.pickedMeritsAndFlaws,
        // Sandman's Resources and the like are never on the sheet lists.
        ...predatorTypeGrants(character),
    ]) {
        max(base, pick.name, pick.level)
    }
    // Nor are the backgrounds and flaws loresheet dots grant (#479).
    for (const grant of characterLoresheetEffects(character).grants) {
        if (grant.kind === "background" && !grant.by_hand) {
            added.set(grant.name, (added.get(grant.name) ?? 0) + grant.level)
            if (!base.has(grant.name)) base.set(grant.name, 0)
        } else if (grant.kind === "background") {
            max(byHand, grant.name, grant.level)
            if (!base.has(grant.name)) base.set(grant.name, 0)
        } else if (grant.kind === "flaw") {
            max(base, grant.name, grant.level)
        }
    }
    return [...base.keys()].map((name) => ({
        name,
        level: Math.max(
            (added.has(name) ? Math.min(MAX_BACKGROUND_DOTS, (base.get(name) ?? 0) + added.get(name)!) : base.get(name) ?? 0),
            byHand.get(name) ?? 0
        ),
    }))
}

/** The write-ups this character needs, in the order of the rules file. */
export const getRequiredStories = (character: Character): RequiredStory[] => {
    const found = new Map<string, RequiredStory>()
    for (const pick of allPicks(character)) {
        const group = groupByName.get(pick.name)
        if (!group) continue
        let entry = found.get(group.key)
        if (!entry) {
            entry = { group, picks: [], level: 0, questions: [] }
            found.set(group.key, entry)
        }
        entry.picks.push({ name: pick.name, level: pick.level })
        entry.level = Math.max(entry.level, pick.level)
    }
    return backgroundStoryGroups
        .filter((group) => found.has(group.key))
        .map((group) => {
            const entry = found.get(group.key)!
            return {
                ...entry,
                questions: group.level_questions?.[String(entry.level)] ?? group.questions,
            }
        })
}

export const getSphere = (name: string | undefined) => (name ? sphereByName.get(name) : undefined)

/** '' when complete, otherwise what is still missing ("write-up", "sphere"). */
export const storyGap = (required: RequiredStory, story: BackgroundStory | undefined): string => {
    const gaps: string[] = []
    if (!(story?.text ?? "").trim()) gaps.push("write-up")
    if (required.group.sphere && !getSphere(story?.sphere)) gaps.push("sphere")
    return gaps.join(" and ")
}

/** Group keys still missing a write-up or sphere. Submission is refused while any remain. */
export const getMissingStories = (character: Character): string[] =>
    getRequiredStories(character)
        .filter((required) => storyGap(required, character.background_stories?.[required.group.key]))
        .map((required) => required.group.key)
