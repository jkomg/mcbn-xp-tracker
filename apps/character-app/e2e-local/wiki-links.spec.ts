import type { Page } from "@playwright/test"
import { approveInReview, expect, saveDraftCopy, submitDraft, test, uniqueName } from "./support"

/**
 * A character's Chronicle Wiki page is linked from My Characters (player) and the staff roster
 * (Refs #497). The page is the one in the "characters" category titled like the character; a
 * player is only linked to a page they can open (active or upcoming), staff also to a draft.
 *
 * Each test makes its own character through the real draft, submit and approve route, so the
 * roster and the player's link come from what the app does, then staff make the wiki page
 * through the real /wiki/new form post. Left manual: how the link looks and reads.
 */

/** Staff create a "characters" wiki page through the form post; returns its address (/wiki/<slug>). */
async function createCharacterPage(staff: Page, title: string, status: "active" | "draft" | "upcoming" | "archived") {
    await staff.goto("/wiki/new")
    const token = await staff.locator('meta[name="csrf-token"]').getAttribute("content")
    expect(token, "No CSRF token on the staff page.").toBeTruthy()
    const response = await staff.request.post("/wiki/new", {
        form: { csrf_token: token as string, title, category: "characters", status },
        maxRedirects: 0,
    })
    expect(response.status(), `Creating the wiki page answered ${response.status()}`).toBe(302)
    const location = response.headers()["location"]
    expect(location, "The new page's address").toMatch(/^\/wiki\/[^/]+$/)
    return location
}

/** An approved roster character owned by the shared player. */
async function approvedCharacter(staff: Page, player: Page, template: Record<string, unknown>, name: string) {
    const id = await saveDraftCopy(player, template, name)
    expect((await submitDraft(player, id)).status()).toBe(200)
    await approveInReview(staff, id)
}

test("My Characters links a player to the active wiki page of their character, and the link opens it in the same tab", async ({
    page: staff,
    player,
    template,
}) => {
    const name = uniqueName("WikiLinkAct")
    await approvedCharacter(staff, player, template, name)
    const address = await createCharacterPage(staff, name, "active")

    await player.goto("/player/")
    const link = player.locator(`a[href="${address}"]`)
    await expect(link, "No wiki link on My Characters for a character with an active page").toHaveCount(1)
    expect(await link.getAttribute("target"), "The link must open in the same tab").toBeNull()
    await link.click()
    await expect(player).toHaveURL(new RegExp(`${address}$`))
    await expect(player.getByRole("heading", { name })).toBeVisible()
})

test("a draft wiki page is linked for staff on the roster and not for the player on My Characters", async ({
    page: staff,
    player,
    template,
}) => {
    const name = uniqueName("WikiLinkDraft")
    await approvedCharacter(staff, player, template, name)
    const address = await createCharacterPage(staff, name, "draft")

    await player.goto("/player/")
    await expect(player.getByText(name).first(), "My Characters did not list the character").toBeVisible()
    await expect(player.locator(`a[href="${address}"]`), "A player was linked to a draft page they cannot open").toHaveCount(0)
    expect((await player.request.get(address)).status(), "A player can open a draft page").toBe(404)

    await staff.goto("/roster/")
    await expect(staff.locator(`a[href="${address}"]`), "Staff were not linked to the draft page").toHaveCount(1)
    await staff.goto(`/roster/${encodeURIComponent(name)}`)
    await expect(staff.locator(`a[href="${address}"]`)).toHaveCount(1)
})

test("a character with no wiki page, or whose name only a coterie page carries, has no wiki link", async ({
    page: staff,
    player,
    template,
}) => {
    const name = uniqueName("WikiLinkNone")
    await approvedCharacter(staff, player, template, name)
    // A page of the same name in another category is not the character's page.
    await staff.goto("/wiki/new")
    const token = await staff.locator('meta[name="csrf-token"]').getAttribute("content")
    const response = await staff.request.post("/wiki/new", {
        form: { csrf_token: token as string, title: name, category: "coteries", status: "active" },
        maxRedirects: 0,
    })
    expect(response.status()).toBe(302)
    const coterieAddress = response.headers()["location"]

    await player.goto("/player/")
    await expect(player.getByText(name).first()).toBeVisible()
    await expect(player.locator(`a[href="${coterieAddress}"]`)).toHaveCount(0)
    await staff.goto("/roster/")
    await expect(staff.locator(`a[href="${coterieAddress}"]`)).toHaveCount(0)
})
