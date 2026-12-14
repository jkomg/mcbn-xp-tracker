import { MantineProvider } from "@mantine/core"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

/**
 * The About & legal dialog and the landing page, rendered. The upstream
 * template's product name, support links and cloud-account promises used to
 * be on the landing page, and the Dark Pack notice the wiki shows was in an
 * unmounted component. Progeny's name may only appear as a labelled credit.
 */

const navigate = vi.fn()
vi.mock("@tanstack/react-router", () => ({
    useNavigate: () => navigate,
    createFileRoute: () => (options: Record<string, unknown>) => ({ options }),
    Link: ({ to, children, ...rest }: { to: string; children: ReactNode }) => (
        <a href={to} {...rest}>
            {children}
        </a>
    )
}))

const loadPage = vi.fn()
vi.mock("~/utils/browserNavigation", () => ({ loadPage: (url: string) => loadPage(url) }))

import AppTopbar from "~/components/AppTopbar"
import LandingPage from "~/pages/LandingPage"
import { Route as MeRoute } from "~/routes/me"

let signedIn = false

const wrap = (ui: ReactNode) =>
    render(
        <QueryClientProvider
            client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
        >
            <MantineProvider>{ui}</MantineProvider>
        </QueryClientProvider>
    )

beforeEach(() => {
    navigate.mockReset()
    loadPage.mockReset()
    localStorage.clear()
    vi.stubGlobal(
        "fetch",
        vi.fn(async (input: RequestInfo | URL) => {
            const path = new URL(String(input), "http://localhost").pathname
            if (path === "/api/auth/me") {
                return signedIn
                    ? Response.json({ id: "1", username: "p", display_name: "P", is_staff: false })
                    : new Response(null, { status: 401 })
            }
            return Response.json([])
        })
    )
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
    cleanup()
    vi.unstubAllGlobals()
    signedIn = false
})

const openAbout = async () => {
    fireEvent.click(screen.getByRole("button", { name: "About, contact and legal" }))
    return screen.findByRole("dialog", { name: "About & legal" })
}

const hrefOf = (scope: HTMLElement, name: string | RegExp) =>
    within(scope).getByRole("link", { name }).getAttribute("href")

describe("About & legal", () => {
    it("is in the shared top bar, and carries the wiki's Dark Pack notice, contact and links", async () => {
        wrap(<AppTopbar />)
        const dialog = await openAbout()

        // The wiki footer's notice, word for word.
        const notice = within(dialog).getByTestId("dark-pack-notice")
        expect(notice).toHaveTextContent(
            "Portions of the materials are the copyrights and trademarks of Paradox Interactive AB, and are used with permission. All rights reserved. For more information please visit worldofdarkness.com."
        )
        expect(notice).toHaveTextContent(
            "Music City by Night is not official World of Darkness material and is not endorsed by Paradox Interactive AB."
        )
        expect(notice).toHaveTextContent("Created by jkomg.")
        const logo = within(notice).getByRole("img", { name: "Dark Pack" })
        expect(logo.closest("a")).toHaveAttribute("href", "https://www.worldofdarkness.com/dark-pack")
        expect(hrefOf(notice, "worldofdarkness.com")).toBe("https://worldofdarkness.com")
        expect(hrefOf(notice, "jkomg")).toBe("mailto:jay@jkomg.us")

        expect(hrefOf(dialog, "The Dark Pack")).toBe("https://www.worldofdarkness.com/dark-pack")
        expect(hrefOf(dialog, "jay@jkomg.us")).toBe("mailto:jay@jkomg.us")
        expect(hrefOf(dialog, /All campaigns/)).toBe("https://gaming.jkomg.us")
        // Same-origin, so dev links stay on dev.
        expect(hrefOf(dialog, "Player portal")).toBe("/player/")
        expect(hrefOf(dialog, "Coteries")).toBe("/coteries/")
        expect(hrefOf(dialog, "Wiki")).toBe("/wiki/")
    })

    it("credits Progeny, Nerdbert and the photographers only under Credits", async () => {
        wrap(<AppTopbar />)
        const dialog = await openAbout()
        const credits = within(dialog).getByTestId("about-legal-credits")

        expect(within(credits).getByRole("heading", { name: "Credits" })).toBeInTheDocument()
        expect(credits).toHaveTextContent("adapted from Progeny by Odin")
        expect(hrefOf(credits, "Progeny")).toBe(
            "https://github.com/Odin94/Progeny-vtm-v5-character-creator"
        )
        expect(hrefOf(credits, "Nerdbert")).toBe("https://linktr.ee/nerdbert")
        expect(credits).toHaveTextContent("Thomas Le")

        const outsideCredits = dialog.textContent!.replace(credits.textContent!, "")
        expect(outsideCredits).not.toMatch(/progeny|odin/i)
    })
})

