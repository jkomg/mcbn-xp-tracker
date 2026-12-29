import {
    approveInReview,
    expect,
    putEditedSheet,
    reviewXpFigures,
    rosterRow,
    saveDraftCopy,
    submitDraft,
    test,
    uniqueName,
    type CharacterData,
} from "./support"

/**
 * Manual plan Set 3, the review page's Creation XP card: 3.2 (it shows the budget, what was
 * spent and what banks into play), 3.3 (the banked figure is the unspent budget, capped at 5),
 * 3.4 (more than 5 unspent: a warning says the excess is forfeit) and 3.7 (the roster
 * character's `creation_xp` is that banked figure). Each case reads the figures and the note
 * from the page's TEXT, then has staff approve and reads the roster.
 *
 * Every draft here is an honest neonate: the wizard-built template (a neonate's 15 XP, none
 * spent), submitted, then given a hand-edit that spends some of the 15 on skills or an
 * attribute, as a player could. The server works the figures out from the saved sheet
 * (`cc_xp.compute_spent`); a skill raise costs its new rating x 3 and an attribute raise its
 * new rating x 5, both measured against the baselines the creator saved (`cc_base_skills`,
 * `cc_base_attributes`).
 *
 * The cases sit either side of the cap on purpose. 15, 6, 5 and 3 XP unspent are all different
 * answers to "what banks, and does the page warn": a cap that moved, a warning that fired at
 * the cap itself, or one that never fired would each fail a different row.
 */

/** Spend `xp` of the 15 on skills: Academics 0 to 2 costs 3 + 6 = 9, Craft 0 to 1 costs 3. */
function spendSkills(academics: number, craft: number) {
    return (data: CharacterData) => {
        const skills = data.skills as Record<string, number>
        skills.academics = academics
        skills.craft = craft
    }
}

/** Raise the one attribute the wizard leaves at 1 to 2: 2 x 5 = 10 XP. */
function raiseTheLowestAttribute(data: CharacterData) {
    const base = data.cc_base_attributes as Record<string, number>
    const lowest = Object.keys(base).filter((key) => base[key] === 1)
    expect(lowest, "A neonate's saved attribute baseline should hold exactly one attribute at 1.").toHaveLength(1)
    ;(data.attributes as Record<string, number>)[lowest[0]] = 2
}

const FORFEIT_TAIL = "banks into play — the rest is forfeit. Players are expected to spend as much as possible at creation."

const cases: Array<{
    step: string
    tag: string
    edit: (data: CharacterData) => void
    figures: { budget: number; spent: number; banks: number; note: string }
}> = [
    {
        step: "3.2 and 3.4 an ordinary draft that spends nothing: 15 unspent, 5 banks, the excess is forfeit",
        tag: "XpNoSpend",
        edit: () => {},
        figures: { budget: 15, spent: 0, banks: 5, note: `15 XP unspent, but only 5 ${FORFEIT_TAIL}` },
    },
    {
        step: "3.4 one XP over the cap (6 unspent): still 5 banks, and the warning says 6",
        tag: "XpSix",
        edit: spendSkills(2, 0),
        figures: { budget: 15, spent: 9, banks: 5, note: `6 XP unspent, but only 5 ${FORFEIT_TAIL}` },
    },
    {
        step: "3.3 exactly the cap (5 unspent): 5 banks and there is nothing to forfeit, so no warning",
        tag: "XpFive",
        edit: raiseTheLowestAttribute,
        figures: { budget: 15, spent: 10, banks: 5, note: "" },
    },
    {
        step: "3.3 below the cap (3 unspent): the banked figure is the unspent budget, and no warning",
        tag: "XpThree",
        edit: spendSkills(2, 1),
        figures: { budget: 15, spent: 12, banks: 3, note: "" },
    },
    {
        // Not a numbered step. A save made after submit can overspend (the submit check ran
        // earlier); the review page says so and approval banks nothing rather than a negative.
        step: "(not a numbered step) overspent by 3: the page says so and nothing banks",
        tag: "XpOver",
        edit: spendSkills(3, 0),
        figures: { budget: 15, spent: 18, banks: 0, note: "Over budget by 3 XP — nothing banks into play." },
    },
]

for (const { step, tag, edit, figures } of cases) {
    test(`Set ${step}`, async ({ page: staff, player, template }) => {
        const name = uniqueName(tag)
        const id = await saveDraftCopy(player, template, name)
        expect((await submitDraft(player, id)).status()).toBe(200)
        const edited = await putEditedSheet(player, id, edit)
        expect(edited.status(), await edited.text()).toBe(200)

        // 3.2, 3.3 and 3.4: what staff are shown, read from the page's text.
        expect(await reviewXpFigures(staff, id)).toEqual(figures)

        // 3.7: approval puts that banked figure on the roster character.
        await approveInReview(staff, id)
        expect((await rosterRow(staff, name)).creationXp).toBe(figures.banks)
    })
}
