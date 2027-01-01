import { createHash } from "node:crypto"
import { expect, test as base, type APIResponse, type Browser, type Page } from "@playwright/test"
import { walkNeonateToStartingXp } from "../e2e/wizard"

/**
 * Shared pieces for the local full-stack specs (#432, slices S1 to S3).
 *
 * Four made-up people, each a session cookie the launcher signed for this run
 * (see e2e-local/server.py and docs/LOCAL_E2E_RUNNER.md):
 *
 *   - `page`            staff. The default session, so a spec can open the staff
 *                       review pages with no setup.
 *   - `player`          a player who is not staff and is on the creator's pilot list.
 *   - `otherPlayer`     a second pilot player, not staff: the "someone else" a player's
 *                       draft must stay closed to. The creator is open to them, so what
 *                       they are refused is the ownership check itself.
 *   - `unlistedPlayer`  a player on neither list: the rollout gate turns them away
 *                       (`character_creation_disabled`) before any ownership check.
 *
 * Specs share one server and one database, so every character name carries a
 * per-spec tag and the run's start time (`uniqueName`).
 */

export type Draft = {
    id: string
    character_name: string | null
    status: string
    revision_notes: string
    character_data: CharacterData | null
}

/** The slice of the creator's sheet the specs read or tamper with. */
export type CharacterData = Record<string, unknown> & {
    clan?: string
    age_category?: string
    cc_xp_budget?: number
    inherited_xp?: number
    backgrounds?: unknown
    background_stories?: Record<string, unknown>
}

type Fixtures = { player: Page; otherPlayer: Page; unlistedPlayer: Page }
type WorkerFixtures = { template: CharacterData }

export const test = base.extend<Fixtures, WorkerFixtures>({
    // The staff page accepts the confirm() dialogs the review page raises (Approve, Delete).
    page: async ({ page }, use) => {
        page.on("dialog", (dialog) => dialog.accept())
        await use(page)
    },
    // One finished neonate sheet, built once per run through the real wizard, that the
    // tampering and refusal specs copy and change (`saveDraftCopy`). Worker-scoped so the
    // wizard is walked once, not once per spec.
    template: [
        async ({ browser }, use) => {
            const page = await signedInPage(browser, process.env.E2E_LOCAL_BASE_URL, "E2E_LOCAL_PLAYER_STORAGE_STATE")
            const id = await buildNeonate(page, uniqueName("Template"), { submit: false })
            const draft = await fetchDraft(page, id)
            expect(draft.character_data, "The wizard saved no sheet.").toBeTruthy()
            await use(draft.character_data as CharacterData)
            await page.context().close()
        },
        { scope: "worker" },
    ],
    player: async ({ browser, baseURL }, use) => {
        const page = await signedInPage(browser, baseURL, "E2E_LOCAL_PLAYER_STORAGE_STATE")
        await use(page)
        await page.context().close()
    },
    otherPlayer: async ({ browser, baseURL }, use) => {
        const page = await signedInPage(browser, baseURL, "E2E_LOCAL_OTHER_PLAYER_STORAGE_STATE")
        await use(page)
        await page.context().close()
    },
    unlistedPlayer: async ({ browser, baseURL }, use) => {
        const page = await signedInPage(browser, baseURL, "E2E_LOCAL_UNLISTED_PLAYER_STORAGE_STATE")
        await use(page)
        await page.context().close()
    },
})
export { expect }

async function signedInPage(
    browser: Browser,
    baseURL: string | undefined,
    variable:
        | "E2E_LOCAL_PLAYER_STORAGE_STATE"
        | "E2E_LOCAL_OTHER_PLAYER_STORAGE_STATE"
        | "E2E_LOCAL_UNLISTED_PLAYER_STORAGE_STATE"
): Promise<Page> {
    const storageState = process.env[variable]
    if (!storageState) throw new Error(`${variable} is not set; run this through \`npm run e2e:local\`.`)
    const context = await browser.newContext({ baseURL, storageState })
    // The fixture that asks for this page closes its context when the test is done.
    const page = await context.newPage()
    page.on("dialog", (dialog) => dialog.accept())
    return page
}

const RUN_STAMP = Date.now().toString(36).slice(-6)
const MAX_NAME_LENGTH = 64

