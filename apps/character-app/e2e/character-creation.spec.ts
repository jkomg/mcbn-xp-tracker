import { expect, test, type Page } from "@playwright/test"
import {
    NEONATE_ATTRIBUTES,
    NEONATE_SKILLS,
    pickAttributes,
    pickSkills,
    takeFlaw,
    takePower,
    walkNeonateToStartingXp,
} from "./wizard"

/**
 * End-to-end walk of the character-creation wizard, from the age-category step
 * through to Submit for Review.
 *
 * This replaces character-creation-pdf.spec.ts, which had gone stale: it
 * assumed clan was the first step (it is age-category now), and finished by
 * downloading a PDF (the Final step submits for ST review now — PDF export
 * moved to the post-approval character sheet). Nine of its twenty-two testids
 * no longer existed.
 *
 * The run is hermetic. Every /api/cc/* call is stubbed, so no Flask app is
 * needed and the assertions do not depend on chronicle data that changes.
 * The submit payload is captured and asserted at the end, which is the closest
 * thing to "the draft the ST would review".
 *
 * Things this would have caught, all reported by hand during testing:
 *   - Continue on the Starting XP step doing nothing (dead nextStep handler)
 *   - Freebies letting a character through with no flaws taken
 *   - Predator-type powers rendering TAKE buttons that could never work
 */

const CHARACTER_NAME = "Evelyn Cross"

type SubmitCapture = { submitted: boolean; draftBody: unknown }

async function stubCharacterCreatorApi(page: Page, capture: SubmitCapture) {
    // Signed in, so CreatorPage autosaves rather than sitting in a guest state.
    await page.route("**/api/auth/me", (route) =>
        route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({
                id: "111111111111111111",
                username: "e2e-player",
                display_name: "e2e-player",
                is_staff: false,
            }),
        })
    )

    // Ancilla needs a 60-day-old roster character; this player has none, which
    // keeps the run on the neonate path deterministically.
    await page.route("**/api/cc/eligibility", (route) =>
        route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({ eligible: false, earliest_approved_at: null }),
        })
    )

    // No banned loresheets, so the Starting XP step renders a stable catalogue.
    await page.route("**/api/cc/restrictions", (route) =>
        route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({ loresheets: [] }),
        })
    )

    // Names only, as the server sends them (#429).
    await page.route("**/api/cc/coteries", (route) =>
        route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({ coteries: ["Rose Court"] }),
        })
    )

    // Draft create, autosave and submit, all under one pattern.
    //
    // These were two routes, and the create/autosave one matched
    // "**/api/cc/characters*" — which does not match "/api/cc/characters/<id>",
    // because a glob "*" stops at a path separator. Every autosave PUT
    // therefore fell through to the dev server's proxy and a Flask that is not
    // running under this suite, so the only body ever captured was the initial
    // POST. Whether cc_base_attributes appeared in it depended on how far the
    // wizard had got when the 1.5 s debounce first fired: the flake.
    await page.route("**/api/cc/characters**", async (route) => {
        const request = route.request()
        const method = request.method()

        if (new URL(request.url()).pathname.endsWith("/submit")) {
            capture.submitted = true
            await route.fulfill({
                status: 200,
                contentType: "application/json",
                body: JSON.stringify({ id: "draft-1", status: "submitted" }),
            })
            return
        }

        if (method === "POST" || method === "PUT") {
            // The last body seen is the draft as the wizard would have persisted it.
            capture.draftBody = request.postDataJSON()
            await route.fulfill({
                status: method === "POST" ? 201 : 200,
                contentType: "application/json",
                body: JSON.stringify({
                    id: "draft-1",
                    character_name: CHARACTER_NAME,
                    status: "draft",
                    character_data: null,
                }),
            })
            return
        }

        if (new URL(request.url()).pathname.endsWith("/draft-1")) {
            await route.fulfill({
                status: 200,
                contentType: "application/json",
                body: JSON.stringify({
                    id: "draft-1",
                    character_name: CHARACTER_NAME,
                    status: "revision_requested",
                    character_data: (capture.draftBody as { character_data?: unknown })?.character_data,
                }),
            })
            return
        }

        await route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify([]),
        })
    })
}

test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
        localStorage.clear()
        sessionStorage.clear()
    })
})

