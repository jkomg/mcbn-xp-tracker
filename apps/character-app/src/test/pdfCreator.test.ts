import { describe, expect, it, vi } from "vitest"
import {
    createPdf_nerdbert,
    fitFoldedRow,
    setButtonImageOverlay,
    setHumanityTracker
} from "~/generator/pdfCreator"
import { mysticPickLabels } from "~/data/MysticOfTheVoid"
import { getBasicTestCharacter } from "./testUtils"
import { readFileSync } from "fs"
import { resolve } from "path"
import { fileURLToPath } from "url"
import fontkit from "@pdf-lib/fontkit"
import { PDFDocument, PDFForm, PDFTextField } from "pdf-lib"

const __filename = fileURLToPath(import.meta.url)
const __dirname = resolve(__filename, "..")

const fontPath = resolve(__dirname, "../../public/fonts/Roboto-Regular.ttf")
const imagePath = resolve(__dirname, "../../src/resources/CheckSolid.png")

let fontBytes: Uint8Array | null = null
let imageBytes: Uint8Array | null = null

const getFontBytes = () => {
    if (!fontBytes) {
        const fontBuffer = readFileSync(fontPath)
        fontBytes = new Uint8Array(fontBuffer)
    }
    return fontBytes
}

const getImageBytes = () => {
    if (!imageBytes) {
        const imageBuffer = readFileSync(imagePath)
        imageBytes = new Uint8Array(imageBuffer)
    }
    return imageBytes
}

const createButtonOverlayHarness = () => {
    const drawImage = vi.fn()
    const pageRef = { id: "page-1" }
    const page = { ref: pageRef, drawImage }
    const widget = {
        P: () => pageRef,
        getRectangle: () => ({ x: 10, y: 20, width: 30, height: 40 })
    }
    const button = {
        acroField: {
            getWidgets: () => [widget]
        }
    }
    const pdfDoc = {
        getPages: () => [page]
    }
    const form = {
        getButton: vi.fn().mockReturnValue(button)
    }
    const image = { id: "image" }

    return { drawImage, form, image, pdfDoc }
}

global.fetch = vi.fn((url: string | Request | URL) => {
    if (typeof url === "string") {
        if (url.includes("Roboto-Regular.ttf")) {
            return Promise.resolve({
                arrayBuffer: () => Promise.resolve(getFontBytes().buffer)
            } as Response)
        }
        if (url.includes("CheckSolid.png")) {
            return Promise.resolve({
                arrayBuffer: () => Promise.resolve(getImageBytes().buffer)
            } as Response)
        }
    }
    return Promise.reject(new Error(`Unexpected fetch: ${url}`))
})

Object.defineProperty(window, "atob", {
    writable: true,
    value: (str: string) => Buffer.from(str, "base64").toString("binary")
})

