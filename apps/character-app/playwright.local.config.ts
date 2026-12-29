import { defineConfig, devices } from "@playwright/test"

/**
 * Playwright config for the local full-stack runner (#432, slices S1 and S2).
 *
 * Not run directly: `npm run e2e:local` (e2e-local/run.mjs) starts Flask on a
 * throwaway SQLite database, then passes this config the server's address and
 * made-up sessions (staff by default; three players, which the specs open
 * through e2e-local/support.ts) through the variables below. Kept apart from
 * playwright.config.ts (hermetic, stubbed API, runs in CI) and
 * playwright.live.config.ts (a real deployment, needs Discord).
 *
 * See docs/LOCAL_E2E_RUNNER.md.
 */

const baseURL = process.env.E2E_LOCAL_BASE_URL
const storageState = process.env.E2E_LOCAL_STORAGE_STATE
const playerStates = [
    process.env.E2E_LOCAL_PLAYER_STORAGE_STATE,
    process.env.E2E_LOCAL_OTHER_PLAYER_STORAGE_STATE,
    process.env.E2E_LOCAL_UNLISTED_PLAYER_STORAGE_STATE,
]
if (!baseURL || !storageState || playerStates.some((state) => !state)) {
    throw new Error("Run this through `npm run e2e:local`; it starts the server and sets the address and the sessions.")
}
// Belt and braces: the runner only ever starts a loopback server.
const host = new URL(baseURL).hostname
if (host !== "127.0.0.1" && host !== "localhost") {
    throw new Error(`Refusing to run the local e2e specs against "${host}". They are for the throwaway local server only.`)
}

export default defineConfig({
    testDir: "./e2e-local",
    testMatch: /.*\.spec\.ts/,
    // One server, one database: parallel specs would race each other's drafts.
    fullyParallel: false,
    workers: 1,
    timeout: 120_000,
    expect: { timeout: 20_000 },
    retries: 0,
    reporter: "list",
    outputDir: "test-results/e2e-local",
    use: {
        baseURL,
        storageState,
        trace: "retain-on-failure",
        screenshot: "only-on-failure",
        video: "retain-on-failure",
    },
    projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
})
