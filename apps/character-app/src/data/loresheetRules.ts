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
import type { LoresheetEffect, LoresheetStatus } from "./loresheetEffects"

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

const OTHER_CITY =
    "Banned: tied to another city. STs may lift the ban if the sheet is adapted to Nashville."

const REVOLT_REVIEW =
    "Under ST review: the guideline ban covers Birth of the Anarch Free States; Anarch Revolt may need its own ruling."

/** Discussion-batch dots: taken as the book prints them, flagged for staff. */
const review = (houseRule?: string): LoresheetDotRule => ({ status: "needs-review", houseRule })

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

    // ── ST review queue (discussion batch) ────────────────────────────────────
    // The book text applies and nothing is granted automatically; each dot
    // shows "Under ST review" until the ST team rules.
    "descendant-of-helena": {
        dots: { 5: review("Under ST review: does the one-franchise cap apply to the Succubus Club Franchise?") },
    },
    bahari: {
        dots: { 3: review("Under ST review: a diablerie bonus on a server that bans Blood Leech and Pack Diablerie.") },
    },
    carna: {
        dots: { 4: review("Under ST review: a Blood Bond through sex; consent rules for player characters.") },
    },
    "sect-war-veteran": {
        dots: { 3: review("Under ST review: bypasses any contest once per story.") },
    },
    "student-of-kirin-taunk": {
        dots: { 3: review("Under ST review: a free formula of any level.") },
    },
    "veins-of-the-earth": {
        dots: {
            1: review("Under ST review: makes anywhere a furcus (with dot 3, locate a Kindred)."),
            3: review("Under ST review: locate a Kindred from any furcus (with dot 1, anywhere)."),
            5: review("Under ST review: Tiamat's Exchange needs a human-sized offering of flesh or blood."),
        },
    },
    "the-red-lady": {
        houseRule: "Under ST review: tied to Prague (ban like other city sheets?); dot 5 erases diablerie evidence.",
        dots: { 1: review(), 2: review(), 3: review(), 4: review(), 5: review() },
    },
    "flesh-eaters": {
        dots: { 3: review("Under ST review: The Perfect Murder.") },
    },
    "harbingers-of-ashur": {
        dots: { 5: review("Under ST review: The Lazarene Mask means no Stains for killing Hecata.") },
    },
    "the-gorgons": {
        dots: { 5: review("Under ST review: Medusa's Gaze.") },
    },
    "descendant-of-kerwiya": {
        houseRule: "Source to confirm: the creator lists Succubus Club, but no page is recorded.",
        dots: { 4: review("Under ST review: a boon upgrade similar to Meerlinda's banned dot 2.") },
    },
    "the-eternal-arena": {
        dots: { 1: review("Under ST review: printed as a copy of Beckett's dot 1 (misprint?).") },
    },
    "child-of-the-angel-michael": {
        dots: { 5: review("Under ST review: removes another vampire's Stain through sex or drugs.") },
    },
    "promise-of-1528": {
        dots: { 2: review("Under ST review: a major boon for a 2-dot ability.") },
    },
    amaranthan: {
        dots: { 5: review("Under ST review: diablerie without the automatic Humanity loss.") },
    },
    "one-true-way": {
        dots: { 5: review("Under ST review: caps frenzy at 1 Stain.") },
    },
    "starfall-ranch": {
        dots: { 5: review("Under ST review: cheats Final Death.") },
    },
    "gehenna-cults": {
        dots: { 5: review("Under ST review: learn any blood cult's Rituals without a teacher, which could bypass the Sabbat rule.") },
    },
    "cult-of-shalim": {
        dots: { 4: review("Under ST review: crush a target's hopes for Aggravated Willpower damage.") },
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
