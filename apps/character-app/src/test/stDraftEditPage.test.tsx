import { MantineProvider } from "@mantine/core"
import { cleanup, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { getBasicTestCharacter } from "./testUtils"

// Issue #531: the staff draft editor turns the detail controls on; the sheet a
// player sees (MePage) does not.

const sheetProps = vi.hoisted(() => ({ latest: null as null | { canEditDetails?: boolean } }))

vi.mock("~/character_sheet/CharacterSheet", () => ({
    default: (props: { canEditDetails?: boolean }) => {
        sheetProps.latest = props
        return <div data-testid="sheet" />
    }
}))
vi.mock("~/utils/api", () => ({
    cc: {
        getDraft: vi.fn(async () => ({
            id: "d1",
            character_name: "Fiona",
            character_data: getBasicTestCharacter()
        })),
        saveDraft: vi.fn()
    }
}))

const auth = vi.hoisted(() => ({ user: { is_staff: true } as { is_staff: boolean } | null }))
vi.mock("~/hooks/useAuth", () => ({ useAuth: () => ({ user: auth.user }) }))

import StDraftEditPage from "~/pages/StDraftEditPage"

beforeAll(() => {
    window.matchMedia = vi.fn((query: string) => ({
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

afterEach(cleanup)

const open = async () => {
    render(
        <MantineProvider>
            <StDraftEditPage draftId="d1" />
        </MantineProvider>
    )
    await waitFor(() => expect(screen.getByTestId("sheet")).toBeInTheDocument())
}

describe("StDraftEditPage", () => {
    it("lets staff set merit and flaw details on the sheet", async () => {
        auth.user = { is_staff: true }
        await open()
        expect(sheetProps.latest?.canEditDetails).toBe(true)
    })

    it.each([
        ["a player who owns the draft", { is_staff: false }],
        ["a session not yet loaded or signed out", null]
    ])("gives %s no detail controls", async (_who, user) => {
        auth.user = user
        await open()
        expect(sheetProps.latest?.canEditDetails).toBe(false)
    })
})
