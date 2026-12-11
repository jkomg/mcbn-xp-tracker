import { expect, test, type Locator, type Page } from "@playwright/test"

/**
 * Entry points around the wizard: the landing page's "Save and start new",
 * the sheet's menu, and the About & legal dialog on every reachable surface.
 *
 * Hermetic like character-creation.spec.ts: every /api call is stubbed, and
 * each request the app makes to the CC draft API is logged so the tests can
 * assert on what was written, not on what the page claimed.
 *
 * Reachability, as Flask serves it (docs/CHARACTER_CREATOR_AUDIT.md): only
 * /player/new and /st/draft/<id> load the SPA directly (/player/<name>/sheet
 * is taken by the Jinja sheet). The landing page (/) and the local sheet
 * (/sheet) render after client-side navigation. The served staff editor also
 * embeds the sheet menu, whose Generator link reaches the landing page.
 * The Vite dev server used here serves every path, so page.goto("/") and
 * page.goto("/sheet") stand in; one test walks the in-app link from the sheet
 * to the landing page.
 */

type Logged = { method: string; path: string; body: unknown }

type Api = {
    log: Logged[]
    /** Status the next GET of a stored draft reports. */
    storedStatus: string
    /** Fail PUTs with this status, if set. */
    putStatus?: number
    /** Sheet data and identity for the Flask-served staff editor entry. */
    characterData?: unknown
    staff?: boolean
    /** Hold a write response to exercise navigation while saving. */
    putBarrier?: Promise<void>
    /**
     * The status the server's row has right now. When set, a PUT that names a
     * different `expected_status` is answered 409, as the real UPDATE predicate
     * does; a PUT naming none is accepted, as the unconditioned save is.
     */
    serverStatus?: string
}

const CC = "/api/cc/characters"

async function stubApi(page: Page, api: Api) {
    await page.route("**/api/auth/me", (route) =>
        route.fulfill({
            json: { id: "111111111111111111", username: "e2e", display_name: "e2e", is_staff: api.staff ?? false }
        })
    )
    await page.route("**/api/cc/eligibility", (route) =>
        route.fulfill({ json: { eligible: false, earliest_approved_at: null } })
    )
    await page.route("**/api/cc/restrictions", (route) =>
        route.fulfill({ json: { loresheets: [] } })
    )

    let created = 0
    await page.route("**/api/cc/characters**", async (route) => {
        const request = route.request()
        const method = request.method()
        const path = new URL(request.url()).pathname
        api.log.push({ method, path, body: request.postDataJSON() })

        if (method === "POST" && path === CC) {
            created += 1
            const id = created === 1 ? "old-draft" : `new-draft-${created}`
            await route.fulfill({ status: 201, json: { id, status: "draft" } })
            return
        }
        if (method === "PUT") {
            if (api.putBarrier) await api.putBarrier
            const expected = (request.postDataJSON() as { expected_status?: string }).expected_status
            if (api.serverStatus && expected !== undefined && expected !== api.serverStatus) {
                await route.fulfill({
                    status: 409,
                    json: {
                        error: "raw server conflict text",
                        code: "draft_status_conflict",
                        status: api.serverStatus
                    }
                })
                return
            }
            if (api.putStatus) {
                await route.fulfill({ status: api.putStatus, json: { error: "Server fell over" } })
                return
            }
            await route.fulfill({ json: { id: path.split("/").pop(), status: "draft" } })
            return
        }
        if (method === "GET" && path === CC) {
            await route.fulfill({ json: [] })
            return
        }
        if (method === "GET") {
            const id = path.split("/").pop()
            await route.fulfill({
                json: {
                    id,
                    status: id === "old-draft" ? api.storedStatus : "draft",
                    character_data: api.characterData ?? null
                }
            })
            return
        }
        await route.fulfill({ status: 405, json: { error: "unexpected" } })
    })
}

const writesSince = (api: Api, mark: number) =>
    api.log.slice(mark).filter((r) => r.method !== "GET")

const stored = (page: Page) =>
    page.evaluate(() => ({
        character: localStorage.getItem("character"),
        draftId: localStorage.getItem("cc-draft-id")
    }))