test("builds a neonate through every step and submits for review", async ({ page }) => {
    const capture: SubmitCapture = { submitted: false, draftBody: null }
    await stubCharacterCreatorApi(page, capture)

    await page.goto("/create")

    // ── Age category ────────────────────────────────────────────────────────
    // 15 XP budget. Ancilla is disabled by the eligibility stub above.
    await page.getByTestId("age-category-neonate-card").click()

    // ── Clan ────────────────────────────────────────────────────────────────
    await page.getByTestId("clan-brujah-card").click()

    // ── Attributes ──────────────────────────────────────────────────────────
    await pickAttributes(page, ["Strength", "Manipulation", "Dexterity", "Charisma", "Wits"])

    // ── Skills ──────────────────────────────────────────────────────────────
    await page.getByTestId("skill-distribution-balanced-button").click()
    await pickSkills(page, [
        "Athletics", "Brawl", "Intimidation", "Awareness", "Insight",
        "Drive", "Firearms", "Melee", "Stealth", "Persuasion",
        "Streetwise", "Subterfuge", "Investigation", "Occult", "Technology",
    ])
    await page.getByTestId("skill-specialty-confirm-button").click()

    // ── Predator type ───────────────────────────────────────────────────────
    await page.getByTestId("predator-type-sandman-card").click()
    await page.getByTestId("predator-type-confirm-button").click()

    // ── Basics ──────────────────────────────────────────────────────────────
    await page.getByTestId("basic-full-name-input").fill(CHARACTER_NAME)
    await page.getByTestId("basic-sire-input").fill("Mara Voss")
    await page.getByTestId("basic-ambition-input").fill("Break the baron's grip on the city")
    await page.getByTestId("basic-desire-input").fill("Protect tonight's informant")
    await page
        .getByTestId("basic-description-input")
        .fill("A sharp-eyed Brujah courier with a battered leather jacket.")
    await page.getByTestId("basics-confirm-button").click()

    // ── Disciplines ─────────────────────────────────────────────────────────
    // Two dots in Potence, one in Celerity, plus the predator-type dot.
    await takePower(page, "POTENCE", "Lethal Body")
    await takePower(page, "POTENCE", "Prowess")
    await takePower(page, "CELERITY", "Cat's Grace")
    await takePower(page, "AUSPEX", "Heightened Senses")
    await page.getByTestId("disciplines-confirm-button").click()

    // ── Touchstones ─────────────────────────────────────────────────────────
    await page.getByTestId("touchstone-0-name-input").fill("Jonah Reyes")
    await page.getByTestId("touchstone-0-conviction-input").fill("Never abandon the vulnerable")
    await page
        .getByTestId("touchstone-0-description-input")
        .fill("A street medic who still believes Evelyn can help.")
    await page.getByTestId("touchstones-confirm-button").click()

    // ── Freebies ────────────────────────────────────────────────────────────
    // A neonate owes 2 flaw dots. Continue stays disabled until they are taken;
    // this used to be enforced only on the In-Memoriam path.
    const meritsConfirm = page.getByTestId("merits-confirm-button")
    await expect(meritsConfirm).toBeDisabled()
    await takeFlaw(page, "Adversary", 1)
    await takeFlaw(page, "Creepy", 1)
    await expect(meritsConfirm).toBeEnabled()
    await meritsConfirm.click()

    // ── Starting XP ─────────────────────────────────────────────────────────
    const continueButton = page.getByTestId("starting-xp-continue-button")
    await expect(continueButton).toBeVisible()
    await expect(page.getByTestId("starting-xp-loresheets-tab")).toBeVisible()
    // Advancing must actually leave the step. It previously re-selected the
    // step the player was already on, silently.
    await continueButton.click()

    // ── Background stories (#494) ───────────────────────────────────────────
    // Adversary (a flaw) and Sandman's Resources • (granted by the predator
    // type, never on the sheet's own lists) need write-ups; Creepy has no
    // prompt. Skipping them reaches Review & Submit, but submit stays blocked.
    await expect(page.getByTestId("background-story-Adversary")).toBeVisible()
    await expect(page.getByTestId("background-story-Resources")).toBeVisible()
    await expect(page.getByTestId("background-story-Creepy")).toHaveCount(0)
    await page.getByTestId("background-stories-confirm-button").click()
    await expect(page.getByTestId("final-missing-stories")).toContainText("Adversary")
    await expect(page.getByTestId("final-submit-button")).toBeDisabled()
    await page.getByTestId("final-go-to-background-stories").click()
    await page
        .getByTestId("background-story-Adversary-text")
        .fill("Marcus Hale, a Ventrue who lost a feeding ground to her and has not forgotten.")
    await page
        .getByTestId("background-story-Resources-text")
        .fill("Night-shift pharmacy work and a small inheritance.")
    await page.getByTestId("nickname-resources").fill("Night pharmacy")
    await page.getByTestId("nickname-resources").blur()
    await page.getByTestId("background-stories-confirm-button").click()

    // ── Review & submit ─────────────────────────────────────────────────────
    await expect(page.getByTestId("final-character-name")).toHaveText(CHARACTER_NAME)
    await expect(page.getByTestId("final-missing-stories")).toHaveCount(0)

    // ── Sect (#483) ─────────────────────────────────────────────────────────
    // Not asked for anywhere the player was made to stop, so it is still to choose:
    // submit is blocked and the way back is one click. Autarkis may be chosen but
    // says staff decide; Anarch is what the character keeps.
    await expect(page.getByTestId("final-sect-problem")).toContainText("Choose your character's sect")
    await expect(page.getByTestId("final-submit-button")).toBeDisabled()
    await page.getByTestId("final-go-to-clan").click()
    await expect(page.getByText("Usually found in the Camarilla")).toBeVisible()
    await page.getByTestId("sect-autarkis-card").click()
    await expect(page.getByTestId("sect-autarkis-note")).toContainText("needs staff approval")
    await page.getByTestId("sect-anarch-card").click()
    await expect(page.getByTestId("sect-autarkis-note")).toHaveCount(0)
    await page.evaluate(() => { location.hash = "#final" })
    await expect(page.getByTestId("final-character-name")).toHaveText(CHARACTER_NAME)
    await expect(page.getByTestId("final-sect-problem")).toHaveCount(0)

    // ── Coterie (#429) ──────────────────────────────────────────────────────
    // Optional: submit is not blocked before a choice, and a typed name is kept.
    await expect(page.getByTestId("final-submit-button")).toBeEnabled()
    await page.getByTestId("coterie-mode-join").click()
    await page.getByTestId("coterie-name-input").fill("Rose Court")
    await page.getByTestId("coterie-note-input").fill("invited by a friend")
    await expect(page.getByTestId("final-submit-button")).toBeEnabled()

    // CreatorPage autosaves on a 1.5s debounce that restarts on every change,
    // so clicking through quickly means no draft exists yet. Final refuses to
    // submit without a draft id ("No draft found..."), which is correct — wait
    // for the autosave the same way a real player implicitly does.
    await expect
        .poll(
            () => {
                const saved = (capture.draftBody as { character_data?: { sect?: string; coterie_plan?: { note?: string } } } | null)
                    ?.character_data
                return `${saved?.sect}/${saved?.coterie_plan?.note}`
            },
            { timeout: 15_000 }
        )
        .toBe("Anarch/invited by a friend")

    await page.getByTestId("final-submit-button").click()

    await expect.poll(() => capture.submitted, { timeout: 10_000 }).toBe(true)

    const draft = capture.draftBody as { character_data?: Record<string, unknown> } | null
    expect(draft?.character_data).toBeTruthy()
    const data = draft!.character_data as Record<string, unknown>
    expect(data.age_category).toBe("neonate")
    expect(data.clan).toBe("Brujah")
    expect(data.sect).toBe("Anarch")
    expect(data.coterie_plan).toEqual({ mode: "join", name: "Rose Court", note: "invited by a friend" })
    expect(data.cc_xp_budget).toBe(15)
    // v8 persists the creation-XP baseline so spend survives a reload.
    expect(data.cc_base_attributes).toBeTruthy()
    expect(data.cc_base_skills).toBeTruthy()
    const stories = data.background_stories as Record<string, { text: string }>
    expect(stories.Adversary.text).toContain("Marcus Hale")
    expect(stories.Resources.text).toContain("pharmacy")
    // The server learns what the predator type grants from the draft itself.
    expect(data.predator_type_grants).toEqual([
        { name: "Resources", level: 1, type: "merit", background: true },
    ])
})

