import { describe, expect, it } from "vitest"
import {
    applyCharacterCompatibilityPatches,
    getEmptyCharacter,
    parseStoredDraft,
    patchV10ToV11Compatibility,
    patchV9ToV10Compatibility,
    schemaVersion,
} from "~/data/Character"

const inMemoriamRecord = {
    use_standard: true,
    embrace_age: "",
    eras: [],
    total_xp: 0,
    total_humanity_loss: 0,
    humanity_sacrifice: false,
    starting_touchstones: [],
    era_xp_spends: [],
}

describe("parseStoredDraft", () => {
    it("moves a v6 draft's backgrounds out of merits, though it already parses", () => {
        // backgrounds has a schema default, so a v6 draft validates as it stands.
        // Parsing before patching would stamp it current with no backgrounds,
        // and approval would then have nothing to sync onto the roster.
        const { backgrounds: _omitted, ...rest } = getEmptyCharacter()
        const haven = { name: "Haven", level: 2, summary: "", excludes: [], type: "merit" }
        const flaw = { name: "Bond Junkie", level: 1, summary: "", excludes: [], type: "flaw" }

        const character = parseStoredDraft({ ...rest, version: 6, merits: [haven, flaw] })

        expect(character.backgrounds.map((b) => b.name)).toEqual(["Haven"])
        expect(character.merits.map((m) => m.name)).toEqual(["Bond Junkie"])
        expect(character.version).toBe(schemaVersion)
    })

    it("rejects data that no patch can make valid", () => {
        expect(() => parseStoredDraft({ ...getEmptyCharacter(), attributes: "nonsense" })).toThrow()
    })
})

describe("character compatibility patches", () => {
    it("adds ceremonies to pre-v6 characters", () => {
        const parsed: Record<string, unknown> = {
            version: 5,
            rituals: [],
            availableDisciplineNames: [],
            predatorType: {
                pickedMeritsAndFlaws: []
            }
        }

        applyCharacterCompatibilityPatches(parsed)

        expect(parsed.ceremonies).toEqual([])
        expect(parsed.version).toBe(schemaVersion)
    })
})

describe("v7 -> v8: persisted creation-XP baselines", () => {
    const v7Character = (): Record<string, unknown> => ({
        version: 7,
        rituals: [],
        ceremonies: [],
        availableDisciplineNames: [],
        predatorType: { pickedMeritsAndFlaws: [] },
        attributes: { strength: 4, dexterity: 2 },
        skills: { brawl: 3 },
        loresheet_purchases: [{ loresheet_id: "a", dot: 2 }],
    })

    it("stamps the current version", () => {
        const parsed = v7Character()
        applyCharacterCompatibilityPatches(parsed)
        expect(parsed.version).toBe(schemaVersion)
    })

    it("does NOT backfill baselines from current ratings", () => {
        // Deliberate: a v7 draft may already have spent XP on attributes or
        // skills. Seeding the baseline from the raised values would record
        // that spend as zero and silently refund the player. Leaving the
        // fields absent makes computeCcXpSpent fall back to loresheet-only
        // spend, which is exactly what these drafts were already shown.
        const parsed = v7Character()
        applyCharacterCompatibilityPatches(parsed)
        expect(parsed.cc_base_attributes).toBeUndefined()
        expect(parsed.cc_base_skills).toBeUndefined()
    })

    it("leaves an existing baseline untouched", () => {
        const parsed = v7Character()
        parsed.cc_base_attributes = { strength: 1 }
        parsed.cc_base_skills = { brawl: 1 }
        applyCharacterCompatibilityPatches(parsed)
        expect(parsed.cc_base_attributes).toEqual({ strength: 1 })
        expect(parsed.cc_base_skills).toEqual({ brawl: 1 })
    })

    it("keeps the character parseable end to end", () => {
        const parsed = v7Character()
        applyCharacterCompatibilityPatches(parsed)
        expect(parsed.cc_xp_budget).toBe(0)
        expect(parsed.loresheet_purchases).toEqual([{ loresheet_id: "a", dot: 2 }])
    })
})

