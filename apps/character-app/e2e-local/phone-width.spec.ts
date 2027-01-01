import type { Page } from "@playwright/test"
import { walkNeonateToStartingXp } from "../e2e/wizard"
import { approveInReview, expect, fetchDraft, saveDraftCopy, submitDraft, test, uniqueName, waitForDraftId } from "./support"

/**
 * What a player sees on a phone, against the real Flask app (Set 1 and Set 2's 2.3b, "on
 * a phone"): My Characters with a draft and the staff note, then the creator walked from
 * the first step to Review & Submit at 390 px wide and submitted. At every stop nothing
 * may stick out sideways, and what a player must press must be on the screen.
 *
 * The hermetic suite already pins the hunting-pool text at this width with a stubbed API;
 * this adds the served pages and a draft that really saves. Left manual: how it looks and
 * feels (spacing, tap comfort, the soft keyboard), and a real phone's browser.
 */

const PHONE = { width: 390, height: 844 }

test.use({ viewport: PHONE })

async function expectNoSidewaysScroll(page: Page, where: string) {
    // How far past the screen's right edge the page (and its body) extend; 0 or less is fine.
    const [pageWidth, bodyWidth] = await page.evaluate(() => [
        document.documentElement.scrollWidth - window.innerWidth,
        document.body.scrollWidth - window.innerWidth,
    ])
    expect(pageWidth, `${where}: the page scrolls sideways`).toBeLessThanOrEqual(0)
    expect(bodyWidth, `${where}: the body scrolls sideways`).toBeLessThanOrEqual(0)
}

async function expectOnScreen(page: Page, testId: string) {
    const box = await page.getByTestId(testId).boundingBox()
    expect(box, `${testId} is not on the page`).toBeTruthy()
    expect(box!.x, `${testId} starts left of the screen`).toBeGreaterThanOrEqual(0)
    expect(box!.x + box!.width, `${testId} ends right of the screen`).toBeLessThanOrEqual(PHONE.width)
}

test("My Characters on a phone: the draft, its staff note and its buttons fit the screen", async ({ page: staff, player, template }) => {
    const name = uniqueName("PhoneList")
    const id = await saveDraftCopy(player, template, name)
    expect((await submitDraft(player, id)).status()).toBe(200)
    await staff.goto(`/cc-admin/drafts/${id}`)
    const note = "Please add more detail about your sire. ".repeat(6).trim()
    await staff.locator("#revision_notes").fill(note)
    await staff.getByRole("button", { name: "Request Revision" }).click()
    await expect.poll(async () => (await fetchDraft(staff, id)).status).toBe("revision_requested")

    await player.goto("/player/")
    const row = player.locator(`#draft-row-${id}`)
    await expect(row.getByText("Revision Requested")).toBeVisible()
    await expect(row.getByText("Please add more detail about your sire.").first()).toBeVisible()
    await expectNoSidewaysScroll(player, "My Characters")
    // Edit and Delete are on the screen, wide enough to press, and the note stays inside its row.
    for (const control of [row.getByRole("link", { name: "Edit" }), row.locator(".draft-delete-btn")]) {
        await expect(control).toBeInViewport({ ratio: 1 })
        const box = await control.boundingBox()
        expect(box!.width).toBeGreaterThanOrEqual(30)
        expect(box!.height).toBeGreaterThanOrEqual(28)
    }
    const rowBox = (await row.boundingBox())!
    const noteBox = (await row.locator(".alert").boundingBox())!
    expect(noteBox.x + noteBox.width).toBeLessThanOrEqual(rowBox.x + rowBox.width + 1)
})

test("My Characters on a phone: a draft named with one very long unbroken word wraps instead of pushing Delete off the screen (#630)", async ({ player, template }) => {
    // Before the #630 fix, 60 unbroken characters overflowed this page by about 210 px.
    const name = `ZZLocal_LongName_${"W".repeat(60)}`
    const id = await saveDraftCopy(player, template, name)
    await player.goto("/player/")
    const row = player.locator(`#draft-row-${id}`)
    await expect(row.getByText(name)).toBeVisible()
    await expectNoSidewaysScroll(player, "My Characters with a long draft name")
    // Across the screen, not down it: the shared player lists many drafts, so the row may sit below the fold.
    for (const control of [row.getByRole("link", { name: "Edit" }), row.locator(".draft-delete-btn")]) {
        const box = (await control.boundingBox())!
        expect(box.x, "a button starts left of the screen").toBeGreaterThanOrEqual(0)
        expect(box.x + box.width, "a button ends right of the screen").toBeLessThanOrEqual(PHONE.width)
    }
})

