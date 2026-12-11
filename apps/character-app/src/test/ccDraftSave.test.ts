import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { saveCharacterAsDraft } from "~/utils/ccDraftSave"
import { getBasicTestCharacter } from "./testUtils"

/**
 * saveCharacterAsDraft sends real requests through the cc adapter; only fetch
 * is stubbed. The PUT must carry the status it just read as `expected_status`,
 * so the server can refuse a save onto a draft that was submitted in between.
 */

type Call = { method: string; path: string; body: unknown }
let calls: Call[]
let replies: Record<string, { status: number; body?: unknown }>

beforeEach(() => {
    calls = []
    replies = {}
    localStorage.clear()
    vi.stubGlobal(
        "fetch",
        vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
            const method = (init?.method ?? "GET").toUpperCase()
            const path = new URL(String(input), "http://localhost").pathname
            calls.push({ method, path, body: init?.body ? JSON.parse(String(init.body)) : undefined })
            const reply = replies[`${method} ${path}`] ?? { status: 599, body: { error: "unstubbed" } }
            return new Response(reply.body === undefined ? null : JSON.stringify(reply.body), {
                status: reply.status,
                headers: { "Content-Type": "application/json" }
            })
        })
    )
})

afterEach(() => {
    vi.unstubAllGlobals()
})

const puts = () => calls.filter((c) => c.method === "PUT")

describe("saveCharacterAsDraft: expected_status", () => {
    it.each(["draft", "revision_requested"])(
        "sends the status it just read (%s) as expected_status on the PUT",
        async (status) => {
            replies["GET /api/cc/characters/d1"] = { status: 200, body: { id: "d1", status } }
            replies["PUT /api/cc/characters/d1"] = { status: 200, body: { id: "d1", status } }

            const saved = await saveCharacterAsDraft(getBasicTestCharacter(), "Name", "d1")

            expect(saved).toEqual({ draftId: "d1", created: false })
            expect(puts()).toHaveLength(1)
            expect(puts()[0].body).toMatchObject({
                character_name: "Name",
                expected_status: status
            })
            expect((puts()[0].body as Record<string, unknown>).character_data).not.toHaveProperty(
                "expected_status"
            )
        }
    )

    it("never sends the condition on a create", async () => {
        replies["POST /api/cc/characters"] = { status: 201, body: { id: "n1", status: "draft" } }

        await saveCharacterAsDraft(getBasicTestCharacter(), "Name", "")

        expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual(["POST /api/cc/characters"])
        expect(calls[0].body).not.toHaveProperty("expected_status")
    })

    it("turns a 409 into a non-destructive message, with no retry and no create", async () => {
        replies["GET /api/cc/characters/d1"] = { status: 200, body: { id: "d1", status: "draft" } }
        replies["PUT /api/cc/characters/d1"] = {
            status: 409,
            body: { error: "raw server text", code: "draft_status_conflict", status: "submitted" }
        }

        const error = await saveCharacterAsDraft(getBasicTestCharacter(), "Name", "d1").then(
            () => null,
            (e: Error) => e
        )

        expect(error).toBeInstanceOf(Error)
        expect(error?.name).toBe("DraftStatusChangedError")
        expect(error?.message).toMatch(/was not overwritten/)
        expect(error?.message).toMatch(/still in this browser/)
        expect(error?.message).not.toContain("raw server text")
        expect(puts()).toHaveLength(1)
        expect(calls.filter((c) => c.method === "POST")).toEqual([])
    })

    it("still rethrows other write failures unchanged", async () => {
        replies["GET /api/cc/characters/d1"] = { status: 200, body: { id: "d1", status: "draft" } }
        replies["PUT /api/cc/characters/d1"] = { status: 500, body: { error: "Internal Server Error" } }

        await expect(saveCharacterAsDraft(getBasicTestCharacter(), "Name", "d1")).rejects.toThrow(
            "Internal Server Error"
        )
    })
})
