import {
    approveInReview,
    auditCount,
    expect,
    fetchDraft,
    putEditedSheet,
    rosterCharacterExists,
    rosterRow,
    saveDraftCopy,
    submitDraft,
    test,
    uniqueName,
    type CharacterData,
} from "./support"

/**
 * Manual plan Set 7 (robustness and tampering), against the real Flask app. The server
 * no longer trusts the draft's own budget, clan or age: a player who edits the saved
 * sheet by hand (the same PUT the creator autosaves through) must still get what
 * approval would have worked out, and no more.
 *
 * Each case saves a copy of a finished sheet, submits it, edits the stored sheet as the
 * player would, and has staff approve it from the review page. The sheet is built by the
 * real wizard once per run (the `template` fixture); the edits are made on top of it.
 *
 * Covers 7.1 to 7.5 and 7.9 and the ownership and role checks around them. Left manual:
 * 7.6 to 7.8 and 7.10 to 7.16 (they need a database write, a stale format, a raw
 * request body or pages this spec does not open).
 */

const approvals: Array<{
    step: string
    tag: string
    edit: (data: CharacterData) => void
    expected: { clan: string; ageCategory: string; creationXp: number }
}> = [
    {
        step: "7.1 a neonate claiming a 500 XP budget banks at most 5",
        tag: "Budget500",
        edit: (data) => { data.cc_xp_budget = 500 },
        expected: { clan: "Brujah", ageCategory: "Neonate", creationXp: 5 },
    },
    {
        step: "7.2 a ghoul claiming a 50 XP budget banks 0",
        tag: "Ghoul50",
        edit: (data) => { data.age_category = "ghoul"; data.cc_xp_budget = 50 },
        expected: { clan: "Brujah", ageCategory: "Ghoul", creationXp: 0 },
    },
    {
        step: "7.3 inherited XP is ignored entirely",
        tag: "Inherited",
        edit: (data) => { data.inherited_xp = 20 },
        expected: { clan: "Brujah", ageCategory: "Neonate", creationXp: 5 },
    },
    {
        step: "7.4 a clan that does not exist is stored blank, not as the junk string",
        tag: "JunkClan",
        edit: (data) => { data.clan = "Definitely Not A Clan" },
        expected: { clan: "", ageCategory: "Neonate", creationXp: 5 },
    },
    {
        // The plan says the roster falls back to Neonate. Pricing does not: an age the app
        // does not know gets no budget (cc_normalize.known_cc_age_category), so nothing banks.
        step: "7.5 an age category that does not exist falls back to Neonate on the roster, and banks nothing",
        tag: "Methuselah",
        edit: (data) => { data.age_category = "methuselah" },
        expected: { clan: "Brujah", ageCategory: "Neonate", creationXp: 0 },
    },
]

for (const { step, tag, edit, expected } of approvals) {
    test(`Set ${step}`, async ({ page: staff, player, template }) => {
        const name = uniqueName(tag)
        const id = await saveDraftCopy(player, template, name)
        expect((await submitDraft(player, id)).status()).toBe(200)

        // The hand edit, after submit, as a player with a copy of their session would.
        const edited = await putEditedSheet(player, id, edit)
        expect(edited.status(), await edited.text()).toBe(200)

        await approveInReview(staff, id)
        const row = await rosterRow(staff, name)
        expect({ clan: row.clan, ageCategory: row.ageCategory, creationXp: row.creationXp }).toEqual(expected)
    })
}

test("Set 7.9 a damaged backgrounds list blocks approval, can be sent back, and nothing reaches the roster", async ({ page: staff, player, template }) => {
    const name = uniqueName("BadBackgrounds")
    const id = await saveDraftCopy(player, template, name)
    expect((await submitDraft(player, id)).status()).toBe(200)
    expect((await putEditedSheet(player, id, (data) => { data.backgrounds = 7 })).status()).toBe(200)

    await staff.goto(`/cc-admin/drafts/${id}`)
    await expect(staff.getByTestId("backgrounds-problem")).toContainText("Approval is blocked: its backgrounds are not a list")
    await staff.getByRole("button", { name: "Approve Character" }).click()
    await expect(staff.getByText("Approval aborted: its backgrounds are not a list.")).toBeVisible()
    expect((await fetchDraft(staff, id)).status).toBe("submitted")
    expect(await rosterCharacterExists(staff, name), "A character reached the roster from a draft whose approval was refused.").toBe(false)

    // Send back still works, and writes its audit row.
    await staff.locator("#revision_notes").fill("Your backgrounds did not save properly; please reopen and save again.")
    await staff.getByRole("button", { name: "Request Revision" }).click()
    await expect.poll(async () => (await fetchDraft(staff, id)).status).toBe("revision_requested")
    expect(await auditCount(staff, "cc_draft_request_revision", name)).toBe(1)
})