test("a player builds and submits a neonate on a phone", async ({ player }) => {
    const name = uniqueName("PhoneBuild")
    await player.goto("/player/new?new=1")
    await expect(player.getByTestId("age-category-neonate-card")).toBeVisible()
    await expectNoSidewaysScroll(player, "age category step")
    await expectOnScreen(player, "age-category-neonate-card")

    await walkNeonateToStartingXp(player, name)
    const draftId = await waitForDraftId(player)
    await expectNoSidewaysScroll(player, "Starting XP step")
    await player.getByTestId("starting-xp-continue-button").click()
    await expectNoSidewaysScroll(player, "Background Stories step")
    await player
        .getByTestId("background-story-Adversary-text")
        .fill("Marcus Hale, a Ventrue who lost a feeding ground to her and has not forgotten.")
    await player.getByTestId("background-story-Resources-text").fill("Night-shift pharmacy work and a small inheritance.")
    await player.getByTestId("nickname-resources").fill("Night pharmacy")
    await player.getByTestId("nickname-resources").blur()
    await player.getByTestId("background-stories-confirm-button").click()

    await expect(player.getByTestId("final-character-name")).toHaveText(name)
    await expectNoSidewaysScroll(player, "Review & Submit")
    await player.getByTestId("final-submit-button").scrollIntoViewIfNeeded()
    await expectOnScreen(player, "final-submit-button")
    await player.getByTestId("final-submit-button").click()
    await expect.poll(async () => (await fetchDraft(player, draftId)).status).toBe("submitted")

    // Back on My Characters nothing offers to edit the submitted draft (the page lists only
    // drafts and revision requests; a submitted one waits for staff).
    await player.goto("/player/")
    await expect(player.getByRole("heading", { name: "My Characters" }), "My Characters did not load").toBeVisible()
    await expect(player.locator(`a[href*="draft=${draftId}"]`)).toHaveCount(0)
    await expectNoSidewaysScroll(player, "My Characters after submit")
})

test("My Characters on a phone: a very long unbroken name with a wiki link keeps both buttons on the screen (Refs #497)", async ({
    page: staff,
    player,
    template,
}) => {
    // 40 unbroken characters: long enough to push the buttons off a 390 px screen before #630.
    const name = uniqueName("W".repeat(40))
    const id = await saveDraftCopy(player, template, name)
    expect((await submitDraft(player, id)).status()).toBe(200)
    await approveInReview(staff, id)
    await staff.goto("/wiki/new")
    const token = await staff.locator('meta[name="csrf-token"]').getAttribute("content")
    const created = await staff.request.post("/wiki/new", {
        form: { csrf_token: token as string, title: name, category: "characters", status: "active" },
        maxRedirects: 0,
    })
    expect(created.status()).toBe(302)
    const address = created.headers()["location"]

    await player.goto("/player/")
    const link = player.locator(`a[href="${address}"]`)
    await expect(link).toHaveCount(1)
    await expect(player.getByText(name).first()).toBeVisible()
    await expectNoSidewaysScroll(player, "My Characters with a long name and a wiki link")
    await link.scrollIntoViewIfNeeded()
    const box = (await link.boundingBox())!
    expect(box.x, "the wiki link starts left of the screen").toBeGreaterThanOrEqual(0)
    expect(box.x + box.width, "the wiki link ends right of the screen").toBeLessThanOrEqual(PHONE.width)
    expect(box.width, "the wiki link is too narrow to press").toBeGreaterThanOrEqual(30)

    // The staff roster list at this width, and the roster character page that carries the link.
    await staff.setViewportSize(PHONE)
    await staff.goto("/roster/")
    await expectNoSidewaysScroll(staff, "the staff roster list")
    await staff.goto(`/roster/${encodeURIComponent(name)}`)
    await expect(staff.locator(`a[href="${address}"]`)).toBeVisible()
    await expectNoSidewaysScroll(staff, "the roster character page with a wiki link")
})
