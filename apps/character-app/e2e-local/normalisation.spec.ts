import {
    approveInReview,
    expect,
    rosterRow,
    saveDraftCopy,
    submitDraft,
    test,
    uniqueName,
    type CharacterData,
} from "./support"

/**
 * Manual plan Set 6 (name and category normalisation), at the approval end, against the
 * real Flask app: the creator and the roster spell clans and ages differently, and
 * approval has to file each character under the roster's own spelling or its clan
 * filters, XP and the bot's roster endpoint break.
 *
 * Each case saves a copy of a finished sheet with its clan or age category set the way
 * the creator writes it (the wizard is walked once per run for the sheet; its clan and age
 * pages are not re-walked here), submits it, approves it from the review page, and reads
 * the roster back: the edit form, and the roster list filtered by clan.
 *
 * Covers 6.1 to 6.5 and 6.7. Left manual: 6.6 and 6.8 (the wizard's own clan and basics
 * steps for a ghoul, and switching from neonate to mortal after spending) and 6.9 to 6.11
 * (loresheet dots removed on a clan change).
 */

const cases: Array<{
    steps: string
    tag: string
    edit: (data: CharacterData) => void
    roster: { clan: string; ageCategory: string; creationXp: number }
    filter: string | null
}> = [
    {
        steps: "6.1 and 6.2 a Ministry character reads The Ministry, and the clan filter finds it",
        tag: "Ministry",
        edit: (data) => { data.clan = "Ministry" },
        roster: { clan: "The Ministry", ageCategory: "Neonate", creationXp: 5 },
        filter: "The Ministry",
    },
    {
        steps: "6.3 a Thin-blood reads Thin-Blood, and the clan filter finds it",
        tag: "ThinBlood",
        edit: (data) => { data.clan = "Thin-blood" },
        roster: { clan: "Thin-Blood", ageCategory: "Neonate", creationXp: 5 },
        filter: "Thin-Blood",
    },
    {
        steps: "6.4 and 6.5 a ghoul stays a Ghoul, not an Ancilla, with 0 creation XP",
        tag: "Ghoul",
        edit: (data) => { data.age_category = "ghoul" },
        roster: { clan: "Brujah", ageCategory: "Ghoul", creationXp: 0 },
        filter: null,
    },
    {
        steps: "6.7 a mortal has Mortal as both clan and age category",
        tag: "Mortal",
        edit: (data) => { data.age_category = "mortal"; data.clan = "" },
        roster: { clan: "Mortal", ageCategory: "Mortal", creationXp: 0 },
        filter: null,
    },
]

for (const { steps, tag, edit, roster, filter } of cases) {
    test(`Set ${steps}`, async ({ page: staff, player, template }) => {
        const name = uniqueName(tag)
        const id = await saveDraftCopy(player, template, name, edit)
        const submitted = await submitDraft(player, id)
        expect(submitted.status(), await submitted.text()).toBe(200)

        await approveInReview(staff, id)
        expect(await rosterRow(staff, name)).toEqual({ ...roster, sect: expect.any(String) })

        if (filter) {
            await staff.goto(`/roster/?clan=${encodeURIComponent(filter)}`)
            await expect(staff.locator('select[name="clan"]')).toHaveValue(filter)
            await expect(staff.getByText(name).first()).toBeVisible()
            // A filter for a clan it is not does not list it. The page is checked to have
            // loaded with that filter first, so an empty or error page cannot pass.
            await staff.goto("/roster/?clan=Toreador")
            await expect(staff.locator('select[name="clan"]')).toHaveValue("Toreador")
            await expect(staff.getByText(name)).toHaveCount(0)
        }
    })
}