describe("createPdf_nerdbert", () => {
    it("should create a PDF with correct character data", async () => {
        const character = getBasicTestCharacter()
        character.disciplines.push({
            name: "Ashes to Ashes",
            description: "",
            rouseChecks: 1,
            amalgamPrerequisites: [],
            summary: "use your vitae to disintegrate non-vampire corpses",
            dicePool: "Stamina + Oblivion",
            level: 1,
            discipline: "oblivion"
        })
        character.ceremonies = [
            {
                name: "The Gift of False Life",
                level: 1,
                summary: "Animate prepared corpses to carry out one simple command.",
                rouseChecks: 1,
                dicePool: "Resolve + Oblivion",
                requiredTime: "5min",
                ingredients: "Prepared corpses and bodily fluids",
                prerequisitePowers: ["Ashes to Ashes"],
                discipline: "oblivion"
            }
        ]
        const pdfBytes = await createPdf_nerdbert(character)

        expect(pdfBytes).toBeInstanceOf(Uint8Array)
        expect(pdfBytes.length).toBeGreaterThan(0)

        const pdfDoc = await PDFDocument.load(pdfBytes)
        const form = pdfDoc.getForm()

        expect(form.getTextField("Name").getText()).toBe(character.name)
        expect(form.getTextField("pcDescription").getText()).toBe(character.description)
        expect(form.getTextField("Predator type").getText()).toBe(character.predatorType.name)
        expect(form.getTextField("Ambition").getText()).toBe(character.ambition)
        expect(form.getTextField("Desire").getText()).toBe(character.desire)
        expect(form.getTextField("Clan").getText()).toBe(character.clan)
        expect(form.getTextField("Sire").getText()).toBe(character.sire)
        expect(form.getTextField("Title").getText()).toBe(character.generation.toString())

        const touchstonesText = form.getTextField("Convictions").getText()
        expect(touchstonesText).toContain(character.touchstones[0].name)
        expect(touchstonesText).toContain(character.touchstones[0].conviction)

        const expText = form.getTextField("tEXP").getText()
        expect(expText).toContain(character.experience.toString())

        const disc1Field = form.getTextField("Disc1")
        const disc1Text = disc1Field.getText() || ""
        expect(disc1Text.length).toBeGreaterThan(0)
        expect(disc1Text.toLowerCase()).toContain("potence")

        const disc1Ability1Text = form.getTextField("Disc1_Ability1").getText() || ""
        expect(disc1Ability1Text).toContain(character.disciplines[0].name) // Prowess

        const disc2Field = form.getTextField("Disc2")
        const disc2Text = disc2Field.getText() || ""
        expect(disc2Text.length).toBeGreaterThan(0)
        expect(disc2Text.toLowerCase()).toContain("blood sorcery")

        const disc2Ability1Text = form.getTextField("Disc2_Ability1").getText() || ""
        expect(disc2Ability1Text).toContain("Corrosive Vitae")

        if (character.rituals.length > 0) {
            const bloodSorceryPowers = character.disciplines.filter(
                (d) => d.discipline === "blood sorcery"
            )
            const ritualFieldIndex = bloodSorceryPowers.length + 1 // First ritual appears after all powers
            const ritualField = form.getTextField(`Disc2_Ability${ritualFieldIndex}`)
            const ritualText = ritualField.getText() || ""
            expect(ritualText).toContain(character.rituals[0].name)
        }

        const disc3Text = form.getTextField("Disc3").getText() || ""
        expect(disc3Text.toLowerCase()).toContain("oblivion")
        expect(form.getTextField("Disc3_Ability1").getText()).toContain("Ashes to Ashes")

        const ceremoniesText = form.getTextField("Disc6").getText() || ""
        expect(ceremoniesText).toContain("Oblivion Ceremonies")
        expect(form.getTextField("Disc6_Ability1").getText()).toContain(
            "The Gift of False Life"
        )

        const allMeritFields = form.getFields().filter((field) => {
            const name = field.getName()
            return name.startsWith("Merit") && name.match(/^Merit\d+$/)
        }) as PDFTextField[]

        const meritTexts = allMeritFields.map((field) => field.getText()).join(" ")
        expect(meritTexts).toContain(character.merits[0].name)
        expect(meritTexts).toContain(character.flaws[0].name)
    })

    it("lists the Discipline an Ingrained Discipline flaw applies to (#475)", async () => {
        const character = getBasicTestCharacter()
        character.flaws = [
            { name: "Ingrained Discipline", level: 0, summary: "s", excludes: [], type: "flaw", detail: "Auspex" }
        ]
        const form = (await PDFDocument.load(await createPdf_nerdbert(character))).getForm()
        const text = form
            .getFields()
            .filter((f) => /^Merit\d+$/.test(f.getName()))
            .map((f) => (f as PDFTextField).getText() ?? "")
            .join(" | ")
        expect(text).toContain("Ingrained Discipline (Auspex): s")
    })

    it("leaves a detail that is not a Discipline off the PDF", async () => {
        const character = getBasicTestCharacter()
        character.flaws = [
            { name: "Ingrained Discipline", level: 0, summary: "s", excludes: [], type: "flaw", detail: "Not a Discipline" }
        ]
        const form = (await PDFDocument.load(await createPdf_nerdbert(character))).getForm()
        const text = form
            .getFields()
            .filter((f) => /^Merit\d+$/.test(f.getName()))
            .map((f) => (f as PDFTextField).getText() ?? "")
            .join(" | ")
        expect(text).toContain("Ingrained Discipline: s")
        expect(text).not.toContain("Not a Discipline")
    })

    describe("merits and flaws that need a detail (#482)", () => {
        const meritText = async (character: ReturnType<typeof getBasicTestCharacter>) => {
            const form = (await PDFDocument.load(await createPdf_nerdbert(character))).getForm()
            return form
                .getFields()
                .filter((f) => /^Merit\d+$/.test(f.getName()))
                .map((f) => (f as PDFTextField).getText() ?? "")
                .join(" | ")
        }

        it("lists the bane beside a Folkloric Bane flaw", async () => {
            const character = getBasicTestCharacter()
            character.flaws = [
                { name: "Folkloric Bane", level: 1, summary: "s", excludes: [], type: "flaw", detail: "Silver" }
            ]
            expect(await meritText(character)).toContain("Folkloric Bane (Silver): s")
        })

        it("lists the object beside an Object of Power merit", async () => {
            const character = getBasicTestCharacter()
            character.merits = [
                { name: "Object of Power", level: 1, summary: "s", excludes: [], type: "merit", detail: "Lucky dice" }
            ]
            expect(await meritText(character)).toContain("Object of Power (Lucky dice): s")
        })

        it("lists the detail of a flaw picked at the predator type", async () => {
            const character = getBasicTestCharacter()
            character.predatorType = {
                ...character.predatorType,
                name: "Osiris",
                pickedMeritsAndFlaws: [
                    { name: "Folkloric Block", level: 1, summary: "s", excludes: [], type: "flaw", detail: "Running water" }
                ]
            }
            expect(await meritText(character)).toContain("Folkloric Block (Running water): s")
        })

        it("cleans markup and mentions out of the detail rather than writing them on the sheet", async () => {
            const character = getBasicTestCharacter()
            character.flaws = [
                {
                    name: "Cursed Object",
                    level: 1,
                    summary: "s",
                    excludes: [],
                    type: "flaw",
                    detail: "**ring** @everyone <@123>\nsecond line"
                }
            ]
            const text = await meritText(character)
            expect(text).toContain("Cursed Object (ring everyone 123 second line): s")
            expect(text).not.toMatch(/[*@<>]/)
        })

        it("leaves the detail off a merit that does not take one", async () => {
            const character = getBasicTestCharacter()
            character.merits = [
                { name: "Beautiful", level: 2, summary: "s", excludes: [], type: "merit", detail: "tall" }
            ]
            const text = await meritText(character)
            expect(text).toContain("Beautiful: s")
            expect(text).not.toContain("tall")
        })
    })

    describe("Mystic of the Void (#545)", () => {
        const meritText = async (character: ReturnType<typeof getBasicTestCharacter>) => {
            const form = (await PDFDocument.load(await createPdf_nerdbert(character))).getForm()
            return form
                .getFields()
                .filter((f) => /^Merit\d+$/.test(f.getName()))
                .map((f) => (f as PDFTextField).getText() ?? "")
                .join(" | ")
        }
        const withMystic = (powers: unknown) => {
            const character = getBasicTestCharacter()
            character.merits = [
                { name: "Mystic of the Void", level: 1, summary: "s", excludes: [], type: "merit", powers } as never
            ]
            return character
        }

        it("lists the chosen Oblivion powers beside the merit", async () => {
            const text = await meritText(withMystic(["Ashes to Ashes", "Shadow Cast"]))
            expect(text).toContain("Mystic of the Void (Ashes to Ashes, Shadow Cast): s")
        })

        it("cleans the names and survives odd shapes", async () => {
            expect(await meritText(withMystic(["**Ashes** @everyone", 7, null, { x: 1 }, ""]))).toContain(
                "Mystic of the Void (Ashes everyone): s"
            )
            for (const odd of [undefined, "Ashes to Ashes", { 0: "x" }, [], [null]]) {
                expect(await meritText(withMystic(odd))).toContain("Mystic of the Void: s")
            }
        })

        it("replaces a lone surrogate in a power name and keeps a real emoji (#570)", async () => {
            // A draft stored before the server refused lone surrogates can still hold one, and
            // it would corrupt the PDF's field text. The server's pages show it as U+FFFD too.
            const labels = mysticPickLabels({ powers: ["Shadow\ud800Cast", "Ashes\udc00", "\ud83d\ude00Ashes"] })
            expect(labels).toEqual(["Shadow\ufffdCast", "Ashes\ufffd", "\ud83d\ude00Ashes"])
            // Halves in the wrong order are two lone ones, not a pair.
            expect(mysticPickLabels({ powers: ["A\udc00\ud800B"] })).toEqual(["A\ufffd\ufffdB"])
            const text = await meritText(withMystic(["Shadow\ud800Cast", "Ashes\udc00"]))
            expect(text).toContain("Mystic of the Void (Shadow\ufffdCast, Ashes\ufffd): s")
        })
    })

    it("lists a loresheet's Stunning in place of the Beautiful it upgrades", async () => {
        const meritNames = async (character: ReturnType<typeof getBasicTestCharacter>) => {
            const form = (await PDFDocument.load(await createPdf_nerdbert(character))).getForm()
            return form
                .getFields()
                .filter((f) => /^Merit\d+$/.test(f.getName()))
                .map((f) => (f as PDFTextField).getText() ?? "")
                .join(" | ")
        }
        const character = getBasicTestCharacter()
        character.merits = [{ name: "Beautiful", level: 2, summary: "+1 die in Social rolls", excludes: [], type: "merit" }]
        character.loresheet_purchases = []
        expect(await meritNames(character)).toContain("Beautiful")
        character.loresheet_purchases = [{ loresheet_id: "child-of-the-angel-michael", dot: 2 }]
        const upgraded = await meritNames(character)
        expect(upgraded).toContain("Stunning")
        expect(upgraded).not.toContain("Beautiful:")
        expect(upgraded).not.toMatch(/(^|\| )Beautiful/)
    })
})

