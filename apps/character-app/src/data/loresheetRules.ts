/**
 * House rules and sheet effects for loresheets, keyed by loresheet id (#479).
 *
 * Loresheets.ts keeps each loresheet's book text; this file adds what the
 * server's ST team has ruled and what each dot puts on a sheet. See
 * loresheetEffects.ts for the effect kinds and how they are applied.
 *
 * Reviewed so far (from the ST team's loresheet review, part 1):
 * Winter's Teeth, Camarilla, Anarchs and Trails of Ash and Bone sheets below,
 * plus Descendant of Al-Ashrad. The discussion batch is flagged "Under ST
 * review": its dots add no backgrounds, merits or flaws, only notes, until
 * the ST team rules (a test holds every needs-review dot to this).
 * Loresheets not listed here follow the book text and grant nothing
 * automatically yet; staff read the dot text at review.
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
/** Haven merits a "Haven Merits" split can go to: every merit the creator lists under Haven, not the Haven rating itself. */
export const HAVEN_MERITS = [...essentialMeritsAndFlaws, ...advancedMeritsAndFlaws]
    .filter((category) => category.title === "🏠 Haven" || category.title === "Haven")
    .flatMap((category) => category.merits.map((m) => m.name))
    .filter((name) => name !== "Haven")
const SEVEN_ARTS_SKILLS: SkillsKey[] = ["academics", "craft", "etiquette", "performance", "persuasion", "science", "subterfuge"]
const ANKOU_SPECIALTIES: [SkillsKey, string][] = [["brawl", "fangs"], ["melee", "blades"], ["occult", "blood"], ["science", "hematology"]]
const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
/** A dot banned on this server. */
const BANNED: LoresheetDotRule = { status: "banned" }

const OTHER_CITY =
    "Banned: tied to another city. STs may lift the ban if the sheet is adapted to Nashville."

const REVOLT_REVIEW =
    "Under ST review: the guideline ban covers Birth of the Anarch Free States; Anarch Revolt may need its own ruling."