test("?draft= opens that draft with nothing in localStorage", async ({ page }) => {
    // What My Characters' Edit button links to. A player returning on another
    // device has no local character or draft id to fall back on.
    const capture: SubmitCapture = { submitted: false, draftBody: null }
    await stubCharacterCreatorApi(page, capture)

    await page.goto("/create")
    await page.getByTestId("age-category-neonate-card").click()
    await page.getByTestId("clan-brujah-card").click()
    await expect.poll(() => capture.draftBody !== null, { timeout: 15_000 }).toBe(true)

    // beforeEach's init script clears storage on this navigation too.
    await page.goto("/create?draft=draft-1")

    await expect
        .poll(() => page.evaluate(() => localStorage.getItem("cc-draft-id")))
        .toBe("draft-1")
    await expect
        .poll(() => page.evaluate(() => JSON.parse(localStorage.getItem("character") ?? "{}").clan))
        .toBe("Brujah")
    // Consumed once, so a reload does not throw away edits made since.
    expect(new URL(page.url()).searchParams.get("draft")).toBeNull()
})

test("blocks the Freebies step until the flaw budget is spent", async ({ page }) => {
    // Narrower guard on the rule itself, so a regression names the cause
    // instead of failing somewhere later in the long walk above.
    const capture: SubmitCapture = { submitted: false, draftBody: null }
    await stubCharacterCreatorApi(page, capture)

    await page.goto("/create")
    await page.getByTestId("age-category-neonate-card").click()
    await page.getByTestId("clan-brujah-card").click()
    await pickAttributes(page, ["Strength", "Manipulation", "Dexterity", "Charisma", "Wits"])
    await page.getByTestId("skill-distribution-balanced-button").click()
    await pickSkills(page, [
        "Athletics", "Brawl", "Intimidation", "Awareness", "Insight",
        "Drive", "Firearms", "Melee", "Stealth", "Persuasion",
        "Streetwise", "Subterfuge", "Investigation", "Occult", "Technology",
    ])
    await page.getByTestId("skill-specialty-confirm-button").click()
    await page.getByTestId("predator-type-sandman-card").click()
    await page.getByTestId("predator-type-confirm-button").click()
    await page.getByTestId("basic-full-name-input").fill(CHARACTER_NAME)
    await page.getByTestId("basics-confirm-button").click()
    await takePower(page, "POTENCE", "Lethal Body")
    await takePower(page, "POTENCE", "Prowess")
    await takePower(page, "CELERITY", "Cat's Grace")
    await takePower(page, "AUSPEX", "Heightened Senses")
    await page.getByTestId("disciplines-confirm-button").click()
    await page.getByTestId("touchstones-confirm-button").click()

    const meritsConfirm = page.getByTestId("merits-confirm-button")
    await expect(meritsConfirm).toBeDisabled()
    await takeFlaw(page, "Adversary", 1)
    // One of two dots is still short.
    await expect(meritsConfirm).toBeDisabled()
    await takeFlaw(page, "Creepy", 1)
    await expect(meritsConfirm).toBeEnabled()
})

