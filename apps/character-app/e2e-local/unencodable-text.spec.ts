import { auditCount, expect, fetchDraft, saveDraftCopy, test, uniqueName } from "./support"

/**
 * Manual plan 7.10 (#555), the request half: a save or a new draft whose body holds a lone
 * surrogate (`"Allies\ud800"`, which no encoding can store) is refused with `400` and the code
 * `unencodable_text`, the message names where the text was, and nothing is stored or audited.
 * The body is sent as raw JSON text, because a JavaScript string holding a lone surrogate is
 * already mangled on its way into a JSON body; here the JSON text carries the `\ud800` escape
 * and it is the server's parser that makes the lone surrogate.
 *
 * Each refusal is read against a draft that was saved cleanly first, so a refusal cannot be a
 * request that was never going to be accepted: the same body with clean text is saved (`200`,
 * and a `cc_draft_save` row) and created (`201`, and a `cc_draft_create` row).
 *
 * Left manual: the other half of 7.10, a draft that was stored this way before saves refused it
 * (a stored value no endpoint here can write), and what the review page, the drafts list, the
 * living sheet, approval, the sheet import and the staff sheet editor do with it.
 */

const JSON_BODY = { "content-type": "application/json" }

// The raw JSON text of each body, for a draft called `name`: `\\ud800` is the six characters
// backslash, u, d, 8, 0, 0. Every body carries the draft's own name (except the one whose
// surrogate is in the name), so what a create would audit is filed under a name that can be counted.
const variants: Array<{ where: string; field: string; named: string; body: (clean: boolean, name: string) => string }> = [
    {
        where: "a background name",
        field: "backgrounds[0].name",
        named: "character_data: backgrounds[0].name",
        body: (clean, name) =>
            `{"character_name": "${name}", "character_data": {"backgrounds": [{"name": "Allies${clean ? "" : "\\ud800"}", "level": 2}]}}`,
    },
    {
        where: "the character name",
        field: "character_name",
        named: "at: character_name.",
        body: (clean, name) => `{"character_name": "${name}${clean ? "" : "\\ud800"}", "character_data": {}}`,
    },
    {
        where: "a nested story field",
        field: "background_stories.Allies.text",
        named: "character_data: background_stories.Allies.text",
        body: (clean, name) =>
            `{"character_name": "${name}", "character_data": {"background_stories": {"Allies": {"text": "A story${clean ? "" : "\\ud800"}"}}}}`,
    },
    {
        where: "a dict key",
        field: "a field name",
        named: "character_data: value (a field name)",
        body: (clean, name) => `{"character_name": "${name}", "character_data": {"bad${clean ? "" : "\\ud800"}key": 1}}`,
    },
]

for (const [index, { where, field, body, named }] of variants.entries()) {
    test(`Set 7.10 a lone surrogate in ${where} is refused on save and on create, and nothing is stored or audited`, async ({
        page: staff,
        player,
        template,
    }) => {
        const name = uniqueName(`Surrogate${index}`)
        const id = await saveDraftCopy(player, template, name)
        // A refused create under the surrogate-bearing name has no name to be counted by.
        const countable = field !== "character_name"

        // The same body with clean text saves, so the refusals below are about the surrogate.
        const clean = await player.request.put(`/api/cc/characters/${id}`, { data: body(true, name), headers: JSON_BODY })
        expect(clean.status(), await clean.text()).toBe(200)
        const afterClean = await fetchDraft(player, id)
        const savesAfterClean = await auditCount(staff, "cc_draft_save", name)
        expect(savesAfterClean, "The clean save left no cc_draft_save row.").toBe(1)
        const createsBefore = await auditCount(staff, "cc_draft_create", name)
        expect(createsBefore, "The template copy's create left no cc_draft_create row.").toBe(1)

        const drafts = async () => ((await (await player.request.get("/api/cc/characters")).json()) as unknown[]).length
        const draftsBefore = await drafts()

        // A save with the lone surrogate: 400, naming where, and the draft is as it was.
        const refusedSave = await player.request.put(`/api/cc/characters/${id}`, { data: body(false, name), headers: JSON_BODY })
        expect(refusedSave.status()).toBe(400)
        const saveRefusal = (await refusedSave.json()) as { code: string; error: string }
        expect(saveRefusal.code).toBe("unencodable_text")
        expect(saveRefusal.error, `The refusal should name ${field}.`).toContain(named)
        expect(await fetchDraft(player, id)).toEqual(afterClean)
        expect(await auditCount(staff, "cc_draft_save", name)).toBe(savesAfterClean)

        // A new draft with it: the same refusal, no draft is made and no `cc_draft_create` row is written.
        const refusedCreate = await player.request.post("/api/cc/characters", { data: body(false, name), headers: JSON_BODY })
        expect(refusedCreate.status()).toBe(400)
        const createRefusal = (await refusedCreate.json()) as { code: string; error: string }
        expect(createRefusal.code).toBe("unencodable_text")
        expect(createRefusal.error).toContain(named)
        expect(await drafts(), "A refused create still made a draft.").toBe(draftsBefore)
        if (countable) expect(await auditCount(staff, "cc_draft_create", name)).toBe(createsBefore)

        // The clean body creates one, and that one is audited (so the counts above could move).
        const created = await player.request.post("/api/cc/characters", { data: body(true, name), headers: JSON_BODY })
        expect(created.status(), await created.text()).toBe(201)
        expect(await drafts()).toBe(draftsBefore + 1)
        expect(await auditCount(staff, "cc_draft_create", name)).toBe(createsBefore + 1)
        await player.request.delete(`/api/cc/characters/${((await created.json()) as { id: string }).id}`)
    })
}