/** Discussion-batch dots: taken as the book prints them, flagged for staff. */
const review = (houseRule?: string): LoresheetDotRule => ({ status: "needs-review", houseRule })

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
            4: {
                status: "needs-review",
                houseRule: REVOLT_REVIEW,
                effects: [bonus("Status 2, Herd 2 and Resources 2 while you put the Anarch cause first; lost on any misstep until you redeem yourself. Staff place these by hand once the ST team rules.")],
            },
            5: {
                status: "needs-review",
                houseRule: REVOLT_REVIEW,
                effects: [bonus("Once per story, +4 dice in a Social conflict against a member of the Camarilla establishment; fail and make good on the threat or lose this.")],
            },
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
        houseRule: "Under ST review: may fall under the Occult Artifacts ruling.",
        dots: {
            1: { status: "needs-review", effects: [bonus("+1 die to Oblivion pools while holding the Torn Shroud.")] },
            2: { status: "needs-review", effects: [bonus("One use: burn it, and at next dusk heal up to 2 extra Aggravated Health damage.")] },
            3: { status: "needs-review", effects: [bonus("While wearing the Gaunt Robe, spend 1 Willpower for 2 automatic successes to resist wraith abilities.")] },
            4: { status: "needs-review", houseRule: "Recommended for a server cap: only three exist.", effects: [bonus("Light piercing weapon, +2 damage, stakes a vampire as if made of wood.")] },
            5: { status: "needs-review", effects: [bonus("Once per story, decode one passage of the Codex: a secret of the dead or any Oblivion ritual you choose.")] },
        },
    },

    // ── ST review, part 2 (the full review) ───────────────────────────────────
    // Dots marked review(...) are the discussion batch: taken as printed, notes
    // only, "Under ST review" until the ST team rules.
    amaranthan: {
        dots: {
            1: { effects: [bonus("+3 dice to all relevant rolls when interrogating suspected diablerists.")] },
            2: {
                houseRule: "Changed: SPCs only.",
                effects: [bonus("Once per story, when you catch an SPC diablerist, prove the crime and argue to spare them: they become your Mawla (••) if they survive sentencing, until you feel their debt is paid.")],
            },
            3: { effects: [bonus("Deliver a diablerist's final message or carry out their final wish to erase one Stain.")] },
            4: { effects: [bg("Status", 3, "with Kindred who condemn diablerie"), flaw("Adversary", 1, "one who holds diablerie sacred")] },
            5: review("Under ST review: diablerie without the automatic Humanity loss."),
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
            3: review("Under ST review: a diablerie bonus on a server that bans Blood Leech and Pack Diablerie."),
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
                    bonus("Learn Protean at in-clan cost without drinking Kindred Blood; Presence can stand in for Dominate or Blood Sorcery amalgams. Take Vicissitude (Players Guide, p. 81) at Protean 2 and a Vicissitude-based power by Protean 4."),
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
            4: review("Under ST review: a Blood Bond through sex; consent rules for player characters."),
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
            4: review("Under ST review: crush a target's hopes for Aggravated Willpower damage."),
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
            3: { effects: [spec("persuasion"), bonus("+1 die to all seduction or charm tests.")] },
            4: { effects: [bonus("Once per story, use any power you don't know, at or below your current level in a Discipline you have.")] },
            5: BANNED,
        },
    },
    eletria: { status: "banned", houseRule: OTHER_CITY },
    "the-eternal-arena": {
        dots: {
            1: review("Under ST review: printed as a copy of Beckett's dot 1 (misprint?)."),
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
            3: review("Under ST review: The Perfect Murder."),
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
            5: review("Under ST review: learn any blood cult's Rituals without a teacher, which could bypass the Sabbat rule."),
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
            5: review("Under ST review: Medusa's Gaze."),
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
            5: review("Under ST review: The Lazarene Mask means no Stains for killing Hecata."),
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
            5: review("Under ST review: does the one-franchise cap apply to the Succubus Club Franchise?"),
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
            1: { effects: [bonus("Learn Obfuscate without drinking another Kindred's Blood (still out-of-clan XP).")] },
            2: { effects: [bonus("A specialty in Politics, Insight and Subterfuge for use against vampires (or the first dot if you have none). You can't take specialties in mortal politics or social customs.")] },
            3: {
                houseRule: "Changed: SPCs only.",
                effects: [bonus("Once per story, ask the ST yes or no: does this decision about an SPC raise your danger in Kindred politics? Ask again if the answer isn't clear.")],
            },
            4: review("Under ST review: a boon upgrade similar to Meerlinda's banned dot 2."),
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
            3: review("Under ST review: a free formula of any level."),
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
            4: { effects: [bonus("Buy one Low Clan's Discipline at in-clan XP cost (Starting XP prices it).")] },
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
            5: { effects: [bonus("Buy Blood Sorcery or Fortitude as in-clan, but suffer both clans' Banes and Compulsions.")] },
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
            5: review("Under ST review: caps frenzy at 1 Stain."),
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
            2: review("Under ST review: a major boon for a 2-dot ability."),
            3: { effects: [bonus("Once per story, your faction (Camarilla court or local Hecata) gives you an audience; 2 automatic successes on rolls using your knowledge there.")] },
            4: { effects: [bonus("Once per story, +3 dice to a roll where memory of the Promise helps.")] },
            5: BANNED,
        },
    },
    "the-red-lady": {
        houseRule: "Under ST review: tied to Prague (ban like other city sheets?); dot 5 erases diablerie evidence.",
        dots: {
            1: { ...review(), effects: [bonus("A contact who can get you into her parties.")] },
            2: { ...review(), effects: [bonus("+1 die to Charisma tests around her or her partygoers.")] },
            3: { ...review(), effects: [bonus("Mawla (••), Herd (•) and Resources (•), only while you keep her favor; staff place them by hand once ruled.")] },
            4: { ...review(), effects: [bonus("Once per story, she attends one of your gatherings and grants a favor; you also gain +1 Status (Camarilla) when she does.")] },
            5: { ...review(), effects: [bonus("Once per story, she cleanses your Blood and aura of all evidence of diablerie.")] },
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
            3: review("Under ST review: bypasses any contest once per story."),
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
            5: review("Under ST review: cheats Final Death."),
        },
    },
    talley: { status: "banned", houseRule: OTHER_CITY },
    "tegyrius-the-vizier": {
        dots: {
            1: { effects: [bonus("+2 dice to Intimidation or Persuasion when mediating between two opposing sides.")] },
            2: { effects: [bg("Haven", 2, "a Banu Haqim library from Alamut"), bg("Library", 2), flaw("Adversary", 2, "one of Ur-Shulgi's Shepherds wants the library")] },
            3: { effects: [bonus("+3 dice to Social tests against Banu Haqim of your sect, +2 against those of another sect.")] },
            4: { effects: [bonus("Buy Auspex at in-clan XP cost (staff adjust the price).")] },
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
            5: review("Under ST review: removes another vampire's Stain through sex or drugs."),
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
                    bonus("Learn Oblivion at in-clan cost without drinking Kindred Blood. Your first Oblivion power must gather information or perception; you need two such powers by your third and three by your fifth. When you learn your first Oblivion dot, take a 1-dot Folkloric Bane or Folkloric Block Flaw (staff add it then)."),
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
            1: review("Under ST review: makes anywhere a furcus (with dot 3, locate a Kindred)."),
            2: { effects: [bg("Herd", 3, "ley-line seekers"), bonus("They drift away without new information about Tiamat.")] },
            3: review("Under ST review: locate a Kindred from any furcus (with dot 1, anywhere). Changed text: once per session, meditate 30+ minutes on a furcus to ask the ST one question about a Kindred's current location, direction and speed; not in the air; warding can block it."),
            4: { effects: [bonus("Once per session, meditate 30+ minutes on a furcus: +1 die to a Discipline pool, on top of Blood Potency.")] },
            5: review("Under ST review: Tiamat's Exchange needs a human-sized offering of flesh or blood."),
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
            5: review("Under ST review: Oblivion lasts three rounds in sunlight, which deals Aggravated Willpower instead of Health damage."),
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
}
