/**
 * Measured layout check for the roll modal's result box (#430 repair 1): the
 * outcome label and the difficulty line must never be clipped, at phone and
 * desktop widths, with many icons and a long label. Chromium measures real
 * boxes (jsdom cannot). Not part of CI: run with
 *   npx playwright test --config=playwright.measure.config.ts
 */
import { expect, test, type Page } from "@playwright/test"

type Scenario = {
    name: string
    width: number
    height: number
    dice: number
    hunger: number
    difficulty: string
    /** Faces the dice will show, in roll order (Hunger dice come first). */
    faces: number[]
    expectLabel: string
    expectDetail: string
}

const eights = (n: number) => Array.from({ length: n }, () => 8)

const SCENARIOS: Scenario[] = [
    {
        name: "phone 390px: eight successes vs difficulty 10 (the reported case)",
        width: 390,
        height: 844,
        dice: 8,
        hunger: 0,
        difficulty: "10",
        faces: eights(8),
        expectLabel: "Failed",
        expectDetail: "Difficulty 10: missing 2"
    },
    {
        name: "phone 390px: 15 dice, Bestial Failure label, difficulty line",
        width: 390,
        height: 844,
        dice: 15,
        hunger: 5,
        difficulty: "20",
        faces: [1, 3, 4, 5, 2, ...eights(10)],
        expectLabel: "Bestial Failure",
        expectDetail: "Difficulty 20: missing"
    },
    {
        name: "phone 360px: 15 dice, Messy Critical label, difficulty line",
        width: 360,
        height: 740,
        dice: 15,
        hunger: 5,
        difficulty: "30",
        faces: [10, 3, 4, 5, 2, 10, ...eights(9)],
        expectLabel: "Messy Critical",
        expectDetail: "Difficulty 30: missing"
    },
    {
        name: "phone 390px: 30 dice (icons overflow their own scroll area)",
        width: 390,
        height: 844,
        dice: 30,
        hunger: 0,
        difficulty: "40",
        faces: eights(30),
        expectLabel: "Failed",
        expectDetail: "Difficulty 40: missing 10"
    },
    {
        name: "desktop 1280px: 15 dice, Bestial Failure label, difficulty line",
        width: 1280,
        height: 900,
        dice: 15,
        hunger: 5,
        difficulty: "20",
        faces: [1, 3, 4, 5, 2, ...eights(10)],
        expectLabel: "Bestial Failure",
        expectDetail: "Difficulty 20: missing"
    },
    {
        name: "desktop 1024x640: eight successes vs difficulty 10",
        width: 1024,
        height: 640,
        dice: 8,
        hunger: 0,
        difficulty: "10",
        faces: eights(8),
        expectLabel: "Failed",
        expectDetail: "Difficulty 10: missing 2"
    }
]

async function openRoller(page: Page, s: Scenario) {
    await page.route("**/api/**", (route) => route.fulfill({ status: 404, json: {} }))
    await page.addInitScript(() => {
        const w = window as unknown as { __faces: number[] }
        w.__faces = []
        crypto.getRandomValues = ((arr: Uint32Array) => {
            const face = w.__faces.shift() ?? 7
            arr[0] = Math.floor(((face - 1 + 0.5) / 10) * 2 ** 32)
            return arr
        }) as typeof crypto.getRandomValues
    })
    await page.setViewportSize({ width: s.width, height: s.height })
    await page.goto("/sheet")
    // The sheet stores its character on load; set the Hunger it rolls with.
    await page.waitForFunction(() => localStorage.getItem("character") !== null)
    await page.evaluate((hunger) => {
        const c = JSON.parse(localStorage.getItem("character") as string)
        c.ephemeral.hunger = hunger
        localStorage.setItem("character", JSON.stringify(c))
    }, s.hunger)
    await page.reload()
    await page.locator("button:has(svg.tabler-icon-dice)").first().click()
    const plus = page
        .locator("p", { hasText: /^\d+ (Die|Dice)$/ })
        .locator("xpath=following-sibling::button")
    await expect(plus).toBeVisible()
    for (let i = 1; i < s.dice; i++) await plus.click()
    await page.getByLabel(/Difficulty \(optional\)/).fill(s.difficulty)
    await page.evaluate((faces) => {
        ;(window as unknown as { __faces: number[] }).__faces = faces
    }, s.faces)
    await page.getByRole("button", { name: /^Roll/ }).first().click()
}

