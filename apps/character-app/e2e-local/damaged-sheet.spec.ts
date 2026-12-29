import type { Page } from "@playwright/test"
import {
    auditCount,
    expect,
    fetchDraft,
    postApprove,
    reviewFingerprint,
    rosterCharacterExists,
    saveDraftCopy,
    submitDraft,
    test,
    uniqueName,
    type CharacterData,
} from "./support"

/**
 * Manual plan 7.15 (#598): a draft whose saved sheet holds a wrong-typed field is a *damaged*
 * draft. Staff see a red notice and no Approve button, only Request Revision and Delete Draft,
 * a hand-built approval is refused, and nothing reaches the roster.
 *
 * The sheet is replaced after the draft was submitted (`PUT`, as a player with a copy of their
 * session could) by a small one the spec writes itself. That is deliberate: the approval
 * checks the draft's fingerprint first ("this draft changed since you opened the review"), and a
 * damaged page draws no Approve form to take one from, so the spec works the fingerprint out
 * from the sheet it saved (`reviewFingerprint`). With the right fingerprint the refusal staff
 * get can only be the damaged-data check, and the spec reads which message it is: the
 * "changed since you opened" one would mean the check was never reached.
 *
 * A control draft whose `touchstones` is text (not damage) goes the same way and is approved,
 * which also shows the fingerprint is the one the app expects.
 *
 * Not run here: the part of 7.15 that needs the stored text itself to be something no endpoint
 * saves (text that is not JSON, JSON that is not an object), and "a database outage on the page".
 */

function sheetWith(extra: Record<string, unknown>) {
    return { clan: "Brujah", age_category: "neonate", sect: "Anarch", ...extra }
}

/** One draft: built from the template, submitted, then given the small sheet as the player would. */
async function submittedDraftHoldingSheet(template: CharacterData, player: Page, name: string, sheet: Record<string, unknown>) {
    const id = await saveDraftCopy(player, template, name)
    expect((await submitDraft(player, id)).status()).toBe(200)
    const saved = await player.request.put(`/api/cc/characters/${id}`, { data: { character_data: sheet } })
    expect(saved.status(), await saved.text()).toBe(200)
    return id
}

const damaged: Array<{ tag: string; field: string; extra: Record<string, unknown> }> = [
    { tag: "Attr", field: '"attributes": "strong"', extra: { attributes: "strong" } },
    { tag: "Disc", field: '"disciplines": 7', extra: { disciplines: 7 } },
    { tag: "Merits", field: '"merits": [null]', extra: { merits: [null] } },
    { tag: "Spec", field: '"skillSpecialties": {"a": 1}', extra: { skillSpecialties: { a: 1 } } },
    { tag: "Touch", field: '"touchstones": [1]', extra: { touchstones: [1] } },
]

for (const { tag, field, extra } of damaged) {
    test(`Set 7.15 ${field}: staff see the damaged notice and can only send it back or delete it, and approval is refused`, async ({
        page: staff,
        player,
        template,
    }) => {
        const name = uniqueName(`Dmg${tag}`)
        const sheet = sheetWith(extra)
        const id = await submittedDraftHoldingSheet(template, player, name, sheet)

        // The page opens (no 500): the notice, the two actions that are left, and no Approve.
        const opened = await staff.goto(`/cc-admin/drafts/${id}`)
        expect(opened?.status()).toBe(200)
        await expect(staff.getByTestId("draft-data-damaged")).toContainText("This draft's saved data is damaged")
        await expect(staff.getByRole("button", { name: "Request Revision" })).toBeVisible()
        await expect(staff.getByRole("button", { name: "Delete Draft" })).toBeVisible()
        await expect(staff.getByRole("button", { name: "Approve Character" })).toHaveCount(0)

        // A hand-built approval that carries the right fingerprint reaches the damaged-data check.
        const approve = await postApprove(staff, id, reviewFingerprint(name, sheet))
        expect(approve.status()).toBe(302)
        await staff.goto(`/cc-admin/drafts/${id}`)
        await expect(staff.getByText("Approval aborted: this draft's saved data is damaged.")).toBeVisible()
        await expect(staff.getByText("changed since you opened the review")).toHaveCount(0)
        expect((await fetchDraft(staff, id)).status).toBe("submitted")
        expect(await rosterCharacterExists(staff, name), "A damaged draft reached the roster.").toBe(false)
        expect(await auditCount(staff, "cc_draft_approve", name)).toBe(0)

        // Request Revision works, and the player can still read the draft back to fix it.
        await staff.locator("#revision_notes").fill("A field of your sheet is damaged; please reopen it and save again.")
        await staff.getByRole("button", { name: "Request Revision" }).click()
        await expect.poll(async () => (await fetchDraft(staff, id)).status).toBe("revision_requested")
        expect(await auditCount(staff, "cc_draft_request_revision", name)).toBe(1)
        const back = await fetchDraft(player, id)
        expect(back.status).toBe("revision_requested")
        expect(back.character_data).toMatchObject(extra)
    })
}

test("Set 7.15 `touchstones` as text is not damage: the page opens as before and the same approval goes through", async ({
    page: staff,
    player,
    template,
}) => {
    const name = uniqueName("DmgControl")
    const sheet = sheetWith({ touchstones: "text" })
    const id = await submittedDraftHoldingSheet(template, player, name, sheet)

    await staff.goto(`/cc-admin/drafts/${id}`)
    await expect(staff.getByRole("button", { name: "Approve Character" })).toBeVisible()
    await expect(staff.getByTestId("draft-data-damaged")).toHaveCount(0)

    // The same hand-built approval, with the fingerprint worked out the same way, is accepted:
    // so the refusals above are the damaged-data check and not the fingerprint.
    expect((await postApprove(staff, id, reviewFingerprint(name, sheet))).status()).toBe(302)
    await expect.poll(async () => (await fetchDraft(staff, id)).status).toBe("approved")
    expect(await rosterCharacterExists(staff, name)).toBe(true)
})