describe("PDF humanity helpers", () => {
    it("draws an image overlay at the matching button widget position", () => {
        const { drawImage, form, image, pdfDoc } = createButtonOverlayHarness()

        setButtonImageOverlay(pdfDoc as any, form as any, "Humanity-1", image as any)

        expect(form.getButton).toHaveBeenCalledWith("Humanity-1")
        expect(drawImage).toHaveBeenCalledWith(image, {
            x: 12.4,
            y: 23.2,
            width: 25.2,
            height: 33.6
        })
    })

    it("draws one humanity mark per filled humanity slot", () => {
        const { drawImage, form, image, pdfDoc } = createButtonOverlayHarness()

        setHumanityTracker(pdfDoc as any, form as any, image as any, 3)

        expect(form.getButton).toHaveBeenNthCalledWith(1, "Humanity-1")
        expect(form.getButton).toHaveBeenNthCalledWith(2, "Humanity-2")
        expect(form.getButton).toHaveBeenNthCalledWith(3, "Humanity-3")
        expect(drawImage).toHaveBeenCalledTimes(3)
    })
})

const ownPowers = (n: number, ingrained = false) =>
    Array.from({ length: n }, (_, i) => ({
        name: `Own ${i}`,
        description: "",
        summary: "s",
        dicePool: "",
        level: 1,
        discipline: "potence" as const,
        rouseChecks: 0,
        amalgamPrerequisites: [],
        ...(ingrained ? { source: "ingrained" as const } : {})
    }))