/** Is the element fully visible: inside the page viewport and inside every clipping ancestor? */
async function clippedBy(page: Page, selector: string): Promise<string[]> {
    return page.locator(selector).first().evaluate((el) => {
        const problems: string[] = []
        const r = el.getBoundingClientRect()
        if (r.height === 0 || r.width === 0) problems.push("zero-size")
        if (r.top < 0 || r.bottom > window.innerHeight)
            problems.push(`outside viewport (${r.top}-${r.bottom} of ${window.innerHeight})`)
        if (r.left < 0 || r.right > window.innerWidth) problems.push("outside viewport horizontally")
        for (let a = el.parentElement; a; a = a.parentElement) {
            const o = getComputedStyle(a)
            const clips = [o.overflowX, o.overflowY].some((v) => v !== "visible")
            if (!clips) continue
            const ar = a.getBoundingClientRect()
            if (r.top < ar.top - 0.5 || r.bottom > ar.bottom + 0.5 || r.left < ar.left - 0.5 || r.right > ar.right + 0.5)
                problems.push(`clipped by <${a.tagName.toLowerCase()}> (${r.top}-${r.bottom} vs ${ar.top}-${ar.bottom})`)
        }
        return problems
    })
}

for (const s of SCENARIOS) {
    test(s.name, async ({ page }, info) => {
        await openRoller(page, s)
        const box = page.getByTestId("success-results-box")
        await expect(box).toBeVisible({ timeout: 8000 })
        await page.waitForTimeout(1500) // icon spring animation

        const label = box.getByText(new RegExp(`Total Successes: \\d+ · ${s.expectLabel}`))
        const detail = box.getByText(new RegExp(`^${s.expectDetail}`))
        await label.scrollIntoViewIfNeeded()
        await detail.scrollIntoViewIfNeeded()
        await expect(label).toBeVisible()
        await expect(detail).toBeVisible()

        const b = (await box.boundingBox())!
        const l = (await label.boundingBox())!
        const d = (await detail.boundingBox())!
        const measured = {
            box: b,
            label: l,
            detail: d,
            labelProblems: await clippedBy(page, `text=/Total Successes: \\d+ · ${s.expectLabel}/`),
            detailProblems: await clippedBy(page, `text=/^${s.expectDetail}/`)
        }
        console.log(`MEASURE ${s.name}: ${JSON.stringify(measured)}`)
        await page.screenshot({ path: info.outputPath("result-box.png") })

        // The heading and the first row of icons are visible too: a squeezed box
        // used to cut them off at the top while the text was squeezed in.
        const heading = box.getByText(/^Successes:/).first()
        await expect(heading).toBeVisible()
        const hb = (await heading.boundingBox())!
        expect(hb.y).toBeGreaterThanOrEqual(b.y - 0.5)
        expect(await clippedBy(page, "text=/^Successes:/")).toEqual([])
        const icons = page.getByTestId("success-results-icons")
        const metrics = await icons.evaluate((el) => ({
            client: el.clientHeight,
            scroll: el.scrollHeight,
            top: el.getBoundingClientRect().top,
            firstIconTop: (el.querySelector("img") as HTMLElement).getBoundingClientRect().top
        }))
        console.log(`ICONS ${s.name}: ${JSON.stringify(metrics)}`)
        // The icon area is never squashed below its content (or its 132px cap,
        // past which it scrolls), and its first icon sits at its top edge.
        expect(metrics.client).toBeGreaterThanOrEqual(Math.min(metrics.scroll, 132) - 1)
        expect(metrics.firstIconTop).toBeGreaterThanOrEqual(b.y - 0.5)

        // Inside the box, which has grown to hold them...
        for (const t of [l, d]) {
            expect(t.y).toBeGreaterThanOrEqual(b.y - 0.5)
            expect(t.y + t.height).toBeLessThanOrEqual(b.y + b.height + 0.5)
        }
        // ...and not clipped by the box, the modal, or the viewport.
        expect(measured.labelProblems).toEqual([])
        expect(measured.detailProblems).toEqual([])
    })
}