describe("Landing page", () => {
    it("is MCbN's, with the notice in its footer and no upstream promises", async () => {
        const { container } = wrap(<LandingPage />)
        await screen.findAllByRole("button", { name: /sign in with discord/i })

        expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Music City by Night")
        expect(container.textContent).not.toMatch(/progeny|odin/i)
        for (const promise of [
            /in the cloud/i,
            /share (your characters|read-only)/i,
            /auto-share dice/i,
            /completely free/i
        ]) {
            expect(container.textContent).not.toMatch(promise)
        }

        const footer = container.querySelector("footer")!
        expect(within(footer).getByTestId("dark-pack-notice")).toBeInTheDocument()
        expect(hrefOf(footer, "jay@jkomg.us")).toBe("mailto:jay@jkomg.us")
        expect(hrefOf(footer, "All campaigns")).toBe("https://gaming.jkomg.us")
        expect(hrefOf(container, "Coteries")).toBe("/coteries/")

        fireEvent.click(within(footer).getByRole("button", { name: /about, credits & legal/i }))
        expect(await screen.findByRole("dialog", { name: "About & legal" })).toBeInTheDocument()
    })

    it("sends account entry to the Flask player portal, and the creator to /player/new", async () => {
        signedIn = true
        wrap(<LandingPage />)
        const open = await screen.findAllByRole("button", { name: "Open player portal" })

        fireEvent.click(open[0])
        expect(loadPage).toHaveBeenCalledWith("/player/")
        expect(navigate).not.toHaveBeenCalledWith(expect.objectContaining({ to: "/me" }))

        // Nothing in progress, so no question: straight to the creator Flask serves.
        fireEvent.click(screen.getByRole("button", { name: /embrace a new character/i }))
        expect(navigate).toHaveBeenCalledWith({ to: "/player/new" })
    })

    it("sends a signed-out player to Discord sign-in rather than /me", async () => {
        wrap(<LandingPage />)
        const assign = vi.fn()
        const original = window.location
        Object.defineProperty(window, "location", {
            configurable: true,
            value: { ...original, pathname: "/", search: "", hash: "", set href(url: string) { assign(url) } }
        })
        try {
            const buttons = await screen.findAllByRole("button", { name: /sign in with discord/i })
            fireEvent.click(buttons[buttons.length - 1])
            await waitFor(() => expect(assign).toHaveBeenCalledWith("/login?next=%2F"))
        } finally {
            Object.defineProperty(window, "location", { configurable: true, value: original })
        }
        expect(loadPage).not.toHaveBeenCalled()
        expect(navigate).not.toHaveBeenCalled()
    })
})

describe("/me", () => {
    it("sends the upstream account page's route to the player portal", () => {
        const Me = (MeRoute as unknown as { options: { component: () => ReactNode } }).options
            .component
        wrap(<Me />)
        expect(loadPage).toHaveBeenCalledWith("/player/")
        expect(screen.getByRole("link", { name: "Open the player portal" })).toHaveAttribute(
            "href",
            "/player/"
        )
    })
})