test("applies staff's merit and flaw restrictions on Freebies", async ({ page }) => {
    // #485: the server's rules reach the picker through /api/cc/restrictions. Object of
    // Power is capped at 2 by default; here staff also ban Creepy and flag Fixer.
    const capture: SubmitCapture = { submitted: false, draftBody: null }
    await stubCharacterCreatorApi(page, capture)
    // Registered after the stub's own, so this answer wins.
    await page.route("**/api/cc/restrictions", (route) =>
        route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({
                loresheets: [],
                merits: {
                    "Object of Power": { kind: "cap", cap: 2, reason: "House rule" },
                    Creepy: { kind: "ban", reason: "Not this chronicle" },
                    Fixer: { kind: "flag", reason: "Cult merit" },
                },
            }),
        })
    )

    await page.goto("/create")
    await page.getByTestId("age-category-neonate-card").click()
    await page.getByTestId("clan-brujah-card").click()
    await pickAttributes(page, ["Strength", "Manipulation", "Dexterity", "Charisma", "Wits"])
    await page.getByTestId("skill-distribution-balanced-button").click()
    await pickSkills(page, [
        "Athletics", "Brawl", "Intimidation", "Awareness", "Insight",
        "Drive", "Firearms", "Melee", "Stealth", "Persuasion",
        "Streetwise", "Subterfuge", "Investigation", "Occult", "Technology",
    ])
    await page.getByTestId("skill-specialty-confirm-button").click()
    await page.getByTestId("predator-type-sandman-card").click()
    await page.getByTestId("predator-type-confirm-button").click()
    await page.getByTestId("basic-full-name-input").fill(CHARACTER_NAME)
    await page.getByTestId("basics-confirm-button").click()
    await takePower(page, "POTENCE", "Lethal Body")
    await takePower(page, "POTENCE", "Prowess")
    await takePower(page, "CELERITY", "Cat's Grace")
    await takePower(page, "AUSPEX", "Heightened Senses")
    await page.getByTestId("disciplines-confirm-button").click()
    await page.getByTestId("touchstones-confirm-button").click()

    // Banned: not selectable, with the reason beside it.
    const creepy = page.getByTestId("flaw-creepy-level-1-button")
    await creepy.scrollIntoViewIfNeeded()
    await expect(creepy).toBeDisabled()
    await expect(page.getByTestId("merit-restriction-ban-creepy")).toContainText("Not this chronicle")

    // Object of Power and Fixer are on the Merits & Flaws tab; Creepy was a background flaw.
    await page.getByRole("tab", { name: "Merits & Flaws" }).click()

    // Capped: the third dot is out of reach, the first two are not.
    const power = (level: number) => page.getByTestId(`merit-object-of-power-level-${level}-button`)
    await power(1).scrollIntoViewIfNeeded()
    await expect(power(2)).toBeEnabled()
    await expect(power(3)).toBeDisabled()
    await expect(page.getByTestId("merit-restriction-cap-object-of-power")).toContainText("Limited to 2 dots")

    // Flagged: still takeable, with a note.
    const fixer = page.getByTestId("merit-fixer-level-2-button")
    await fixer.scrollIntoViewIfNeeded()
    await expect(fixer).toBeEnabled()
    await expect(page.getByTestId("merit-restriction-flag-fixer")).toContainText("Staff will review")
})

test("reopened steps keep earlier picks, and one power can be swapped", async ({ page }) => {
    const capture: SubmitCapture = { submitted: false, draftBody: null }
    await stubCharacterCreatorApi(page, capture)
    await page.goto("/create")
    await walkNeonateToStartingXp(page, CHARACTER_NAME)
    const goTo = (step: string) => page.evaluate((s) => { location.hash = `#${s}` }, step)
    const stored = () =>
        page.evaluate(() => JSON.parse(localStorage.getItem("character") ?? "{}"))

    // Unconfirmed merits survive leaving the step.
    await goTo("merits")
    const contacts = page.getByTestId("merit-contacts-level-1-button")
    await contacts.scrollIntoViewIfNeeded()
    await contacts.click()
    await goTo("touchstones")
    await expect(page.getByTestId("touchstones-confirm-button")).toBeVisible()
    expect((await stored()).backgrounds).toContainEqual(
        expect.objectContaining({ name: "Contacts", level: 1 })
    )
    expect((await stored()).flaws).toHaveLength(2)

    await goTo("disciplines")
    await expect(page.getByTestId("disciplines-confirm-button")).toBeEnabled()
    const before = (await stored()).disciplines.map((p: { name: string }) => p.name)
    expect(before).toHaveLength(4)
    await page.getByTestId("discipline-celerity-accordion").click()
    await page.getByTestId("power-card-cat's-grace").getByRole("button", { name: "Undo" }).click()
    await expect(page.getByTestId("disciplines-confirm-button")).toBeDisabled()
    await page.getByTestId("take-power-rapid-reflexes-button").click()
    await page.getByTestId("disciplines-confirm-button").click()
    await expect
        .poll(async () => (await stored()).disciplines.map((p: { name: string }) => p.name))
        .toEqual(before.map((n: string) => (n === "Cat's Grace" ? "Rapid Reflexes" : n)))
})


