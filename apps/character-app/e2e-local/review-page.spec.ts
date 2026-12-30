import { readFileSync } from "node:fs"
import type { Page } from "@playwright/test"
import {
    approveInReview,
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
 * What the staff review page tells staff about a draft, and what approval then files:
 *
 *  - 7.7  a draft written before the current schema carries an "older character-creator
 *         format" warning that lists what it missed.
 *  - 7.8  and 3.10  loresheet dots the clan cannot take are listed (from Freebies or Starting
 *         XP, with the clans they are open to) and marked "Not open to clan"; approval still
 *         works. A pick whose loresheet is not in the catalogue is listed as "could not be
 *         checked".
 *  - 3.6  the roster character's sect is the one the player chose, not the one the clan maps to.
 *
 * Each case edits a copy of the finished template after submit (the same `PUT` a player's
 * browser uses). Warnings are only believed beside a control: a draft the same page draws with
 * nothing to warn about, so a missing warning cannot be a page that did not load.
 */

async function submitted(player: Page, template: CharacterData, name: string, edit?: (data: CharacterData) => void) {
    const id = await saveDraftCopy(player, template, name)
    expect((await submitDraft(player, id)).status()).toBe(200)
    if (edit) {
        const saved = await putEditedSheet(player, id, edit)
        expect(saved.status(), await saved.text()).toBe(200)
    }
    return id
}

// ---------------------------------------------------------------------------------------------
// 7.7: a draft from before the current schema

const schema = JSON.parse(readFileSync(new URL("../../../packages/api-contract/cc_schema.json", import.meta.url), "utf8")) as {
    current_version: number
    minimum_supported_version: number
    history: Record<string, string>
}

/** The `v<n>: ...` lines the page lists for a draft written at `version` (none: unversioned). */
function missedChanges(version: number | null) {
    const floor = version ?? schema.minimum_supported_version - 1
    return Object.entries(schema.history)
        .filter(([raw]) => Number(raw) > floor)
        .sort(([a], [b]) => Number(a) - Number(b))
        .map(([raw, description]) => `v${raw}: ${description}`)
}

const OLDER = "Older character-creator format"

test("Set 7.7 a current draft has no old-format warning; an older or unversioned one lists what it missed and still approves", async ({
    page: staff,
    player,
    template,
}) => {
    // The control: the wizard stamps the schema version the contract says is current, and the
    // page for such a draft shows no warning (it has loaded: the Approve button is there).
    expect(template.version, "The wizard no longer writes the current schema version.").toBe(schema.current_version)
    const current = await submitted(player, template, uniqueName("SchemaCur"))
    await staff.goto(`/cc-admin/drafts/${current}`)
    await expect(staff.getByRole("button", { name: "Approve Character" })).toBeVisible()
    await expect(staff.getByText(OLDER)).toHaveCount(0)

    for (const { tag, version } of [
        { tag: "SchemaV3", version: 3 as number | null },
        // A version inside the contract's history: only the later entries are missed, so the
        // list stops at the boundary (v8 itself is not listed as missed).
        { tag: "SchemaV8", version: 8 },
        { tag: "SchemaNone", version: null },
    ]) {
        const name = uniqueName(tag)
        const id = await submitted(player, template, name, (data) => {
            if (version === null) delete data.version
            else data.version = version
        })
        await staff.goto(`/cc-admin/drafts/${id}`)
        const warning = staff.locator(".alert", { hasText: OLDER })
        await expect(warning).toHaveCount(1)
        const heading = version === null ? "unversioned" : `v${version}`
        const title = (await warning.locator("strong").innerText()).replace(/\s+/g, " ").trim()
        expect(title).toBe(`${OLDER} (${heading} vs current v${schema.current_version}).`)
        const listed = (await warning.locator("li").allInnerTexts()).map((line) => line.trim())
        expect(missedChanges(version), "The contract lists nothing this draft missed, so the check proves nothing.").not.toHaveLength(0)
        expect(listed).toEqual(missedChanges(version))
        // A version 8 draft missed every change after 8, whatever the current version is.
        if (version === 8) {
            const after8 = Object.keys(schema.history).map(Number).filter((n) => n > 8).sort((a, b) => a - b)
            expect(after8.length).toBeGreaterThanOrEqual(2)
            expect(listed.map((line) => line.split(":")[0])).toEqual(after8.map((n) => `v${n}`))
        }
        // A warning only: approval still works.
        await approveInReview(staff, id)
        expect(await rosterCharacterExists(staff, name)).toBe(true)
    }
})

// ---------------------------------------------------------------------------------------------
// 7.8 and 3.10: loresheet dots the clan cannot take

/** A Freebies dot (a merit named "<Loresheet>: <dot>") and a Starting XP purchase of the same dot. */
function helenaDots(data: CharacterData) {
    data.merits = [{ name: "Descendant of Helena: Skin-Deep", level: 1 }]
    data.loresheet_purchases = [{ loresheet_id: "descendant-of-helena", dot: 1 }]
}

const WARNING = "loresheet-clan-warning"
const UNCHECKED = "loresheet-clan-unchecked"

test("Set 7.8 and 3.10 Helena's dots are not open to a Brujah: listed with where they came from and who may take them, and approval still works", async ({
    page: staff,
    player,
    template,
}) => {
    // The control: the same two dots on a Toreador (Helena is Toreador only). The page lists the
    // picks and draws no warning and no badge, so what follows is the clan, not the picks.
    const toreadorName = uniqueName("HelenaTor")
    const toreador = await submitted(player, template, toreadorName, (data) => {
        data.clan = "Toreador"
        helenaDots(data)
    })
    await staff.goto(`/cc-admin/drafts/${toreador}`)
    await expect(staff.getByRole("button", { name: "Approve Character" })).toBeVisible()
    await expect(staff.getByText("Descendant of Helena: Skin-Deep")).toBeVisible()
    await expect(staff.getByTestId(WARNING)).toHaveCount(0)
    await expect(staff.getByTestId(UNCHECKED)).toHaveCount(0)
    await expect(staff.getByText("Not open to clan")).toHaveCount(0)

    const name = uniqueName("HelenaBru")
    const id = await submitted(player, template, name, helenaDots)
    await staff.goto(`/cc-admin/drafts/${id}`)
    const warning = staff.getByTestId(WARNING)
    await expect(warning).toContainText("2 loresheet picks not open to Brujah.")
    await expect(warning).toContainText("This is a warning only: it does not block approval or change the draft.")
    const lines = (await warning.locator("li").allInnerTexts()).map((line) => line.replace(/\s+/g, " ").trim())
    expect(lines).toEqual([
        "Starting XP: Descendant of Helena • dot 1 — Skin-Deep — Descendant of Helena is Toreador only",
        "Freebies merit: Descendant of Helena: Skin-Deep — Descendant of Helena is Toreador only",
    ])
    // The rows themselves are marked: one in the merits list, one in the loresheet purchases.
    await expect(staff.locator(".badge", { hasText: "Not open to clan" })).toHaveCount(2)
    await expect(staff.getByTestId(UNCHECKED)).toHaveCount(0)

    // "Approve still works": the Brujah is filed as a Brujah.
    await approveInReview(staff, id)
    expect((await rosterRow(staff, name)).clan).toBe("Brujah")
})

test("Set 7.8 a loresheet that is not in the catalogue is listed as could not be checked, and its approval is refused", async ({
    page: staff,
    player,
    template,
}) => {
    const name = uniqueName("HelenaUnk")
    const id = await submitted(player, template, name, (data) => {
        data.loresheet_purchases = [{ loresheet_id: "no-such-sheet", dot: 1 }]
    })
    await staff.goto(`/cc-admin/drafts/${id}`)
    await expect(staff.getByRole("button", { name: "Approve Character" })).toBeVisible()
    const unchecked = staff.getByTestId(UNCHECKED)
    await expect(unchecked).toContainText("1 loresheet pick could not be checked against the clan.")
    await expect(unchecked.locator("li")).toHaveText([
        /^Starting XP: no-such-sheet • dot 1 — "no-such-sheet" is not in the loresheet catalogue$/,
    ])
    await expect(staff.getByTestId(WARNING)).toHaveCount(0)

    // Since #479 the catalogue must list every pick, so this draft cannot be approved as it is.
    // The draft stays submitted and the roster stays empty.
    await staff.getByRole("button", { name: "Approve Character" }).click()
    await expect(staff.getByText("Approval aborted; redeploy so the catalogue is rebuilt, then approve again.")).toBeVisible()
    expect((await fetchDraft(staff, id)).status).toBe("submitted")
    expect(await rosterCharacterExists(staff, name)).toBe(false)
})

// ---------------------------------------------------------------------------------------------
// 3.6: the sect the player chose

// A Brujah maps to Anarch (`CLAN_SECT` in cc_sect.py, and the template's own choice), so only a
// different sect can tell a chosen sect from a derived one.
for (const sect of ["Camarilla", "Hecata"]) {
    test(`Set 3.6 a Brujah who chose ${sect} is filed as ${sect}, not as the Anarch the clan maps to`, async ({
        page: staff,
        player,
        template,
    }) => {
        expect(template.sect, "The template no longer chooses the sect the clan maps to, so this proves nothing.").toBe("Anarch")
        const name = uniqueName(`Sect${sect.slice(0, 5)}`)
        const id = await submitted(player, template, name, (data) => {
            data.sect = sect
        })
        await staff.goto(`/cc-admin/drafts/${id}`)
        await expect(staff.getByTestId("sect-value")).toHaveText(sect)
        await expect(staff.getByTestId("sect-derived")).toHaveCount(0)

        await approveInReview(staff, id)
        expect((await rosterHero(staff, name)).meta).toBe(`Brujah · ${sect} · Neonate`)
        expect((await rosterRow(staff, name)).sect).toBe(sect)
    })
}
