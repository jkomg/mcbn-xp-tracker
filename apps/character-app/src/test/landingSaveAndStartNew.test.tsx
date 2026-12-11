import { MantineProvider } from "@mantine/core"
import { Notifications, notifications } from "@mantine/notifications"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { getBasicTestCharacter } from "./testUtils"

/**
 * LandingPage's "Save and start new", driven through the rendered page with
 * only fetch stubbed, so the assertions are on the requests the real cc
 * adapter sends.
 *
 * It used to call api.createCharacter/updateCharacter, which are no-ops,
 * announce "Character saved", empty the browser's character and leave
 * cc-draft-id pointing at the old draft, so the next character's first
 * autosave was written over it.
 */

const navigate = vi.fn()
vi.mock("@tanstack/react-router", () => ({
    useNavigate: () => navigate,
    Link: ({ to, children, ...rest }: { to: string; children: ReactNode }) => (
        <a href={to} {...rest}>
            {children}
        </a>
    )
}))

const loadPage = vi.fn()
vi.mock("~/utils/browserNavigation", () => ({ loadPage: (url: string) => loadPage(url) }))

import LandingPage from "~/pages/LandingPage"

type Reply = { status: number; body?: unknown }
type Handler = (body: unknown) => Reply | Promise<Reply>
type Call = { method: string; path: string; body: unknown }

const PLAYER = { id: "111", username: "p", display_name: "Player One", is_staff: false }
const NAME = "Old Draft"

let calls: Call[]
let handlers: Record<string, Handler>

const installFetch = () => {
    vi.stubGlobal(
        "fetch",
        vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
            const url = new URL(String(input), "http://localhost")
            const method = (init?.method ?? "GET").toUpperCase()
            const body = init?.body ? JSON.parse(String(init.body)) : undefined
            calls.push({ method, path: url.pathname, body })
            const key = `${method} ${url.pathname}`
            const handler =
                handlers[key] ??
                (key === "GET /api/auth/me"
                    ? () => ({ status: 200, body: PLAYER })
                    : key === "GET /api/cc/characters"
                      ? () => ({ status: 200, body: [] })
                      : () => ({ status: 599, body: { error: `unstubbed ${key}` } }))
            const reply = await handler(body)
            return new Response(reply.body === undefined ? null : JSON.stringify(reply.body), {
                status: reply.status,
                headers: { "Content-Type": "application/json" }
            })
        })
    )
}

const writes = () => calls.filter((c) => c.method !== "GET")
const storedCharacter = () => JSON.parse(localStorage.getItem("character") ?? "null")

const seed = (draftId: string | null) => {
    localStorage.clear()
    localStorage.setItem("character", JSON.stringify({ ...getBasicTestCharacter(), name: NAME }))
    if (draftId) localStorage.setItem("cc-draft-id", draftId)
}

const renderLanding = () =>
    render(
        <QueryClientProvider
            client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
        >
            <MantineProvider>
                <Notifications />
                <LandingPage />
            </MantineProvider>
        </QueryClientProvider>
    )

/** Opens the dialog and saves. Resolves to the browser's storage as it was just before. */
const saveAndStartNew = async (beforeSaving?: () => void) => {
    renderLanding()
    // Signed in, with a character in progress: the hero button asks first.
    await waitFor(() => expect(calls.some((c) => c.path === "/api/auth/me")).toBe(true))
    await screen.findByText("Player One")
    fireEvent.click(await screen.findByRole("button", { name: /embrace a new character/i }))
    const dialog = await screen.findByRole("dialog", { name: /start a new character/i })
    // The storage hook rewrites the character in its own format on mount, so
    // "unchanged" is measured from here rather than from the seed.
    const before = {
        character: localStorage.getItem("character"),
        draftId: localStorage.getItem("cc-draft-id")
    }
    beforeSaving?.()
    fireEvent.click(within(dialog).getByRole("button", { name: /save and start new/i }))
    return before
}

