/**
 * House rules and sheet effects for loresheets, keyed by loresheet id (#479).
 *
 * Loresheets.ts keeps each loresheet's book text; this file adds what the
 * server's ST team has ruled and what each dot puts on a sheet. See
 * loresheetEffects.ts for the effect kinds and how they are applied.
 *
 * Reviewed so far (from the ST team's loresheet review, part 1):
 * Winter's Teeth, Camarilla, Anarchs and Trails of Ash and Bone sheets below,
 * plus Descendant of Al-Ashrad. The owner ruled the discussion batch on
 * 2026-12-22, so no dot is "Under ST review" any more (a test holds to this).
 *
 * The sheets the review didn't cover (the "Unreviewed sheets" section at the
 * end) take their effects straight from the book text. Those on the
 * server's banned-content list are banned; Succubus Club Copycat and Occult
 * Artifacts follow the owner's 2026-12-22 rulings. Once-per-story
 * favours are notes; standing dots usable only once per story or in one narrow
 * field are scoped, for staff to place. Every loresheet has an entry here (a
 * test holds to this).
 *
 * Conventions:
 * - "Allies (N)" grants N dots split between Allies: Effectiveness and
 *   Reliability, as the creator stores Allies.
 * - "Counts as Status among X" and once-per-story/chronicle temporary dots are
 *   bonuses (listed on the sheet), not backgrounds.
 * - Book names for backgrounds the creator spells differently: Retainers →
 *   Retainer, Mentor → Mawla.
 */
import type { FixedLoresheetEffect, LoresheetEffect, LoresheetStatus } from "./loresheetEffects"
import type { SkillsKey } from "./Skills"
import { advancedMeritsAndFlaws } from "./MeritsAndFlawsAdvanced"
import { essentialMeritsAndFlaws } from "./MeritsAndFlawsEssentials"

export type LoresheetDotRule = {
    status?: LoresheetStatus
    /** The server's ruling, shown with the dot. */
    houseRule?: string
    effects?: LoresheetEffect[]
}

export type LoresheetRule = {
    /** "banned" bans every dot. */
    status?: "banned"
    /** A Descendant-of lineage: one per character. */
    bloodline?: boolean
    /** Shown with the loresheet. */
    houseRule?: string
    /** Effects that apply once for the whole loresheet when the character holds any of its dots ("any dot gives…"). */
    anyDot?: FixedLoresheetEffect[]
    dots?: Partial<Record<1 | 2 | 3 | 4 | 5, LoresheetDotRule>>
}

const ALLIES = ["Allies: Effectiveness", "Allies: Reliability"]
const allies = (total: number, note?: string): LoresheetEffect => ({ kind: "split", total, options: ALLIES, note })
const bg = (name: string, level: number, note?: string): LoresheetEffect => ({ kind: "background", name, level, note })
/**
 * Dots that only count in one place or faction ("in any Anarch domain"). The
 * roster has one rating per background, so staff place these by hand; see
 * `scoped` in loresheetEffects.ts.
 */
const scoped = (effect: LoresheetEffect): LoresheetEffect =>
    effect.kind === "background" || effect.kind === "split" ? { ...effect, scoped: true } : effect
const flaw = (name: string, level: number, note?: string): LoresheetEffect => ({ kind: "flaw", name, level, note })
const bonus = (text: string): LoresheetEffect => ({ kind: "bonus", text })
/**
 * A Discipline the dot lets the character learn (#478): Starting XP buys it at
 * the in-clan or the out-of-clan price, with no Mawla or teacher, and flags the
 * purchase for ST review. Powers a dot says must be taken are requiresPower or
 * staffPowerCheck effects.
 */
const learns = (price: "in-clan" | "out-of-clan", disciplines: string[], note?: string, noTeacher?: boolean): LoresheetEffect => ({
    kind: "discipline",
    disciplines,
    price,
    note,
    ...(noTeacher ? { noTeacher: true } : {}),
})
/** A power the dot says must be taken once `atRating` powers of the Discipline are known (#478). */
const requiresPower = (discipline: string, atRating: number, power: string, note?: string): LoresheetEffect => ({
    kind: "requiresPower",
    discipline,
    atRating,
    power,
    note,
})
/** A power rule the Discipline data cannot check: shown to staff, never enforced (#478). */
const staffPowerCheck = (discipline: string, text: string): LoresheetEffect => ({ kind: "staffPowerCheck", discipline, text })
/** The dot lets `use` stand in for each Discipline in `instead` in `discipline`'s amalgam prerequisites (#478). */
const amalgamSubstitute = (discipline: string, use: string, instead: string[]): LoresheetEffect => ({
    kind: "amalgamSubstitute",
    discipline,
    use,
    instead,
})
const merit = (name: string, level: number, note?: string): LoresheetEffect => ({ kind: "merit", name, level, note })
const spec = (skill: SkillsKey, name?: string): LoresheetEffect => ({ kind: "specialty", skill, name })
/** A specialty the sheet says doesn't count toward the skill's one-per-dot limit. */
const extraSpec = (skill: SkillsKey, name?: string): LoresheetEffect => ({ kind: "specialty", skill, name, outsideLimit: true })
const split = (total: number, options: string[], note?: string): LoresheetEffect => ({ kind: "split", total, options, note })
const pick = (prompt: string, options: [string, LoresheetEffect[]][]): LoresheetEffect => ({
    kind: "pick",
    prompt,
    options: options.map(([label, effects]) => ({ label, effects })),
})
/**
 * Low Clan 4, Trade Among Equals (#480): the Disciplines of the Low Clans, in a
 * fixed order. A saved pick is an index into this list, so never reorder it; a
 * test holds it to the Low Clans' own Disciplines.
 */
export const TRADE_AMONG_EQUALS_DISCIPLINES = [
    "animalism", "auspex", "blood sorcery", "celerity", "dominate",
    "fortitude", "obfuscate", "potence", "presence", "protean",
]
export const TRADE_AMONG_EQUALS_PROMPT = "The Low Clan Discipline Trade Among Equals applies to"
const tradeLabel = (discipline: string) => discipline.replace(/\b\w/g, (c) => c.toUpperCase())
/** Haven merits a "Haven Merits" split can go to: every merit the creator lists under Haven, not the Haven rating itself. */
export const HAVEN_MERITS = [...essentialMeritsAndFlaws, ...advancedMeritsAndFlaws]
    .filter((category) => category.title === "🏠 Haven" || category.title === "Haven")
    .flatMap((category) => category.merits.map((m) => m.name))
    .filter((name) => name !== "Haven")
const SEVEN_ARTS_SKILLS: SkillsKey[] = ["academics", "craft", "etiquette", "performance", "persuasion", "science", "subterfuge"]
const ANKOU_SPECIALTIES: [SkillsKey, string][] = [["brawl", "fangs"], ["melee", "blades"], ["occult", "blood"], ["science", "hematology"]]
const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
/** Ballard Industries 5's choices: two different Backgrounds, one at •••• and one at •••. */
const BALLARD_BACKGROUNDS = ["Haven", "Herd", "Influence", "Resources", "Retainer"]
/** Ends every "or its first dot" pick option's label; loresheetClashes.ts finds those picks by it. */
export const FIRST_DOT_OPTION = "•, if you have no dots in it (staff add it)"
/**
 * "Select a specialty in one of these Skills (or gain the first dot if you
 * lack a rating)": each Skill offers an outside-the-limit specialty, or, for a
 * Skill with no dots, its first dot, which staff add (the creator has no
 * Skill-dot grant). Staff check the first-dot pick against the sheet.
 */
const specialtyOrFirstDot = (prompt: string, skills: SkillsKey[]): LoresheetEffect =>
    pick(`${prompt}: a specialty, or the first dot of a Skill you have none in`, [
        ...skills.map((skill): [string, LoresheetEffect[]] => [`${capitalize(skill)} specialty`, [extraSpec(skill)]]),
        // The pick itself is listed on the sheet for staff ("…: Brawl •, …").
        ...skills.map((skill): [string, LoresheetEffect[]] => [`${capitalize(skill)} ${FIRST_DOT_OPTION}`, []]),
    ])
/**
 * Descendant of Count Jocalo 2: a free specialty in the Skill, outside the
 * usual limit (owner ruling 2026-12-21), or its first dot (staff add it).
 */
const specialtyOrFirstDotIn = (skill: SkillsKey): LoresheetEffect =>
    pick(capitalize(skill), [
        [`${capitalize(skill)} specialty`, [extraSpec(skill)]],
        [`${capitalize(skill)} ${FIRST_DOT_OPTION}`, []],
    ])
const JOCALO_SKILLS: SkillsKey[] = ["insight", "larceny", "persuasion", "streetwise", "subterfuge"]
/** Every way to choose three different items, in order. */
const threeOf = <T,>(items: T[]): T[][] =>
    items.flatMap((a, i) => items.slice(i + 1).flatMap((b, j) => items.slice(i + j + 2).map((c) => [a, b, c])))
/** A dot banned on this server. */
const BANNED: LoresheetDotRule = { status: "banned" }

const OTHER_CITY =
    "Banned: tied to another city. STs may lift the ban if the sheet is adapted to Nashville."

/**
 * On the server's banned-content list (owner, 2026-12-20). The dots keep
 * their book effects, so lifting a ban means removing the sheet's `status`
 * and `houseRule` lines; a banned sheet grants nothing.
 */
const SERVER_BAN = "Banned: on the server's banned-content list."

/**
 * Server caps (owner rulings 2026-12-22). The catalogue doesn't carry house
 * rules, so each is a note on the sheet too, where staff review shows it.
 */
const ONE_PER_SERVER = "One per server: only one character may hold it at a time (staff check)."
const COPYCAT_CAP = "One Copycat club per server, separate from Helena's Succubus Club Franchise (staff check)."
const NAIL_CAP = "Server cap: only three Nails exist, so at most three characters may hold this dot (staff check)."

/** The Book of Nod (Book of Nod Apocrypha, p. 37; also in Chicago by Night). */
const BOOK_OF_NOD: LoresheetRule = {
    dots: {
        1: { effects: [bonus("Once per story, +2 dice to an Academics roll on ancient Cainite history.")] },
        2: { effects: [bonus("Once per story, consult your sire or Mawla on Noddist lore: +2 dice to an Occult test about the book.")] },
        3: { effects: [bonus("Once per session, +3 dice to Persuasion when debating the Book of Nod's finer points.")] },
        4: BANNED,
        5: BANNED,
    },
}