/**
 * A character name that no other spec, no earlier run on this database and no earlier repeat of
 * the same test (`--repeat-each`) used. Keep the tag short: the name is only a label, and the
 * 64-character cap stops a runaway tag. (It was 32 while My Characters let one unbroken word of
 * about 35 characters push a draft's Delete button off a 390 px screen, #630; that is fixed and
 * `phone-width` now saves a 77-character name on purpose.)
 */
export function uniqueName(tag: string): string {
    let repeat = ""
    try {
        const index = base.info().repeatEachIndex
        if (index > 0) repeat = `r${index}`
    } catch {
        // Not inside a running test: nothing is repeating.
    }
    const name = `ZZLocal_${tag}_${RUN_STAMP}${repeat}`
    if (name.length > MAX_NAME_LENGTH) {
        throw new Error(`uniqueName("${tag}") is ${name.length} characters; keep it to ${MAX_NAME_LENGTH} or fewer.`)
    }
    return name
}

export async function expectSession(page: Page, who: { isStaff: boolean }) {
    const me = await page.request.get("/api/auth/me")
    expect(me.ok(), "The local session was not accepted by the server.").toBe(true)
    expect(((await me.json()) as { is_staff: boolean }).is_staff).toBe(who.isStaff)
}

export async function waitForDraftId(page: Page): Promise<string> {
    await expect
        .poll(() => page.evaluate(() => localStorage.getItem("cc-draft-id")), {
            timeout: 30_000,
            message: "No draft id appeared. Autosave is debounced 1.5s; longer means it is not reaching Flask.",
        })
        .toBeTruthy()
    return (await page.evaluate(() => localStorage.getItem("cc-draft-id"))) as string
}

export async function fetchDraft(page: Page, id: string): Promise<Draft> {
    const response = await page.request.get(`/api/cc/characters/${id}`)
    expect(response.ok(), `GET /api/cc/characters/${id} failed (${response.status()})`).toBe(true)
    return response.json()
}

/**
 * A neonate through the real wizard, as the signed-in player: the same steps the
 * smoke spec takes, then the Background Stories step (#494) and, if asked, Submit.
 * Returns the draft id once the server holds it.
 */
export async function buildNeonate(page: Page, name: string, options: { submit: boolean }): Promise<string> {
    await page.goto("/player/new?new=1")
    await expect(page.getByTestId("age-category-neonate-card")).toBeVisible()
    await walkNeonateToStartingXp(page, name)
    const draftId = await waitForDraftId(page)
    await page.getByTestId("starting-xp-continue-button").click()
    await page
        .getByTestId("background-story-Adversary-text")
        .fill("Marcus Hale, a Ventrue who lost a feeding ground to her and has not forgotten.")
    await page
        .getByTestId("background-story-Resources-text")
        .fill("Night-shift pharmacy work and a small inheritance.")
    await page.getByTestId("nickname-resources").fill("Night pharmacy")
    await page.getByTestId("nickname-resources").blur()
    await page.getByTestId("background-stories-confirm-button").click()
    await expect(page.getByTestId("final-character-name")).toHaveText(name)
    // Autosave is debounced: wait until the server holds the stories before reading or submitting.
    await expect
        .poll(async () => Object.keys((await fetchDraft(page, draftId)).character_data?.background_stories ?? {}).length, {
            message: "The background stories never reached the server.",
        })
        .toBeGreaterThan(0)
    if (options.submit) {
        await page.getByTestId("final-submit-button").click()
        await expect.poll(async () => (await fetchDraft(page, draftId)).status).toBe("submitted")
    }
    return draftId
}

/**
 * A copy of a finished sheet under a new name, saved through the same endpoint the
 * creator's first autosave uses. The sheet can be changed on the way in
 * (`mutate`), which is how the tampering specs build the draft a hand-edited save
 * would leave. The server, not this helper, decides what the sheet is worth.
 */
export async function saveDraftCopy(
    page: Page,
    template: CharacterData,
    name: string,
    mutate: (data: CharacterData) => CharacterData | void = () => {}
): Promise<string> {
    const data = structuredClone(template)
    data.name = name
    const changed = mutate(data) ?? data
    const response = await page.request.post("/api/cc/characters", {
        data: { character_name: name, character_data: changed },
    })
    expect(response.status(), `POST /api/cc/characters: ${await response.text()}`).toBe(201)
    return ((await response.json()) as Draft).id
}

