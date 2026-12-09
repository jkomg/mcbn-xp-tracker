import { PredatorTypeName } from "./NameSchemas"

// Reference text for the predator type step. It is only displayed: nothing here
// is saved on the character, exported or used to roll dice.

type HuntingPool = { formula: string; when?: string }

// A type with no fixed pool must say why in a note.
export type PredatorHunting = { source: string } & (
    | { pools: [HuntingPool, ...HuntingPool[]]; note?: string }
    | { pools: []; note: string }
)

export const predatorHunting: Record<Exclude<PredatorTypeName, "">, PredatorHunting> &
    Record<"", null> = {
    Alleycat: {
        pools: [
            { formula: "Strength + Brawl" },
            { formula: "Wits + Streetwise", when: "to find criminal prey" }
        ],
        source: "The Crimson Gutter, p. 152"
    },
    Bagger: {
        pools: [{ formula: "Intelligence + Streetwise" }],
        source: "The Crimson Gutter, p. 152"
    },
    "Blood Leech": {
        pools: [],
        note: "No fixed pool: it varies with each hunt. Your Storyteller sets it.",
        source: "The Crimson Gutter, p. 152"
    },
    Cleaver: {
        pools: [{ formula: "Manipulation + Subterfuge" }],
        source: "The Crimson Gutter, p. 152"
    },
    Consensualist: {
        pools: [{ formula: "Manipulation + Persuasion" }],
        source: "The Crimson Gutter, p. 152"
    },
    Farmer: {
        pools: [{ formula: "Composure + Animal Ken" }],
        source: "The Crimson Gutter, p. 152"
    },
    Osiris: {
        pools: [{ formula: "Manipulation + (Subterfuge or Intimidation) + Fame" }],
        source: "The Crimson Gutter, p. 153"
    },
    Sandman: {
        pools: [{ formula: "Dexterity + Stealth" }],
        source: "The Crimson Gutter, p. 153"
    },
    "Scene Queen": {
        pools: [{ formula: "Manipulation + Persuasion" }],
        source: "The Crimson Gutter, p. 153"
    },
    Siren: {
        pools: [{ formula: "Charisma + Subterfuge" }],
        source: "The Crimson Gutter, p. 153"
    },
    Extortionist: {
        pools: [
            { formula: "Strength + Intimidation", when: "for open coercion" },
            { formula: "Manipulation + Intimidation", when: "for subtle coercion" }
        ],
        source: "Players Guide, p. 107"
    },
    Graverobber: {
        pools: [
            { formula: "Resolve + Medicine", when: "to find a usable corpse" },
            {
                formula: "Manipulation + Insight",
                when: "to feed on mourners or other vulnerable people"
            }
        ],
        source: "Players Guide, p. 108"
    },
    "Grim Reaper": {
        pools: [{ formula: "Intelligence + (Awareness or Medicine)" }],
        source: "Players Guide, p. 108"
    },
    Montero: {
        pools: [
            { formula: "Intelligence + Stealth", when: "to plan the hunt with your retainers" },
            { formula: "Resolve + Stealth", when: "to wait out a well-practised plan" }
        ],
        source: "Players Guide, p. 108"
    },
    Pursuer: {
        pools: [
            { formula: "Intelligence + Investigation", when: "to choose prey who won't be missed" },
            { formula: "Stamina + Stealth", when: "for a long stalk" }
        ],
        source: "Players Guide, pp. 108–109"
    },
    Trapdoor: {
        pools: [
            { formula: "Charisma + Stealth", when: "to lure in guests" },
            { formula: "Dexterity + Stealth", when: "to feed on intruders" }
        ],
        note: "Finding your way around your den is a separate roll: Wits + Awareness + Haven dots.",
        source: "Players Guide, p. 109"
    },
    "Roadside Killer": {
        pools: [],
        note: "The book entry gives no fixed pool. Agree your approach with your Storyteller.",
        source: "Let the Streets Run Red, p. 76"
    },
    "": null
}
