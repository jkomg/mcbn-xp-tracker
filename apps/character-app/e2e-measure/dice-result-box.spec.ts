/**
 * Measured layout check for the roll modal's result box (#430 repairs 1-2): the
 * total, the outcome label and the difficulty line must be inside the visible
 * modal AND the viewport in the INITIAL state (nothing is scrolled into view
 * before measuring), at phone and desktop sizes, with many icons and a long
 * label. Chromium measures real boxes (jsdom cannot). A separate check proves
 * the modal body scrolls by keyboard when content exceeds the window. Not part
 * of CI: run with
 *   npx playwright test --config=playwright.measure.config.ts
 */
import { expect, test, type Page } from "@playwright/test"

type Viewport = { name: string; width: number; height: number }
type Case = {
    name: string
    dice: number
    hunger: number
    difficulty: string
    /** Faces the dice will show, in roll order (Hunger dice come first). */
    faces: number[]
    expectLabel: string
    expectDetail: string
}

const eights = (n: number) => Array.from({ length: n }, () => 8)

const VIEWPORTS: Viewport[] = [
    { name: "390x844", width: 390, height: 844 },
    { name: "360x740", width: 360, height: 740 },
    { name: "1280x900", width: 1280, height: 900 },
    { name: "1024x640", width: 1024, height: 640 },
    { name: "1280x720", width: 1280, height: 720 }
]

const CASES: Case[] = [
    {
        name: "8 successes vs difficulty 10",
        dice: 8,
        hunger: 0,
        difficulty: "10",
        faces: eights(8),
        expectLabel: "Failed",
        expectDetail: "Difficulty 10: missing 2"
    },
    {
        name: "15 dice, Bestial Failure",
        dice: 15,
        hunger: 5,
        difficulty: "20",
        faces: [1, 3, 4, 5, 2, ...eights(10)],
        expectLabel: "Bestial Failure",
        expectDetail: "Difficulty 20: missing"
    },
    {
        name: "15 dice, Messy Critical",
        dice: 15,
        hunger: 5,
        difficulty: "30",
        faces: [10, 3, 4, 5, 2, 10, ...eights(9)],
        expectLabel: "Messy Critical",
        expectDetail: "Difficulty 30: missing"
    },
    {
        name: "30 dice",
        dice: 30,
        hunger: 0,
        difficulty: "40",
        faces: eights(30),
        expectLabel: "Failed",
        expectDetail: "Difficulty 40: missing 10"
    }
]

async function openRoller(page: Page, v: { width: number; height: number }, s: Case) {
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
    await page.setViewportSize({ width: v.width, height: v.height })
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

for (const v of VIEWPORTS) {
    for (const s of CASES) {
        test(`${v.name}: ${s.name}`, async ({ page }, info) => {
            await openRoller(page, v, s)
            const box = page.getByTestId("success-results-box")
            await expect(box).toBeVisible({ timeout: 8000 })
            await page.waitForTimeout(1500) // icon spring animation

            // INITIAL state: no scrollIntoView, no scrolling by this test.
            const bodyScroll = await page.getByTestId("dice-modal-body").evaluate((el) => el.scrollTop)

            const labelSel = `text=/Total Successes: \\d+ · ${s.expectLabel}/`
            const detailSel = `text=/^${s.expectDetail}/`
            const measured = {
                bodyScrollTop: bodyScroll,
                box: await box.boundingBox(),
                label: await page.locator(labelSel).first().boundingBox(),
                detail: await page.locator(detailSel).first().boundingBox(),
                labelProblems: await clippedBy(page, labelSel),
                detailProblems: await clippedBy(page, detailSel)
            }
            console.log(`MEASURE ${v.name} ${s.name}: ${JSON.stringify(measured)}`)
            await page.screenshot({ path: info.outputPath("result-box.png") })

            expect(measured.label, "label is rendered").not.toBeNull()
            expect(measured.detail, "difficulty line is rendered").not.toBeNull()
            // Inside the visible modal body and the viewport, with nothing scrolled.
            expect(measured.labelProblems).toEqual([])
            expect(measured.detailProblems).toEqual([])
            expect(bodyScroll).toBe(0)

            // The icon area is never squashed below its content (or its cap, past
            // which it scrolls).
            const icons = page.getByTestId("success-results-icons")
            const m = await icons.evaluate((el) => ({
                client: el.clientHeight,
                scroll: el.scrollHeight,
                cap: parseFloat(getComputedStyle(el).maxHeight)
            }))
            expect(m.client).toBeGreaterThanOrEqual(Math.min(m.scroll, m.cap) - 1)
        })
    }
}

/** Short windows: the modal body must scroll, by keyboard too, and reach everything. */
for (const v of [
    { name: "1024x420", width: 1024, height: 420 },
    { name: "360x480", width: 360, height: 480 }
]) {
    test(`${v.name}: the modal body scrolls by keyboard and reaches the result`, async ({ page }) => {
        const s = CASES[1]
        await openRoller(page, v, s)
        const box = page.getByTestId("success-results-box")
        await expect(box).toBeVisible({ timeout: 8000 })
        await page.waitForTimeout(1500)

        const body = page.getByTestId("dice-modal-body")
        const info = await body.evaluate((el) => ({
            overflowY: getComputedStyle(el).overflowY,
            client: el.clientHeight,
            scroll: el.scrollHeight
        }))
        console.log(`SCROLL ${v.name}: ${JSON.stringify(info)}`)
        expect(info.overflowY).toBe("auto")
        expect(info.scroll).toBeGreaterThan(info.client) // content really exceeds the window here

        await body.focus()
        await page.keyboard.press("Home")
        expect(await body.evaluate((el) => el.scrollTop)).toBe(0)
        await page.keyboard.press("End")
        await expect
            .poll(() => body.evaluate((el) => Math.round(el.scrollTop + el.clientHeight)))
            .toBeGreaterThanOrEqual(info.scroll - 1)

        // Somewhere along the scroll the summary lines are fully visible.
        const reached = await page.evaluate(() => {
            const body = document.querySelector('[data-testid="dice-modal-body"]') as HTMLElement
            const lines = [...document.querySelectorAll("p")].filter((p) =>
                /^(Total Successes: \d+|Difficulty \d+:)/.test(p.textContent ?? "")
            )
            const fits = () =>
                lines.every((p) => {
                    const r = p.getBoundingClientRect()
                    const b = body.getBoundingClientRect()
                    return r.top >= b.top - 0.5 && r.bottom <= b.bottom + 0.5 && r.bottom <= window.innerHeight
                })
            for (let top = 0; top <= body.scrollHeight; top += 20) {
                body.scrollTop = top
                if (lines.length >= 2 && fits()) return true
            }
            return false
        })
        expect(reached).toBe(true)
    })
}