/**
 * What a player (or anyone holding a copy of the session) can do by hand: read the
 * saved sheet, change it, and PUT it back through the endpoint the creator autosaves to.
 * Returns the response, because some tampered saves are refused.
 */
export async function putEditedSheet(
    page: Page,
    id: string,
    mutate: (data: CharacterData) => CharacterData | void
): Promise<APIResponse> {
    const draft = await fetchDraft(page, id)
    const data = structuredClone(draft.character_data) as CharacterData
    const changed = mutate(data) ?? data
    return page.request.put(`/api/cc/characters/${id}`, { data: { character_data: changed } })
}

export function submitDraft(page: Page, id: string): Promise<APIResponse> {
    return page.request.post(`/api/cc/characters/${id}/submit`)
}

/** Staff opens the review page, ticks nothing, and approves. */
export async function approveInReview(staff: Page, id: string) {
    await staff.goto(`/cc-admin/drafts/${id}`)
    await staff.getByRole("button", { name: "Approve Character" }).click()
    await expect.poll(async () => (await fetchDraft(staff, id)).status).toBe("approved")
}

/**
 * What the roster character page prints as text: the heading and the clan, sect and age
 * line (`.char-hero-meta`, whitespace collapsed). Use this, not `rosterRow`, to say a clan
 * or sect is BLANK or is not some string: the edit form's fields are `<select>`s whose
 * first option is a blank "—" and an option is only chosen on an exact match, so a stored
 * value with no matching option reads as '' there, the same as a stored blank.
 */
export async function rosterHero(staff: Page, name: string) {
    const response = await staff.goto(`/roster/${encodeURIComponent(name)}`)
    expect(response?.status(), `The roster page for ${name} did not load.`).toBe(200)
    const heading = (await staff.locator("h1.char-hero-name").innerText()).trim()
    const meta = (await staff.locator(".char-hero-meta").innerText()).replace(/\s+/g, " ").trim()
    return { heading, meta }
}

/**
 * What the roster edit form holds for a character the app made. These are selects (see
 * `rosterHero`): a value read here that is not blank proves the stored value matched an
 * option exactly, but a blank proves nothing about what is stored.
 */
export async function rosterRow(staff: Page, name: string) {
    await staff.goto(`/roster/${encodeURIComponent(name)}/edit`)
    return {
        clan: await staff.locator("#clan").inputValue(),
        ageCategory: await staff.locator("#age_category").inputValue(),
        sect: await staff.locator("#sect").inputValue(),
        creationXp: Number(await staff.locator("#creation_xp").inputValue()),
    }
}

/**
 * Whether the roster holds a character of this name: its edit page opens (200) or is missing
 * (404, `roster.edit_form`). Any other status (a 500, a redirect to login) is neither answer, so
 * it fails here rather than reading as "absent" and passing a negative check.
 */
export async function rosterCharacterExists(staff: Page, name: string): Promise<boolean> {
    const response = await staff.request.get(`/roster/${encodeURIComponent(name)}/edit`, { maxRedirects: 0 })
    const status = response.status()
    expect([200, 404], `The roster edit page for ${name} answered ${status}, neither found nor missing.`).toContain(status)
    return status === 200
}

/**
 * How many audit log rows name this action and this character. Reads the log page's own
 * row attributes (`data-action`, `data-character`, the lower-cased target), which the page
 * keeps for its filters, so a name or action that merely appears elsewhere on the page
 * (the filter list, another row's details) does not count. The page shows the latest 500.
 */
export async function auditCount(staff: Page, actionType: string, target: string): Promise<number> {
    const response = await staff.request.get("/audit/")
    expect(response.ok(), "GET /audit/ failed").toBe(true)
    const html = await response.text()
    const rows = [...html.matchAll(/data-character="([^"]*)" data-action="([^"]*)"/g)]
    expect(rows.length, "The audit page listed no rows at all.").toBeGreaterThan(0)
    return rows.filter(([, character, action]) => action === actionType && character === target.toLowerCase()).length
}

/**
 * The review page's "Creation XP" card, read as text: the three figures staff are shown and, if
 * there is one, the note under them (the forfeit warning, or the over-budget one). Also asserts
 * that what loaded is the real review page of a draft staff can decide on (it has an Approve
 * button), so a blank card, an error page or a login redirect cannot read as "no warning".
 */
