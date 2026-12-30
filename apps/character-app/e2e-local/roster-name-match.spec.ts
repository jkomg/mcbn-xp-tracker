import type { Page } from "@playwright/test"
import {
    approveInReview,
    auditCount,
    deleteDraftAsStaff,
    expect,
    fetchDraft,
    putEditedSheet,
    rosterListCount,
    rosterRow,
    saveDraftCopy,
    submitDraft,
    test,
    uniqueName,
    type CharacterData,
} from "./support"

/**
 * Manual plan 3.8 and 3.8a: approving a draft whose name is already on the roster.
 *
 *  - 3.8   the same player's own character: the draft links to it (the approved draft's review page
 *          offers "Also delete linked roster entry" only when the link is set). No second roster row,
 *          and the character's XP is untouched (it is not re-banked from the new draft).
 *  - 3.8a  another player's character, or one nobody has linked: approval is refused with a
 *          message, the draft stays submitted and the roster character is untouched.
 *
 * "XP untouched" is only a proof if the second draft would have banked something different, so
 * the first character is approved with nothing spent (it banks the cap, 5) and the later drafts
 * spend 12 of their 15 (an honest approval would bank 3). A refusal is only a proof if the same
 * request, from the owner, is accepted, so each refusal comes after a linked approval.
 *
 * Not covered: the refusal when two roster characters have names that differ only in capitals
 * ("approval would have to guess"), which needs two such characters made by hand.
 */

function spendTwelve(data: CharacterData) {
    const skills = data.skills as Record<string, number>
    skills.academics = 2
    skills.craft = 1
}

/** A submitted draft of this name, as `owner`. */
async function submittedAs(owner: Page, template: CharacterData, name: string, edit?: (data: CharacterData) => void) {
    const id = await saveDraftCopy(owner, template, name)
    expect((await submitDraft(owner, id)).status()).toBe(200)
    if (edit) expect((await putEditedSheet(owner, id, edit)).status()).toBe(200)
    return id
}

/** What staff see after pressing Approve on a draft: its status, and the alert text on the page. */
async function pressApprove(staff: Page, id: string) {
    await staff.goto(`/cc-admin/drafts/${id}`)
    await staff.getByRole("button", { name: "Approve Character" }).click()
    // Approval redirects to the drafts list on success and back to the review page when it is refused;
    // either way a flash message is drawn.
    await expect(staff.locator(".alert").first()).toBeVisible()
    const alerts = (await staff.locator(".alert").allInnerTexts()).map((text) => text.replace(/\s+/g, " ").trim())
    return { status: (await fetchDraft(staff, id)).status, alerts }
}

/**
 * Whether the staff review page shows the draft as linked to a roster character. The Danger Zone
 * offers "Also delete linked roster entry" (`#delete_roster`) only when the draft's roster link is
 * set, and the page draws the zone either way, so reading it is a positive check on the page
 * before the absence of the control means anything. Nothing is pressed.
 */
async function linkedToRoster(staff: Page, id: string) {
    await staff.goto(`/cc-admin/drafts/${id}`)
    await expect(staff.getByText("Danger Zone")).toBeVisible()
    return (await staff.locator("#delete_roster").count()) === 1
}

async function rosterOwner(staff: Page, name: string) {
    await staff.goto(`/roster/${encodeURIComponent(name)}/edit`)
    return staff.locator("#player_discord").inputValue()
}

test("Set 3.8 a draft with the same player's roster character's name links to it: no second row, XP untouched", async ({
    page: staff,
    player,
    template,
}) => {
    const name = uniqueName("LinkSame")
    const first = await submittedAs(player, template, name)
    expect(await linkedToRoster(staff, first), "A draft not yet approved already shows a roster link.").toBe(false)
    await approveInReview(staff, first)
    expect(await linkedToRoster(staff, first), "The first approval did not link the draft to its new character.").toBe(true)
    const owner = await rosterOwner(staff, name)
    expect(owner, "The first approval left the character with no owner.").not.toBe("")
    expect((await rosterRow(staff, name)).creationXp).toBe(5)
    expect(await rosterListCount(staff, name)).toBe(1)

    // The same player's second draft under the same name, then the same name in other capitals.
    for (const spelling of [name, name.toLowerCase()]) {
        const again = await submittedAs(player, template, spelling, spendTwelve)
        const result = await pressApprove(staff, again)
        expect(result.alerts[0], "The approval did not say it went through.").toBe(`Character "${spelling}" approved.`)
        expect(result.status).toBe("approved")
        expect(await linkedToRoster(staff, again), "The approval did not link the draft to the existing character.").toBe(
            true,
        )
        expect(await rosterListCount(staff, name), "A second roster row was made.").toBe(1)
        // It would have banked 3; the character still holds the 5 it was approved with.
        expect((await rosterRow(staff, name)).creationXp).toBe(5)
        expect(await rosterOwner(staff, name)).toBe(owner)
    }
    // All three approvals are audited (the log page files targets in lower case, so the spellings are one name).
    expect(await auditCount(staff, "cc_draft_approve", name)).toBe(3)
})

