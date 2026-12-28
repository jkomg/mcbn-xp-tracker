import { defineConfig, devices } from "@playwright/test"

/**
 * Layout measurement checks that are not part of CI (#430 repair 1). Run by hand:
 *   npx playwright test --config=playwright.measure.config.ts
 * Not referenced from package.json scripts or the workflows.
 */
export default defineConfig({
    testDir: "./e2e-measure",
    fullyParallel: false,
    reporter: "list",
    use: { baseURL: "http://127.0.0.1:3000" },
    webServer: {
        command: "node ./node_modules/vite/bin/vite.js --host 127.0.0.1 --base=/",
        url: "http://127.0.0.1:3000",
        reuseExistingServer: true,
        timeout: 120_000
    },
    projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }]
})
