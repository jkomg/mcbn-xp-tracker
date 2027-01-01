import { expect, test, type Page } from "@playwright/test"
import { walkNeonateToStartingXp } from "../e2e/wizard"

/**
 * Smoke scenario for the local full-stack runner (#432, slice S1): one neonate
 * built through the real wizard, saved by the real Flask app into a fresh
 * SQLite database, reviewed and approved by staff, and read back from the
 * roster. Nothing is stubbed.
 *
 * It is deliberately one scenario. The runner's job is to prove the stack
 * starts, a character can be made through it, and it stops cleanly. Broader
 * coverage (docs/MANUAL_TEST_PLAN_CHARACTER_CREATION.md) is built on top.
 */

const characterName = `ZZLocal_${Date.now()}`

test("a neonate goes from the wizard through staff approval to the roster", async ({ page }) => {
    page.on("dialog", (dialog) => dialog.accept())
    await requireStaffWithCreatorEnabled(page)

    await page.goto("/player/new?new=1")
    await expect(page.getByTestId("age-category-neonate-card")).toBeVisible()
    await walkNeonateToStartingXp(page, characterName)

    const draftId = await waitForDraftId(page)
    await page.getByTestId("starting-xp-continue-button").click()

    // Background stories (#494): the Adversary flaw and the Sandman's Resources
    // need a write-up before submit is allowed.
    await page
        .getByTestId("background-story-Adversary-text")
        .fill("Marcus Hale, a Ventrue who lost a feeding ground to her and has not forgotten.")
    await page
        .getByTestId("background-story-Resources-text")
        .fill("Night-shift pharmacy work and a small inheritance.")
    await page.getByTestId("nickname-resources").fill("Night pharmacy")
    await page.getByTestId("nickname-resources").blur()
    await page.getByTestId("background-stories-confirm-button").click()
    await expect(page.getByTestId("final-character-name")).toHaveText(characterName)
    await page.getByTestId("final-submit-button").click()
    await expect.poll(async () => (await fetchDraft(page, draftId)).status).toBe("submitted")

    // Staff review page, served by Flask from the database the wizard wrote to.
    await page.goto(`/cc-admin/drafts/${draftId}`)
    await expect(page.getByRole("button", { name: "Approve Character" })).toBeVisible()
    await expect(page.getByText(characterName).first()).toBeVisible()
    await page.getByRole("button", { name: "Approve Character" }).click()
    await expect.poll(async () => (await fetchDraft(page, draftId)).status).toBe("approved")

    // The roster page: the character exists with the figures approval sets.
    await page.goto(`/roster/${encodeURIComponent(characterName)}/edit`)
    expect({
        clan: await page.locator("#clan").inputValue(),
        ageCategory: await page.locator("#age_category").inputValue(),
        sect: await page.locator("#sect").inputValue(),
        creationXp: Number(await page.locator("#creation_xp").inputValue()),
    }).toEqual({ clan: "Brujah", ageCategory: "Neonate", sect: "Anarch", creationXp: 5 })

    await page.goto("/roster/")
    await expect(page.getByText(characterName).first()).toBeVisible()
})

test("the session is a real one: without the cookie the staff pages ask for a login", async ({ browser, baseURL }) => {
    const context = await browser.newContext({ baseURL, storageState: { cookies: [], origins: [] } })
    try {
        const me = await context.request.get("/api/auth/me")
        expect(me.status()).toBe(401)
        const admin = await context.request.get("/cc-admin/drafts", { maxRedirects: 0 })
        expect(admin.status()).toBe(302)
        expect(admin.headers()["location"]).toContain("login")
    } finally {
        await context.close()
    }
})

type Draft = { id: string; character_name: string | null; status: string }

async function requireStaffWithCreatorEnabled(page: Page) {
    const me = await page.request.get("/api/auth/me")
    expect(me.ok(), "The local staff session was not accepted by the server.").toBe(true)
    expect(((await me.json()) as { is_staff: boolean }).is_staff).toBe(true)
    const creator = await page.request.get("/player/new", { maxRedirects: 0 })
    expect(creator.status(), "The creator is gated off on the local server.").toBe(200)
}

async function waitForDraftId(page: Page): Promise<string> {
    await expect
        .poll(() => page.evaluate(() => localStorage.getItem("cc-draft-id")), {
            timeout: 30_000,
            message: "No draft id appeared. Autosave is debounced 1.5s; longer means it is not reaching Flask.",
        })
        .toBeTruthy()
    return (await page.evaluate(() => localStorage.getItem("cc-draft-id"))) as string
}

async function fetchDraft(page: Page, id: string): Promise<Draft> {
    const response = await page.request.get(`/api/cc/characters/${id}`)
    expect(response.ok(), `GET /api/cc/characters/${id} failed`).toBe(true)
    return response.json()
}