test("Set 3.8a a draft with another player's roster character's name is refused, and the character is untouched", async ({
    page: staff,
    player,
    otherPlayer,
    template,
}) => {
    const name = uniqueName("LinkOther")
    await approveInReview(staff, await submittedAs(player, template, name))
    const owner = await rosterOwner(staff, name)
    expect(owner).not.toBe("")
    // The control: the owner's second draft under this name is accepted.
    const ownersId = await submittedAs(player, template, name, spendTwelve)
    const owners = await pressApprove(staff, ownersId)
    expect(owners.alerts[0]).toBe(`Character "${name}" approved.`)
    expect(owners.status).toBe("approved")
    expect(await linkedToRoster(staff, ownersId), "The owner's approval did not link the draft.").toBe(true)

    // The other player's drafts stay `submitted` (refused), and `tampering` expects that player's own
    // list to hold only the draft it makes: staff delete these when the test is done.
    const theirs: string[] = []
    try {
        for (const spelling of [name, name.toLowerCase()]) {
            const id = await submittedAs(otherPlayer, template, spelling, spendTwelve)
            theirs.push(id)
            const result = await pressApprove(staff, id)
            expect(result.status, "A draft with someone else's character name was approved.").toBe("submitted")
            expect(await linkedToRoster(staff, id), "A refused draft was linked to someone else's character.").toBe(false)
            expect(result.alerts[0]).toBe(
                `"${name}" is already on the roster and belongs to another player. ` +
                    "Send this draft back so the player can choose another name. Approval aborted.",
            )
            // Only the owner's two approvals are audited: the refusals added none.
            expect(await auditCount(staff, "cc_draft_approve", name)).toBe(2)
            expect(await rosterListCount(staff, name)).toBe(1)
            expect((await rosterRow(staff, name)).creationXp).toBe(5)
            expect(await rosterOwner(staff, name)).toBe(owner)
        }
    } finally {
        for (const id of theirs) await deleteDraftAsStaff(staff, id)
    }
})

test("Set 3.8a a draft with a roster character nobody has linked is refused, and the character is untouched", async ({
    page: staff,
    player,
    template,
}) => {
    const name = uniqueName("LinkUnlinked")
    // Staff add a roster character with no player on it, and 7 creation XP.
    await staff.goto("/roster/add")
    const token = await staff.locator('meta[name="csrf-token"]').getAttribute("content")
    expect(token, "No CSRF token on the staff page.").toBeTruthy()
    const added = await staff.request.post("/roster/add", {
        form: { csrf_token: token as string, character_name: name, creation_xp: "7", clan: "Brujah", age_category: "Neonate", sect: "Anarch" },
    })
    expect(added.ok(), `POST /roster/add answered ${added.status()}`).toBe(true)
    expect(await rosterOwner(staff, name), "The character was meant to have no player.").toBe("")
    expect((await rosterRow(staff, name)).creationXp).toBe(7)

    const id = await submittedAs(player, template, name, spendTwelve)
    const result = await pressApprove(staff, id)
    expect(result.status, "A draft was approved onto a character nobody had linked.").toBe("submitted")
    expect(await linkedToRoster(staff, id), "A refused draft was linked to an unlinked character.").toBe(false)
    expect(result.alerts[0]).toBe(
        `"${name}" is already on the roster but not linked to a player. If it is theirs, have them link it and ` +
            "approve again. Otherwise, send this draft back so they can choose another name. Approval aborted.",
    )
    expect(await auditCount(staff, "cc_draft_approve", name)).toBe(0)
    expect(await rosterListCount(staff, name)).toBe(1)
    expect((await rosterRow(staff, name)).creationXp).toBe(7)
    expect(await rosterOwner(staff, name)).toBe("")
})