describe("the PDF with Ingrained Discipline powers (#530)", () => {
    const load = async (character: ReturnType<typeof getBasicTestCharacter>) => {
        const bytes = await createPdf_nerdbert(character)
        return (await PDFDocument.load(bytes)).getForm()
    }
    const dots = (form: ReturnType<PDFDocument["getForm"]>) =>
        [1, 2, 3, 4, 5].filter((n) => form.getCheckBox(`Disc1-${n}`).isChecked())

    it("does not throw on more powers than the template has rows, and notes the overflow", async () => {
        const character = getBasicTestCharacter()
        character.disciplines = [...ownPowers(4), ...ownPowers(2, true)].map((p, i) => ({
            ...p,
            name: `Power ${i + 1}`,
            discipline: "potence" as const
        }))
        const form = await load(character)
        expect(form.getTextField("Disc1_Ability5").getText()).toContain("also: Power 6")
        expect(dots(form)).toEqual([1, 2, 3, 4])
    })

    it("fills a rating dot only for the powers that count", async () => {
        const character = getBasicTestCharacter()
        character.disciplines = [...ownPowers(3), ...ownPowers(1, true)].map((p, i) => ({
            ...p,
            name: `Power ${i + 1}`,
            discipline: "potence" as const
        }))
        expect(dots(await load(character))).toEqual([1, 2, 3])
    })
})