describe("v9 -> v10: loresheet choices", () => {
    it("gives a v9 draft an empty choice record and stamps it current", () => {
        const { loresheet_choices: _omitted, ...rest } = getEmptyCharacter()
        const merit = { name: "High Clan: Peacock", level: 1, summary: "", excludes: [], type: "merit" }
        const character = parseStoredDraft({ ...rest, version: 9, merits: [merit] })
        expect(character.loresheet_choices).toEqual({})
        // An untagged Freebies dot is left as it was saved.
        expect(character.merits).toEqual([merit])
        expect(character.version).toBe(schemaVersion)
    })

    it("keeps choices already made, and replaces a malformed record", () => {
        const kept: Record<string, unknown> = { loresheet_choices: { "the-nictuku:4:1": { split: { Postern: 2 } } } }
        patchV9ToV10Compatibility(kept)
        expect(kept.loresheet_choices).toEqual({ "the-nictuku:4:1": { split: { Postern: 2 } } })
        const broken: Record<string, unknown> = { loresheet_choices: [] }
        patchV9ToV10Compatibility(broken)
        expect(broken.loresheet_choices).toEqual({})
    })
})

describe("v10 -> v11: Standard Ancilla starting Blood Potency and Humanity (#626)", () => {
    const standardAncilla = (over: Record<string, unknown> = {}): Record<string, unknown> => ({
        ...getEmptyCharacter(),
        age_category: "ancilla",
        in_memoriam: { ...inMemoriamRecord, use_standard: true },
        generation: 13,
        bloodPotency: 1,
        humanity: 7,
        version: 10,
        ...over,
    })

    it("lifts a saved v10 Standard Ancilla draft from 1 / 7 to 2 / 6 on load", () => {
        const character = parseStoredDraft(standardAncilla())
        expect(character).toMatchObject({ bloodPotency: 2, humanity: 6 })
        expect(character.version).toBe(schemaVersion)
    })

    it("keeps a predator type's change on top", () => {
        // Blood Leech: Blood Potency +1, Humanity -1 (saved as 2 and 6 before the fix).
        const character = parseStoredDraft(standardAncilla({ bloodPotency: 2, humanity: 6 }))
        expect(character).toMatchObject({ bloodPotency: 3, humanity: 5 })
    })

    it("does not give a 10th/11th generation a second point (its base was already 2)", () => {
        const character = parseStoredDraft(standardAncilla({ generation: 11, bloodPotency: 2 }))
        expect(character).toMatchObject({ bloodPotency: 2, humanity: 6 })
    })

    it("keeps a Humanity or Blood Potency moved since, and never goes below 0", () => {
        expect(parseStoredDraft(standardAncilla({ humanity: 5, bloodPotency: 4 }))).toMatchObject({
            bloodPotency: 5,
            humanity: 4,
        })
        expect(parseStoredDraft(standardAncilla({ humanity: 0, bloodPotency: 0 }))).toMatchObject({
            bloodPotency: 1,
            humanity: 0,
        })
    })

    it("applies once: a draft already at v11, or with no version, is left as it is", () => {
        const once = standardAncilla()
        applyCharacterCompatibilityPatches(once)
        applyCharacterCompatibilityPatches(once)
        expect(once).toMatchObject({ bloodPotency: 2, humanity: 6, version: schemaVersion })
        const { version: _omitted, ...unversioned } = standardAncilla()
        const patched: Record<string, unknown> = { ...unversioned }
        patchV10ToV11Compatibility(patched)
        expect(patched).toMatchObject({ bloodPotency: 1, humanity: 7 })
    })

    it("leaves every other v10 character untouched", () => {
        const others: Record<string, unknown>[] = [
            standardAncilla({ age_category: "neonate" }),
            standardAncilla({ age_category: "fledgling" }),
            standardAncilla({ in_memoriam: { ...inMemoriamRecord, use_standard: false } }),
            standardAncilla({ in_memoriam: undefined }),
        ]
        for (const draft of others) {
            expect(parseStoredDraft(draft)).toMatchObject({ bloodPotency: 1, humanity: 7 })
        }
    })
})
