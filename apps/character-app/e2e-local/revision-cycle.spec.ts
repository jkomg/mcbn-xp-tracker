import {
    approveInReview,
    auditCount,
    buildNeonate,
    expect,
    fetchDraft,
    rosterRow,
    test,
    uniqueName,
    waitForDraftId,
} from "./support"

/**
 * Manual plan Set 4 (4.1 to 4.5), end to end against the real Flask app: staff
 * send a submitted draft back with a note, the player sees the note and opens
 * the draft in a browser that has never seen it, resubmits, staff still see the
 * note, and approval puts the character on the roster.
 *
 * Not covered here: the Discord notification a send-back sends (no Discord).
 */

const NOTE = "Please spell out how Marcus Hale hurt your feeding ground.\nSecond line of the note."

test("a draft sent back is edited by the player, resubmitted and approved (Set 4)", async ({ page: staff, player, browser, baseURL }) => {
    const name = uniqueName("Revision")
    const draftId = await buildNeonate(player, name, { submit: true })

    // 4.1 Staff send it back with a note.
    await staff.goto(`/cc-admin/drafts/${draftId}`)
    await expect(staff.getByText("Awaiting Review")).toBeVisible()
    await staff.locator("#revision_notes").fill(NOTE)
    await staff.getByRole("button", { name: "Request Revision" }).click()
    await expect(staff.getByText(`Revision requested for "${name}".`)).toBeVisible()
    const sentBack = await fetchDraft(staff, draftId)
    expect(sentBack.status).toBe("revision_requested")
    // A browser sends a textarea's line break as CRLF; the note is stored as sent.
    expect(sentBack.revision_notes.replace(/\r\n/g, "\n")).toBe(NOTE)
    // One send-back, one audit row (it shares the status change's commit).
    expect(await auditCount(staff, "cc_draft_request_revision", name)).toBe(1)

    // 4.2 The player's My Characters shows the status and the note, line break kept.
    await player.goto("/player/")
    const row = player.locator(`#draft-row-${draftId}`)
    await expect(row.getByText("Revision Requested")).toBeVisible()
    await expect(row.getByText("Please spell out how Marcus Hale hurt your feeding ground.")).toBeVisible()
    await expect(row.getByText("Second line of the note.")).toBeVisible()

    // 4.3 Edit, in a browser that has never opened this draft, opens that draft.
    const fresh = await browser.newContext({ baseURL, storageState: process.env.E2E_LOCAL_PLAYER_STORAGE_STATE })
    try {
        const reopened = await fresh.newPage()
        await reopened.goto("/player/")
        await reopened.locator(`#draft-row-${draftId}`).getByRole("link", { name: "Edit" }).click()
        await expect(reopened.getByTestId("age-category-neonate-card")).toBeVisible()
        expect(await waitForDraftId(reopened)).toBe(draftId)
        await expect
            .poll(() => reopened.evaluate(() => JSON.parse(localStorage.getItem("character") ?? "{}").clan))
            .toBe("Brujah")

        // 4.3a Resubmit from the review step.
        await reopened.evaluate(() => { location.hash = "#final" })
        await expect(reopened.getByTestId("final-character-name")).toHaveText(name)
        await reopened.getByTestId("final-submit-button").click()
        await expect.poll(async () => (await fetchDraft(reopened, draftId)).status).toBe("submitted")
    } finally {
        await fresh.close()
    }

    // 4.4 Staff see it awaiting review again, with the original note still on the page.
    await staff.goto(`/cc-admin/drafts/${draftId}`)
    await expect(staff.getByText("Awaiting Review")).toBeVisible()
    await expect(staff.getByText("Please spell out how Marcus Hale hurt your feeding ground.")).toBeVisible()
    expect((await fetchDraft(staff, draftId)).revision_notes.replace(/\r\n/g, "\n")).toBe(NOTE)

    // 4.5 Approve: the roster character is made as normal.
    await approveInReview(staff, draftId)
    expect(await rosterRow(staff, name)).toEqual({ clan: "Brujah", ageCategory: "Neonate", sect: "Anarch", creationXp: 5 })
    await player.goto("/player/")
    await expect(player.getByText(name).first()).toBeVisible()
    await expect(player.locator(`#draft-row-${draftId}`)).toHaveCount(0)
})