test("spends Starting XP on Disciplines and backgrounds, and keeps them when going back", async ({ page }) => {
    const capture: SubmitCapture = { submitted: false, draftBody: null }
    await stubCharacterCreatorApi(page, capture)
    await page.goto("/create")
    await walkNeonateToStartingXp(page, CHARACTER_NAME)

    const spent = page.getByTestId("starting-xp-spent")
    await page.getByTestId("starting-xp-disciplines-tab").click()

    // The new level's powers come first, so they are not hidden below the fold.
    await page.getByTestId("starting-xp-discipline-potence").click()
    await expect(page.getByTestId("starting-xp-next-dot")).toContainText("Potence 3 costs 15 XP")
    await expect(page.getByText(/\(level \d\)/).first()).toContainText("(level 3)")

    // In clan: first dot of Presence for a Brujah, new rating 1 x 5.
    await page.getByTestId("starting-xp-discipline-presence").click()
    await page.getByTestId("starting-xp-buy-awe").click()
    await expect(spent).toHaveText("-5 XP")

    // Out of clan is closed until there is a Mawla to teach it.
    await page.getByTestId("starting-xp-discipline-obfuscate").click()
    await expect(page.getByTestId("starting-xp-discipline-blocked")).toContainText("Mawla")
    await page.getByTestId("starting-xp-advantages-tab").click()
    await page.getByTestId("starting-xp-advantage-search").fill("mawla")
    await page.getByTestId("starting-xp-buy-mawla-1").click()
    await page.getByTestId("starting-xp-disciplines-tab").click()
    await page.getByTestId("starting-xp-discipline-obfuscate").click()
    await page.getByTestId("starting-xp-buy-cloak-of-shadows").click()
    await expect(spent).toHaveText("-15 XP")
    await page.screenshot({ path: test.info().outputPath("disciplines.png") })

    // Freebies must not lose them, nor count the Mawla against its own dots.
    await page.getByText("Freebies", { exact: true }).first().click()
    await page.getByTestId("merits-confirm-button").click()
    await expect(spent).toHaveText("-15 XP")

    // Undoing the Mawla refunds the Discipline that needed it, and says so.
    await page.getByTestId("starting-xp-advantages-tab").click()
    await page.getByTestId("starting-xp-undo-mawla").click()
    await expect(spent).toHaveText("-5 XP")
    await expect(page.getByTestId("starting-xp-refunded")).toContainText("Cloak of Shadows")
    await page.screenshot({ path: test.info().outputPath("advantages.png") })

    await page.getByTestId("starting-xp-specialties-tab").click()
    await page.getByTestId("starting-xp-specialty-skill").click()
    await page.getByRole("option", { name: /^Brawl/ }).click()
    await page.getByTestId("starting-xp-specialty-name").fill("Grappling")
    await page.getByTestId("starting-xp-buy-specialty").click()
    await expect(spent).toHaveText("-8 XP")
    await page.screenshot({ path: test.info().outputPath("specialties.png") })
    await page.setViewportSize({ width: 390, height: 844 })
    await page.getByTestId("starting-xp-disciplines-tab").click()
    await page.screenshot({ path: test.info().outputPath("phone.png") })
    await page.getByTestId("starting-xp-continue-button").click()

    await expect
        .poll(() => {
            const body = capture.draftBody as { character_data?: { cc_xp_purchases?: unknown[] } } | null
            return body?.character_data?.cc_xp_purchases
        }, { timeout: 15_000 })
        .toEqual([
            { kind: "discipline", discipline: "presence", name: "Awe" },
            { kind: "specialty", skill: "brawl", name: "grappling" },
        ])
})

test("asks for a nickname by each main advantage, and what belongs to it", async ({ page }) => {
    const capture: SubmitCapture = { submitted: false, draftBody: null }
    await stubCharacterCreatorApi(page, capture)
    await page.goto("/create")
    await walkNeonateToStartingXp(page, CHARACTER_NAME)
    await page.getByText("Freebies", { exact: true }).first().click()

    // Creepy was taken with no Haven to be part of.
    await expect(page.getByTestId("owner-creepy")).toHaveValue("")
    await page.getByTestId("merit-haven-level-1-button").click()
    await page.getByTestId("nickname-haven").fill("The Loft")
    await page.getByTestId("nickname-haven").blur()
    await expect(page.getByTestId("owner-creepy")).toHaveValue("Haven (The Loft)")
    await page.getByTestId("owner-creepy").scrollIntoViewIfNeeded()
    await page.screenshot({ path: test.info().outputPath("freebies.png") })
    await page.getByTestId("merits-confirm-button").click()

    // Bought with Starting XP: the nickname is asked for there too, and picks are kept.
    await page.getByTestId("starting-xp-advantages-tab").click()
    await page.getByTestId("starting-xp-advantage-search").fill("allies: rel")
    await page.getByTestId("starting-xp-buy-allies-reliability-1").click()
    await page.getByTestId("nickname-allies").fill("Dee at the DMV")
    await page.getByTestId("nickname-allies").blur()
    await page.screenshot({ path: test.info().outputPath("starting-xp.png") })
    await page.getByTestId("starting-xp-continue-button").click()

    const panel = page.getByTestId("background-owners")
    await expect(panel.getByTestId("nickname-haven")).toHaveValue("The Loft")
    await expect(panel.getByTestId("nickname-allies")).toHaveValue("Dee at the DMV")
    await page.getByTestId("provided-name").click()
    await page.getByRole("option", { name: "Contacts", exact: true }).click()
    await page.getByTestId("provided-add").click()
    await expect(page.getByTestId("provided-backgrounds")).toContainText("from Allies (Dee at the DMV)")
    await page.getByLabel(/^Haven/).filter({ visible: true }).last().check()
    await page.screenshot({ path: test.info().outputPath("panel.png") })

    // Without a nickname it cannot be submitted.
    await panel.getByTestId("nickname-haven").fill("")
    await page.getByTestId("background-stories-confirm-button").click()
    await expect(page.getByTestId("final-nickname-problems")).toContainText("Haven needs a nickname")
    await expect(page.getByTestId("final-submit-button")).toBeDisabled()
    await expect
        .poll(() => {
            const saved = (capture.draftBody as { character_data?: Record<string, unknown> } | null)?.character_data
            return [saved?.background_nicknames, saved?.coterie_assets, saved?.attached_backgrounds]
        }, { timeout: 15_000 })
        .toMatchObject([
            { Haven: "", Allies: "Dee at the DMV" },
            { Haven: "donated" },
            [{ name: "Contacts", belongs_to: "Allies" }],
        ])
})