beforeEach(() => {
    calls = []
    handlers = {}
    navigate.mockReset()
    loadPage.mockReset()
    installFetch()
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn()
    }))
    window.ResizeObserver = class {
        observe() {}
        unobserve() {}
        disconnect() {}
    }
})

afterEach(() => {
    act(() => notifications.clean())
    cleanup()
    vi.unstubAllGlobals()
})

describe("LandingPage: save the current character and start a new one", () => {
    const pendingSave = async () => {
        seed("old-draft")
        handlers["GET /api/cc/characters/old-draft"] = () => ({
            status: 200, body: { id: "old-draft", status: "draft" }
        })
        let reply!: (value: Reply) => void
        handlers["PUT /api/cc/characters/old-draft"] = () => new Promise<Reply>((resolve) => { reply = resolve })
        await saveAndStartNew()
        await waitFor(() => expect(reply).toBeTypeOf("function"))
        return () => act(async () => { reply({ status: 200, body: { id: "old-draft" } }) })
    }

    it("prevents dismissal while the save transition is pending", async () => {
        const finish = await pendingSave()
        try {
            const dialog = screen.getByRole("dialog", { name: /start a new character/i })
            expect(within(dialog).queryByRole("button", { name: /close/i })).toBeNull()
            expect(within(dialog).getByRole("button", { name: "Keep editing" })).toBeDisabled()
            fireEvent.keyDown(dialog, { key: "Escape" })
            // Allow Mantine's exit transition to complete if Escape dismissed
            // the dialog; checking immediately would pass before it unmounted.
            await act(async () => { await new Promise((resolve) => setTimeout(resolve, 250)) })
            expect(screen.getByRole("dialog", { name: /start a new character/i })).toBeInTheDocument()
        } finally {
            await finish()
        }
    })

    it("ignores a late save response after leaving the landing page", async () => {
        const finish = await pendingSave()
        cleanup()
        const later = JSON.stringify({ ...getBasicTestCharacter(), name: "Later sheet edit" })
        localStorage.setItem("character", later)
        await finish()
        expect(loadPage).not.toHaveBeenCalled()
        expect(localStorage.getItem("character")).toBe(later)
        expect(screen.queryByText("Character saved")).toBeNull()
    })

    it("keeps newer browser work when it changes while a save is pending", async () => {
        const finish = await pendingSave()
        const later = JSON.stringify({ ...getBasicTestCharacter(), name: "Newer browser work" })
        localStorage.setItem("character", later)
        await finish()
        expect(loadPage).not.toHaveBeenCalled()
        expect(localStorage.getItem("character")).toBe(later)
        expect(await screen.findByText("Draft saved; current work kept")).toBeInTheDocument()
    })

    it("does not create a duplicate when the stored draft ID cannot be read", async () => {
        seed("old-draft")
        handlers["POST /api/cc/characters"] = () => ({ status: 201, body: { id: "duplicate" } })
        const originalRead = Storage.prototype.getItem
        let restore = () => {}
        try {
            const before = await saveAndStartNew(() => {
                const spy = vi.spyOn(Storage.prototype, "getItem").mockImplementation(function (this: Storage, key) {
                    if (key === "cc-draft-id") throw new Error("Browser storage unavailable")
                    return originalRead.call(this, key)
                })
                restore = () => spy.mockRestore()
            })
            expect(await screen.findByText("Browser storage unavailable")).toBeInTheDocument()
            expect(writes()).toEqual([])
            expect(loadPage).not.toHaveBeenCalled()
            restore()
            expect(localStorage.getItem("character")).toBe(before.character)
            expect(localStorage.getItem("cc-draft-id")).toBe(before.draftId)
        } finally {
            restore()
        }
    })

    it.each(["GET", "PUT", "POST"])("keeps local data after a %s network failure", async (method) => {
        seed(method === "POST" ? null : "old-draft")
        handlers["GET /api/cc/characters/old-draft"] = () => ({
            status: 200, body: { id: "old-draft", status: "draft" }
        })
        const path = method === "POST" ? "/api/cc/characters" : "/api/cc/characters/old-draft"
        handlers[`${method} ${path}`] = () => { throw new TypeError("Failed to fetch") }
        const before = await saveAndStartNew()
        expect(await screen.findByText("Failed to fetch")).toBeInTheDocument()
        expect(loadPage).not.toHaveBeenCalled()
        expect(localStorage.getItem("character")).toBe(before.character)
        expect(localStorage.getItem("cc-draft-id")).toBe(before.draftId)
        if (method === "GET") expect(writes()).toEqual([])
    })

    it("updates the stored draft, reports success only once the server answers, then starts fresh", async () => {
        seed("old-draft")
        handlers["GET /api/cc/characters/old-draft"] = () => ({
            status: 200,
            body: { id: "old-draft", status: "draft" }
        })
        let acknowledge: (reply: Reply) => void = () => undefined
        handlers["PUT /api/cc/characters/old-draft"] = () =>
            new Promise<Reply>((resolve) => {
                acknowledge = resolve
            })

        await saveAndStartNew()

        await waitFor(() => expect(writes()).toHaveLength(1))
        expect(writes()[0]).toMatchObject({
            method: "PUT",
            path: "/api/cc/characters/old-draft",
            body: { character_name: NAME, character_data: { name: NAME, clan: "Brujah" } }
        })
        // Not yet acknowledged: nothing claimed, nothing cleared.
        expect(screen.queryByText("Character saved")).toBeNull()
        expect(loadPage).not.toHaveBeenCalled()
        expect(localStorage.getItem("cc-draft-id")).toBe("old-draft")

        await act(async () =>
            acknowledge({ status: 200, body: { id: "old-draft", status: "draft" } })
        )

        expect(await screen.findByText("Character saved")).toBeInTheDocument()
        await waitFor(() => expect(loadPage).toHaveBeenCalledWith("/player/new?new=1"))
        expect(writes()).toHaveLength(1)
        expect(navigate).not.toHaveBeenCalledWith(expect.objectContaining({ to: "/create" }))
    })

    it.each(["draft", "revision_requested"])(
        "sends the %s status it read as expected_status on the PUT",
        async (status) => {
            seed("old-draft")
            handlers["GET /api/cc/characters/old-draft"] = () => ({
                status: 200,
                body: { id: "old-draft", status }
            })
            handlers["PUT /api/cc/characters/old-draft"] = () => ({
                status: 200,
                body: { id: "old-draft", status }
            })

            await saveAndStartNew()

            await waitFor(() => expect(loadPage).toHaveBeenCalledWith("/player/new?new=1"))
            expect(writes()).toHaveLength(1)
            expect(writes()[0]).toMatchObject({
                method: "PUT",
                path: "/api/cc/characters/old-draft",
                body: { expected_status: status }
            })
        }
    )

    it("keeps everything when the server refuses the save because the draft changed", async () => {
        seed("old-draft")
        handlers["GET /api/cc/characters/old-draft"] = () => ({
            status: 200,
            body: { id: "old-draft", status: "draft" }
        })
        // The server's answer to a PUT whose expected_status no longer matches.
        handlers["PUT /api/cc/characters/old-draft"] = (body) =>
            (body as { expected_status?: string }).expected_status === "draft"
                ? {
                      status: 409,
                      body: {
                          error: "raw server conflict text",
                          code: "draft_status_conflict",
                          status: "submitted"
                      }
                  }
                : { status: 200, body: { id: "old-draft", status: "submitted" } }

        const before = await saveAndStartNew()

        expect(await screen.findByText("Character not saved")).toBeInTheDocument()
        expect(await screen.findByText(/was not overwritten/)).toBeInTheDocument()
        expect(screen.queryByText("raw server conflict text")).toBeNull()
        expect(screen.queryByText("Character saved")).toBeNull()
        expect(writes()).toHaveLength(1)
        expect(writes()[0].body).toMatchObject({ expected_status: "draft" })
        expect(loadPage).not.toHaveBeenCalled()
        expect(navigate).not.toHaveBeenCalled()
        expect(localStorage.getItem("character")).toBe(before.character)
        expect(localStorage.getItem("cc-draft-id")).toBe("old-draft")
        expect(storedCharacter().name).toBe(NAME)
    })

    it("creates a draft for a character that was never saved", async () => {
        seed(null)
        handlers["POST /api/cc/characters"] = () => ({
            status: 201,
            body: { id: "new-1", status: "draft" }
        })

        await saveAndStartNew()

        await waitFor(() => expect(loadPage).toHaveBeenCalledWith("/player/new?new=1"))
        expect(writes()).toEqual([
            expect.objectContaining({
                method: "POST",
                path: "/api/cc/characters",
                body: expect.objectContaining({ character_name: NAME })
            })
        ])
        expect(calls.some((c) => c.path.startsWith("/api/cc/characters/"))).toBe(false)
    })

    it("creates a draft when the stored one no longer exists", async () => {
        seed("gone")
        handlers["GET /api/cc/characters/gone"] = () => ({
            status: 404,
            body: { error: "Not found" }
        })
        handlers["POST /api/cc/characters"] = () => ({
            status: 201,
            body: { id: "new-2", status: "draft" }
        })

        await saveAndStartNew()

        await waitFor(() => expect(loadPage).toHaveBeenCalledWith("/player/new?new=1"))
        expect(writes().map((c) => `${c.method} ${c.path}`)).toEqual(["POST /api/cc/characters"])
    })

    it.each(["submitted", "approved"])(
        "does not write over a draft that is %s, and keeps everything in the browser",
        async (status) => {
            seed("in-review")
            handlers["GET /api/cc/characters/in-review"] = () => ({
                status: 200,
                body: { id: "in-review", status }
            })

            const before = await saveAndStartNew()

            expect(await screen.findByText("Character not saved")).toBeInTheDocument()
            expect(writes()).toEqual([])
            expect(loadPage).not.toHaveBeenCalled()
            expect(navigate).not.toHaveBeenCalled()
            expect(screen.queryByText("Character saved")).toBeNull()
            expect(localStorage.getItem("character")).toBe(before.character)
            expect(localStorage.getItem("cc-draft-id")).toBe("in-review")
        }
    )

    it.each([
        ["PUT", 403, "Character creation is not open yet."],
        ["PUT", 422, "Cannot edit a draft with status: approved"],
        ["PUT", 500, "Internal Server Error"],
        ["GET", 403, "Forbidden"],
        ["GET", 500, "Internal Server Error"],
        ["POST", 403, "Character creation is not open yet."]
    ])("a %s refused with %i reports it and keeps everything", async (method, status, error) => {
        const draftId = method === "POST" ? null : "old-draft"
        seed(draftId)
        handlers["GET /api/cc/characters/old-draft"] =
            method === "GET"
                ? () => ({ status, body: { error } })
                : () => ({ status: 200, body: { id: "old-draft", status: "draft" } })
        handlers[`${method === "GET" ? "PUT" : method} ${method === "POST" ? "/api/cc/characters" : "/api/cc/characters/old-draft"}`] =
            method === "GET"
                ? () => ({ status: 200, body: { id: "old-draft", status: "draft" } })
                : () => ({ status, body: { error } })

        const before = await saveAndStartNew()

        expect(await screen.findByText(error)).toBeInTheDocument()
        expect(screen.queryByText("Character saved")).toBeNull()
        expect(loadPage).not.toHaveBeenCalled()
        expect(navigate).not.toHaveBeenCalled()
        expect(localStorage.getItem("character")).toBe(before.character)
        expect(localStorage.getItem("cc-draft-id")).toBe(draftId)
        expect(storedCharacter().name).toBe(NAME)
        if (method === "GET") expect(writes()).toEqual([])
    })
})
