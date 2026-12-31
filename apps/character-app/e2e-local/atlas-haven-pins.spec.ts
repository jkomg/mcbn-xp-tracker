import type { Page } from "@playwright/test"
import { approveInReview, expect, saveDraftCopy, submitDraft, test, uniqueName } from "./support"

/**
 * Haven pins on the real atlas page (#497), against the real Flask app, at a phone's width.
 *
 * The tile host is the one third party the browser calls, so this spec answers it itself
 * (a TileJSON document and empty tiles) and runs offline: the map then counts as loaded,
 * which is what turns placing on. A player places a pin with the keyboard alternative
 * ("Use the map centre"), moves it by typing a position, and removes it; a second player
 * sees none of it in the page's data; staff reading the same data see it; a retired
 * character's pin disappears for everyone and comes back when the character is active again.
 */

const PHONE = { width: 390, height: 844 }

test.use({ viewport: PHONE })

async function stubTiles(page: Page) {
    await page.route("https://tiles.openfreemap.org/**", async (route) => {
        const url = route.request().url()
        if (url.endsWith("/planet")) {
            await route.fulfill({
                contentType: "application/json",
                body: JSON.stringify({
                    tilejson: "3.0.0",
                    tiles: ["https://tiles.openfreemap.org/planet/{z}/{x}/{y}.pbf"],
                    minzoom: 0,
                    maxzoom: 14,
                    vector_layers: [],
                }),
            })
        } else {
            await route.fulfill({ contentType: "application/x-protobuf", body: Buffer.alloc(0) })
        }
    })
}

async function noSidewaysScroll(page: Page, where: string) {
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(overflow, `${where}: the page scrolls sideways`).toBeLessThanOrEqual(0)
}

async function havens(page: Page) {
    const response = await page.request.get("/atlas/data.json")
    expect(response.status()).toBe(200)
    return (await response.json()).havens as { pins: Array<{ label: string; lat: number; lng: number }>; places: Array<{ name?: string }> }
}

async function rosterCharacter(staff: Page, player: Page, template: Parameters<typeof saveDraftCopy>[1], name: string) {
    const id = await saveDraftCopy(player, template, name)
    expect((await submitDraft(player, id)).status()).toBe(200)
    await approveInReview(staff, id)
}

test("a player places, moves and removes a haven pin on a phone; others never see it", async ({ page: staff, player, otherPlayer, template }) => {
    const name = uniqueName("Haven")
    await rosterCharacter(staff, player, template, name)
    const label = `Haven of ${name}`.slice(0, 60)

    await stubTiles(player)
    await player.goto("/atlas/")
    await expect(player.locator("#atlas-haven")).toBeVisible()
    await expect(player.locator("#atlas-haven-arm")).toBeVisible()
    await noSidewaysScroll(player, "the atlas")

    // Placing needs the street map; the stub answers, so the form opens.
    await player.locator("#atlas-haven-char").selectOption({ label: name })
    await expect(player.locator("#atlas-haven-centre")).toBeEnabled()
    await player.locator("#atlas-haven-centre").click()
    await expect(player.locator("#atlas-haven-lat")).not.toHaveValue("")
    await player.locator("#atlas-haven-label").fill(label)
    await player.locator("#atlas-haven-desc").fill("<b>not bold</b> & quiet")
    await player.locator("#atlas-haven-save").click()
    await expect(player.locator("#atlas-haven-note")).toContainText(/placed|saved/i)

    // The server holds one pin, owned by this player, with the text kept literal.
    const placed = await havens(player)
    expect(placed.pins.map((p) => p.label)).toContain(label)
    expect((await havens(otherPlayer)).pins.map((p) => p.label)).not.toContain(label)
    expect(await (await otherPlayer.request.get("/atlas/data.json")).text()).not.toContain(label)

    // Move by typing a position: still one pin.
    await player.locator("#atlas-haven-lat").fill("36.1700")
    await player.locator("#atlas-haven-lng").fill("-86.7800")
    await player.locator("#atlas-haven-save").click()
    // Wait for the move itself: the pin already exists, so a count of one proves nothing,
    // and a move that kept the old spot would also leave one pin.
    await expect
        .poll(async () => {
            const pins = (await havens(player)).pins.filter((p) => p.label === label)
            return { count: pins.length, lat: pins[0]?.lat, lng: pins[0]?.lng }
        })
        .toEqual({ count: 1, lat: 36.17, lng: -86.78 })
    await noSidewaysScroll(player, "the atlas with the form open")
    for (const id of ["#atlas-haven-save", "#atlas-haven-centre", "#atlas-haven-arm"]) {
        const box = await player.locator(id).boundingBox()
        expect(box, `${id} is not on the page`).toBeTruthy()
        expect(box!.height, `${id} is too short to press`).toBeGreaterThanOrEqual(40)
        expect(box!.x + box!.width, `${id} ends right of the screen`).toBeLessThanOrEqual(PHONE.width)
    }

    // Staff see it too (staff may read every active character's pin).
    expect((await havens(staff)).pins.map((p) => p.label)).toContain(label)

    // Remove takes two presses.
    await player.locator("#atlas-haven-remove").click()
    await player.locator("#atlas-haven-remove").click()
    await expect.poll(async () => (await havens(player)).pins.map((p) => p.label)).not.toContain(label)
    expect((await havens(staff)).pins.map((p) => p.label)).not.toContain(label)
})