describe("a Discipline row that carries the overflow (#530)", () => {
    const sizeOf = (da: string) => Number(/([\d.]+)\s+Tf/.exec(da)?.[1])

    it("measures to fit inside the field at the size it is set at", async () => {
        const character = getBasicTestCharacter()
        character.disciplines = [...ownPowers(4), ...ownPowers(2, true)].map((p, i) => ({
            ...p,
            name: `Power ${i + 1}`,
            summary: "x".repeat(40)
        }))
        const pdfDoc = await PDFDocument.load(await createPdf_nerdbert(character))
        pdfDoc.registerFontkit(fontkit)
        const font = await pdfDoc.embedFont(getFontBytes())
        const field = pdfDoc.getForm().getTextField("Disc1_Ability5")
        const text = field.getText() ?? ""
        const width = field.acroField.getWidgets()[0].getRectangle().width
        const size = sizeOf(field.acroField.getDefaultAppearance() ?? "")

        expect(text).toContain("also: Power 6")
        expect(size).toBeGreaterThanOrEqual(4)
        expect(font.widthOfTextAtSize(text, size)).toBeLessThanOrEqual(width)
    })

    it("keeps the power names when the row's own text is too long", () => {
        const font = { widthOfTextAtSize: (t: string, size: number) => t.length * size * 0.5 }
        const long = `Power 5: ${"word ".repeat(40)}// also: Power 6, Power 7`
        const fitted = fitFoldedRow(long, 98, font)
        expect(fitted.fontSize).toBeGreaterThanOrEqual(4)
        expect(font.widthOfTextAtSize(fitted.text, fitted.fontSize)).toBeLessThanOrEqual(98)
        expect(fitted.text).toContain("Power 5")
        expect(fitted.text).toContain("also: Power 6, Power 7")
    })

    it("cuts the note with an ellipsis only as a last resort, still fitting", () => {
        const font = { widthOfTextAtSize: (t: string, size: number) => t.length * size * 0.5 }
        const names = Array.from({ length: 30 }, (_, i) => `Power ${i + 6}`).join(", ")
        const fitted = fitFoldedRow(`Power 5: s // also: ${names}`, 98, font)
        expect(fitted.text.endsWith("...")).toBe(true)
        expect(font.widthOfTextAtSize(fitted.text, fitted.fontSize)).toBeLessThanOrEqual(98)
    })

    it("fills the rating dots in order when an ingrained power sits in the middle of the list", async () => {
        const character = getBasicTestCharacter()
        const [a, b, c] = ownPowers(3)
        character.disciplines = [
            { ...a, name: "First" },
            { ...ownPowers(1, true)[0], name: "Bought" },
            { ...b, name: "Second" },
            { ...c, name: "Third" }
        ]
        const form = (await PDFDocument.load(await createPdf_nerdbert(character))).getForm()
        expect([1, 2, 3, 4, 5].filter((n) => form.getCheckBox(`Disc1-${n}`).isChecked())).toEqual([1, 2, 3])
        expect(form.getTextField("Disc1_Ability2").getText()).toContain("Bought")
    })

    it("rethrows an error that is not a missing field", async () => {
        const character = getBasicTestCharacter()
        const original = PDFForm.prototype.getTextField
        PDFForm.prototype.getTextField = function (name: string) {
            if (name === "Disc1_Ability2") throw new TypeError("boom")
            return original.call(this, name)
        }
        try {
            await expect(createPdf_nerdbert(character)).rejects.toThrow("boom")
        } finally {
            PDFForm.prototype.getTextField = original
        }
    })
})