test("changing clan removes a loresheet the new clan cannot take and refunds it", async ({ page }) => {
    // #476, through the real wizard: the clan step works on the sheet without
    // Starting XP purchases and Generator replays them on save. The API is
    // stubbed as for every test here; the autosaved body is the draft.
    const capture: SubmitCapture = { submitted: false, draftBody: null }
    await stubCharacterCreatorApi(page, capture)
    await page.goto("/create")
    await walkNeonateToStartingXp(page, CHARACTER_NAME)

    const spent = page.getByTestId("starting-xp-spent")
    // Descendant of Tyler is Brujah only; Theo Bell is open to every clan.
    await page.getByTestId("starting-xp-loresheets-tab").click()
    for (const [sheet, dot] of [["Descendant of Tyler", "Instigator"], ["Theo Bell", "Rebel Cell"]]) {
        await page.getByPlaceholder("Search loresheets…").fill(sheet)
        await page.getByRole("button", { name: new RegExp(`^${sheet}`) }).click()
        await page.getByRole("button", { name: new RegExp(dot) }).click()
    }
    await expect(spent).toHaveText("-6 XP")

    await page.getByText("Clan", { exact: true }).first().click()
    await page.getByTestId("clan-toreador-card").click()
    const notice = page.getByText("Removed Loresheets").locator("..")
    await expect(notice).toContainText("Not open to Toreador: Descendant of Tyler • Instigator.")
    await expect(notice).toContainText("Their 3 Starting XP is available again.")

    await page.getByText("Starting XP", { exact: true }).first().click()
    await expect(spent).toHaveText("-3 XP")

    await expect
        .poll(() => {
            const body = capture.draftBody as {
                character_data?: { clan?: string; loresheet_purchases?: unknown[] }
            } | null
            return [body?.character_data?.clan, body?.character_data?.loresheet_purchases]
        }, { timeout: 15_000 })
        .toEqual(["Toreador", [{ loresheet_id: "theo-bell", dot: 1 }]])
})

test("builds a mortal without a clan, predator type or Disciplines", async ({ page }) => {
    const capture: SubmitCapture = { submitted: false, draftBody: null }
    await stubCharacterCreatorApi(page, capture)
    await page.goto("/create")

    await page.getByTestId("age-category-mortal-card").click()
    await pickAttributes(page, NEONATE_ATTRIBUTES)
    await page.getByTestId("skill-distribution-balanced-button").click()
    await pickSkills(page, NEONATE_SKILLS)
    await page.getByTestId("skill-specialty-confirm-button").click()

    await page.getByTestId("basic-full-name-input").fill(CHARACTER_NAME)
    await expect(page.getByTestId("basic-sire-input")).toHaveCount(0)
    await page.getByTestId("basics-confirm-button").click()

    await page.getByTestId("touchstone-0-name-input").fill("Jonah Reyes")
    await page.getByTestId("touchstone-0-conviction-input").fill("Never abandon the vulnerable")
    await page.getByTestId("touchstone-0-description-input").fill("A street medic.")
    await page.getByTestId("touchstones-confirm-button").click()

    await takeFlaw(page, "Adversary", 1)
    await takeFlaw(page, "Creepy", 1)
    await page.getByTestId("merits-confirm-button").click()

    await page.getByTestId("background-story-Adversary-text").fill("A rival tenant she reported.")
    await page.getByTestId("background-stories-confirm-button").click()

    await expect(page.getByTestId("final-character-name")).toHaveText(CHARACTER_NAME)
    await page.getByTestId("final-submit-button").click()
    await expect.poll(() => capture.submitted, { timeout: 10_000 }).toBe(true)

    const data = (capture.draftBody as { character_data: Record<string, unknown> }).character_data
    expect(data).toMatchObject({ age_category: "mortal", clan: "", disciplines: [], bloodPotency: 0 })
    expect(data.maxHealth).toBeGreaterThan(3)
    expect(data.humanity).toBe(7)
})

