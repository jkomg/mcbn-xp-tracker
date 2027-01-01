import { walkNeonateToStartingXp } from "../e2e/wizard"
import {
    auditCount,
    expect,
    fetchDraft,
    saveDraftCopy,
    submitDraft,
    test,
    uniqueName,
    waitForDraftId,
    type CharacterData,
} from "./support"

/**
 * Drafts that cannot be submitted, against the real Flask app. The wizard blocks the
 * background stories itself; the server refuses the rest (a required choice left out,
 * a sheet over its XP budget, a merit or flaw missing the detail it needs) even when
 * the request is hand-built. In each server case the answer is a 422 with a stable
 * code, the draft stays a draft (editable) and no submit is audited.
 *
 * Manual plan: Set 10 (background stories, #494) through the wizard, Set 12 (merit and
 * flaw details, #482) at the API, plus the server's over-budget check (a separate
 * refusal, not plan step 2.13, which stays manual). Left manual: how each refusal reads
 * at every step of the wizard, and the other refusals
 * (Sets 11, 13 to 19), which this slice does not exercise.
 */

test("Set 10: a player who skips the background stories cannot submit, and is sent back to write them", async ({ player }) => {
    const name = uniqueName("NoStories")
    await player.goto("/player/new?new=1")
    await walkNeonateToStartingXp(player, name)
    const draftId = await waitForDraftId(player)
    await player.getByTestId("starting-xp-continue-button").click()

    // The step says what is outstanding, and lets the player move on and come back.
    await expect(player.getByTestId("background-stories-remaining")).toContainText("2 still to write")
    await player.getByTestId("background-stories-confirm-button").click()
    await expect(player.getByTestId("final-character-name")).toHaveText(name)

    // Review & Submit names the stories, will not submit, and leads back to them.
    await expect(player.getByTestId("final-missing-stories")).toContainText("Adversary")
    await expect(player.getByTestId("final-missing-stories")).toContainText("Resources")
    await expect(player.getByTestId("final-submit-button")).toBeDisabled()
    const stored = await fetchDraft(player, draftId)
    expect(stored.status).toBe("draft")
    expect(stored.character_data?.background_stories ?? {}).toEqual({})

    // Writing them is enough: the same draft then submits.
    await player.getByTestId("final-go-to-background-stories").click()
    await player
        .getByTestId("background-story-Adversary-text")
        .fill("Marcus Hale, a Ventrue who lost a feeding ground to her and has not forgotten.")
    await player.getByTestId("background-story-Resources-text").fill("Night-shift pharmacy work and a small inheritance.")
    await player.getByTestId("nickname-resources").fill("Night pharmacy")
    await player.getByTestId("nickname-resources").blur()
    await expect(player.getByTestId("background-stories-remaining")).toHaveCount(0)
    await player.getByTestId("background-stories-confirm-button").click()
    await expect(player.getByTestId("final-missing-stories")).toHaveCount(0)
    await expect(player.getByTestId("final-submit-button")).toBeEnabled()
    await player.getByTestId("final-submit-button").click()
    await expect.poll(async () => (await fetchDraft(player, draftId)).status).toBe("submitted")
})

type Refusal = {
    step: string
    tag: string
    edit: (data: CharacterData) => void
    status: number
    code: string
    message: RegExp
}

const refusals: Refusal[] = [
    {
        step: "Set 10 a sheet with no stories at all",
        tag: "StoriesGone",
        edit: (data) => { data.background_stories = {} },
        status: 422,
        code: "missing_background_stories",
        message: /still need their story/,
    },
    {
        step: "Over budget: a sheet whose raised attribute costs more than the Starting XP budget",
        tag: "OverBudget",
        // Strength 4 to 5 costs 25 XP against the neonate's 15.
        edit: (data) => {
            const attributes = data.attributes as Record<string, number>
            attributes.strength = 5
        },
        status: 422,
        code: "over_xp_budget",
        message: /XP over your Starting XP budget/,
    },
    {
        step: "Set 12 a Folkloric Bane flaw with no detail",
        tag: "NoDetail",
        edit: (data) => {
            const flaws = data.flaws as Array<Record<string, unknown>>
            flaws.push({ name: "Folkloric Bane", level: 1 })
        },
        status: 422,
        code: "missing_merit_detail",
        message: /need a detail before they can be submitted/,
    },
]

for (const { step, tag, edit, status, code, message } of refusals) {
    test(`${step} is refused at submit and stays a draft`, async ({ page: staff, player, template }) => {
        const name = uniqueName(tag)
        const id = await saveDraftCopy(player, template, name, edit)

        const response = await submitDraft(player, id)
        expect(response.status()).toBe(status)
        const body = (await response.json()) as { code: string; error: string }
        expect(body.code).toBe(code)
        expect(body.error).toMatch(message)

        // Stored: still a draft, in the player's list with the status `draft`.
        const draft = await fetchDraft(player, id)
        expect(draft.status).toBe("draft")
        const mine = (await (await player.request.get("/api/cc/characters")).json()) as Array<{ id: string; status: string }>
        expect(mine.find((row) => row.id === id)?.status).toBe("draft")
        expect(await auditCount(staff, "cc_draft_submitted", name)).toBe(0)
    })
}

test("a refused draft can be fixed and then submits", async ({ page: staff, player, template }) => {
    const name = uniqueName("FixedSubmit")
    const id = await saveDraftCopy(player, template, name, (data) => { data.background_stories = {} })
    expect((await submitDraft(player, id)).status()).toBe(422)

    // Put the stories back with a plain save, as the creator's autosave does.
    const saved = await player.request.put(`/api/cc/characters/${id}`, {
        data: { character_data: { ...structuredClone(template), name } },
    })
    expect(saved.status(), await saved.text()).toBe(200)
    expect((await submitDraft(player, id)).status()).toBe(200)
    expect((await fetchDraft(player, id)).status).toBe("submitted")
    await staff.goto("/cc-admin/drafts")
    await expect(staff.getByText(name).first()).toBeVisible()
    expect(await auditCount(staff, "cc_draft_submitted", name)).toBe(1)
})