export async function reviewXpFigures(staff: Page, id: string) {
    const response = await staff.goto(`/cc-admin/drafts/${id}`)
    expect(response?.status(), `The review page of draft ${id} did not load.`).toBe(200)
    await expect(staff.getByRole("button", { name: "Approve Character" })).toBeVisible()
    const text = (await staff.locator(".card-body", { hasText: "Creation XP budget:" }).last().innerText())
        .replace(/\s+/g, " ")
        .trim()
    const match = /^Creation XP budget: (\d+) Spent: (\d+) Banks into play: (\d+)(?: (.+))?$/.exec(text)
    expect(match, `The Creation XP card did not read as budget, spent, banks and an optional note: "${text}"`).toBeTruthy()
    const [, budget, spent, banks, note] = match as RegExpExecArray
    return { budget: Number(budget), spent: Number(spent), banks: Number(banks), note: note ?? "" }
}

/**
 * Python's `json.dumps(value)` for the values these specs store (strings, integers, booleans,
 * null, arrays and objects of those): `, ` and `: ` separators, and every character outside
 * printable ASCII written as a `\uXXXX` escape. Floats are not handled (Python prints `1.0`).
 */
export function pythonJsonDumps(value: unknown): string {
    if (value === null) return "null"
    if (typeof value === "string") {
        return JSON.stringify(value).replace(/[\u007f-\uffff]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`)
    }
    if (typeof value === "number") {
        expect(Number.isInteger(value), `pythonJsonDumps handles integers only, got ${value}`).toBe(true)
        return String(value)
    }
    if (typeof value === "boolean") return String(value)
    if (Array.isArray(value)) return `[${value.map(pythonJsonDumps).join(", ")}]`
    return `{${Object.entries(value as object)
        .map(([key, item]) => `${pythonJsonDumps(key)}: ${pythonJsonDumps(item)}`)
        .join(", ")}}`
}

/**
 * The `reviewed_fingerprint` the Approve form posts back (`review_fingerprint` in cc_admin.py):
 * SHA-256 of the draft's name, a NUL, and its stored sheet text. A hand-built approval needs
 * the right one, or the app's first check (the draft changed since it was opened) turns it away
 * before any later check is reached. The stored text is what the app wrote with `json.dumps`
 * for the sheet that was saved, so this fits only a sheet the spec saved itself, key order and
 * all (`pythonJsonDumps`).
 */
export function reviewFingerprint(name: string, storedSheet: unknown): string {
    return createHash("sha256").update(`${name}\x00${pythonJsonDumps(storedSheet)}`).digest("hex")
}

/** A hand-built `POST /cc-admin/drafts/<id>/approve` as staff, with a real CSRF token. Not followed. */
export async function postApprove(staff: Page, id: string, fingerprint: string): Promise<APIResponse> {
    await staff.goto("/cc-admin/drafts")
    const token = await staff.locator('meta[name="csrf-token"]').getAttribute("content")
    expect(token, "No CSRF token on the staff page.").toBeTruthy()
    return staff.request.post(`/cc-admin/drafts/${id}/approve`, {
        form: { csrf_token: token as string, reviewed_fingerprint: fingerprint },
        maxRedirects: 0,
    })
}

/** How many rows of the staff roster list carry exactly this character name (any case, one per character). */
export async function rosterListCount(staff: Page, name: string): Promise<number> {
    const response = await staff.request.get("/roster/")
    expect(response.ok(), "GET /roster/ failed").toBe(true)
    const html = await response.text()
    expect(html, "The roster list drew no character rows at all.").toContain("roster-row")
    return [...html.matchAll(/data-name="([^"]*)"/g)].filter(([, row]) => row === name.toLowerCase()).length
}

/**
 * Staff delete a draft whatever its status (a player may only delete `draft` and `revision_requested`
 * ones). For a spec that made a draft for a player another spec reads the list of, so it leaves none.
 */
export async function deleteDraftAsStaff(staff: Page, id: string) {
    await staff.goto("/cc-admin/drafts")
    const token = await staff.locator('meta[name="csrf-token"]').getAttribute("content")
    expect(token, "No CSRF token on the staff page.").toBeTruthy()
    const response = await staff.request.post(`/cc-admin/drafts/${id}/delete`, {
        form: { csrf_token: token as string },
        maxRedirects: 0,
    })
    expect(response.status(), `Deleting draft ${id} answered ${response.status()}`).toBe(302)
}