test("gives a ghoul one level 1 power from their domitor's clan", async ({ page }) => {
    await stubCharacterCreatorApi(page, { submitted: false, draftBody: null })
    await page.goto("/create")

    await page.getByTestId("age-category-ghoul-card").click()
    await expect(page.getByText("What clan is your Domitor?")).toBeVisible()
    await page.getByTestId("clan-brujah-card").click()
    await pickAttributes(page, NEONATE_ATTRIBUTES)
    await page.getByTestId("skill-distribution-balanced-button").click()
    await pickSkills(page, NEONATE_SKILLS)
    await page.getByTestId("skill-specialty-confirm-button").click()

    // No predator type: Skills leads straight to Basics.
    await page.getByTestId("basic-full-name-input").fill(CHARACTER_NAME)
    await expect(page.getByLabel("Domitor")).toBeVisible()
    await page.getByTestId("basics-confirm-button").click()

    await expect(page.getByTestId("disciplines-confirm-button")).toBeDisabled()
    await expect(page.getByText(/^Predator Type ·/)).toHaveCount(0)
    await page.getByTestId("discipline-celerity-accordion").click()
    await expect(page.getByTestId("power-card-fleetness")).toHaveCount(0)
    await page.getByTestId("take-power-rapid-reflexes-button").click()
    await expect(page.getByTestId("take-power-cat's-grace-button")).toBeDisabled()
    await page.getByTestId("disciplines-confirm-button").click()
    await expect(page.getByTestId("touchstone-0-name-input")).toBeVisible()
})

for (const { status, resumes } of [
    { status: "submitted", resumes: false },
    { status: "draft", resumes: true },
]) {
    test(`the ticket link ${resumes ? "resumes an unfinished" : "does not reopen a submitted"} draft`, async ({ page }) => {
        const capture: SubmitCapture = { submitted: false, draftBody: null }
        await stubCharacterCreatorApi(page, capture)
        await page.goto("/create")
        await page.getByTestId("age-category-neonate-card").click()
        await page.getByTestId("clan-brujah-card").click()
        await expect.poll(() => capture.draftBody !== null, { timeout: 15_000 }).toBe(true)
        const stored = (capture.draftBody as { character_data: unknown }).character_data

        // What the browser still holds when the player comes back.
        await page.addInitScript((character) => {
            localStorage.setItem("character", JSON.stringify(character))
            localStorage.setItem("cc-draft-id", "draft-1")
        }, stored)
        const writes: string[] = []
        await page.route("**/api/cc/characters/draft-1", async (route) => {
            if (route.request().method() === "PUT") writes.push("PUT draft-1")
            await route.fulfill({ status: 200, json: { id: "draft-1", status, character_data: stored } })
        })
        await page.route("**/api/cc/characters", async (route) => {
            if (route.request().method() === "POST") {
                writes.push(`POST ${route.request().postDataJSON().ticket_channel_id}`)
            }
            await route.fulfill({ status: 201, json: { id: "draft-2", status: "draft" } })
        })

        await page.goto("/create?ticket=123")
        const clan = () =>
            page.evaluate(() => JSON.parse(localStorage.getItem("character") ?? "{}").clan)
        if (!resumes) await expect.poll(clan).toBe("")
        await page.getByTestId("age-category-ghoul-card").click()
        await expect.poll(() => writes.length, { timeout: 10_000 }).toBeGreaterThan(0)
        expect(writes[0]).toBe(resumes ? "PUT draft-1" : "POST 123")
        expect(await clan()).toBe(resumes ? "Brujah" : "")
    })
}

test("a refused submit shows the reason and the MCbN contact", async ({ page }) => {
    await stubCharacterCreatorApi(page, { submitted: false, draftBody: null })
    await page.route("**/api/cc/characters/*/submit", (route) =>
        route.fulfill({ status: 422, json: { error: "You are 3 XP over your Starting XP budget." } })
    )
    await page.goto("/create")
    await page.getByTestId("age-category-mortal-card").click()
    await expect(page.getByTestId("attribute-strength-button")).toBeVisible()
    await page.evaluate(() => { location.hash = "#final" })
    await page.getByTestId("final-submit-button").click()
    await expect(page.getByText("You are 3 XP over your Starting XP budget.", { exact: true })).toBeVisible()
    await expect(page.getByRole("link", { name: "jay@jkomg.us" })).toHaveAttribute("href", "mailto:jay@jkomg.us")
    await expect(page.getByText(/api\.ts/)).toHaveCount(0)
})