test("a player cannot reach, change or approve what is not theirs, and an approved draft is locked", async ({ page: staff, player, otherPlayer, template }) => {
    const name = uniqueName("Ownership")
    const id = await saveDraftCopy(player, template, name)
    expect((await submitDraft(player, id)).status()).toBe(200)

    // Another player: closed on every verb the creator uses.
    expect((await otherPlayer.request.get(`/api/cc/characters/${id}`)).status()).toBe(403)
    expect((await otherPlayer.request.put(`/api/cc/characters/${id}`, { data: { character_data: {} } })).status()).toBe(403)
    expect((await otherPlayer.request.post(`/api/cc/characters/${id}/submit`)).status()).toBe(403)
    expect((await otherPlayer.request.delete(`/api/cc/characters/${id}`)).status()).toBe(403)
    // ...and their own list does not hold it.
    const theirs = (await (await otherPlayer.request.get("/api/cc/characters")).json()) as Array<{ id: string }>
    expect(theirs.map((draft) => draft.id)).not.toContain(id)
    // The sheet itself is untouched by all of that.
    expect((await fetchDraft(staff, id)).character_data?.clan).toBe("Brujah")

    // Staff-only pages and actions are closed to a player, the owner included.
    for (const path of ["/cc-admin/drafts", `/cc-admin/drafts/${id}`]) {
        const response = await player.request.get(path, { maxRedirects: 0 })
        expect([302, 403], `${path} for a player`).toContain(response.status())
        expect(await response.text()).not.toContain("Approve Character")
    }
    // A hand-built approval from the player's own session, with a real CSRF token read from a
    // page they can open (so it is the staff check that refuses it, not the token): sent to the
    // login page, and the draft stays as it was.
    await player.goto("/player/")
    const token = await player.locator('meta[name="csrf-token"]').getAttribute("content")
    expect(token, "No CSRF token on the player page.").toBeTruthy()
    const forged = await player.request.post(`/cc-admin/drafts/${id}/approve`, {
        form: { csrf_token: token as string, reviewed_fingerprint: "x" },
        maxRedirects: 0,
    })
    expect(forged.status()).toBe(302)
    expect(forged.headers()["location"]).toContain("login")
    expect((await fetchDraft(staff, id)).status).toBe("submitted")
    expect(await rosterCharacterExists(staff, name)).toBe(false)

    // After approval the draft is locked: even its owner cannot edit or delete it.
    await approveInReview(staff, id)
    expect(await rosterCharacterExists(staff, name)).toBe(true)
    const edit = await putEditedSheet(player, id, (data) => { data.clan = "Toreador" })
    expect(edit.status()).toBe(422)
    expect(await edit.text()).toContain("Cannot edit a draft with status: approved")
    expect((await player.request.delete(`/api/cc/characters/${id}`)).status()).toBe(422)
    expect((await rosterRow(staff, name)).clan).toBe("Brujah")
})

test("without a session the creator API and the staff pages send you to the login", async ({ browser, baseURL }) => {
    const context = await browser.newContext({ baseURL, storageState: { cookies: [], origins: [] } })
    try {
        const refused = [
            await context.request.get("/api/cc/characters", { maxRedirects: 0 }),
            await context.request.get("/api/cc/eligibility", { maxRedirects: 0 }),
            await context.request.post("/api/cc/characters", {
                data: { character_name: "Nobody", character_data: {} },
                maxRedirects: 0,
            }),
            await context.request.get("/cc-admin/drafts", { maxRedirects: 0 }),
        ]
        for (const response of refused) {
            expect(response.status(), response.url()).toBe(302)
            expect(response.headers()["location"], response.url()).toContain("login")
        }
    } finally {
        await context.close()
    }
})