export const LORESHEET_RULES: Record<string, LoresheetRule> = {
    // ── Winter's Teeth ────────────────────────────────────────────────────────
    "the-nictuku": {
        dots: {
            1: { effects: [bonus("Once per story, learn for certain whether a crime or disappearance was the Nictuku's work.")] },
            2: { effects: [bonus("+2 dice to Occult or Investigation rolls about the Nictuku.")] },
            3: { effects: [bonus("Once per session, +2 dice to Obfuscate when contested by Sense the Unseen.")] },
            4: {
                effects: [
                    flaw("Adversary", 4, "the Nictuku"),
                    { kind: "split", total: 4, optional: true, options: ["Security System", "Watchmen", "Postern", "Hidden Armory", "Cell"], note: "haven security" },
                    bonus("Once per story, may permanently give up to 3 Background dots to escape the Nictuku (ST discretion)."),
                ],
            },
            5: {
                effects: [
                    { kind: "specialty", skill: "brawl", name: "Kindred" },
                    bonus("+2 dice to all conflict rolls against cannibalistic Kindred (diablerists, Blood Leeches and the like)."),
                ],
            },
        },
    },
    "wolves-in-sheeps-clothing": {
        dots: {
            1: { effects: [bonus("Recognize the Wolves (a ghoul cult) on sight; your Beast stirs in their presence.")] },
            2: {
                effects: [
                    bonus("+1 die to Investigation rolls to track or investigate the Wolves."),
                    bonus("+1 die to all rolls made while acting during the day."),
                ],
            },
            3: { effects: [bonus("Spend a Rouse Check and roll Resolve + Occult (Difficulty 3) to preserve a severed organ or limb for a year.")] },
            4: { effects: [bonus("Once per chronicle, Share the Senses (Resolve + Insight) with the ghoul wearing your stolen body part; Difficulty −2 if you already have Share the Senses.")] },
            5: {
                effects: [
                    allies(4, "a cell of Wolves"),
                    bonus("Once per chronicle, send the Wolves after a Kindred enemy. If they learn what you are, they may become Enemies (••••)."),
                ],
            },
        },
    },
    minneapolis: {
        status: "banned",
        houseRule: OTHER_CITY,
        dots: {
            1: {
                effects: [
                    bg("Herd", 2, "unreliable resonance"),
                    { kind: "pick", prompt: "Flaw", options: [
                        { label: "Addiction (•)", effects: [flaw("Addiction", 1)] },
                        { label: "Dark Secret: Plague Bearer (•)", effects: [flaw("Dark Secret", 1, "Plague Bearer")] },
                    ] },
                ],
            },
            2: { effects: [bg("Fame", 3), flaw("Known Corpse", 1)] },
            3: { effects: [{ kind: "split", total: 4, options: [...ALLIES, "Contacts", "Influence"] }, flaw("Shunned", 1, "Camarilla")] },
            4: {
                effects: [
                    { kind: "split", total: 3, options: ["Contacts", "Mawla"], note: "Mawla must be Nosferatu" },
                    bonus("Once per story, gain one valuable piece of information about your Ambition (ST discretion)."),
                ],
            },
            5: { effects: [bonus("Your blood bond to the Prince is broken. Once per chronicle, invoke the Six to sway the Anarchs (ST discretion).")] },
        },
    },
    "st-paul": {
        status: "banned",
        houseRule: OTHER_CITY,
        dots: {
            1: { houseRule: "The book text says \"one rank\" but prints ••; this follows the dots.", effects: [bg("Status", 2, "Camarilla, St. Paul"), flaw("Shunned", 1, "Anarchs, Minneapolis")] },
            2: { effects: [bg("Haven", 2, "the Caves"), bg("Postern", 1), bg("Luxury", 1)] },
            3: { effects: [{ kind: "specialty", skill: "larceny" }, bonus("+2 dice to Streetwise rolls to gather information on local criminal activity.")] },
            4: { effects: [{ kind: "specialty", skill: "etiquette", name: "High Society" }, bonus("Once per session, +2 dice to one Social conflict roll in Elysium or a court setting.")] },
            5: { effects: [scoped(bg("Mask", 2, "cover identity in the other Twin City")), bonus("Once per story, pin a serious Masquerade or Tradition breach on that identity.")] },
        },
    },

    // ── Camarilla ─────────────────────────────────────────────────────────────
    "carmelita-neillson": {
        dots: {
            1: { effects: [bonus("Toreador are drawn to listen when you tell Kindred history or legend.")] },
            2: { effects: [bonus("Once per session, meditate an hour on a relic from Neillson and roll Resolve + Academics (Difficulty 5) before day-sleep; wake with +1 Willpower.")] },
            3: { effects: [bg("Haven", 2, "Neillson Library"), bg("Library", 2)] },
            4: { status: "banned" },
            5: { status: "banned" },
        },
    },
    "fatima-al-faqadi": {
        dots: {
            1: { effects: [bonus("Once per chronicle, pull a hand-held weapon of your choice from a hidden Banu Haqim cache (ST approval).")] },
            2: { effects: [{ kind: "split", total: 3, options: [...ALLIES, "Contacts", "Mawla"], note: "Extended Web members; using them always costs a price" }] },
            3: { effects: [bg("Status", 2), bonus("+1 die to Social pools when your survival story helps.")] },
            4: { status: "banned" },
            5: { status: "banned" },
        },
    },
    "fiorenza-savona": {
        houseRule:
            "Betrayal: if the dot-1 Retainer catches you acting against Fiorenza, or dies, lose every ability from this loresheet and gain Suspect (Ventrue). If you are Ventrue, gain Fiorenza as Adversary (•) instead.",
        dots: {
            1: {
                status: "restricted",
                houseRule:
                    "Retainer (•••, Gifted): Fiorenza's own ghoul, blood bound to her, not you. Spies on you and reports back; unavailable during downtime. At creation only for fledglings, neonates and ancillae with backstory support and no Suspect or Shunned (Camarilla or Ventrue).",
                effects: [bg("Retainer", 3, "Gifted; Fiorenza's ghoul")],
            },
            2: { effects: [bonus("Once per story, Fiorenza makes time to meet you.")] },
            3: { effects: [bg("Mawla", 3, "Fiorenza")] },
            4: {
                effects: [
                    { kind: "pick", prompt: "The Directorate's offer", options: [
                        { label: "Accept: Blood Bond, lose your memory of them, 6 dots among Contacts, Mawla and Resources", effects: [{ kind: "split", total: 6, options: ["Contacts", "Mawla", "Resources"], note: "the Directorate" }] },
                        // Staff ruling: the six dots come either way; only accepting costs the bond and memory.
                        { label: "Become Fiorenza's double agent, with the same 6 dots among Contacts, Mawla and Resources", effects: [{ kind: "split", total: 6, options: ["Contacts", "Mawla", "Resources"], note: "the Directorate, as Fiorenza's double agent" }] },
                    ] },
                ],
            },
            5: { effects: [bonus("Once per chronicle, Fiorenza leans on a mortal political leader: 5 dice to spread across rolls involving government action.")] },
        },
    },
    "pure-ventrue-lineage": {
        dots: {
            1: { effects: [bonus("+1 die to Social checks where naming your sire helps, mostly with Ventrue.")] },
            2: { status: "banned" },
            3: { effects: [bonus("Once per story, recite your lineage (30+ minutes): +1 die to all Social tests against Kindred for the rest of the scene.")] },
            4: {
                effects: [
                    { kind: "pick", prompt: "Legendary lineage", options: [
                        { label: "Alexander", effects: [bonus("+2 dice to Persuasion and Performance in a crowd. If interrupted mid-speech, fury frenzy check (Difficulty 3).")] },
                        { label: "Antonius", effects: [bonus("+2 dice to Academics and Leadership when planning or building a domain's defense. If disrupted mid-plan, fury frenzy check (Difficulty 3).")] },
                        { label: "Mithras", effects: [bonus("−2 Difficulty to resist fear frenzy from fire. −2 dice to resist Dominate from older vampires of Mithras' line.")] },
                    ] },
                ],
            },
            5: { effects: [bonus("Once per chronicle, speak the Antediluvian's name: all Ventrue nearby stop and fall silent to hear you.")] },
        },
    },
    "cult-of-mithras": {
        dots: {
            1: { effects: [bonus("+1 die to all Social rolls with your herd or retainers.")] },
            2: { effects: [bonus("+2 dice to rolls where Ventrue or Mithraic customs are discussed or studied."), bonus("Counts as Status (••) among Ventrue.")] },
            3: { effects: [bonus("+1 die to non-Discipline rolls to get other vampires to trust you.")] },
            4: {
                effects: [
                    scoped({ kind: "split", total: 3, options: [...ALLIES, "Contacts", "Haven", "Herd", "Influence", "Mawla", "Resources", "Retainer", "Status"], note: "only in domains where the cult is present" }),
                    bonus("Licensed to kill the cult's enemies, with its protection if exposed."),
                ],
            },
            5: { effects: [bonus("When you please Mithras, +3 dice to Dominate, Fortitude or Presence (choose one) for the rest of the night.")] },
        },
    },
    "the-pyramid": {
        dots: {
            1: { effects: [bg("Mawla", 1, "apprentice or master")] },
            2: { effects: [bonus("Once per chronicle, ask a Regent for a major boon.")] },
            3: { status: "restricted", houseRule: "Earned in play.", effects: [bg("Status", 1, "Tremere"), bg("Haven", 3, "the chantry")] },
            4: { status: "banned" },
            5: { status: "banned" },
        },
    },
    "victoria-ash": {
        dots: {
            1: { effects: [bonus("−1 Difficulty on Social rolls involving Victoria or anyone connected to her.")] },
            2: { effects: [bonus("Once per story, +3 dice to a Social test using your knowledge of Vermilion Wedding attendees.")] },
            3: { effects: [bonus("+2 dice to Insight when scrutinizing a target for vulnerabilities.")] },
            4: {
                effects: [
                    bg("Haven", 2, "mobile home"),
                    { kind: "pick", prompt: "Roadies", options: [
                        { label: "Herd (••)", effects: [bg("Herd", 2, "roadies")] },
                        { label: "Retainers (••)", effects: [bg("Retainer", 2, "roadies")] },
                    ] },
                ],
            },
            5: { effects: [bonus("Once per chronicle, for one session, Victoria counts as Mawla (•••••) and gives you Status (•••).")] },
        },
    },

    // ── Anarchs ───────────────────────────────────────────────────────────────
    "salvador-garcia": {
        dots: {
            1: { effects: [bonus("+2 dice to political debate rolls when you invoke Anarch principles.")] },
            2: { effects: [scoped(bg("Mawla", 3, "old-school Anarchs; Movement matters only"))] },
            3: { effects: [bonus("Anyone digging for facts about you takes −2 dice, and their results are tainted unless they roll a critical win.")] },
            4: { effects: [scoped(allies(3, "in any Anarch domain"))] },
            5: { status: "banned" },
        },
    },
    "agata-starek": {
        dots: {
            1: { effects: [bonus("Once per story, reroll an Intimidation test against a lick with more age, resources or Status than you.")] },
            2: { effects: [bonus("Once per story, Contacts (••••) for finding a weakness in a stronger enemy.")] },
            3: { effects: [bonus("Once per story, cash in a boon owed to Starek to get a particular vampire's Blood.")] },
            4: { effects: [bonus("Once per story, an oppressed servant of your enemies helps you if they won't get caught.")] },
            5: { effects: [bonus("No automatic Humanity loss for diablerizing someone with more Sect Status than you (rolled loss still applies).")] },
        },
    },
    "hesha-ruhadze": {
        dots: {
            1: { effects: [bonus("+1 die to Occult or vampire-origin pools. Can be sold for Resources (•).")] },
            2: { effects: [bonus("+3 dice to Persuasion or Intimidation involving Hesha or his cult, or sell it for +3 Resources (max 5) for the story.")] },
            3: { effects: [bonus("+3 dice to researching vampires and vampire history. Donate a new treasure every year or lose access.")] },
            4: { effects: [{ kind: "split", total: 3, options: ["Herd", "Retainer"], note: "specialist cultists" }, bonus("Your cultists get +1 die in all dealings with vampires.")] },
            5: { effects: [bonus("Once per session, automatically resist frenzy and take a Ministry Compulsion instead.")] },
        },
    },
    "church-of-set": {
        dots: {
            1: { effects: [bg("Herd", 2, "a religious flock")] },
            2: { effects: [bonus("+2 dice to Insight to tell whether someone is hiding a secret.")] },
            3: { effects: [bonus("+2 dice to resist Dominate and Presence from vampires of other clans.")] },
            4: { effects: [bonus("Manipulation + Persuasion to get anyone to break a Tenet or Conviction; afterward they heal 3 Superficial or 1 Aggravated Willpower damage.")] },
            5: { effects: [bg("Status", 4, "among Ministers"), bonus("Once per story, reduce Stains from breaking a Tenet by 1 when following Set's will.")] },
        },
    },
    "descendant-of-xaviar": {
        bloodline: true,
        dots: {
            1: { effects: [bg("Status", 2, "with Gangrel"), bonus("Sanctuary with any Gangrel in your domain until you grievously insult them.")] },
            2: { effects: [bonus("Resolve + Awareness to detect a vampire merged with the earth or torpid underground.")] },
            3: { effects: [{ kind: "split", total: 4, options: ["Domain", "Herd", "Status"], note: "from the Prince" }, bonus("Non-Camarilla Gangrel despise you.")] },
            4: { effects: [bonus("Once per story, take a man-sized bat-hybrid form: +1 to all Physical Attributes, glide, bites deal +1 Aggravated.")] },
            5: { effects: [bonus("You are somewhat mad (paranoia or claustrophobia). Once per story, touching open ground, sense any Gangrel and drain vitae to reset your Hunger to 2.")] },
        },
    },
    "descendant-of-tyler": {
        bloodline: true,
        dots: {
            1: { effects: [bonus("Once per story, +2 dice to persuade a mortal crowd to violence.")] },
            2: { effects: [bonus("+2 Status with vampires during a rebellion.")] },
            3: { effects: [bonus("Once per story, during a frenzy, take a Brujah Compulsion to end it at once.")] },
            4: { effects: [bonus("Once per chronicle: arms, sanctuary and surprise Allies (up to 5 dots) for one scene, only to take down a Prince, an unfit Baron or a vampire of higher station.")] },
            5: { status: "banned" },
        },
    },
    "ruins-of-carthage": {
        dots: {
            1: { effects: [bonus("+1 die to Social tests where your knowledge of Brujah, Lasombra and Banu Haqim history helps.")] },
            2: { effects: [bonus("+2 dice to Leadership to lead others against oppression.")] },
            3: { effects: [bonus("+1 die to all contests against someone with authority over you.")] },
            4: {
                effects: [
                    { kind: "pick", prompt: "Four-dot option (the book prints two)", options: [
                        { label: "Moloch's Will", effects: [bonus("You feed your Beast through atrocity and never lose control; a hellish charm lures young vampires and mortals into service (no mechanics given).")] },
                        { label: "Troile's Wish", effects: [bonus("+2 dice to Social tests involving vampiric servants (retainers or herd, yours or others').")] },
                    ] },
                ],
            },
            5: { status: "banned" },
        },
    },
    "blood-plagued": {
        dots: {
            1: { effects: [bonus("+2 dice to Medicine or Occult rolls about the plague.")] },
            2: { effects: [bonus("+2 dice to Investigation and other tests to track active plague victims.")] },
            3: { effects: [bonus("Resolve + Occult (Difficulty 4, adjusted for the area) to find a torpid infected victim.")] },
            4: { effects: [bonus("Immune to the plague. Give blood (a Rouse Check) to add +2 dice to an attempt to make a cure.")] },
            5: { effects: [bonus("A symptomless carrier: infect others by spilling your vitae or feeding it to a vessel (effects set with the ST).")] },
        },
    },
    "anarch-revolt": {
        dots: {
            1: {
                effects: [
                    { kind: "pick", prompt: "Critical ancestor", options: [
                        { label: "Anarch Status (•) and Suspect (Camarilla)", effects: [bg("Status", 1, "Anarch"), flaw("Suspect", 1, "Camarilla")] },
                        { label: "Camarilla Status (•) and Suspect (Anarchs)", effects: [bg("Status", 1, "Camarilla"), flaw("Suspect", 1, "Anarchs")] },
                    ] },
                ],
            },
            2: { effects: [bonus("+2 dice to Social tests to stir up Anarch activism.")] },
            3: { effects: [bg("Mawla", 4, "Anarch comrades"), flaw("Adversary", 1)] },
            // Owner ruling 2026-12-22: allowed as printed. The dots last only while
            // the cause comes first, so staff place them and remove them on a misstep.
            4: {
                effects: [
                    scoped(bg("Status", 2, "while you put the Anarch cause first")),
                    scoped(bg("Herd", 2, "while you put the Anarch cause first")),
                    scoped(bg("Resources", 2, "while you put the Anarch cause first")),
                    bonus("Lost on any misstep until you redeem yourself (staff remove them)."),
                ],
            },
            5: { effects: [bonus("Once per story, +4 dice in a Social conflict against a member of the Camarilla establishment; fail and make good on the threat or lose this.")] },
        },
    },

    // ── Trails of Ash and Bone ────────────────────────────────────────────────
    "ruby-throat": {
        status: "banned",
        houseRule: "Banned: tied to another city (the sheet says it can move to any gambling or crime city).",
        dots: {
            4: { effects: [scoped(bg("Herd", 2, "Atlantic City")), flaw("Adversary", 1), bonus("+2 to existing Resources (max 4).")] },
            5: { effects: [bonus("Until the Johnson game: Status (•••) among Atlantic City Kindred.")] },
        },
    },
    "descendant-of-de-camden": {
        bloodline: true,
        dots: {
            1: { effects: [bg("Status", 2, "in Hecata-controlled domains")] },
            2: { effects: [bonus("+2 dice to investigate a body's cause of injury or death. Nearby wraiths can always talk to you easily.")] },
            3: { effects: [bonus("+2 dice to Persuasion or Intimidation with Ventrue.")] },
            4: { effects: [bonus("Embrace an old corpse, as long as it hasn't rotted beyond recognition.")] },
            5: { effects: [bonus("During day-sleep or torpor your spirit sometimes wanders the Shadowlands; attacked there, you snap back with 1 Superficial Willpower damage.")] },
        },
    },
    "relics-of-the-veil": {
        dots: {
            1: { effects: [bonus("+1 die to Oblivion pools while holding the Torn Shroud. It's delicate: with constant use it dissolves to nothing.")] },
            2: { effects: [bonus("Once, burn the effigy: at next dusk, heal up to 2 extra Aggravated Health damage. After a story, it's back in your haven, untouched by flames.")] },
            3: { effects: [bonus("While wearing the Gaunt Robe, spend 1 Willpower for 2 automatic successes to resist wraith abilities.")] },
            4: { houseRule: NAIL_CAP, effects: [bonus(NAIL_CAP), bonus("Light piercing weapon, +2 damage, stakes a vampire as if made of wood. A Kindred staked with it takes 1 Aggravated Willpower damage each dawn while staked.")] },
            5: { effects: [bonus("Once per story, decode one passage of the Codex: the names of significant wraiths, a particular wraith's fetter, or any Oblivion ritual you choose. If you aren't Hecata, the Necromancers aggressively seek to reclaim it.")] },
        },
    },

    // ── ST review, part 2 (the full review) ───────────────────────────────────
    // The discussion batch was ruled by the owner on 2026-12-22: most dots
    // allowed as printed, a few banned or changed (noted on each).
    amaranthan: {
        dots: {
            1: { effects: [bonus("+3 dice to all relevant rolls when interrogating suspected diablerists.")] },
            2: {
                houseRule: "Changed: SPCs only.",
                effects: [bonus("Once per story, when you catch an SPC diablerist, prove the crime and argue to spare them: they become your Mawla (••) if they survive sentencing, until you feel their debt is paid.")],
            },
            3: { effects: [bonus("Deliver a diablerist's final message or carry out their final wish to erase one Stain.")] },
            4: { effects: [bg("Status", 3, "with Kindred who condemn diablerie"), flaw("Adversary", 1, "one who holds diablerie sacred")] },
            5: { effects: [bonus("When you diablerize a confirmed descendant of Amarantha's diablerist, no automatic Humanity loss; you can still lose Humanity in the contest between souls. All other effects apply.")] },
        },
    },
    "ambrus-maropis": {
        dots: {
            1: { effects: [bonus("+1 die to find shared Kindred hiding places in a city (not in domains opposed to your politics).")] },
            2: { effects: [bonus("Once per story, get one piece of online information about most mortals within 2–20 hours.")] },
            3: { effects: [bg("Mawla", 3, "Ambrus")] },
            4: { effects: [bonus("Once per story, log in for 2 automatic successes on Investigation into anyone's phone or online activity.")] },
            5: {
                effects: [
                    bg("Mask", 2, "first identity"),
                    bg("Mask", 2, "second identity"),
                    merit("Zeroed", 1),
                    bonus("+3 dice to resist online research into you or your mortal-world activities."),
                ],
            },
        },
    },
    anubi: {
        dots: {
            1: { effects: [bonus("Once per story, a silver hand-held weapon or ammunition of your choice.")] },
            2: { effects: [bonus("Once per story, 2 automatic successes on Investigation to locate Lupines in your domain.")] },
            3: { effects: [split(4, ["Haven", "Retainer"], "defense against Lupines")] },
            4: {
                effects: [
                    pick("In the City, In the Woods", [
                        ["War Eternal", [bonus("+2 damage on Firearms and Athletics against Lupines.")]],
                        ["Strange Bedfellows", [bonus("+2 dice to Persuasion with Lupines."), allies(2, "a werewolf")]],
                        ["Most Dangerous Game", [bonus("Once per story, slake 2 Hunger with a sip of werewolf blood, with its usual benefits and drawbacks (Core, p. 376).")]],
                    ]),
                ],
            },
            5: { effects: [bonus("When Lupines are involved, once per story: temporary Mawla (•••) and Allies (••••, Anubi bikers). Help for anything else costs favors or boons.")] },
        },
    },
    ashfinders: {
        dots: {
            1: { effects: [bg("Influence", 2, "a local subculture")] },
            2: { effects: [bonus("−1 damage from spectral claws and other semi-material attacks.")] },
            3: { effects: [bonus("No Rouse Check when you use Ashe (Cults of the Blood Gods, p. 46).")] },
            4: { effects: [bonus("When you learn a new distillation method, carry up to four formulae over to it for free. Ashfinder Blood Alchemy can't carry over.")] },
            5: {
                houseRule: "Changed: the book halves all formula research times.",
                effects: [bonus("Reduces the milestones of projects to learn Thin-Blood Alchemy formulae by the formula's level.")],
            },
        },
    },
    bahari: {
        dots: {
            1: { effects: [bonus("Once per story, +2 dice to Intimidation against Caine-worshipers who know your allegiance.")] },
            2: { effects: [bonus("Once per session, take 1 Aggravated damage to heal 1 Willpower damage (Superficial or Aggravated).")] },
            3: { effects: [bonus("If you diablerize your own childe, +3 dice to the Humanity + Blood Potency pool to absorb their Disciplines.")] },
            4: { effects: [bonus("Once per story, after drinking blood from a uterus, +2 Stamina or Resolve (raising Health or Willpower) until dawn.")] },
            5: {
                effects: [
                    bonus("Keep your bane, but walk in the first hour of daylight and the last hour of dusk, and have sex without Rousing the Blood. You count as having Obvious Predator; Social tests to ostracize or slander you are −1 Diff; anyone using Auspex on you loses Resolve and Willpower equal to half your Resolve (round up) for a scene."),
                ],
            },
        },
    },
    "bankers-of-dunsirn": {
        bloodline: true,
        dots: {
            1: { effects: [bg("Mask", 2), bonus("You must maintain the Mask at least once per story.")] },
            2: { effects: [bonus("Once per story, for one scene, gather information as if you had Contacts equal to your Resources.")] },
            3: { effects: [bonus("+1 die to rolls where you use your own equipment.")] },
            4: { effects: [bg("Resources", 3, "max 5"), bonus("Your whole coterie loses Destitute and buys Resources at 2 XP per dot instead of 3.")] },
            5: {
                effects: [
                    bg("Status", 3, "with the Hecata"),
                    bonus("Once per chronicle, give every Hecata in the chronicle +2 Resources, or strip all their Resources, for one story; stripping them creates a chronicle-long Adversary."),
                ],
            },
        },
    },
    "descendant-of-baron-vollgirre": {
        dots: {
            1: {
                effects: [
                    bonus("Three specialties, each one of grammar, logic, rhetoric, geometry, mathematics, astronomy or music, in Academics, Craft, Etiquette, Performance, Persuasion, Science or Subterfuge. They don't count toward the usual limit and work without Skill dots."),
                    ...[1, 2, 3].map((n) => pick(`Seven Arts specialty ${n} of 3: which Skill (name it grammar, logic, rhetoric, geometry, mathematics, astronomy or music; staff check)`, SEVEN_ARTS_SKILLS.map((skill): [string, LoresheetEffect[]] => [capitalize(skill), [extraSpec(skill)]]))),
                    flaw("Disliked", 1),
                ],
            },
            2: {
                effects: [
                    learns("in-clan", ["protean"], "no Kindred Blood needed", true),
                    amalgamSubstitute("protean", "presence", ["dominate", "blood sorcery"]),
                    requiresPower("protean", 2, "Vicissitude", "your second Protean dot"),
                    staffPowerCheck("protean", "At Protean 4 the dot says to take a power that has Vicissitude as a prerequisite. The creator's Discipline data names no such power, so this is not checked."),
                    flaw("Dark Secret", 1, "Vicissitude; if exposed, the ST swaps it for another Flaw"),
                ],
            },
            3: { effects: [bonus("Deal 3 Health or Willpower damage to a vessel right before or during feeding to slake 1 extra Hunger (not below your Blood Potency minimum, or below 1 unless you drain them).")] },
            4: {
                effects: [
                    bg("Mawla", 5, "a current Sabbat member, another Vollgirre descendant, or a Tzimisce"),
                    pick("Bonding", [
                        ["Bondslave", [flaw("Bondslave", 2)]],
                        ["Bond Junkie", [flaw("Bond Junkie", 1)]],
                        ["Long Bond", [flaw("Long Bond", 1)]],
                        ["Lose any Bonding Merits", [bonus("Lose any Bonding Merits you have.")]],
                    ]),
                ],
            },
            5: { effects: [bonus("Once per story, on a Social pool to intimidate, torture, or influence Sabbat members, Toreador, Tzimisce or Vicissitude users, set one die you just rolled to 10, even a Hunger die.")] },
        },
    },
    beckett: {
        dots: {
            1: { effects: [bonus("+2 dice to Occult tests investigating any vampire's ancestry.")] },
            2: { effects: [bonus("Once per story, when someone tells you a dream, roll Intelligence + Occult (Diff 2): the ST gives you actionable facts equal to 1 + your margin.")] },
            3: { effects: [bonus("Once per session, +2 dice to resist a supernatural coercive power from a vampire of higher Blood Potency.")] },
            4: { effects: [split(6, ["Influence", "Haven", "Herd", "Resources", "Retainer", "Status"], "as long as you obey at least one of the cult's requests per story")] },
            5: { effects: [bonus("Once per story, facing a methuselah or elder, Intelligence + Occult (Diff 4) to get them to truthfully answer one question about their past or bygone Kindred, if it doesn't seriously endanger them.")] },
        },
    },
    "birth-of-the-anarch-free-states": {
        dots: {
            1: { effects: [bonus("+1 die to rally, cajole or manipulate Anarchs. Against anyone who really was in Los Angeles then, Manipulation + Subterfuge (Diff 4) to keep up the lie.")] },
            2: { effects: [bonus("Once per story, ask a contact who was there one question on Anarch politics or Free States history and get an honest answer.")] },
            3: { effects: [bonus("+1 die to all tests involving a revolution against the Camarilla.")] },
            4: BANNED,
            5: BANNED,
        },
    },
    "book-of-nod": BOOK_OF_NOD,
    // The same loresheet printed in Chicago by Night: the review's ruling covers both.
    "the-book-of-nod": BOOK_OF_NOD,
    "cainite-heresy": {
        dots: {
            1: { effects: [bonus("Once per story, the ST gives you one clue about the Heresy's actions or plans, past or present.")] },
            2: { effects: [split(3, [...ALLIES, "Herd", "Mawla", "Retainer"]), bonus("Dark Secret (Heresy) in some domains.")] },
            3: { effects: [bonus("Smell True Faith on a human. If a roll is needed: Resolve + your Cainite Heresy rating.")] },
            4: { effects: [bonus("Once per story, induce a Red Pentecost in a human congregation (they act on their worst natures). Requires a Hunger check; may trigger frenzy in Kindred present.")] },
            5: BANNED,
        },
    },
    "calling-the-family-reunion": {
        dots: {
            1: { effects: [bonus("+2 dice to Persuasion against a Hecata who tries to revive old disagreements.")] },
            2: { effects: [bonus("Counts as Status (•••) with the Hecata when asking for information or small favors.")] },
            3: BANNED,
            4: { effects: [bg("Mawla", 5, "an elder who owes you for a backroom deal"), bonus("They become a potent Adversary if the secret gets out.")] },
            5: BANNED,
        },
    },
    carna: {
        dots: {
            1: { effects: [bonus("+1 die to all Willpower tests around other House Carna members.")] },
            2: { effects: [bonus("When at risk of a Blood Bond, Willpower test (Diff = the vitae's Blood Potency) to ignore it.")] },
            3: { effects: [bonus("Once per story, cast a known ritual without spending Blood. On a messy critical, gain a derangement (paranoia, fear of blood) until the story ends.")] },
            4: { effects: [bonus("Sex with a target, mortal or undead, creates a Blood Bond between them, you and Carna; repeat encounters strengthen it. It gets around the Tremere bane but ends with the story. The server's consent rules apply.")] },
            5: { effects: [bonus("1 automatic success on Occult tests about Gehenna, preventing it, or breaking Bonds. Unbondable while you keep the book and follow it. The Tremere hunt you, and the ST may impose −1 die on Social or Mental tests from paranoia.")] },
        },
    },
    "childe-of-the-revolution": {
        dots: {
            1: { effects: [bonus("+2 dice to Persuasion or Leadership when arguing against the established order.")] },
            2: { effects: [bonus("Once per story, reroll a failed Hunger Frenzy test.")] },
            3: { effects: [bonus("+2 dice to Social tests when you connect with the target through grief, +3 if they also attended.")] },
            4: BANNED,
            5: { effects: [split(5, ["Haven", "Contacts", "Resources"]), bonus("Occasional use of the Halls of Montmartre as a hideout.")] },
        },
    },
    "children-of-tenochtitlan": {
        bloodline: true,
        dots: {
            1: { effects: [bonus("+1 die to any roll to hide, including with Disciplines or Ceremonies.")] },
            2: { effects: [bonus("+2 dice to Oblivion Ceremony rolls to summon, control or destroy ghosts.")] },
            3: { effects: [bonus("Once per story, reroll any Skill roll. Also one free Skill reroll in any scene where you work against another Hecata (+1 success on it against a Harbinger of Skulls).")] },
            4: { effects: [bonus("2 automatic successes on any roll to activate a necromantic Oblivion Ceremony.")] },
            5: { effects: [bg("Status", 2, "with the Hecata"), bonus("Mawla (•••••) in the Hecata leadership, every other story.")] },
        },
    },
    "circulatory-system": {
        dots: {
            1: {
                houseRule: "Changed: the book lets you request specific vessels \"to convey certain abilities\", with no effect spelled out.",
                effects: [bonus("Once per story, request a vessel: slake 2 Hunger without a hunting roll. The blood has at least a Fleeting Resonance of your choice, or meets a specific Ventrue's feeding preference.")],
            },
            2: {
                houseRule: "Changed: the book halves research time for those formulae.",
                effects: [bonus("+1 die to Investigation, Alchemy, Medicine or Science tests to track or test a specific vintage. Reduces the milestone for projects to learn 2- or 3-dot thin-blood Alchemy formulae by the formula's level.")],
            },
            3: { status: "restricted", houseRule: "Needs ST approval.", effects: [bg("Herd", 4, "potent vessels"), bonus("Feed once per week unless you take over the farm.")] },
            4: { effects: [bonus("Access to an armored System van with armed ghoul drivers. Arrange secure travel for Kindred with little effort.")] },
            5: {
                effects: [
                    bonus("+2 dice to discover blood Resonance. Once per story, ask the ST about the most valuable vessel's blood."),
                    split(3, ["Contacts", ...ALLIES, ...HAVEN_MERITS]),
                ],
            },
        },
    },
    cleopatras: {
        dots: {
            1: { effects: [bonus("Once per story, +3 dice to Wits + Insight to learn an SPC's deepest flaw (a critical reveals it). Revealing it earns a long-term Adversary.")] },
            2: { effects: [bonus("Pick an outfit, scent or routine. Once per story while using it, reroll a failed Social roll or fury frenzy test.")] },
            3: { effects: [bonus("During day-sleep your Bane fades and you look as you did in life (wounds still show). Anyone who sees it return knows what you are.")] },
            4: BANNED,
            5: { effects: [bonus("Once per story, in your finest clothes, negate your clan Bane for a session when dealing with other vampires. No effect on mortals.")] },
        },
    },
    "the-cobweb": {
        dots: {
            1: { effects: [bonus("Catch fragments on the Cobweb (orders, calls for aid), but you can't respond.")] },
            2: { effects: [bonus("Talk with nearby Malkavians over the Network in short phrases, images and emotions.")] },
            3: { effects: [bonus("Fuller conversations with Malkavians in your city. Once per story, send the Call (a time and place) to all who can hear; obedience isn't guaranteed.")] },
            4: { effects: [bonus("Once per story, ride your sire's or a childe's senses as an observer only.")] },
            5: { effects: [bonus("Once per story, ask the ST for a secret about another Malkavian, or what the mind in the Cobweb wants you to do.")] },
        },
    },
    "convention-of-thorns": {
        dots: {
            1: { effects: [bonus("Once per story, ask the ST for known information about the Convention. Use old pacts for legal pressure.")] },
            2: { effects: [bonus("Once per chronicle, invoke a never-adopted Tradition in a domain whose rulers may still sympathize.")] },
            3: { status: "banned", houseRule: "The guidelines list this as ••••; this printing has it at •••." },
            4: { effects: [bonus("You (or your sire) have powerful backing to become your clan's next Justicar.")] },
            5: { effects: [bonus("Propose a new Tradition or amendment to the Inner Circle and be heard without prejudgment.")] },
        },
    },
    "criminal-puttanesca": {
        bloodline: true,
        dots: {
            1: { effects: [split(2, [...ALLIES, "Resources"], "reassignable at the start of each story"), bonus("They draw police scrutiny immediately.")] },
            2: { effects: [bonus("+3 dice to convince people not to hurt, endanger or act against you.")] },
            3: { effects: [bonus("Against mortals, +2 dice to intimidate and +1 unarmed damage.")] },
            4: { effects: [bonus("Once per story, gather a brawling gang: local Puttanesca Kindred plus mortals equal to Allies (•••••). 1 automatic success to convince others the beatdown is needed.")] },
            5: {
                effects: [
                    bg("Contacts", 3, "crime"),
                    bg("Influence", 3, "crime"),
                    bg("Resources", 3, "crime"),
                    bonus("Careless upkeep draws the FBI as potent Enemies."),
                ],
            },
        },
    },
    "cult-of-shalim": {
        dots: {
            1: { effects: [bonus("Once per story, +2 dice to Insight or Investigation into the cult or to spot a member.")] },
            2: { effects: [bonus("Speak the cult's phrase to a member for +2 dice on Persuasion to get their help. Saying it to outsiders may expose you.")] },
            3: { effects: [bonus("In any church or temple, ignore Impairment penalties.")] },
            4: { effects: [bonus("After a successful Insight roll, the ST reveals the target's foremost ambition; once per scene, reroll failed dice on a Persuasion roll against them. Manipulation + Persuasion vs. Composure + Insight plunges them into despair for 1 Aggravated Willpower damage; a total failure turns them against you.")] },
            5: {
                effects: [
                    bg("Herd", 2, "a religious community"),
                    bg("Influence", 3, "a religious community"),
                    flaw("Dark Secret", 1, "the Cult of Shalim"),
                    bonus("Automatically pass Composure rolls to hide your membership."),
                ],
            },
        },
    },
    cultivar: { status: "banned", houseRule: OTHER_CITY },
    "descendant-of-dracula": {
        dots: {
            1: { effects: [bonus("Once per story, +1 die to all Physical tests for a scene.")] },
            2: { effects: [bonus("Once per story, bury yourself (Earth Meld or a shovel) to heal all Aggravated Willpower or Physical damage over 48 hours.")] },
            // "A free specialty": outside the usual limit, like Count Jocalo 2 (owner ruling 2026-12-21).
            3: { effects: [extraSpec("persuasion"), bonus("+1 die to all seduction or charm tests. The specialty doesn't count toward the usual limit.")] },
            4: { effects: [bonus("Once per story, use any power you don't know, at or below your current level in a Discipline you have.")] },
            5: BANNED,
        },
    },
    eletria: { status: "banned", houseRule: OTHER_CITY },
    "the-eternal-arena": {
        dots: {
            // The catalogue had Beckett's dot 1 here; Champion's Aura is the text
            // the owner supplied on 2026-12-22 (see formerNames in Loresheets.ts).
            1: {
                effects: [bonus("Once per story, +2 dice to Intimidation tests against vampires for a scene, if they know your reputation (or you make them aware of it).")],
            },
            2: { effects: [bonus("Once per story, goad a target into fighting only you for the rest of the scene. If that would put them in lethal danger, first beat them on Charisma + Brawl vs. Composure + Insight.")] },
            3: { effects: [bonus("Once per session in a physical conflict, Intelligence + Awareness (Diff 3) before attacking: +2 dice on your next physical attack.")] },
            4: { effects: [bonus("Once per session, when you lead a group through a Brawl or Melee fight, +4 dice on Leadership tests.")] },
            5: { effects: [bonus("Once per story, survive Final Death from violence if you can plausibly describe how (ST decides). Heals only what's needed to survive.")] },
        },
    },
    "la-famiglia-giovanni": {
        bloodline: true,
        dots: {
            1: { effects: [bonus("Once per session, ask another Giovanni a direct question for a straight answer, then answer one of theirs. Once per story, a favor from mortal family as Allies (•••).")] },
            2: { effects: [bonus("Once per session, +1 automatic success on a Social roll against another Hecata, ghoul or retainer.")] },
            3: { effects: [split(4, ["Resources", "Retainer"]), bonus("Family elders can take these dots back at any time.")] },
            4: {
                houseRule: "Cults of the Blood Gods rates the spectre Effectiveness ••••.",
                effects: [bonus("A spectre Ally (Core spectre stats, p. 377) that wants to devour your soul. Summon once per session; it arrives within 10 hours.")],
            },
            5: { effects: [bg("Status", 5, "among the Hecata"), bonus("A private audience with the Capuchin every few stories.")] },
        },
    },
    "fires-and-floods": { status: "banned", houseRule: OTHER_CITY },
    "first-inquisition": {
        dots: {
            1: { effects: [bonus("Once per story, ask the ST for one piece of information on the original Inquisition.")] },
            2: { effects: [bonus("Once per story, ask the ST for the name of a descendant of an Inquisition collaborator in your domain, if there is one.")] },
            3: { effects: [bonus("Contacts (••••): the Sect of St. James's abbé, reachable once per story.")] },
            4: { effects: [bonus("A Contact in the Second Inquisition or local archdiocese. Pump them for information or feed them disinformation.")] },
            5: { effects: [bonus("Once per story, anyone hiding at a certain site in your domain makes the Second Inquisition call off its search.")] },
        },
    },
    firstlight: {
        dots: {
            1: { effects: [bonus("+1 die to avoid being tailed or overheard.")] },
            2: { effects: [bonus("You know where FIRSTLIGHT's nearest base is.")] },
            3: { effects: [bonus("Once per story, ask the ST for one piece of FIRSTLIGHT's intel on you or a coterie-mate.")] },
            4: { effects: [bonus("You're erased from their records. +3 dice to Larceny, Stealth or Survival against FIRSTLIGHT operations.")] },
            5: { effects: [bonus("A mole who warns you when they come for you and, once per story, commits minor sabotage on your orders.")] },
        },
    },
    "flesh-eaters": {
        bloodline: true,
        dots: {
            1: {
                houseRule: "Cults of the Blood Gods: slakes 1 Hunger per point of damage dealt.",
                effects: [bonus("Eat flesh instead of drinking blood: biting a mortal for Aggravated damage counts as feeding. Fresh corpses work too.")],
            },
            2: { effects: [bonus("Without Obfuscate, gain a free Cloak of Shadows that works only against ghosts and spirits. With Obfuscate, all your Obfuscate powers also work against them.")] },
            3: { effects: [bonus("With at least a night to plan a deliberate murder, +1 success on every roll in that murder scene. Someone with Send a Murderer cancels it.")] },
            4: { effects: [bonus("+2 dice to study murder scenes or track killers."), split(3, ["Contacts", "Status"], "Contacts among police or Kindred investigators, and Status")] },
            5: { effects: [bonus("No called-shot penalty on bite attacks, +1 success on all Intimidation rolls, and bite damage 3.")] },
        },
    },
    "gehenna-cults": {
        dots: {
            1: { effects: [bonus("Once per session, when you start investigating a blood cult you haven't used this on, the ST gives you one free clue to find it or its plans.")] },
            2: { effects: [bonus("Status (•••) with the Camarilla or the Anarchs while investigating or persecuting a cult for them.")] },
            3: { effects: [bonus("Once per session, when you discuss a vampire's faith or watch them practice it, the ST tells you its main doctrines, Convictions or code.")] },
            4: { effects: [bonus("Once per story, for a scene, cult members dealing with you lose the benefit of their cult Status. If they can't beat you in a conflict, they lose it for the rest of the story.")] },
            5: { effects: [bonus("Once you've studied a blood cult's practices or texts, learn its Rituals or other powers without a teacher, still paying XP as normal.")] },
        },
    },
    golconda: {
        dots: {
            1: { effects: [bonus("Once per story, ask the ST whether an action would jeopardize pursuing Golconda.")] },
            2: { effects: [bonus("Once per story, +3 dice to a Social test about the nature of Golconda.")] },
            3: { effects: [bonus("After you willingly frenzy, automatically succeed on your next frenzy test.")] },
            4: { effects: [bonus("Once per session, lower Hunger by 1 (not below 1) without feeding.")] },
            5: { effects: [bonus("Once per story, walk in full daylight unharmed. The next night, you wake in a hunger frenzy.")] },
        },
    },
    "the-gorgons": {
        bloodline: true,
        dots: {
            1: { effects: [bonus("Once per story, infect mortal prey: 1 Aggravated Health damage per night for three nights. No effect on vampires.")] },
            2: { effects: [bonus("+2 dice to Block when protecting someone else.")] },
            3: { effects: [bonus("Once per story, bite a mortal: −2 dice (−3 with a Dyscrasia) to everything that doesn't feed their current resonance, until night's end or their resonance changes.")] },
            4: { effects: [bonus("Once per session, turn a messy critical in combat into a regular critical.")] },
            5: { effects: [bonus("Once per session, after you win an Intimidation or conflict roll, those who lost can't act on the next conflict turn. Outside combat, they can't move for a scene unless they spend 1 Willpower.")] },
        },
    },
    "grudge-masters": {
        bloodline: true,
        dots: {
            1: { effects: [bonus("Once per story, +3 dice to a Social roll when you invoke the Milliner name.")] },
            2: { effects: [bonus("Once per story, borrow from a Milliner SPC: Resources 5 for the rest of the story, but you owe them a favor (set by the ST) due before the story ends.")] },
            3: { effects: [bonus("When an SPC slights you or beats you on a roll, start a revenge Project: its Launch Roll automatically succeeds and you get +2 dice to Goal Rolls. You can hold as many as your Composure.")] },
            4: { effects: [bonus("Once per story, spend 1 Willpower to declare that an SPC in the scene secretly owes you a favor, due by the end of the story (ST decides).")] },
            5: { effects: [bonus("Pick a Second Inquisition faction. Once per story, when it acts against you, redirect the action onto any enemy Kindred SPC. If they survive, they know it was you.")] },
        },
    },
    "harbingers-of-ashur": {
        bloodline: true,
        dots: {
            1: {
                houseRule: "Cults of the Blood Gods: the Conviction lasts only until the corpse decays beyond recognition.",
                effects: [bonus("When a Touchstone dies, study the corpse to pass their Conviction to another mortal as if they died peacefully (+1 die to the Humanity test if they did). If anyone else disturbs the corpse, test fury frenzy (Diff 3).")],
            },
            2: { effects: [bonus("Counts as Influence (••••) when covering up a death.")] },
            3: { effects: [bonus("+3 dice to Social rolls against Harbingers, +2 against other Hecata.")] },
            4: { effects: [bonus("You're a wraith in a vampire's body. Learn Oblivion Ceremonies without a teacher (half time with one). −2 dice to resist effects that target ghosts; +2 dice to resist control of your body, such as Dominate.")] },
            5: { effects: [bonus("No Stains for any action taken in pursuit of killing a Hecata Kindred or anyone who serves the Hecata.")] },
        },
    },
    "descendant-of-hardestadt": {
        dots: {
            1: { effects: [bonus("Your voice carries over any noise and draws attention.")] },
            2: { effects: [bonus("Once per story, no dice penalty for sending others into danger.")] },
            3: { effects: [bg("Status", 3, "with Ventrue")] },
            4: { effects: [bonus("Once per chronicle, contact one of the Camarilla's founders. Whether they answer depends on how important your request is.")] },
            5: BANNED,
        },
    },
    "descendant-of-helena": {
        dots: {
            1: { effects: [bonus("Once per story, drop Helena's name for +1 Status with Toreador or anyone who knows of her.")] },
            2: { effects: [bonus("Choose Craft, Etiquette or Performance. Raising it costs half XP (round down).")] },
            3: { effects: [bonus("Once per story, throw a party: +2 Status and/or Influence with the invited group while it lasts.")] },
            4: { effects: [bonus("+2 dice to avoid blame for your actions.")] },
            5: {
                houseRule: ONE_PER_SERVER,
                effects: [
                    split(4, ["Resources", "Fame", "Status"], "from the franchise"),
                    bonus("While your Succubus Club franchise stays open, your coterie Domain's Chasse rises by 2 (staff apply it)."),
                    bonus(ONE_PER_SERVER),
                ],
            },
        },
    },
    "high-clan": {
        dots: {
            1: { effects: [bonus("Once per session, reroll one die when demanding deference from a non-titled vampire in your domain.")] },
            2: { effects: [bg("Mawla", 3, "bullied Low Clan vampires"), bonus("+3 dice to Intimidation or Leadership against them. On a total failure, compensate them or they turn on you.")] },
            3: { effects: [bonus("Once per chronicle, raise one Low Clan to High Clan in your city. Until then, +1 die to Social tests against Low Clan Kindred when you hint at it.")] },
            4: { effects: [bonus("+1 die to Leadership with High Clan vampires who know your lineage. Once per story, High Clan vampires defer to you in a vote or for a position, unless there's a personal grievance.")] },
            5: { effects: [bonus("Once per session, spend 1 Willpower to ignore your clan bane.")] },
        },
    },
    "voerman-twins": {
        dots: {
            1: { effects: [bonus("Skip the line, best seats. Hunt at the Asylum once or twice per session (Diff 2).")] },
            2: { effects: [bonus("The sisters send you on missions and repay any boons they owe.")] },
            3: { effects: [scoped(bg("Mawla", 4, "Jeanette, for Malkavian and Anarch dealings only")), bonus("Use any Asylum's day chamber, host parties there, ask favors.")] },
            4: { effects: [bg("Mawla", 3, "Therese"), bonus("She speaks up for you wherever there's an Asylum and can teach business and finance.")] },
            5: { effects: [split(4, ["Haven", "Herd", "Resources", "Domain"], "while your franchised Asylum is open; Domain means its Chasse; can be moved over time")] },
        },
    },
    juggler: { status: "banned", houseRule: OTHER_CITY },
    "descendant-of-karl-schrekt": {
        dots: {
            1: { effects: [bonus("Once per story, ask the ST for information on House Tremere before its fall.")] },
            2: { effects: [bonus("With ST agreement, +2 dice to resist being swayed from Schrekt's goals.")] },
            3: { effects: [bonus("Once per story, cast one of your rituals in five minutes.")] },
            4: { effects: [allies(4, "a hunted mage, werewolf, wraith, changeling or stranger"), bonus("Once per story, they come within 1–10 hours when called.")] },
            5: { effects: [bg("Library", 3), bonus("Three Occult specialties on supernatural creatures. Once per story, ask the ST a simple question about such creatures.")] },
        },
    },
    "descendant-of-kerwiya": {
        houseRule: "Source to confirm: the creator lists Succubus Club, but no page is recorded.",
        dots: {
            1: { effects: [learns("out-of-clan", ["obfuscate"], "no other Kindred's Blood needed; still out-of-clan XP", true)] },
            2: { effects: [bonus("A specialty in Politics, Insight and Subterfuge for use against vampires (or the first dot if you have none). You can't take specialties in mortal politics or social customs.")] },
            3: {
                houseRule: "Changed: SPCs only.",
                effects: [bonus("Once per story, ask the ST yes or no: does this decision about an SPC raise your danger in Kindred politics? Ask again if the answer isn't clear.")],
            },
            4: BANNED,
            5: { effects: [bonus("When rolling Insight, Subterfuge or Politics, set any one die to 10 after rolling.")] },
        },
    },
    "kevin-jackson": { status: "banned", houseRule: OTHER_CITY },
    "kindred-iconography": {
        dots: {
            1: { effects: [bonus("+2 dice to relevant Academics rolls.")] },
            2: { effects: [bonus("+3 dice to Streetwise for local information from graffiti, flyers or art.")] },
            3: { effects: [bonus("+2 dice to Social rolls when wearing your clan's or affiliation's imagery.")] },
            4: { effects: [bonus("+3 dice to Craft rolls on art involving Kindred iconography.")] },
            5: { effects: [bonus("Once per story, an outfit you design gives someone +2 Status for the session, or your critique costs someone 1 Status for the session.")] },
        },
    },
    "kindred-social-media-influencer": {
        dots: {
            1: { effects: [bonus("Once per chapter, crowdsource a problem: roll 2 dice in a Skill you lack, or +2 automatic successes where you have some skill. Needs time to consult followers.")] },
            2: { effects: [bg("Influence", 2, "your field"), bonus("Once per story, +1 temporary Resources from writing an article or hosting a small video chat.")] },
            3: { effects: [bg("Resources", 2), bonus("Once per story, hold a small meetup and feed on an attendee: Herd (•).")] },
            4: { effects: [bg("Fame", 2), allies(2, "fans"), bg("Contacts", 2, "at a sponsor")] },
            5: { effects: [bg("Fame", 3), bg("Resources", 3), bonus("If elders or FIRSTLIGHT learn what you are, punishment is swift and deadly.")] },
        },
    },
    "student-of-kirin-taunk": {
        dots: {
            1: { effects: [bonus("All formula distillation times are halved.")] },
            2: { effects: [bonus("Once per session (ST discretion), use your Thin-Blood Alchemy rating in place of any lower Social Skill.")] },
            3: { effects: [bonus("One formula of any level at no XP cost (staff add it); usable once your Thin-Blood Alchemy reaches its level. +2 dice to its Distillation.")] },
            4: { effects: [bg("Status", 2, "Camarilla"), bg("Status", 2, "Anarch")] },
            5: { effects: [bg("Mawla", 5, "your patron, chosen by the ST"), bonus("Each story, pick three formulae you know; if your patron approves of you, +2 dice to each one's Distillation.")] },
        },
    },
    "the-labyrinth": { status: "banned", houseRule: OTHER_CITY },
    "little-siblings": {
        bloodline: true,
        dots: {
            1: { effects: [bonus("Anyone trying to intimidate or manipulate you takes −1 die (stacks with other penalties).")] },
            2: { effects: [bonus("+3 dice to command a wraith after you damage its fetter, loved ones or ectoplasmic form.")] },
            3: { effects: [bonus("−1 Diff on Oblivion Ceremonies.")] },
            4: {
                houseRule: "Children of the Blood: heals Willpower damage equal to the ghost's current Willpower.",
                effects: [bonus("Bite the fetter of a ghost you command hard enough to damage it. Drinking what bleeds out heals 1 level of Willpower damage (Superficial or Aggravated).")],
            },
            5: { effects: [bonus("Your attacks on ghosts always deal Aggravated damage, even outside the Shadowlands, and you can hit them while they're intangible.")] },
        },
    },
    "descendant-of-lodin": { status: "banned", houseRule: OTHER_CITY },
    "lost-secrets-milwaukee-chantry": { status: "banned", houseRule: OTHER_CITY },
    "low-clan": {
        dots: {
            1: { effects: [bonus("Once per story, shrug off verbal barbs for a scene without a test.")] },
            2: { effects: [bonus("Once per story, 1 automatic success when you use your clan bane in an action.")] },
            3: { effects: [split(3, ["Mawla", "Status"], "with other Low Clans in the domain")] },
            4: {
                effects: [
                    bonus("Buy one Low Clan's Discipline at in-clan XP cost (Starting XP prices it)."),
                    // Which one is the player's choice (#480). The options are every Low Clan
                    // Discipline in this order; the creator greys out those the character can't
                    // use (their own clan's, ones another dot already prices in-clan), and
                    // pricing ignores a pick that isn't eligible. Never reorder: a saved
                    // choice is the option's index.
                    pick(TRADE_AMONG_EQUALS_PROMPT, TRADE_AMONG_EQUALS_DISCIPLINES.map((d): [string, LoresheetEffect[]] => [tradeLabel(d), []])),
                ],
            },
            5: { effects: [bonus("+1 die to Projects undermining High Clans in your domain. Once per chronicle, sacrifice up to 10 of your Background dots to bring down that many High Clan Kindred in a coup.")] },
        },
    },
    "lupine-expert": {
        dots: {
            1: { effects: [bonus("Once per session, +3 dice to a Mental test to pursue Lupines.")] },
            2: { effects: [bonus("In Teamwork against Lupines, every character can always add one die, whatever Skill the test uses.")] },
            3: { effects: [bonus("Shifted Lupines' claws and teeth hit you less hard: they \"only have a −2 damage modifier\".")] },
            4: { effects: [bonus("Once per story, show a werewolf your trophy and choose: it flees, or it fights only you. Shown again in the same story, the ST chooses.")] },
            5: { effects: [bonus("+2 dice to Social tests to reconcile or unite vampires and werewolves. Once per chronicle, with enough effort, get a city's Kindred and Lupines to work together on one task, no roll.")] },
        },
    },
    "machinations-of-saulot": {
        dots: {
            1: { effects: [bonus("Once per session, ask the ST whether an event or place shows signs of Salubri or Tremere influence.")] },
            2: { effects: [bonus("Once per session, +2 dice to resist Auspex, Blood Sorcery, Dominate or Oblivion powers.")] },
            3: { effects: [bonus("Once per story, after watching a Kindred act, ask the ST why they did it.")] },
            4: { effects: [bonus("Once per story, summon your sire, a childe, or anyone who has tasted your Blood as with Presence's Summon, using Auspex or Dominate instead. Once per story, you can also ignore such a summons.")] },
            5: {
                effects: [
                    learns("in-clan", ["blood sorcery", "fortitude"], "as if clan Disciplines"),
                    bonus("You suffer both the Salubri and Tremere Banes and Compulsions (staff apply them)."),
                ],
            },
        },
    },
    "mark-decker": { status: "banned", houseRule: OTHER_CITY },
    maxwell: { status: "banned", houseRule: OTHER_CITY },
    meneleans: {
        dots: {
            1: { effects: [bonus("Once per session, reroll up to 3 dice on a Social roll involving mortals, without spending Willpower.")] },
            2: { effects: [bonus("Once per session in a social or physical conflict, +2 dice to resolve it diplomatically. If one of your allies then breaks the terms, roll to resist fury frenzy.")] },
            3: { effects: [bonus("Once per story, when you chastise or humiliate someone above you, add your Status as bonus dice to sway them or turn the crowd. Likely earns an Adversary as powerful as the target.")] },
            4: { effects: [bg("Mask", 2, "an almost mortal life"), split(2, ["Contacts", "Resources", "Influence"]), bonus("Mortal family and friends bring security risks.")] },
            5: { effects: [merit("Unbondable", 5), bonus("Feeding a thrall one Rouse Check of your vitae breaks their Bond. You can't create Blood Bonds.")] },
        },
    },
    "milwaukee-null-zone": { status: "banned", houseRule: OTHER_CITY },
    modius: { status: "banned", houseRule: OTHER_CITY },
    "descendant-of-montano": {
        dots: {
            1: { effects: [bonus("Once per story, write to Montano for one piece of information about the Camarilla or Clan Lasombra. He replies with the truth or with clues to it.")] },
            2: { effects: [bg("Status", 2, "with Lasombra, recognized in every sect")] },
            3: { effects: [bonus("Once per story, use an Oblivion power you don't know at or below your current level.")] },
            4: { effects: [bonus("Your Camarilla Status with non-Lasombra holds anywhere in your home country, even without a local position.")] },
            5: { effects: [bonus("Remorse rolls never use fewer than 2 dice.")] },
        },
    },
    "nasyon-san-an": {
        bloodline: true,
        dots: {
            1: { effects: [bonus("Examine a mortal corpse to learn its cause of death at once. You can roll even if it's supernaturally hidden.")] },
            2: {
                houseRule: "Cults of the Blood Gods: each takes a penalty equal to their own Bane Severity (min 1).",
                effects: [bonus("Accept a freely given gift and you and the giver take −3 dice on actions against each other for the rest of the night.")],
            },
            3: { effects: [bonus("Once a night, eat, drink, smoke or have sex like a human, with no Humanity penalty or Hunger effect. It looks convincingly human.")] },
            4: { effects: [bonus("Once per story, a favor from a Ministry friend worth 3 dots of Allies, Influence or Resources.")] },
            5: { effects: [bg("Mawla", 5, "the Bloody Doctor, helping in cryptic ways, until you accept the role")] },
        },
    },
    "nathaniel-bordruff": { status: "banned", houseRule: OTHER_CITY },
    "one-true-way": {
        dots: {
            1: { effects: [bonus("When you speak with genuine empathy, −1 Diff on rolls to get a vampire to tell the truth.")] },
            2: { effects: [bonus("Once per story, +2 dice to one roll that acts on a secret.")] },
            3: { effects: [bonus("On a messy critical or bestial failure, ask your Beast one question about the situation. The ST answers truthfully, in its voice.")] },
            4: { effects: [bonus("Once per story, spend 1 Willpower to frenzy at once and Ride the Wave (Core, p. 219).")] },
            5: { effects: [bonus("Once per story, whatever you do in frenzy costs at most 1 Stain; Convictions can't reduce it further.")] },
        },
    },
    "order-of-repentants": {
        houseRule: "Your backstory must include losing and regaining Humanity.",
        dots: {
            1: { effects: [bg("Mawla", 3, "from the Order"), bonus("They help once per story and may interfere if you stray.")] },
            2: { effects: [bonus("Once per session, +2 dice to an Insight or Persuasion test.")] },
            3: { effects: [bonus("+1 die to resist frenzy. That night you must punish yourself for 1 Aggravated damage, or automatically fail your next frenzy test.")] },
            4: { effects: [bonus("Once per story, reroll a bestial failure without spending Willpower.")] },
            5: { effects: [bonus("Once per story, reroll a failed Remorse test, or let another player reroll theirs.")] },
        },
    },
    "the-painted-lady": { status: "banned", houseRule: OTHER_CITY },
    "promise-of-1528": {
        dots: {
            1: { effects: [bonus("+2 dice to Persuasion in legal disputes with Camarilla or Hecata Kindred.")] },
            2: BANNED,
            3: { effects: [bonus("Once per story, your faction (Camarilla court or local Hecata) gives you an audience; 2 automatic successes on rolls using your knowledge there.")] },
            4: { effects: [bonus("Once per story, +3 dice to a roll where memory of the Promise helps.")] },
            5: BANNED,
        },
    },
    "the-red-lady": {
        // Owner ruling 2026-12-22: banned, tied to Prague.
        status: "banned",
        houseRule: OTHER_CITY,
        dots: {
            1: { effects: [bonus("A contact who can get you into her parties.")] },
            2: { effects: [bonus("+1 die to Charisma tests around her or her partygoers.")] },
            3: { effects: [bonus("Mawla (••), Herd (•) and Resources (•), only while you keep her favor.")] },
            4: { effects: [bonus("Once per story, she attends one of your gatherings and grants a favor; you also gain +1 Status (Camarilla) when she does.")] },
            5: { effects: [bonus("Once per story, she cleanses your Blood and aura of all evidence of diablerie.")] },
        },
    },
    "revenant-family-ducheski": {
        houseRule: "Cap: two Tremere at a time.",
        anyDot: [{ kind: "background", name: "Retainer", level: 1, note: "a Weak Mortal revenant with Auspex 1 and Blood Sorcery 1" }],
        dots: {
            1: { effects: [bonus("Feeding from your revenant ignores your Blood Potency's slake penalty for humans and never risks a Blood Bond. They're still harmed.")] },
            2: { effects: [bonus("Choose two of Academics, Investigation and Occult: +1 die on any test using a specialty in them.")] },
            3: {
                houseRule: "Changed: the book lets you learn the Ritual in half the usual time.",
                effects: [bg("Retainer", 2, "3–5 revenants; with the any-dot Retainer •, Retainer ••• on the roster"), bonus("Once per story, cut the milestone to learn a Ritual by half the Ritual's level.")],
            },
            4: { effects: [bonus("With your revenant's help, −1 Diff to activate a known Ritual; +1 die for every two extra assistants after the first.")] },
            5: { effects: [bonus("A one-of-a-kind device: a Skill specialty giving +3 dice when you use it. Your revenants can repair it if they have the parts.")] },
        },
    },
    rudi: {
        dots: {
            1: { effects: [bonus("Once per story, reroll one Skill test when acting against or decrying the establishment.")] },
            2: { effects: [bonus("You sense when any coterie member's Touchstone is threatened.")] },
            3: { effects: [bonus("+1 die to Social tests with Gangrel. Charisma + Politics (ST sets Diff) to arrange Gangrel–Camarilla meetings.")] },
            4: { effects: [bg("Mawla", 3, "the Bear Pack"), bonus("Once per story, you and the pack get 1 automatic success to rouse Anarchs and disenfranchised mortals against the establishment.")] },
            5: { effects: [split(6, [...ALLIES, "Influence", "Contacts"]), bonus("Rudi's Army can be directed, never controlled.")] },
        },
    },
    "sect-war-veteran": {
        dots: {
            1: { effects: [bonus("Once per story, ask the ST for information about the sect war in your domain.")] },
            2: { effects: [split(3, ["Status", "Mawla"]), bonus("A hero to your sect, a war criminal to the other.")] },
            3: { effects: [bonus("Once per story, use the legend of your trophy kill to bypass a contest where it would help. The ST can always send enemies after you for it.")] },
            4: { effects: [bonus("+2 to your Domain's Portillon. +2 dice to relevant Streetwise, Larceny and Stealth in two neighboring domains.")] },
            5: { effects: [bonus("+2 dice to all Social tests to inflame sectarian tension.")] },
        },
    },
    "servitor-of-irad": {
        dots: {
            1: { effects: [bonus("+1 die to lie to other Kindred.")] },
            2: { effects: [bonus("Once per story, +3 dice to a roll that's integral to the cult's plans.")] },
            3: { effects: [bonus("An extra Conviction tied to your infiltration goals; cult membership acts as its Touchstone. It changes if you infiltrate a new group.")] },
            4: { effects: [bonus("Once per story, ignore your clan bane.")] },
            5: { effects: [bonus("Once per story, an attack that deals Aggravated damage to a vampire deals +2 damage, and you don't roll to resist frenzy if it involves fire.")] },
        },
    },
    "society-of-st-leopold": {
        dots: {
            1: { effects: [bonus("Once per story, ask the ST for a known fact about the Society.")] },
            2: { effects: [bg("Contacts", 2, "the local church")] },
            3: { effects: [bonus("+2 dice to Academics and Occult about your religious district. Once per story, a hiding place on church property (Haven •).")] },
            4: {
                effects: [
                    scoped(bg("Influence", 3, "the diocese, for dealing with the Society")),
                    bg("Haven", 2, "on church property"),
                    flaw("Infamy", 1),
                    bonus("You know the local Society's members and meetings."),
                ],
            },
            5: { effects: [bonus("Once per story, ask the ST for one true fact about the Society's current activities.")] },
        },
    },
    "starfall-ranch": {
        dots: {
            1: { effects: [bonus("Once per session, use 2 dots in a Skill you lack for one roll, or ask the ST for one fact about an SPC.")] },
            2: { effects: [bonus("+3 dice to the Launch roll of Projects started at Starfall Ranch.")] },
            3: { effects: [bonus("Once per story, swap one of your Skill ratings for another One Moon cultist's (PC or SPC) for the rest of the story.")] },
            4: { effects: [bg("Mawla", 4, "Dr. Starr"), bonus("Once per story, Marta answers one relevant question truthfully through him.")] },
            5: { effects: [bonus("Once, when you meet Final Death, become another One Moon cultist SPC instead (staff run the swap): keep your Skills, Advantages, Flaws and out-of-clan Disciplines; redistribute your Attributes and in-clan Disciplines.")] },
        },
    },
    talley: { status: "banned", houseRule: OTHER_CITY },
    "tegyrius-the-vizier": {
        dots: {
            1: { effects: [bonus("+2 dice to Intimidation or Persuasion when mediating between two opposing sides.")] },
            2: { effects: [bg("Haven", 2, "a Banu Haqim library from Alamut"), bg("Library", 2), flaw("Adversary", 2, "one of Ur-Shulgi's Shepherds wants the library")] },
            3: { effects: [bonus("+3 dice to Social tests against Banu Haqim of your sect, +2 against those of another sect.")] },
            4: { effects: [learns("in-clan", ["auspex"], "as if one of your clan Disciplines")] },
            5: { effects: [bonus("Once per chronicle, Mawla (•••••): Tegyrius, short of breaking the Camarilla–Ashirra alliance.")] },
        },
    },
    "child-of-the-angel-michael": {
        dots: {
            1: { effects: [split(2, ["Contacts", "Fame", "Herd", "Influence"]), bonus("Your followers verge on fanatical and dangerous.")] },
            2: { effects: [merit("Stunning", 4, "if you have Beautiful, this replaces it and what you paid for Beautiful counts toward it"), bonus("Hard to disguise; witnesses remember your face.")] },
            3: {
                effects: [
                    bonus("+2 dice to score drugs, find a partner or get invited to a party."),
                    pick("Hedonistic Pleasure", [
                        ["Fame (••)", [bg("Fame", 2)]],
                        ["Status (••)", [bg("Status", 2)]],
                    ]),
                ],
            },
            4: { effects: [bonus("Once per story, use all of one cult member's relevant Backgrounds as your own.")] },
            5: { effects: [bonus("Once per story, spend 1 Willpower to remove a Stain from another vampire after at least an hour of sex, drugs or another hedonistic activity together. The server's consent rules apply.")] },
        },
    },
    "descendant-of-the-ankou": {
        dots: {
            1: {
                effects: [
                    bonus("Three different specialties from Brawl (fangs), Melee (blades), Occult (blood) and Science (hematology). They don't count toward the usual limit and work without Skill dots."),
                    pick(
                        "Bleed Them Dry: which specialty to leave out",
                        ANKOU_SPECIALTIES.map(([skill, name], omit): [string, LoresheetEffect[]] => [
                            `Leave out ${capitalize(skill)} (${name})`,
                            ANKOU_SPECIALTIES.filter((_, i) => i !== omit).map(([s2, n2]) => extraSpec(s2, n2)),
                        ])
                    ),
                    flaw("Creepy", 1, "every haven you occupy"),
                ],
            },
            2: {
                effects: [
                    learns("in-clan", ["oblivion"], "no Kindred Blood needed", true),
                    staffPowerCheck("oblivion", "The first Oblivion power must relate to perception or gaining information (the book names Oblivion's Sight, Fatal Prediction and Shadow Perspective), with two such powers by the third dot and three by the fifth. The creator's Discipline data does not say which powers qualify, so this is not checked."),
                    bonus("When you learn your first Oblivion dot, take a 1-dot Folkloric Bane or Folkloric Block Flaw (staff add it then)."),
                ],
            },
            3: { effects: [bonus("+2 dice to Auspex pools, or to Occult pools for information Rituals or Ceremonies, if you spill two extra Rouse Checks' worth of human blood or kill an animal. That blood can't slake Hunger. Blood Surge still works.")] },
            4: { effects: [bonus("A fine focus object tied to one chosen Skill. Once per session using it with that Skill, change one Hunger die showing 1 or 10 to a failure. If it's lost, no replacement until the next story.")] },
            5: { effects: [bonus("At the start of each story, gain 2 temporary dots of Contacts, Influence or Resources, or a minor boon from a local Kindred usable once that story.")] },
        },
    },
    "theo-bell": {
        dots: {
            1: { effects: [allies(3, "rebel mortals"), bonus("They do one dangerous task without you, then disband until the next story.")] },
            2: { effects: [bonus("2 automatic successes on Investigation about vampires who defected to the Anarchs.")] },
            3: { effects: [bonus("You can get word to Theo. Whether he answers, and what it does, is up to the ST.")] },
            4: { effects: [bg("Mawla", 5, "Theo, with many drawbacks")] },
            5: { effects: [split(5, ["Contacts", "Haven", "Mawla", "Retainer"], "a small loyal Brujah following, until they rebel; Haven means safe houses")] },
        },
    },
    "the-trinity": {
        dots: {
            1: { effects: [bonus("Once per story, ask the ST a question about Constantinople's past and get an accurate answer.")] },
            2: { effects: [bonus("+2 dice to Politics tests about domain government. Once per story, calm any court debate.")] },
            3: { effects: [bonus("+1 die to Insight to gauge another's Beast. Once per story, spend 1 Willpower to let another vampire reroll up to 3 dice resisting frenzy.")] },
            4: { effects: [scoped(bg("Mawla", 5, "the Dracon, for spiritual and Discipline matters"))] },
            5: { effects: [bonus("Once per story, remove up to 5 Stains earned pursuing the New Trinity before a Remorse test.")] },
        },
    },
    "the-vanderbilt-ventrue": {
        dots: {
            1: { status: "banned", houseRule: "Characters can still be related to the Vanderbilts; the ability was written for tables and SPCs, not play-by-post." },
            2: {
                houseRule: "Changed: the book gives any temporary Retainer (investigator, lawyer, bodyguard), with no rating cap.",
                effects: [bg("Resources", 1), bonus("Spend 1 Willpower for a temporary mortal Retainer (••) for the story.")],
            },
            3: { effects: [bonus("+1 die to Social tests with high society, mortal or Kindred. +1 die to gauge anyone's intentions.")] },
            4: BANNED,
            5: { effects: [bonus("Sacrifice a mortal of great promise (rare Dyscrasia): +2 successes on tests involving finance, financial crime or its investigation for one story, but −1 die on any test where failure means Final Death. Renew each story.")] },
        },
    },
    "descendant-of-vasantasena": {
        dots: {
            1: { effects: [bonus("Once per session in a chaotic situation, reroll one die without spending Willpower.")] },
            2: { effects: [bonus("Once per story, counsel others in chaos. If they listen, each may reroll one dice pool later in the same situation.")] },
            3: { effects: [bonus("Once per story, Resolve + Awareness (Diff 4) to smell a Blood Bond on a vampire and recognize the other party.")] },
            4: { effects: [bonus("Once per story, drink a mouthful of a thrall's vitae and ride out a frenzy to break their Blood Bond.")] },
            5: {
                houseRule: "Changed: SPCs only.",
                effects: [bonus("Once per story, deprogram an SPC's sect beliefs: isolate them; extended Intelligence or Charisma + Insight test, one roll per 3 nights, needing successes equal to twice their Willpower.")],
            },
        },
    },
    "veins-of-the-earth": {
        dots: {
            1: { effects: [bonus("Once per story, at the ST's discretion, declare where you are to be a furcus.")] },
            2: { effects: [bg("Herd", 3, "ley-line seekers"), bonus("They drift away without new information about Tiamat.")] },
            3: {
                houseRule: "Changed: warding can block it.",
                effects: [bonus("Once per session, meditate 30+ minutes on a furcus to ask the ST one question about a Kindred's current location, direction and speed, answered truthfully. Not a Kindred in the air; warding can block it.")],
            },
            4: { effects: [bonus("Once per session, meditate 30+ minutes on a furcus: +1 die to a Discipline pool, on top of Blood Potency.")] },
            5: { effects: [bonus("Once per story, offer a human-sized or larger offering of flesh or blood to a furcus at the start of the story for 3 automatic successes on one test or contest of your choice.")] },
        },
    },
    "vienna-zero": { status: "banned", houseRule: "Banned. Blood sorcerers only." },
    wauneka: { status: "banned", houseRule: OTHER_CITY },
    "week-of-nightmares": {
        dots: {
            1: { effects: [bonus("+3 dice to Performance when telling the story.")] },
            2: { effects: [bg("Mawla", 3, "Ravnos remnants"), bonus("They may cast great illusions for you once per chronicle; association is frowned on.")] },
            3: { status: "banned", houseRule: "Characters can still have been there in their backstory." },
            4: { effects: [bonus("Once per story, stare at the Red Star for 10 minutes: reduce Hunger to 2, or +1 die to one Discipline for the night.")] },
            5: BANNED,
        },
    },
    "descendant-of-zelios": {
        dots: {
            1: { effects: [split(2, ["Postern", "Security System"]), bonus("Someone, somewhere has your plans.")] },
            2: { effects: [bonus("With hand tools and nights on site equal to the ST's difficulty (4 for a house, 9 for a skyscraper), collapse a building.")] },
            3: BANNED,
            4: { effects: [bonus("A secret maze under your domain. Not a haven, but no one can follow you into it.")] },
            5: { effects: [bonus("See ley lines. Vampires sleeping where they converge roll 2 dice for the waking Rouse Check and keep the best. More secrets can be researched.")] },
        },
    },

    // ── Courts of the Damned ──────────────────────────────────────────────────
    "descendant-of-meerlinda": {
        bloodline: true,
        dots: {
            1: { effects: [bonus("Assist any Blood Sorcery Ritual even if you don't know it. Once you've assisted a sorcerer, +2 dice to Persuasion to get them to share or cast a Ritual for you.")] },
            2: BANNED,
            3: {
                effects: [
                    spec("etiquette"),
                    spec("politics"),
                    bonus("Name both specialties for a Kindred or faction (staff check). Without Etiquette or Politics, staff add its first dot instead. Once per session with Kindred, use Etiquette or Politics in place of Insight, Persuasion or Subterfuge."),
                ],
            },
            4: { effects: [bg("Status", 1, "max 5"), bonus("Once per session, your faction treats you as one Status higher, or use your full Status far from home or with another sect.")] },
            5: { effects: [bonus("A Conviction about diplomacy or neutrality, not tied to a Touchstone, that can't be lost. Once per session acting on it, change one Hunger die showing 1 or 10 to a 2.")] },
        },
    },
    "descendant-of-marconius": {
        bloodline: true,
        dots: {
            1: { effects: [bonus("Learn ward Rituals as Oblivion Ceremonies with no power prerequisite; they deal Aggravated Willpower damage and disorient. Take a Folkloric Bane or Block Flaw the first time (staff add it then).")] },
            2: { effects: [spec("occult", "Ceremonies"), bonus("Learn Ceremonies without the prerequisite power, taking a Folkloric Bane or Block Flaw each time (staff add it then); it goes when you learn the power.")] },
            3: { effects: [merit("Stunning", 4, "if you have Beautiful, this replaces it and what you paid for Beautiful counts toward it"), bonus("−2 dice to disguise yourself, even supernaturally.")] },
            4: { effects: [bonus("Once per session, Mesmerize can demand a secret. On a failure, shed bloody tears equal to the margin (seven if the power fails); four or more forces a Rouse Check.")] },
            5: { effects: [bonus("Your Oblivion powers and Ceremonies last three rounds in sunlight, and for up to three rounds in sunlight you take Aggravated Willpower damage instead of Aggravated Health damage.")] },
        },
    },
    // Not in the ST review: each dot grants what its book text prints.
    "descendant-of-count-jocalo": {
        bloodline: true,
        dots: {
            1: {
                effects: [
                    scoped(bg("Status", 1, "with both the Anarchs and the Camarilla")),
                    bonus("Autarks, the Hecata and most blood cults let you into their domains if you don't overstay or cause trouble. Most domains watch you closely."),
                ],
            },
            2: {
                effects: [
                    pick(
                        "Tools of the Trade: three Skills",
                        threeOf(JOCALO_SKILLS).map((skills): [string, LoresheetEffect[]] => [
                            skills.map(capitalize).join(", "),
                            skills.map((skill) => specialtyOrFirstDotIn(skill)),
                        ])
                    ),
                    bonus("The specialties don't count toward the usual limit. Local authorities and boon holders bring you underhanded jobs, or suspect you."),
                ],
            },
            3: {
                effects: [
                    merit("Enduring Bond", 1),
                    bonus("+2 dice to interact with mortals while or just after feeding from them. Discipline powers that rely on others drinking your Blood or receiving your Kiss last twice as long."),
                ],
            },
            4: { effects: [bonus("+2 dice to pools for seeking texts or items about Kindred history or sorcery; on those tests, turn one Hunger die showing 1 or 10 into a 2.")] },
            5: { effects: [bonus("Once per story or game month, whichever is shorter, move all the dots in one Allies, Contacts, Influence or Retainer to another of the same kind or to another Background (staff make the change).")] },
        },
    },

    // ── Blood Sigils ──────────────────────────────────────────────────────────
    "descendant-of-al-ashrad": {
        dots: {
            1: { effects: [bonus("+2 dice to Leadership tests and contests when you invoke the legacy of al-Ashrad and Haqim.")] },
            2: { effects: [bonus("Once per session, use Sense the Unseen as if you had Auspex, with Blood Potency in place of Auspex; if you already have it, +2 dice when actively using it.")] },
            3: { effects: [bonus("Once per session in a violent conflict, +2 dice to a Blood Sorcery power meant to harm a vampire.")] },
            4: { effects: [bonus("Blood Sorcery powers and Rituals that harm physical things affect incorporeal beings the same way.")] },
            5: {
                effects: [
                    bg("Status", 5, "with the Banu Haqim"),
                    bonus("One free Ritual at or below your Blood Sorcery level."),
                    flaw("Adversary", 3, "a leader of ur-Shulgi's sorcerers"),
                ],
            },
        },
    },

    // ── Unreviewed sheets: from the book text, no ST review yet ──────────────
    // The ST review didn't cover these. Each dot grants what its book text
    // prints. Sheets on the server's banned-content list are banned. The owner
    // allowed Succubus Club Copycat (one per server) and Occult Artifacts as
    // printed on 2026-12-22. Grants the book says can be lost (Chamber 1444 3, Stories of the
    // Daughters 3) are granted with that condition in their note; staff
    // remove them if it happens.

    // Chicago by Night
    annabelle: {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("Once per story, ask Annabelle's guidance on a matter; whether it helps you is questionable.")] },
            2: { effects: [bonus("Once per story, get on the guest list for an event you weren't invited to.")] },
            3: { effects: [bonus("Once per story, Annabelle gets you a meeting with someone in charge at a museum or recording studio.")] },
            4: { effects: [bonus("Once per story, when you perform for her associates or she brokers your art, +1 Resources until the end of the story.")] },
            5: { effects: [bonus("Once per story, Annabelle presents an issue of your choice to the Primogen council.")] },
        },
    },
    "ballard-industries": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("Once per story, after anything that lowers your Resources, restore them to their original value.")] },
            2: { effects: [bonus("Once per story, +3 dice to a Social test in a corporate setting using one of Ballard's false identities; using his real name succeeds automatically but may breach the Masquerade.")] },
            3: { effects: [scoped(bg("Influence", 3, "police, in your home state or district"))] },
            4: { effects: [bonus("Spend your resources for an SPC and declare a debt: +2 dice to Intimidation or Persuasion if they resist. Hold as many debts as your total Status.")] },
            5: {
                effects: [
                    pick(
                        "The View from the Top: your company's •••• and ••• Backgrounds",
                        BALLARD_BACKGROUNDS.flatMap((four) =>
                            BALLARD_BACKGROUNDS.filter((three) => three !== four).map((three): [string, LoresheetEffect[]] => [
                                `${four} (••••) and ${three} (•••)`,
                                [bg(four, 4, "your company"), bg(three, 3, "your company")],
                            ])
                        )
                    ),
                    flaw("Enemy", 2, "business rivals"),
                    bonus("The book adds a second business rival, Enemy (•); staff add it."),
                ],
            },
        },
    },
    "blacksite-24": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("Once per story, the ST feeds you one rumor about the people in unmarked vans, true or not.")] },
            2: { effects: [bonus("Once per story, ask the ST for a solid piece of information about the weirdness you've seen.")] },
            3: { effects: [scoped(bg("Contacts", 4, "FIRSTLIGHT or government vampire-hunting; once per story before they go dark"))] },
            4: { effects: [bg("Status", 2, "among Kindred, as a security specialist"), bg("Influence", 2, "among kine")] },
            5: { effects: [bonus("Once per story, ask the ST for a clear memory of your imprisonment. Immune to FIRSTLIGHT-induced Rötschreck. Your former captors likely hunt you.")] },
        },
    },
    "the-blue-velvet": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("+2 dice to rolls recalling and using the club's history.")] },
            2: { effects: [bonus("Once per story, ask the ST about a club-goer's movements: when they last visited, how they acted, who they were with.")] },
            3: { effects: [bonus("Once per story when you perform, gain Resources (•••) or Herd (•••) of fans until the end of the story.")] },
            4: { effects: [bg("Mawla", 4, "Bronwyn"), bonus("A table is always ready for you, and a private VIP room for meetings and feeding.")] },
            5: { effects: [bonus("Once per story, request and receive Bronwyn's aid: influence, money, or the club for a private endeavor.")] },
        },
    },
    "capone-gang": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [scoped(bg("Contacts", 1, "Capone Gang; one use per story")), scoped(allies(1, "Capone Gang; one use per story"))] },
            2: { effects: [bonus("Once per story, the gang fixes a problem for you; Eddie will call in a favor in return.")] },
            3: { effects: [bonus("Resources (•••) from a successfully completed heist with the gang.")] },
            4: { effects: [bg("Resources", 2), allies(2, "Capone Gang, with Eddie Wu's permission"), bonus("+1 die to Streetwise rolls about organized crime.")] },
            5: {
                effects: [
                    allies(4, "Capone Gang"),
                    bg("Mawla", 2, "Eddie Wu"),
                    bg("Haven", 2, "Capone Gang safehouse"),
                    bonus("Put your interests before the gang's and you lose all these benefits, and may gain Eddie as an Enemy."),
                ],
            },
        },
    },

    // Chicago Folios
    archons: {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("A false identity as a minor member of the faction you investigate: +1 die to rolls to keep your cover. The book lets you buy this more than once.")] },
            2: { effects: [bonus("Once per chapter, 2 automatic successes on an Investigation or Academics test about the subject of your investigation.")] },
            3: { effects: [bonus("A reliable line to your patron Justicar; what they do is up to the ST.")] },
            4: { effects: [bonus("Counts as Status (••••) in most Camarilla domains, with the right to judge and destroy Camarilla Kindred. Judging arbitrarily risks Adversaries.")] },
            5: { effects: [bonus("Once per story, your Justicar's vitae: +3 dice for the night to rolls with one of their three clan Disciplines.")] },
        },
    },
    "convention-of-chicago": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("Once per story, a small group of fledgling Anarchs acts as Allies (•••) for one dangerous action.")] },
            2: { effects: [split(2, [...ALLIES, "Contacts"]), bonus("Once per story, ask the ST for a piece of information about the convention.")] },
            3: { effects: [scoped(bg("Status", 2, "among the Kindred of Chicago")), bonus("Once per chronicle, your domain's authorities overlook a minor breach of the Traditions.")] },
            4: { effects: [split(4, [...ALLIES, "Contacts", "Retainer", "Resources"], "related to the convention"), bonus("A standing invitation to Elysium in Chicago or your home domain.")] },
            5: { effects: [bonus("Once per story, collect a Major Boon from a convention attendee in your debt (ST picks who).")] },
        },
    },
    "descendant-of-menele": {
        dots: {
            1: { effects: [bonus("Reroll a single die on any Persuasion roll.")] },
            2: { effects: [split(3, ["Retainer", "Influence", ...ALLIES, "Resources"], "Helena and her agents will try to take them")] },
            3: { effects: [bonus("Once per session, spend a Willpower to reroll a frenzy check affected by the Brujah bane.")] },
            4: { effects: [bonus("Once per story, ask the ST for a secret about a clan or Kindred where Menele had influence.")] },
            5: { effects: [bonus("Aware during day-sleep: −2 Difficulty to Humanity tests to wake by day. Once per session, Resolve + Occult to read daytime visions; each success may bring a cryptic hint.")] },
        },
    },
    "goblin-roads": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("+2 dice to Survival tests to survive the Goblin Roads if isolated in the Weird.")] },
            2: { effects: [bonus("Once per story, a Psychopomp ferries you and your coterie between Chicago and Milwaukee, for a price.")] },
            3: { effects: [bg("Status", 2, "as a Psychopomp"), bonus("Travel the Goblin Roads at will after 24 hours' preparation.")] },
            4: { effects: [scoped(allies(4, "a denizen of the Weird; comes within 10 hours of your summons once per game"))] },
            5: { effects: [bonus("You know one of the Weird's deeper mysteries, defined with the ST. There will be a price.")] },
        },
    },
    "justicar-lucinde": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("+1 die to Investigation rolls about the Ministry.")] },
            2: { effects: [bonus("Once per story, automatically succeed on an Investigation test about an Anathema or other threat to the Camarilla.")] },
            3: { effects: [bonus("Once per chronicle, automatically succeed on a test where the tale of your Red List kill helps.")] },
            4: { effects: [bonus("Once per story, immune to one use of Presence from a vampire of equal or higher generation than you.")] },
            5: {
                effects: [
                    bg("Mask", 2, "Alastor cover"),
                    merit("Zeroed", 1),
                    bonus("+3 dice to resist attempts to uncover your identity; immune to prosecution by any Prince. Revealing yourself counts as Status (••••), and an Anathema the ST picks hunts you as an Adversary."),
                ],
            },
        },
    },
    "khalid-al-rashid": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [split(2, ["Postern", "Security System"])] },
            2: { effects: [bonus("+1 damage with any sword you wield.")] },
            3: { effects: [bonus("Once per story, ask the ST for a secret Khalid would know about Helena, Menele, or a Kindred under their control.")] },
            4: { effects: [bonus("Once per story, −4 Difficulty on Investigation tests about Nerissa Blackwater or what she serves. On a total failure she learns of it.")] },
            5: { effects: [bonus("Once per chronicle, automatically escape one attempt by an ancient to draw you into their Jyhad.")] },
        },
    },
    "kindred-dueling": {
        dots: {
            1: { effects: [bonus("+2 dice to Etiquette tests about Kindred dueling.")] },
            2: { effects: [split(3, ["Resources", ...ALLIES, "Contacts"], "your dueling society"), bonus("The Prince or Primogen frown on it.")] },
            3: { effects: [bonus("No −2 called-shot penalty when trying to stake a vampire.")] },
            4: { effects: [bonus("Once per chapter, ignore a bonfire's provocation to terror frenzy; −1 Difficulty to resist terror frenzy from being burned for the scene.")] },
            5: { effects: [bonus("No called-shot penalty to bite outside a grapple; opponents biting you outside a grapple take a −2 called-shot penalty. Your successful bites raise their Hunger by 2.")] },
        },
    },
    "malkavian-family": {
        dots: {
            1: { effects: [bonus("+2 dice to an Awareness or Insight roll involving another Malkavian.")] },
            2: { effects: [bg("Haven", 2, "shared with a clan sibling"), bg("Herd", 1, "shared with a clan sibling"), bonus("Once per story, a significant favor from your sibling; they'll ask the same of you.")] },
            3: { effects: [bonus("Once per story, follow the Cobweb to a clan member in the city: a glimpse of where they are and who with, or one sentence into their mind.")] },
            4: { effects: [bonus("Once per story, use an Auspex, Dominate or Obfuscate power you haven't learned (at your level or below) to hide, escape a crowd or avoid detection.")] },
            5: { effects: [bg("Mawla", 5, "a clan elder who adopted you"), bonus("Once per story, they shield you from an obligation Son tries to impose.")] },
        },
    },
    "occult-artifacts": {
        dots: {
            1: { effects: [bonus("Rowan Ring: after a Rouse Check, becomes a stake for one stake attack, then falls off.")] },
            2: { effects: [bonus("Cloak of Abalone: after a Rouse Check, one Toreador target acts as on a Bestial Failure with their Obsession in effect.")] },
            3: { effects: [bonus("Powder of Rigidity: opposed Dexterity + Athletics; on a hit, the target can't change shape for four hours.")] },
            4: { effects: [bonus("Monocle of Clarity: after a Rouse Check, Wits or Resolve + 3 dice against Wits + Obfuscate pierces Obfuscate. Total failure: 1 Aggravated Willpower damage.")] },
            5: { effects: [bonus("Tapestry of Blood: five Rouse Checks and a night's contemplation; Wits or Resolve + Occult at dawn for visions of your fate. Total failure: a Compulsion.")] },
        },
    },
    "pony-express": {
        dots: {
            1: { effects: [bonus("Send or receive a secure message or packet to any domain the Express serves, within three nights to a week.")] },
            2: { effects: [bg("Mask", 2, "Express station agent"), merit("Zeroed", 1), bonus("Use of the local station, Haven (••) with Postern (•), while on Express business.")] },
            3: { effects: [bonus("Once per story, a vehicle suited to your journey. Use of the national station network, Havens (••) a night apart.")] },
            4: { effects: [bonus("Once per story, international travel suited to Kindred, with Haven (••) stations at each end.")] },
            5: { effects: [bonus("Once per story, passage for you and your coterie to any destination the Express serves.")] },
        },
    },
    "sheriff-damien": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [scoped(bg("Influence", 2, "among Baby Chorus fans"))] },
            2: { effects: [bonus("Once per story, +3 dice to an Insight, Intimidation or Streetwise roll. Some call you a snitch.")] },
            3: { effects: [bonus("Once per story, Damien acts as Mawla (•••) in the entertainment world.")] },
            4: { effects: [bg("Mawla", 4, "Damien"), bonus("Once per story, he puts you in touch with one of his contacts around the country.")] },
            5: { effects: [bg("Contacts", 4, "the Hound's agents"), bg("Status", 2, "Camarilla"), bonus("Act with the Sheriff's authority on Kindred matters; you must answer when Damien calls.")] },
        },
    },
    "wolf-pack": {
        dots: {
            1: { effects: [bonus("−1 Difficulty on Survival rolls for travel and outdoorsmanship.")] },
            2: { effects: [bonus("+2 dice to Drive tests on a motorcycle.")] },
            3: { effects: [bonus("Once per chapter, a custom motorcycle: Influence (•••) among biker gangs, or Resources (••) if sold (earning the gang's ire).")] },
            4: { effects: [bonus("Once per story, hundreds of bikers anywhere in the continental US within three nights: Allies (•••••) for one objective, with collateral damage.")] },
            5: { effects: [bonus("Once per session, ignore one attempt to intimidate you or make you back down, mundane or supernatural, until the next scene.")] },
        },
    },

    // Fall of London
    "court-of-shadows": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("Once per session, a willing vessel of random Resonance, no Dyscrasia, that suits your feeding restrictions.")] },
            2: { effects: [bonus("Once per session, trade information with the network; what you get matches what you give, or the King asks a service.")] },
            3: { effects: [bonus("Once per story, contraband from the Court, always at a high price.")] },
            4: { effects: [bonus("Once per story, request sanctuary: taken blindfolded somewhere safe for as long as you need.")] },
            5: { effects: [bonus("Once per story, call on the King of Shadows directly for aid (ST decides how).")] },
        },
    },
    "hunt-club": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("Once per story, notice of Blood Hunts declared in Avalon and western Europe.")] },
            2: { effects: [bonus("+1 die to Strength + Resolve tests to commit diablerie. Signs of diablerie may show in your aura.")] },
            3: { effects: [bonus("Once per story, ask the Club where a named local Kindred is or likes to go.")] },
            4: { effects: [bonus("An armored van or truck with a soundproofed cage that holds a Kindred, registered to you or a Mask.")] },
            5: { effects: [bonus("Once per story, name a Kindred as the Club's next quarry; members harass and attack them.")] },
        },
    },
    "london-under-london": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("Wits + Stealth (Difficulty 3) to pass through or hunt in any tube station undetected; companions can benefit.")] },
            2: { effects: [bonus("Wits + Larceny (Difficulty 3) to find an underground hiding place others would miss.")] },
            3: { effects: [bonus("+1 die to Animalism powers with creatures below the surface of London.")] },
            4: { effects: [bonus("A secret underground bolt-hole, safe from the sun and mundane discovery, not from Auspex or Blood Sorcery.")] },
            5: { effects: [bonus("Once per story, travel undetected underground between two surface locations.")] },
        },
    },
    "operation-antigen": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("Once, an insider warns you before Antigen comes for you.")] },
            2: { effects: [bonus("A dossier on Antigen's procedures helps you outwit them in a scene, until they change methods.")] },
            3: { effects: [scoped(bg("Contacts", 4, "an Antigen insider; once per story"))] },
            4: { effects: [bonus("Once, blackmail an Antigen leader into one service; afterwards you're on Antigen's watch list.")] },
            5: { effects: [bonus("Once, false credentials let you command Antigen personnel, take custody of prisoners or evidence, or infiltrate.")] },
        },
    },
    "oskar-anasov": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("Message any Kindred in London through Anasov's network without interception.")] },
            2: { effects: [bonus("Once per story, for a fee, a face-to-face meeting with any Kindred in London.")] },
            3: { effects: [bonus("Once per story, smuggle up to six people in or out of London.")] },
            4: { effects: [bg("Mawla", 4, "Oskar Anasov"), bonus("A discount on his services; he may call on you once per story.")] },
            5: { effects: [bonus("Invited to every meeting of London's Landlords; once per story, ask Anasov to call one.")] },
        },
    },

    // Forbidden Religions
    "chamber-1444": {
        dots: {
            1: { effects: [bonus("Counts as Status (••) among the Hecata, only to force compliance or intimidate.")] },
            2: { effects: [bonus("Once per story, arrange Hecata mercenaries for a vampire outside your coterie or clan: up to 3 dots in a fitting Background.")] },
            3: { effects: [bg("Resources", 4, "lost while you disappoint your patron")] },
            4: { effects: [bonus("Once per story, your patron compels a wraith to perform one task for you.")] },
            5: { effects: [bonus("Once per chronicle, your anziani patron calls all loyal Hecata in the region to your aid. The Chamber expects repayment.")] },
        },
    },
    "blood-asceticism": {
        dots: {
            1: { effects: [bonus("Once per session, if you haven't fed tonight, +2 dice to prove your strength of will or dedication.")] },
            2: { effects: [bonus("Alone in your place of contemplation, reroll one Rouse Check per session.")] },
            3: { effects: [bonus("Alone, animal blood slakes 1 more Hunger than it usually would, but never more than one level per scene. If word gets out, gain Infamy (•) Animal Drinker.")] },
            4: { effects: [bonus("Counts as Status (•••••) among vampires who see you as holy; lost for the scene they see you drink and the next.")] },
            5: { effects: [bonus("Your Hunger frenzy Difficulty is always 2.")] },
        },
    },
    "plagues-of-gehenna": {
        dots: {
            1: { effects: [bonus("A successful Medicine roll on a mortal also tells you whether a Kindred inflicted their disease.")] },
            2: { effects: [scoped(bg("Herd", 3, "kept clean; drawn on once per story; sharing it costs you access for the story"))] },
            3: { effects: [bonus("Once per scene, contracting a spreadable disease from a mortal mends 1 Superficial Health and 1 Superficial Willpower. You sense infectious blood.")] },
            4: { effects: [scoped(bg("Influence", 5, "only to control disease outbreaks that would affect Kindred")), bonus("Use it successfully and gain Status (••) with your sect for the story.")] },
            5: { effects: [bonus("A phial of plague blood lethal to Kindred; the ST decides what it does.")] },
        },
    },
    praepositor: {
        dots: {
            1: { effects: [bonus("Reroll one die in a pool to directly harm a Tremere you believe is a renegade.")] },
            2: { effects: [bonus("Once per story, Status (••) with any sect or clan for one interaction; they'll want something back.")] },
            3: { effects: [bonus("Rousing the Blood to protect your clan's members or secrets: roll two dice and take the higher.")] },
            4: { effects: [bonus("Once per story, set up a safehouse: up to Haven (•••••) for you or another for the scene; costs Resources (•••) for the story.")] },
            5: { effects: [bonus("Blood contracts: one Rouse Check per Bond level; breaching takes Resolve + Intelligence vs Bond Strength. Ends when the contract does.")] },
        },
    },
    "spear-of-orthia": {
        dots: {
            1: { effects: [bonus("Once per session, ask the ST whether a Ventrue would welcome, tolerate or oppose your faith.")] },
            2: { effects: [bonus("Pick a Conviction of the Spear; once per story, use it to mitigate Stains as if it were yours.")] },
            3: {
                effects: [
                    pick("The Enduring Faith: what the secret followers of Orthia give you, once you enlist them", [
                        ["Allies (••••)", [allies(4, "secret followers of Orthia")]],
                        ["Mawla (••••)", [bg("Mawla", 4, "secret followers of Orthia")]],
                    ]),
                ],
            },
            4: { effects: [bonus("Once per scene, after rolling to convince, exhort or lead Ventrue, turn all 1s into 10s.")] },
            5: { effects: [bonus("Carrying the splinter: 2 automatic successes on Melee with spears or piercing weapons, stakes included. Cowardice deals 1 Aggravated Willpower damage.")] },
        },
    },

    // Succubus Club
    "descendant-of-idder": {
        dots: {
            1: { effects: [bonus("Reroll Rouse Checks to maintain animal ghouls. With Bond Famulus, keep two Famuli.")] },
            2: { effects: [bonus("Slake one extra Hunger from your Herd per session.")] },
            3: { effects: [bonus("+2 dice the first time you hunt mortals in a new city or setting.")] },
            4: { effects: [bonus("Unrestrained with 30 minutes before sunrise, your Beast finds you shelter for 1 Hunger.")] },
            5: { effects: [bonus("+2 dice to defend or avenge threatened Relationship Map connections for the scene. Once per story, declare a vendetta: +2 dice against one target until it's settled.")] },
        },
    },
    "descendant-of-phaedyme": {
        dots: {
            1: {
                effects: [
                    specialtyOrFirstDot("Skilled Traveler: first", ["athletics", "brawl", "melee"]),
                    specialtyOrFirstDot("Skilled Traveler: second", ["drive", "stealth"]),
                    bonus("The specialties don't count toward the usual limit. You can't take Academics, Science or Medicine specialties."),
                ],
            },
            2: { effects: [bonus("Once per session, evade roadblocks and obstacles by the longer route, perhaps arriving late.")] },
            3: { effects: [bonus("Once per story, the local authority grants you a security role, perhaps as a temporary Hound or Archon.")] },
            4: { effects: [bonus("An extra Conviction about duty, honor or chivalry that needs no Touchstone.")] },
            5: { effects: [bonus("Once per story, defending a charge (not just yourself), reroll Blood Surge Rouse Checks for the scene.")] },
        },
    },
    "descendant-of-the-fallen-lord": {
        dots: {
            1: {
                effects: [
                    ...[1, 2].map((n) => specialtyOrFirstDot(`Instinct for Death: combat specialty ${n} of 2`, ["athletics", "brawl", "firearms", "melee"])),
                    bonus("The specialties don't count toward the usual limit. +1 Difficulty to Social tests with Kindred of Humanity 9–10 or especially humane mortals."),
                ],
            },
            2: { effects: [bonus("+2 dice to track any opponent you've attacked in combat.")] },
            3: { effects: [bonus("Once per scene, after a close-combat hit, use a Discipline power on that target as if you had eye contact or touch.")] },
            4: { effects: [bonus("An extra Conviction about destroying your enemies that can't be lost and needs no Touchstone.")] },
            5: { effects: [bonus("Spending Willpower to reroll in melee, reroll one more die, which can be a Hunger die. Your third eye shows, which may breach the Masquerade.")] },
        },
    },
    "succubus-club-copycat": {
        houseRule: COPYCAT_CAP,
        anyDot: [{ kind: "bonus", text: COPYCAT_CAP }],
        dots: {
            1: { effects: [bonus("+1 die to Social pools with important mortals.")] },
            2: { effects: [bonus("All Resonance counts as Intense when you hunt in the club.")] },
            3: { effects: [bonus("Once per session hunting in the club, reroll all dice after a Messy Critical or failed Frenzy test.")] },
            4: { effects: [bonus("Other Kindred's Blood Bonds, Dominate or Presence on your staff fail if they'd harm you or the club.")] },
            5: { effects: [bonus("Once per session, when the city's undead leaders are hosting a gathering, you can successfully petition to have it hosted at your club.")] },
        },
    },
    "temple-of-boom-contract": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bg("Fame", 1), bg("Contacts", 1), flaw("Stalkers", 1)] },
            2: { effects: [bonus("At ST discretion, an advance: +2 Resources or Contacts for the story, in exchange for recruiting new talent.")] },
            3: { effects: [bonus("Once per story, name-drop Victor Temple: +3 dice to Social tests in business or entertainment for the scene, and Enemy (•) for the story.")] },
            4: {
                effects: [
                    bg("Haven", 1, "your franchise club"),
                    bg("Fame", 1),
                    bg("Resources", 1),
                    bg("Herd", 1),
                    pick("Maharaja/Maharani: specialty", [
                        ["Finance (Accounting)", [spec("finance", "Accounting")]],
                        ["Performance (Showmanship)", [spec("performance", "Showmanship")]],
                    ]),
                    flaw("Compromised", 2),
                ],
            },
            5: { effects: [bonus("Victor Temple owes you a Major Boon. Calling it in exposes your Anarch ties: gain Shunned (Camarilla).")] },
        },
    },

    // Downloads
    "stories-of-the-daughters": {
        dots: {
            1: { effects: [bonus("+2 dice to rolls involving singing; on a failure, an immediate Compulsion.")] },
            2: { effects: [bonus("Once per story, +2 successes on a public-speaking roll, after rolling; works with Presence.")] },
            3: { effects: [split(4, ["Status", "Herd", "Mawla"]), bonus("Someone knows you aren't a real Daughter. If exposed, lose these dots and gain Suspect with your main faction.")] },
            4: { effects: [flaw("Stalkers", 1), bonus("+4 dice to vocal performances. A powerful Adversary, jealous or possessive, chosen by the ST.")] },
            5: { effects: [bonus("+2 dice to non-intimidating Presence, Quell the Beast and Obeah. Once per story, a scene-long song restores 3 Superficial Willpower to all who hear; if interrupted, they take 1 instead.")] },
        },
    },
    "road-courier": {
        dots: {
            1: { effects: [bonus("+2 dice to Intelligence + Streetwise to find a temporary vehicle in a city or along a major road.")] },
            2: { effects: [bonus("Once per story, with a vehicle on a road, +4 dice to a Survival test to find shelter.")] },
            3: { effects: [bonus("+3 dice to operate or work on one vehicle you've had for a whole story.")] },
            4: { effects: [bonus("Your first three nights in a new city after announcing yourself: +3 dice to Intimidation, Investigation and Streetwise with vampires, and Adversary (••) while you stay.")] },
            5: { effects: [bg("Contacts", 2, "spotters and couriers across the country"), bonus("Once per story, they clear the roads for a night.")] },
        },
    },
    "amanda-chastain": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("Once per story, +3 dice to a Finance pool.")] },
            2: { effects: [bg("Mawla", 2, "Amanda Chastain"), bonus("Too public about it and one of her enemies (•) may notice you.")] },
            3: { effects: [bg("Contacts", 1, "mortal hackers"), bonus("Once per story, +3 dice while hacking; failures may compromise your Mask or Haven.")] },
            4: { effects: [bonus("Up to twice per story, a task for Chastain (Difficulty 4) earns a vessel of the Resonance you choose.")] },
            5: { effects: [bg("Influence", 2), bonus("+2 dice to Social pools with mortal politicians, police or media. Once per story, Chastain's help (ST discretion).")] },
        },
    },
    "sheriff-qui": {
        status: "banned",
        houseRule: SERVER_BAN,
        dots: {
            1: { effects: [bonus("Once per story, talk your way out of (or into) trouble by invoking Qui's name.")] },
            2: { effects: [bonus("+2 dice to Finance, Streetwise or Persuasion tests buying or selling vehicles and parts.")] },
            3: {
                effects: [
                    pick("Private Eye: specialty", [
                        ["Investigation (Sleuthing)", [spec("investigation", "Sleuthing")]],
                        ["Streetwise (Sleuthing)", [spec("streetwise", "Sleuthing")]],
                    ]),
                    bonus("Once per story, +4 dice to a roll using it."),
                ],
            },
            4: { effects: [bg("Mawla", 3, "Qui's comrades from Ottawa"), bonus("They fight for you once per story with 24 hours' notice, and give 1 automatic success in conflicts involving the Sabbat.")] },
            5: {
                effects: [
                    pick("Dangerous Secrets: sell Qui's secret or keep it", [
                        ["Sell it", [split(6, ["Contacts", "Influence", "Haven", "Resources"]), flaw("Adversary", 4, "Qui")]],
                        ["Keep it", [bonus("Once per chronicle, call on Qui as Mawla (••••).")]],
                    ]),
                ],
            },
        },
    },
    "parthenon-troupe": {
        dots: {
            1: { effects: [bonus("Once per story, ask the ST for a piece of information hidden from everyone but you.")] },
            2: { effects: [bg("Fame", 1), flaw("Enemy", 1, "a jealous troupe ghoul"), bonus("+2 dice performing plays you learned with the troupe.")] },
            3: { effects: [bonus("When your coterie tries to stay low around you, make them fail for +3 dice on your next Charisma roll.")] },
            4: { effects: [split(3, ["Fame", "Herd"]), flaw("Enemy", 2, "a stalker"), bonus("+2 dice to performances on stage.")] },
            5: { effects: [split(3, ["Influence", "Status"]), bonus("Once per story, +3 dice to a Performance roll to sway others; a Messy Critical or Bestial Failure can go disastrously.")] },
        },
    },

    // Nashville
    "castoff-court": {
        dots: {
            1: { effects: [bonus("+1 die to Social tests with scavengers, outcasts, sewer denizens or frightened people; lesser chimera and nightmare-things hesitate to attack you.")] },
            2: { effects: [bonus("−1 Difficulty on Social rolls with Thallain, hostile changelings, scavenger spirits or supernatural predators if you come without aggression. Once per session, a symbolic gift de-escalates long enough to talk.")] },
            3: { effects: [bonus("Once per story, \"Something down here remembers me\": a chimera stands down, a watcher leaves information, an object reveals a clue, or a scavenger warns you. +1 die to resist ambush or stalking in abandoned or underground places.")] },
            4: { effects: [bonus("Once per story, Crackjaw Mercy gives shelter, intelligence, protection or intervention, as Allies 3/2 or Contacts 3/2. Their help makes more problems.")] },
            5: { effects: [bonus("Once per story, without a roll, vanish into the urban underside, break off pursuit, shelter among nightmare-things or cross a dangerous underground space. Predators need Resolve + Awareness (Difficulty 4) to attack you on first meeting below.")] },
        },
    },
    "langford-plantation": {
        dots: {
            1: { effects: [bonus("+1 die to Lien, Portillon or similar spirit- or place-mediated actions at or tied to the Plantation; its spirits don't treat you as an intruder.")] },
            2: { effects: [bonus("−1 Difficulty to open, stabilize or cross a known threshold on the Langford ley line.")] },
            3: { effects: [bonus("+1 die to rituals or extended occult actions drawing on Langford's land, spirits or ley flow; spirits or Fae you convince can help.")] },
            4: { effects: [bonus("Once per story, a binding directive to a spirit, guardian or trod function of the Langford line: Allies 4/2, played by the ST, who may twist your words.")] },
            5: { effects: [bonus("Once per story, without a roll, open, close, reroute or deny passage on the Langford Trod unless opposed by an equal power. Expect friction and trouble from the Deep Dreaming.")] },
        },
    },
    "nashville-sewers": {
        dots: {
            1: { effects: [spec("streetwise", "Sewer Echoes")] },
            2: { effects: [bonus("Navigate the sewers freely and safely, appearing almost anywhere in Nashville given time; useful for escaping pursuit.")] },
            3: { effects: [merit("Side Hustler", 2), bg("Contacts", 1, "The Liminals")] },
            4: { effects: [bg("Mawla", 4, "an emissary of the Whispered Court; at your own peril")] },
            5: { effects: [allies(4, "a Thallain motley"), bonus("They may not stay in check, or leave, once pointed at a task.")] },
        },
    },
}