test("shows a long hunting pool on a phone, and going back keeps picks and step order", async ({ page }) => {
    // Before the app loads: it chooses its phone layout from the viewport.
    await page.setViewportSize({ width: 390, height: 844 })
    await stubCharacterCreatorApi(page, { submitted: false, draftBody: null })
    await page.goto("/create")
    await page.getByTestId("age-category-neonate-card").click()
    await page.getByTestId("clan-brujah-card").click()
    // Nothing may stick out sideways: not the element, not any box it sits in,
    // not its text, and not the page.
    const sidewaysOverflow = (testId: string) =>
        page.getByTestId(testId).evaluate((element) => {
            const problems: string[] = []
            const { left, right } = element.getBoundingClientRect()
            if (left < 0 || right > window.innerWidth) problems.push(`spans ${left}-${right}`)
            for (let box: Element | null = element; box; box = box.parentElement) {
                if (box.clientWidth && box.scrollWidth > box.clientWidth) {
                    problems.push(`${box.tagName}.${box.className} ${box.scrollWidth}>${box.clientWidth}`)
                }
            }
            for (const text of element.querySelectorAll("p")) {
                const rect = text.getBoundingClientRect()
                if (rect.left < left || rect.right > right + 0.5) problems.push(`text ${text.textContent}`)
            }
            return problems
        })

    const stored = () =>
        page.evaluate(() => JSON.parse(localStorage.getItem("character") ?? "{}"))
    const preview = page.getByTestId("hunting-preview")
    const toggle = page.getByTestId("hunting-preview-toggle")
    const browse = async (name: string, screenshot: string) => {
        await expect(toggle).toBeInViewport({ ratio: 1 })
        await toggle.click()
        await page.getByTestId("hunting-preview-select").selectOption(name)
        await expect(preview).toContainText("Players Guide, p. 109")
        await expect(preview).toContainText("Charisma + Stealth to lure in guests")
        // Let the opening transition finish before measuring.
        await expect(page.getByRole("dialog")).toHaveCSS("opacity", "1")
        await expect(preview).toBeInViewport({ ratio: 1 })
        expect(await sidewaysOverflow("hunting-preview")).toEqual([])
        await page.screenshot({ path: test.info().outputPath(screenshot) })
        // Keyboard focus follows the panel in, and Escape hands it back.
        await expect(page.getByTestId("hunting-preview-select")).toBeFocused()
        await page.keyboard.press("Escape")
        await expect(preview).toHaveCount(0)
        await expect(toggle).toBeFocused()
    }

    // Attributes: look before spending a dot, and again part way through.
    await expect(page.getByTestId("attribute-strength-button")).toBeVisible()
    await browse("Trapdoor", "hunting-preview-attributes-phone.png")
    await pickAttributes(page, NEONATE_ATTRIBUTES.slice(0, 2))
    await toggle.click()
    await page.getByTestId("hunting-preview-select").selectOption("Sandman")
    await expect(preview).toContainText("Dexterity + Stealth")
    await toggle.click()
    expect((await stored()).predatorType.name).toBe("")
    await pickAttributes(page, NEONATE_ATTRIBUTES.slice(2))

    // Skills: the same, before choosing a distribution and part way through.
    await expect(page.getByTestId("skill-distribution-balanced-button")).toBeVisible()
    await browse("Trapdoor", "hunting-preview-skills-phone.png")
    await page.getByTestId("skill-distribution-balanced-button").click()
    await pickSkills(page, NEONATE_SKILLS.slice(0, 7))
    await browse("Trapdoor", "hunting-preview-skills-picking-phone.png")
    expect((await stored()).predatorType.name).toBe("")
    await pickSkills(page, NEONATE_SKILLS.slice(7))
    await page.getByTestId("skill-specialty-confirm-button").click()

    // The half-made picks survived the browsing.
    await expect
        .poll(async () => (await stored()).attributes)
        .toMatchObject({ strength: 4, manipulation: 1, dexterity: 3, charisma: 3, wits: 3 })
    expect((await stored()).skills).toMatchObject({ athletics: 3, melee: 2, technology: 1 })
    expect((await stored()).predatorType.name).toBe("")

    const rowPools = page.getByTestId("predator-type-trapdoor-hunting")
    await rowPools.scrollIntoViewIfNeeded()
    await expect(rowPools).toContainText("Charisma + Stealth to lure in guests")
    await expect(rowPools).toContainText("Wits + Awareness + Haven dots")
    await expect(rowPools).toContainText("Players Guide, p. 109")
    expect(await sidewaysOverflow("predator-type-trapdoor-hunting")).toEqual([])
    await page.screenshot({ path: test.info().outputPath("hunting-row-phone.png") })

    await page.getByTestId("predator-type-trapdoor-card").click()
    const modalPools = page.getByRole("dialog").getByTestId("predator-type-modal-hunting")
    await expect(modalPools).toBeInViewport()
    await expect(modalPools).toContainText("Dexterity + Stealth to feed on intruders")
    await expect(modalPools).toContainText("Wits + Awareness + Haven dots")
    // Let the opening transition finish before measuring.
    await expect(page.getByRole("dialog")).toHaveCSS("opacity", "1")
    expect(await sidewaysOverflow("predator-type-modal-hunting")).toEqual([])
    await page.screenshot({ path: test.info().outputPath("hunting-modal-phone.png") })
    await page.getByTestId("predator-type-confirm-button").click()
    await expect(page.getByTestId("basic-full-name-input")).toBeVisible()

    const picks = await stored()
    expect(picks.predatorType.name).toBe("Trapdoor")

    const stages = page.getByRole("complementary")
    // Button text is the stage's number or tick followed by its name.
    const stageNames = async () =>
        (await stages.getByRole("button").allInnerTexts()).map((text) => text.replace(/^[\d\s]+/, ""))
    const goTo = async (name: string) => {
        await page.getByRole("button", { name: "Open side bar" }).click()
        await stages.getByRole("button", { name: new RegExp(`${name}$`) }).click()
        await page.getByRole("button", { name: "Close side bar" }).click()
        await expect(stages).toHaveCount(0)
    }
    await page.getByRole("button", { name: "Open side bar" }).click()
    const order = await stageNames()
    expect(order.slice(0, 6)).toEqual([
        "Age Category", "Clan", "Attributes", "Skills", "Predator Type", "Basics",
    ])
    await page.getByRole("button", { name: "Close side bar" }).click()

    await goTo("Attributes")
    await expect(page.getByTestId("attribute-strength-button")).toBeVisible()
    await toggle.click()
    await expect(page.getByTestId("hunting-preview-select")).toHaveValue("Trapdoor")
    await toggle.click()
    await goTo("Skills")
    await expect(page.getByTestId("skill-distribution-balanced-button")).toBeVisible()
    await goTo("Predator Type")
    await expect(rowPools).toBeAttached()

    expect(await stored()).toEqual(picks)
    await page.getByRole("button", { name: "Open side bar" }).click()
    expect(await stageNames()).toEqual(order)
})
