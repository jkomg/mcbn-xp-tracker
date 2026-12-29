import type { APIResponse } from "@playwright/test"
import {
    approveInReview,
    auditCount,
    expect,
    fetchDraft,
    putEditedSheet,
    rosterCharacterExists,
    rosterHero,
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
 * Covers 7.1 to 7.5, one variant of 7.9 (`backgrounds = 7`) and the ownership, rollout-gate
 * and role checks around them. Left manual: the other 7.9 variants, and 7.6 to 7.8 and
 * 7.10 to 7.16 (they need a database write, a stale format, a raw request body or pages
 * this spec does not open).
 */

/**
 * The finished template spends none of a neonate's 15 XP, so honestly it banks 5, which is also the
 * banking cap (MAX_BANKED_XP in packages/rules/cc_xp.json). A tampered budget that the server
 * wrongly trusted would be clipped back to 5 and look identical. Cases that tamper with the
 * budget therefore first spend 12 XP on skills (cc_xp._spent_on_traits: each dot costs its new
 * rating x 3, measured against cc_base_skills): Academics 0 to 2 is 3 + 6 and Craft 0 to 1 is 3.
 * That leaves 3, so an honest approval banks 3, and a trusted 500 budget or 20 inherited XP
 * would show as 5. The review page's own figures are checked first, so the premise is not assumed.
 */
function spendTwelve(data: CharacterData) {
    const skills = data.skills as Record<string, number>
    skills.academics = 2
    skills.craft = 1
}

const approvals: Array<{
    step: string
    tag: string
    edit: (data: CharacterData) => void
    /** What the review page says approval will use, checked before staff approve. */
    review?: { budget: number; spent: number; banks: number }
    expected: { clan: string; ageCategory: string; creationXp: number; meta: string }
}> = [
    {
        step: "7.1 a neonate claiming a 500 XP budget banks what it has left of 15 (3), not 5",
        tag: "Budget500",
        edit: (data) => { spendTwelve(data); data.cc_xp_budget = 500 },
        review: { budget: 15, spent: 12, banks: 3 },
        expected: { clan: "Brujah", ageCategory: "Neonate", creationXp: 3, meta: "Brujah · Anarch · Neonate" },
    },
    {
        step: "7.2 a ghoul claiming a 50 XP budget banks 0",
        tag: "Ghoul50",
        edit: (data) => { data.age_category = "ghoul"; data.cc_xp_budget = 50 },
        expected: { clan: "Brujah", ageCategory: "Ghoul", creationXp: 0, meta: "Brujah · Anarch · Ghoul" },
    },
    {
        step: "7.3 inherited XP is ignored entirely",
        tag: "Inherited",
        edit: (data) => { spendTwelve(data); data.inherited_xp = 20 },
        review: { budget: 15, spent: 12, banks: 3 },
        expected: { clan: "Brujah", ageCategory: "Neonate", creationXp: 3, meta: "Brujah · Anarch · Neonate" },
    },
    {
        step: "7.4 a clan that does not exist is stored blank, not as the junk string",
        tag: "JunkClan",
        edit: (data) => { data.clan = "Definitely Not A Clan" },
        expected: { clan: "", ageCategory: "Neonate", creationXp: 5, meta: "· Anarch · Neonate" },
    },
    {
        // The plan says the roster falls back to Neonate. Pricing does not: an age the app
        // does not know gets no budget (cc_normalize.known_cc_age_category), so nothing banks.
        step: "7.5 an age category that does not exist falls back to Neonate on the roster, and banks nothing",
        tag: "Methuselah",
        edit: (data) => { data.age_category = "methuselah" },
        expected: { clan: "Brujah", ageCategory: "Neonate", creationXp: 0, meta: "Brujah · Anarch · Neonate" },
    },
]

for (const { step, tag, edit, review, expected } of approvals) {
    test(`Set ${step}`, async ({ page: staff, player, template }) => {
        const name = uniqueName(tag)
        const id = await saveDraftCopy(player, template, name)
        expect((await submitDraft(player, id)).status()).toBe(200)

        // The hand edit, after submit, as a player with a copy of their session would.
        const edited = await putEditedSheet(player, id, edit)
        expect(edited.status(), await edited.text()).toBe(200)

        if (review) {
            // The premise: the figures approval will use are below the cap, so a tampered
            // budget could not hide behind the clip to 5.
            await staff.goto(`/cc-admin/drafts/${id}`)
            await expect(staff.locator(".card-body", { hasText: "Creation XP budget:" }).last()).toContainText(
                new RegExp(`budget:\\s*${review.budget}\\s*Spent:\\s*${review.spent}\\s*Banks into play:\\s*${review.banks}\\b`, "i"),
            )
        }

        await approveInReview(staff, id)
        const row = await rosterRow(staff, name)
        const hero = await rosterHero(staff, name)
        expect(hero.heading).toBe(name)
        // The page prints the stored clan, sect and age as text, so a junk clan kept as the clan
        // would show here (the edit form's select reads blank for it too, which proves nothing).
        expect(hero.meta).not.toContain("Definitely Not A Clan")
        expect(hero.meta).toBe(expected.meta)
        expect({ clan: row.clan, ageCategory: row.ageCategory, creationXp: row.creationXp }).toEqual({
            clan: expected.clan,
            ageCategory: expected.ageCategory,
            creationXp: expected.creationXp,
        })
    })
}

test("Set 7.9 (the `backgrounds = 7` variant) a damaged backgrounds list blocks approval, can be sent back, and nothing reaches the roster", async ({ page: staff, player, template }) => {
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

/** What the ownership check in character_creator.py answers: 403 and `{"error": "Forbidden"}`, with no `code`. */
async function expectOwnershipRefusal(response: APIResponse, what: string) {
    expect(response.status(), what).toBe(403)
    expect(await response.json(), `${what}: the refusal must be the ownership check's, not the rollout gate's`).toEqual({
        error: "Forbidden",
    })
}

test("another player who may create characters is still refused a draft that is not theirs", async ({ page: staff, player, otherPlayer, template }) => {
    const name = uniqueName("Ownership")
    const id = await saveDraftCopy(player, template, name)
    expect((await submitDraft(player, id)).status()).toBe(200)

    // The other player is on the pilot list like the owner, so the creator is open to them: the
    // rollout gate lets their requests through and it is the ownership check that has to refuse.
    // Proof that the gate is open to them: they can start a draft of their own.
    const own = await otherPlayer.request.post("/api/cc/characters", {
        data: { character_name: uniqueName("OtherOwn"), character_data: {} },
    })
    expect(own.status(), "The pilot player could not start a draft, so the gate is not what these checks test.").toBe(201)
    const ownId = ((await own.json()) as { id: string }).id

    await expectOwnershipRefusal(await otherPlayer.request.get(`/api/cc/characters/${id}`), "read another player's draft")
    await expectOwnershipRefusal(
        await otherPlayer.request.put(`/api/cc/characters/${id}`, { data: { character_data: {} } }),
        "save over another player's draft"
    )
    await expectOwnershipRefusal(await otherPlayer.request.post(`/api/cc/characters/${id}/submit`), "submit another player's draft")
    await expectOwnershipRefusal(await otherPlayer.request.delete(`/api/cc/characters/${id}`), "delete another player's draft")
    // ...and their own list holds their own draft and not this one.
    const theirs = (await (await otherPlayer.request.get("/api/cc/characters")).json()) as Array<{ id: string }>
    expect(theirs.map((draft) => draft.id)).toEqual([ownId])
    // The sheet itself is untouched by all of that.
    const after = await fetchDraft(staff, id)
    expect(after.status).toBe("submitted")
    expect(after.character_data?.clan).toBe("Brujah")
    expect(after.character_data?.name).toBe(name)
    expect((await otherPlayer.request.delete(`/api/cc/characters/${ownId}`)).status()).toBe(204)
})

test("a player the creator is not open to is turned away by the rollout gate", async ({ player, unlistedPlayer, template }) => {
    const id = await saveDraftCopy(player, template, uniqueName("Gate"))
    const closed = async (response: APIResponse, what: string) => {
        expect(response.status(), what).toBe(403)
        expect(await response.json(), what).toMatchObject({ code: "character_creation_disabled" })
    }
    await closed(await unlistedPlayer.request.post("/api/cc/characters", { data: { character_name: "No", character_data: {} } }), "start a draft")
    await closed(await unlistedPlayer.request.put(`/api/cc/characters/${id}`, { data: { character_data: {} } }), "save a draft")
    await closed(await unlistedPlayer.request.post(`/api/cc/characters/${id}/submit`), "submit a draft")
    const page = await unlistedPlayer.request.get("/player/new", { maxRedirects: 0 })
    expect(page.status(), "the creator page").toBe(302)
    // The gate sends them to My Characters with a notice (require_character_creation_page), not to the login page.
    const target = new URL(page.headers()["location"] ?? "", "http://local.invalid")
    expect(target.pathname, "where the gate sends an unlisted player").toBe("/player/")
    expect(target.pathname).not.toContain("login")
    // Delete is not behind the gate, so someone else's draft meets the ownership check there.
    await expectOwnershipRefusal(await unlistedPlayer.request.delete(`/api/cc/characters/${id}`), "delete as a player outside the gate")
    expect((await fetchDraft(player, id)).status).toBe("draft")
})

test("a player cannot reach or approve staff pages, and an approved draft is locked", async ({ page: staff, player, template }) => {
    const name = uniqueName("StaffWalls")
    const id = await saveDraftCopy(player, template, name)
    expect((await submitDraft(player, id)).status()).toBe(200)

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