test.beforeEach(async ({ page }) => {
    // Once per test, not per page load: these tests reload into the creator
    // and must see what the previous page left in localStorage.
    await page.addInitScript(() => {
        if (sessionStorage.getItem("e2e-seeded")) return
        localStorage.clear()
        sessionStorage.setItem("e2e-seeded", "1")
    })
})

/** Start a character in the creator and let autosave create its draft. */
async function startCharacterInCreator(page: Page, api: Api) {
    await page.goto("/create")
    await page.getByTestId("age-category-neonate-card").click()
    await expect(page.getByTestId("clan-brujah-card")).toBeVisible()
    await expect.poll(() => api.log.some((r) => r.method === "POST")).toBe(true)
    await expect.poll(async () => (await stored(page)).draftId).toBe("old-draft")
}

async function saveAndStartNewFromLanding(page: Page, name: string) {
    await page.goto("/")
    await page.getByRole("button", { name: /embrace a new character/i }).click()
    const dialog = page.getByRole("dialog", { name: /start a new character/i })
    await dialog.getByLabel("Current character name").fill(name)
    await dialog.getByRole("button", { name: /save and start new/i }).click()
}

test.describe("landing page: save the current character and start a new one", () => {
    test("keeps the pending save dialog exclusive, including Escape and overlay", async ({ page }) => {
        const api: Api = { log: [], storedStatus: "draft" }
        await stubApi(page, api)
        await startCharacterInCreator(page, api)
        let release!: () => void
        api.putBarrier = new Promise<void>((resolve) => { release = resolve })
        const mark = api.log.length
        try {
            await saveAndStartNewFromLanding(page, "Old")
            await expect.poll(() => writesSince(api, mark).some((r) => r.method === "PUT")).toBe(true)
            const dialog = page.getByRole("dialog", { name: /start a new character/i })
            await expect(dialog.getByRole("button", { name: /close/i })).toHaveCount(0)
            await expect(dialog.getByLabel("Current character name")).toBeDisabled()
            await page.keyboard.press("Escape")
            await expect(dialog).toBeVisible()
            await page.mouse.click(4, 4)
            await expect(dialog).toBeVisible()
            release()
            await expect(page).toHaveURL(/\/player\/new/)
        } finally { release() }
    })

    test("does not reset sheet edits when a save finishes after browser-back navigation", async ({ page }) => {
        const api: Api = { log: [], storedStatus: "draft" }
        await stubApi(page, api)
        await startCharacterInCreator(page, api)
        await page.goto("/sheet")
        await page.getByRole("button", { name: "Sheet menu" }).click()
        await page.getByRole("dialog").first().getByRole("link", { name: "Generator" }).click()
        let release!: () => void
        api.putBarrier = new Promise<void>((resolve) => { release = resolve })
        const mark = api.log.length
        try {
            await page.getByRole("button", { name: /embrace a new character/i }).click()
            const dialog = page.getByRole("dialog", { name: /start a new character/i })
            await dialog.getByLabel("Current character name").fill("Old")
            await dialog.getByRole("button", { name: /save and start new/i }).click()
            await expect.poll(() => writesSince(api, mark).some((r) => r.method === "PUT")).toBe(true)
            await page.goBack()
            await expect(page).toHaveURL(/\/sheet$/)
            await page.getByPlaceholder("Unnamed Character").fill("Later sheet edit")
            await page.getByPlaceholder("Unnamed Character").press("Tab")
            const acknowledged = page.waitForResponse((response) =>
                response.url().endsWith("/old-draft") && response.request().method() === "PUT"
            )
            release()
            await (await acknowledged).finished()
            await page.evaluate(() => new Promise<void>((resolve) =>
                requestAnimationFrame(() => requestAnimationFrame(() => resolve()))
            ))
            await expect.poll(async () => (await stored(page)).character).toContain("Later sheet edit")
            // Await the actual response and its callback, not a fixed sleep.
            await expect(page.getByPlaceholder("Unnamed Character")).toHaveValue("Later sheet edit")
            await expect(page).toHaveURL(/\/sheet$/)
        } finally { release() }
    })

    test("updates the stored draft, then the next character gets its own", async ({ page }) => {
        const api: Api = { log: [], storedStatus: "draft" }
        await stubApi(page, api)
        await startCharacterInCreator(page, api)

        const beforeSave = api.log.length
        await saveAndStartNewFromLanding(page, "Old Draft")

        await expect
            .poll(() => writesSince(api, beforeSave).map((r) => `${r.method} ${r.path}`))
            .toEqual([`PUT ${CC}/old-draft`])
        expect(writesSince(api, beforeSave)[0].body).toMatchObject({
            character_name: "Old Draft",
            character_data: { name: "Old Draft", age_category: "neonate" },
            expected_status: "draft"
        })

        // The fresh-draft entry Flask serves, with ?new=1 consumed on load.
        await expect(page).toHaveURL(/\/player\/new#age-category$/)
        await expect(page.getByTestId("age-category-neonate-card")).toBeVisible()
        expect((await stored(page)).draftId).toBeNull()

        // The next character's first edit creates a draft of its own and
        // never touches the one just saved.
        const beforeNext = api.log.length
        await page.getByTestId("age-category-mortal-card").click()
        await expect
            .poll(() => writesSince(api, beforeNext).map((r) => `${r.method} ${r.path}`))
            .toEqual([`POST ${CC}`])
        await page.waitForTimeout(2000)
        expect(
            writesSince(api, beforeNext).filter((r) => r.path.endsWith("/old-draft"))
        ).toEqual([])
        await expect.poll(async () => (await stored(page)).draftId).toBe("new-draft-2")
    })

    test("creates a draft for a character that was never saved", async ({ page }) => {
        const api: Api = { log: [], storedStatus: "draft" }
        await stubApi(page, api)
        await startCharacterInCreator(page, api)
        // As if every autosave had failed: a character, but no draft id.
        await page.evaluate(() => localStorage.removeItem("cc-draft-id"))

        const beforeSave = api.log.length
        await saveAndStartNewFromLanding(page, "Never Saved")

        await expect(page).toHaveURL(/\/player\/new#age-category$/)
        expect(api.log.slice(beforeSave).map((r) => `${r.method} ${r.path}`)).toEqual(
            expect.arrayContaining([`POST ${CC}`])
        )
        expect(writesSince(api, beforeSave)[0].body).toMatchObject({
            character_name: "Never Saved"
        })
        expect(writesSince(api, beforeSave).filter((r) => r.method === "PUT")).toEqual([])
    })

    test("a submission landing while the save is in flight is a conflict that keeps everything", async ({ page }) => {
        const api: Api = { log: [], storedStatus: "draft", serverStatus: "draft" }
        await stubApi(page, api)
        await startCharacterInCreator(page, api)

        await page.goto("/")
        const before = await stored(page)
        let release!: () => void
        api.putBarrier = new Promise<void>((resolve) => { release = resolve })
        const mark = api.log.length
        try {
            await page.getByRole("button", { name: /embrace a new character/i }).click()
            const dialog = page.getByRole("dialog", { name: /start a new character/i })
            await dialog.getByLabel("Current character name").fill("Kept")
            await dialog.getByRole("button", { name: /save and start new/i }).click()
            await expect.poll(() => writesSince(api, mark).some((r) => r.method === "PUT")).toBe(true)
            // The draft is read as editable; the Storytellers' submission lands
            // before the held PUT reaches the server.
            api.serverStatus = "submitted"
            release()

            await expect(page.getByText("Character not saved")).toBeVisible()
            await expect(page.getByText(/was not overwritten/)).toBeVisible()
            await expect(page.getByText("raw server conflict text")).toHaveCount(0)
            await expect(page.getByText("Character saved", { exact: true })).toHaveCount(0)
            await expect(page).toHaveURL(/\/$/)
        } finally { release() }

        const writes = writesSince(api, mark)
        expect(writes.map((r) => `${r.method} ${r.path}`)).toEqual([`PUT ${CC}/old-draft`])
        expect(writes[0].body).toMatchObject({ expected_status: "draft" })
        expect(await stored(page)).toEqual(before)
    })

    test("creator autosaves carry no expected_status", async ({ page }) => {
        const api: Api = { log: [], storedStatus: "draft" }
        await stubApi(page, api)
        await startCharacterInCreator(page, api)
        const mark = api.log.length
        await page.getByTestId("clan-brujah-card").click()
        await expect
            .poll(() => writesSince(api, mark).filter((r) => r.method === "PUT").length)
            .toBeGreaterThan(0)
        for (const write of writesSince(api, mark)) {
            expect(write.body).not.toHaveProperty("expected_status")
        }
    })

    for (const refusal of [
        { name: "a submitted draft is not overwritten", storedStatus: "submitted" },
        { name: "a failed save", storedStatus: "draft", putStatus: 500 }
    ]) {
        test(`${refusal.name} keeps the character and its draft id`, async ({ page }) => {
            const api: Api = {
                log: [],
                storedStatus: "draft",
                putStatus: refusal.putStatus
            }
            await stubApi(page, api)
            await startCharacterInCreator(page, api)
            api.storedStatus = refusal.storedStatus

            await page.goto("/")
            const before = await stored(page)
            const beforeSave = api.log.length
            await page.getByRole("button", { name: /embrace a new character/i }).click()
            const dialog = page.getByRole("dialog", { name: /start a new character/i })
            await dialog.getByLabel("Current character name").fill("Kept")
            await dialog.getByRole("button", { name: /save and start new/i }).click()

            await expect(page.getByText("Character not saved")).toBeVisible()
            await expect(page.getByText("Character saved", { exact: true })).toHaveCount(0)
            await expect(page).toHaveURL(/\/$/)
            expect(await stored(page)).toEqual(before)
            expect(writesSince(api, beforeSave).filter((r) => r.method === "POST")).toEqual([])
            if (refusal.storedStatus === "submitted") {
                expect(writesSince(api, beforeSave)).toEqual([])
            }
        })
    }
})

/** The page does not scroll sideways. */
const noSidewaysPageScroll = (page: Page) =>
    page.evaluate(
        () => document.documentElement.scrollWidth <= document.documentElement.clientWidth
    )

async function expectFullNotice(page: Page) {
    const dialog = page.getByRole("dialog", { name: "About & legal" })
    await expect(dialog).toBeVisible()
    await expect(dialog).toHaveCSS("opacity", "1")
    const notice = dialog.getByTestId("dark-pack-notice")
    await expect(notice.getByRole("img", { name: "Dark Pack" })).toBeVisible()
    await expect(notice).toContainText("not endorsed by Paradox Interactive AB")
    await expect(dialog.getByRole("link", { name: "The Dark Pack" })).toHaveAttribute(
        "href",
        "https://www.worldofdarkness.com/dark-pack"
    )
    await expect(dialog.getByRole("link", { name: "jay@jkomg.us" })).toHaveAttribute(
        "href",
        "mailto:jay@jkomg.us"
    )
    await expect(dialog.getByRole("link", { name: /All campaigns/ })).toHaveAttribute(
        "href",
        "https://gaming.jkomg.us"
    )
    await expect(dialog.getByRole("link", { name: "Player portal" })).toHaveAttribute(
        "href",
        "/player/"
    )
    // Mantine puts role="dialog" on the modal's content box.
    const box = (await dialog.boundingBox())!
    const width = page.viewportSize()!.width
    expect(box.x).toBeGreaterThanOrEqual(0)
    expect(box.x + box.width).toBeLessThanOrEqual(width)
    await page.screenshot({ path: test.info().outputPath("about-legal-phone.png") })
    await page.keyboard.press("Escape")
    await expect(dialog).toHaveCount(0)
}

const aboutButton = (page: Page): Locator =>
    page.getByRole("button", { name: "About, contact and legal" })

test.describe("About & legal at phone width", () => {
    test.beforeEach(async ({ page }) => {
        // Before the app loads: it chooses its phone layout from the viewport.
        await page.setViewportSize({ width: 390, height: 844 })
    })

    test("is reachable from the served staff editor through its sheet menu", async ({ page }) => {
        const api: Api = { log: [], storedStatus: "draft", staff: true }
        await stubApi(page, api)
        await startCharacterInCreator(page, api)
        api.characterData = await page.evaluate(() => JSON.parse(localStorage.getItem("character")!))
        // Vite serves the SPA; Flask separately enforces staff authorization.
        await page.goto("/st/draft/old-draft")
        await expect(page.getByText("ST Edit", { exact: true })).toBeVisible()
        await page.getByRole("button", { name: "Sheet menu" }).click()
        await page.getByRole("dialog").first().getByRole("button", { name: "About & legal" }).click()
        await expectFullNotice(page)

        // The staff editor is a real served entry into the previously
        // misclassified client-only landing/local-sheet navigation graph.
        await page.getByRole("button", { name: "Sheet menu" }).click()
        await page.getByRole("dialog").first().getByRole("link", { name: "Generator" }).click()
        await expect(page.getByRole("heading", { level: 1 })).toHaveText("Music City by Night")
        expect(await noSidewaysPageScroll(page)).toBe(true)
    })

    test("is in the top bar on every creator step, without covering the step", async ({
        page
    }) => {
        const api: Api = { log: [], storedStatus: "draft" }
        await stubApi(page, api)
        await page.goto("/player/new")
        await expect(page.getByTestId("age-category-neonate-card")).toBeVisible()

        await aboutButton(page).click()
        await expectFullNotice(page)
        // The step still works after the dialog closes.
        await page.getByTestId("age-category-neonate-card").click()
        await expect(page.getByTestId("clan-brujah-card")).toBeVisible()

        const steps = [
            "age-category", "clan", "attributes", "skills", "predator-type", "basics",
            "disciplines", "touchstones", "merits", "loresheet", "final",
        ]
        for (const step of steps) {
            await page.evaluate((id) => { location.hash = `#${id}` }, step)
            await expect(page).toHaveURL(new RegExp(`#${step}$`))
            await expect(aboutButton(page)).toBeInViewport({ ratio: 1 })
            expect(await noSidewaysPageScroll(page), step).toBe(true)
            // Nothing pinned over the bottom of the step.
            const bottom = await page.evaluate(() => {
                const el = document.elementFromPoint(window.innerWidth / 2, window.innerHeight - 4)
                return el?.closest("[data-testid='dark-pack-notice'], footer, header") ? "covered" : "clear"
            })
            expect(bottom, step).toBe("clear")
        }

        await aboutButton(page).click()
        await expectFullNotice(page)
        await expect(page.getByTestId("final-submit-button")).toBeVisible()
    })

    test("is on the landing page, whose footer also carries the notice", async ({ page }) => {
        await stubApi(page, { log: [], storedStatus: "draft" })
        await page.goto("/")
        await expect(page.getByRole("heading", { level: 1 })).toHaveText("Music City by Night")
        await expect(page.locator("body")).not.toContainText(/progeny/i)

        await expect(aboutButton(page)).toBeInViewport({ ratio: 1 })
        await aboutButton(page).click()
        await expectFullNotice(page)

        const footer = page.locator("footer")
        await footer.scrollIntoViewIfNeeded()
        await expect(footer.getByTestId("dark-pack-notice")).toBeVisible()
        await expect(footer.getByRole("link", { name: "All campaigns" })).toHaveAttribute(
            "href",
            "https://gaming.jkomg.us"
        )
        expect(await noSidewaysPageScroll(page)).toBe(true)
    })

    test("is on the sheet and its menu, which leads to the portal and back to the landing page", async ({
        page
    }) => {
        await stubApi(page, { log: [], storedStatus: "draft" })
        await page.goto("/sheet")
        await expect(aboutButton(page)).toBeInViewport({ ratio: 1 })
        await aboutButton(page).click()
        await expectFullNotice(page)

        // The upstream session-chat bubble (no backend here) is no longer offered:
        // the menu is the only floating button left.
        await expect(page.getByRole("button", { name: "Sheet menu" })).toBeVisible()
        await expect(page.locator("svg.tabler-icon-message-circle")).toHaveCount(0)

        await page.getByRole("button", { name: "Sheet menu" }).click()
        const menu = page.getByRole("dialog").first()
        await expect(menu.getByRole("link", { name: "Player portal" })).toHaveAttribute(
            "href",
            "/player/"
        )
        await expect(menu.getByRole("link", { name: "Account" })).toHaveCount(0)
        await menu.getByRole("button", { name: "About & legal" }).click()
        await expectFullNotice(page)

        // The in-app route to the landing page, which a direct load cannot reach.
        await page.getByRole("button", { name: "Sheet menu" }).click()
        await page.getByRole("dialog").first().getByRole("link", { name: "Generator" }).click()
        await expect(page.getByRole("heading", { level: 1 })).toHaveText("Music City by Night")
        expect(await noSidewaysPageScroll(page)).toBe(true)
    })
})
