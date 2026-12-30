import { z } from "zod";
import { attributesSchema } from "./Attributes.js";
import {
  powerSchema,
  ritualSchema,
  customDisciplineSchema,
} from "./Disciplines.js";
import { ceremonySchema } from "./Ceremonies.js";
import {
  clanNameSchema,
  disciplineNameSchema,
  predatorTypeNameSchema,
} from "./NameSchemas.js";
import { skillsSchema } from "./Skills.js";
import { specialtySchema } from "./Specialties.js";
import { clans } from "./Clans";
import { getAllKnownMeritsAndFlaws, getKnownBackgroundNames } from "./MeritsAndFlaws";
import type { Power } from "./Disciplines.js";
import {
  STANDARD_ANCILLA_BASE_BLOOD_POTENCY,
  STANDARD_ANCILLA_HUMANITY_CHANGE,
  generationBaseBloodPotency,
} from "./BloodPotencyBase";

export const inMemoriamEraSchema = z.object({
  type: z.enum(["adversity", "calm", "intrigue", "excess", "violence", "sorcery", "torpor"]),
  gambit_taken: z.boolean().default(false),
  gambit_roll: z.number().min(1).max(10).optional(),
  xp_gained: z.number().default(0),
  humanity_loss: z.number().default(0),
  touchstone_sacrificed: z.string().optional(),
})

export type InMemoriamEra = z.infer<typeof inMemoriamEraSchema>
export type InMemoriamEraType = InMemoriamEra["type"]

export const eraXpSpendSchema = z.object({
  pool: z.enum(["skills", "disciplines", "sorcery", "free"]),
  category: z.enum(["skill", "discipline", "attribute", "ritual", "ceremony"]),
  label: z.string(),
  from_level: z.number(),
  to_level: z.number(),
  xp_cost: z.number(),
  skill_name: z.string().optional(),
  discipline_name: z.string().optional(),
  power_name: z.string().optional(),
  attribute_name: z.string().optional(),
  ritual_name: z.string().optional(),
  ceremony_name: z.string().optional(),
})

export type EraXpSpend = z.infer<typeof eraXpSpendSchema>

export const inMemoriamSchema = z.object({
  use_standard: z.boolean(),
  embrace_age: z.enum(["", "up_to_100", "up_to_150", "over_150"]).default(""),
  eras: z.array(inMemoriamEraSchema).default([]),
  total_xp: z.number().default(0),
  total_humanity_loss: z.number().default(0),
  humanity_sacrifice: z.boolean().optional().default(false),
  starting_touchstones: z.array(z.object({ name: z.string(), conviction: z.string() })).default([]),
  era_xp_spends: z.array(eraXpSpendSchema).optional().default([]),
})

export type InMemoram = z.infer<typeof inMemoriamSchema>

export const meritFlawSchema = z.object({
  name: z.string(),
  // 0 is allowed: Ingrained Discipline is a flaw that costs no dots (#475).
  level: z.number().min(0).int(),
  summary: z.string(),
  excludes: z.string().array(),
  // What the entry applies to, for ones that need it: the Discipline an
  // Ingrained Discipline flaw is taken for (#475). Optional so older sheets
  // load unchanged.
  detail: z.string().optional(),
  // Mystic of the Void (#481): the Oblivion powers it counts as known, by name.
  // Optional so older sheets load unchanged; judged by data/MysticOfTheVoid.ts.
  powers: z.string().array().optional(),
  type: z.union([z.literal("merit"), z.literal("flaw")]),
  // A loresheet dot bought with Freebies (#479): which sheet and dot, so the
  // web app can place it even if the sheet's name changes or two sheets share
  // one (The Book of Nod). Merits saved before this carry only the name.
  loresheet_id: z.string().optional(),
  loresheet_dot: z.number().int().optional(),
  // On a flaw: the background it modifies, by name (Haven for Creepy, #264).
  // Set when the draft is saved (backgroundFlawLinks.ts); the web app only
  // trusts it while the sheet still holds that background.
  background: z.string().optional(),
});

export type MeritFlaw = z.infer<typeof meritFlawSchema>;

export const backgroundStorySchema = z.object({
  text: z.string().optional().default(""),
  // Influence sphere (influence_spheres.json) for Allies, Contacts and Influence.
  sphere: z.string().optional().default(""),
});

export type BackgroundStory = z.infer<typeof backgroundStorySchema>;

export const touchstoneSchema = z.object({
  name: z.string(),
  description: z.string(),
  conviction: z.string(),
});

export type Touchstone = z.infer<typeof touchstoneSchema>;

/**
 * One thing bought on the Starting XP step. The item itself is also on the
 * sheet; this records that XP paid for it. Cost is never stored: ccPurchases.ts
 * and apps/web/app/cc_xp.py each work it out.
 */
export const ccXpPurchaseSchema = z.object({
  kind: z.enum(["discipline", "specialty", "merit", "background", "ritual", "ceremony"]),
  // Power, specialty, merit, background, ritual or ceremony name.
  name: z.string(),
  discipline: z.string().optional(),
  skill: z.string().optional(),
  // Rituals and ceremonies.
  level: z.number().min(1).int().optional(),
  // Merits and backgrounds: dots bought, and the rating they were added to.
  dots: z.number().min(1).int().optional(),
  from: z.number().min(0).int().optional(),
  // A merit that needs a detail (Linguistics: which language), written when it is
  // bought. Kept here because the sheet's item is rebuilt from the purchase on
  // every replay (#482).
  detail: z.string().optional(),
  // Mystic of the Void (#481): the powers it was bought with, kept for the same
  // reason as `detail`: the sheet's entry is rebuilt from the purchase on replay.
  powers: z.string().array().optional(),
});

export type CcXpPurchase = z.infer<typeof ccXpPurchaseSchema>;

export const schemaVersion = 11;

export const characterSchema = z.object({
  id: z.string().optional().default(""),
  name: z.string(),
  description: z.string(),
  sire: z.string(),
  player: z.string().optional().default(""),
  chronicle: z.string().optional().default(""),
  sect: z.string().optional().default(""),
  // Optional note of which coterie the player plans to join or form (#429). For
  // staff only; nothing acts on it. Absent on every earlier draft, so it needs no
  // version bump or patch; a malformed stored value reads as absent.
  coterie_plan: z
    .object({
      mode: z.enum(["join", "form", "none"]),
      name: z.string().default(""),
      note: z.string().default(""),
    })
    .optional()
    .catch(undefined),

  clan: clanNameSchema,
  predatorType: z.object({
    name: predatorTypeNameSchema,
    pickedDiscipline: disciplineNameSchema,
    pickedSpecialties: specialtySchema.array(),
    pickedMeritsAndFlaws: meritFlawSchema.array(),
  }),
  touchstones: touchstoneSchema.array(),
  ambition: z.string(),
  desire: z.string(),

  attributes: attributesSchema,
  skills: skillsSchema,
  skillSpecialties: specialtySchema.array(),
  availableDisciplineNames: disciplineNameSchema.array(),
  disciplines: powerSchema.array(),
  rituals: ritualSchema.array(),
  ceremonies: ceremonySchema.array().optional().default([]),
  customDisciplines: z
    .record(disciplineNameSchema, customDisciplineSchema)
    .optional()
    .default({}),

  bloodPotency: z.number().min(0).int(),
  generation: z.number().min(0).int(),

  maxHealth: z.number().min(0).int(),
  willpower: z.number().min(0).int(),
  experience: z.number().min(0).int(),
  humanity: z.number().min(0).int(),

  merits: meritFlawSchema.array(),
  flaws: meritFlawSchema.array(),
  backgrounds: meritFlawSchema.array().optional().default([]),
  // Write-ups for backgrounds and flaws, keyed by the group key in
  // packages/rules/background_stories.json (#494). Required before submission.
  background_stories: z
    .record(z.string(), backgroundStorySchema)
    .optional()
    .default({}),

  notes: z.string().optional().default(""),

  // MCbN character creator extensions
  draft_id: z.string().optional().default(""),
  age_category: z.enum(["", "mortal", "fledgling", "ghoul", "neonate", "ancilla"]).optional().default(""),
  cc_xp_budget: z.number().optional().default(0),
  inherited_xp: z.number().optional().default(0),
  // Attribute/skill ratings as they stood when the XP-spending step was first
  // entered. Persisted (not component state) so creation spend survives a
  // reload — without this the baseline reset to the already-raised values and
  // the player got their whole budget back. Absent on pre-v8 drafts.
  cc_base_attributes: z.record(z.string(), z.number()).optional(),
  cc_base_skills: z.record(z.string(), z.number()).optional(),
  cc_xp_purchases: ccXpPurchaseSchema.array().optional().default([]),
  submission_notes: z.string().optional().default(""),
  loresheet_purchases: z
    .array(z.object({
      loresheet_id: z.string(),
      dot: z.number().min(1).max(5).int(),
      dot_name: z.string().optional(),
      description: z.string().optional(),
    }))
    .optional()
    .default([]),
  // Choices the player made about what loresheet dots grant (#479): how dots
  // are split, which option was taken, a specialty's name. Keyed by
  // choiceKey() in loresheetEffects.ts; entries for dots no longer held are
  // ignored.
  loresheet_choices: z
    .record(
      z.string(),
      z.object({
        split: z.record(z.string(), z.number().int().min(0)).optional(),
        pick: z.number().int().min(0).optional(),
        specialty: z.string().optional(),
      })
    )
    .optional()
    .default({}),
  in_memoriam: inMemoriamSchema.optional(),
  im_generation: z.enum(["", "12", "11-10", "9-8"]).optional().default(""),
  im_discipline_spread: z.enum(["", "focused", "strategic"]).optional().default(""),

  ephemeral: z.object({
    hunger: z.number().min(0).int(),
    superficialDamage: z.number().min(0).int(),
    aggravatedDamage: z.number().min(0).int(),
    superficialWillpowerDamage: z.number().min(0).int(),
    aggravatedWillpowerDamage: z.number().min(0).int(),
    humanityStains: z.number().min(0).int(),
    experienceSpent: z.number().min(0).int(),
  }),
  version: z.number().int().positive().optional().default(schemaVersion),
  characterVersion: z.number().int().min(0).optional().default(0),
});

export type Character = z.infer<typeof characterSchema>;

export const getEmptyCharacter = (): Character => {
  return {
    id: "",
    name: "",
    description: "",
    sire: "",
    player: "",
    chronicle: "",
    sect: "",

    clan: "",
    predatorType: {
      name: "",
      pickedDiscipline: "",
      pickedSpecialties: [],
      pickedMeritsAndFlaws: [],
    },
    touchstones: [],
    ambition: "",
    desire: "",

    attributes: {
      strength: 1,
      dexterity: 1,
      stamina: 1,
      charisma: 1,
      manipulation: 1,
      composure: 1,
      intelligence: 1,
      wits: 1,
      resolve: 1,
    },
    skills: {
      athletics: 0,
      brawl: 0,
      craft: 0,
      drive: 0,
      firearms: 0,
      melee: 0,
      larceny: 0,
      stealth: 0,
      survival: 0,
      "animal ken": 0,
      etiquette: 0,
      insight: 0,
      intimidation: 0,
      leadership: 0,
      performance: 0,
      persuasion: 0,
      streetwise: 0,
      subterfuge: 0,
      academics: 0,
      awareness: 0,
      finance: 0,
      investigation: 0,
      medicine: 0,
      occult: 0,
      politics: 0,
      science: 0,
      technology: 0,
    },
    skillSpecialties: [],
    availableDisciplineNames: [],
    disciplines: [],
    rituals: [],
    ceremonies: [],
    customDisciplines: {},

    bloodPotency: 0,
    generation: 0,

    maxHealth: 0,
    willpower: 0,
    experience: 0,
    humanity: 0,

    backgrounds: [],
    background_stories: {},
    merits: [],
    flaws: [],

    notes: "",

    draft_id: "",
    age_category: "",
    cc_xp_budget: 0,
    inherited_xp: 0,
    submission_notes: "",
    cc_xp_purchases: [],
    loresheet_purchases: [],
    loresheet_choices: {},
    in_memoriam: undefined,
    im_generation: "",
    im_discipline_spread: "",

    ephemeral: {
      hunger: 0,
      superficialDamage: 0,
      aggravatedDamage: 0,
      superficialWillpowerDamage: 0,
      aggravatedWillpowerDamage: 0,
      humanityStains: 0,
      experienceSpent: 0,
    },
    version: schemaVersion,
    characterVersion: 0,
  };
};

export const containsBloodSorcery = (powers: Power[]) =>
  powers.filter((power) => power.discipline === "blood sorcery").length > 0;

export const containsOblivion = (powers: Power[]) =>
  powers.filter((power) => power.discipline === "oblivion").length > 0;

export const applyCharacterCompatibilityPatches = (
  parsed: Record<string, unknown>,
): void => {
  if (!parsed["rituals"]) parsed["rituals"] = [];
  if (!parsed["ceremonies"]) parsed["ceremonies"] = [];
  if (parsed["predatorType"]) {
    const predatorType = parsed["predatorType"] as Record<string, unknown>;
    if (!predatorType["pickedMeritsAndFlaws"]) {
      predatorType["pickedMeritsAndFlaws"] = [];
    }
  }
  if (!parsed["availableDisciplineNames"]) {
    // backwards compatibility for characters that were saved before Caitiff were added
    const clan = clanNameSchema.parse(parsed["clan"]);
    const clanDisciplines = clans[clan].nativeDisciplines;

    parsed["availableDisciplineNames"] = Array.from(new Set(clanDisciplines));
  }
  if (!parsed["notes"]) parsed["notes"] = "";
  if (!parsed["draft_id"]) parsed["draft_id"] = "";
  if (!parsed["age_category"]) parsed["age_category"] = "";
  if (parsed["cc_xp_budget"] === undefined) parsed["cc_xp_budget"] = 0;
  if (parsed["inherited_xp"] === undefined) parsed["inherited_xp"] = 0;
  if (parsed["submission_notes"] === undefined) parsed["submission_notes"] = "";
  if (!Array.isArray(parsed["loresheet_purchases"])) parsed["loresheet_purchases"] = [];
  if (parsed["im_generation"] === undefined) parsed["im_generation"] = "";
  if (parsed["im_discipline_spread"] === undefined) parsed["im_discipline_spread"] = "";
  if (!parsed["id"]) parsed["id"] = "";
  if (!parsed["player"]) parsed["player"] = "";
  if (!parsed["chronicle"]) parsed["chronicle"] = "";
  if (!parsed["sect"]) parsed["sect"] = "";
  if (!parsed["customDisciplines"]) parsed["customDisciplines"] = {};
  if (!parsed["ephemeral"]) {
    // backwards compatibility for characters that were saved before ephemeral was added
    parsed["ephemeral"] = {
      hunger: 0,
      superficialDamage: 0,
      aggravatedDamage: 0,
      superficialWillpowerDamage: 0,
      aggravatedWillpowerDamage: 0,
      humanityStains: 0,
      experienceSpent: 0,
    };
  } else {
    // Ensure all ephemeral fields exist, defaulting to 0 if missing
    const ephemeral = parsed["ephemeral"] as Record<string, unknown>;
    parsed["ephemeral"] = {
      hunger: ephemeral["hunger"] ?? 0,
      superficialDamage: ephemeral["superficialDamage"] ?? 0,
      aggravatedDamage: ephemeral["aggravatedDamage"] ?? 0,
      superficialWillpowerDamage: ephemeral["superficialWillpowerDamage"] ?? 0,
      aggravatedWillpowerDamage: ephemeral["aggravatedWillpowerDamage"] ?? 0,
      humanityStains: ephemeral["humanityStains"] ?? 0,
      experienceSpent: ephemeral["experienceSpent"] ?? 0,
    };
  }

  patchV2ToV3Compatibility(parsed);
  patchV3ToV4Compatibility(parsed);
  patchV5ToV6Compatibility(parsed);
  patchV6ToV7Compatibility(parsed);
  patchV7ToV8Compatibility(parsed);
  patchV8ToV9Compatibility(parsed);
  patchV9ToV10Compatibility(parsed);
  patchV10ToV11Compatibility(parsed);

  parsed["version"] = schemaVersion;
};

/**
 * Validates character data read back from a server draft, upgrading it first.
 *
 * Patches run before validation, not only when it fails: fields like
 * `backgrounds` have schema defaults, so an old draft can validate as it stands
 * and silently lose data the patches would have moved. Throws if it is invalid.
 */
export const parseStoredDraft = (data: Record<string, unknown>): Character => {
  applyCharacterCompatibilityPatches(data);
  return characterSchema.parse(data);
};

/**
 * v8 persists the creation-XP baseline (cc_base_attributes/cc_base_skills).
 *
 * Deliberately does NOT backfill them from the character's current ratings.
 * A pre-v8 draft may already have spent XP on attributes/skills, and seeding
 * the baseline from the raised values would record that spend as zero —
 * silently refunding the player. Leaving them absent makes computeCcXpSpent
 * fall back to loresheet-only spend, which is what the sidebar already showed
 * for those drafts, so nothing regresses. Baselines are captured for real when
 * the player next enters the XP step.
 */
export const patchV7ToV8Compatibility = (
  parsed: Record<string, unknown>,
): void => {
  const version = typeof parsed["version"] === "number" ? (parsed["version"] as number) : 0;
  if (version >= 8) return;
  // No data migration needed — the new fields are optional by design.
};

/** v9 records Starting XP purchases. Nothing could be bought before it. */
export const patchV8ToV9Compatibility = (
  parsed: Record<string, unknown>,
): void => {
  if (!Array.isArray(parsed["cc_xp_purchases"])) parsed["cc_xp_purchases"] = [];
};

/**
 * v10 records loresheet choices (loresheet_choices: splits, picks, specialty
 * names) and tags Freebies loresheet dots with loresheet_id/loresheet_dot
 * (#479). No choice could be made before it, so an older draft starts with
 * none; its untagged Freebies dots are still found by their "Sheet: Dot" or
 * older bare names, so nothing is rewritten.
 */
export const patchV9ToV10Compatibility = (
  parsed: Record<string, unknown>,
): void => {
  const choices = parsed["loresheet_choices"];
  if (!choices || typeof choices !== "object" || Array.isArray(choices)) parsed["loresheet_choices"] = {};
};

/**
 * v11 gives a Standard Ancilla its card's starting Blood Potency 2 and -1 Humanity
 * (#626). Before it, the creator recomputed both from the generation and predator
 * type alone, so a Standard Ancilla was saved with Blood Potency 1 and Humanity 7.
 *
 * Only a Standard Ancilla (age category ancilla, In Memoriam record with
 * use_standard) saved at a version below 11 is touched; everything else, and a
 * character already stamped 11, is left alone. The change is applied as a
 * difference to the stored numbers, not a recompute, so a predator type's change
 * stays on top and a Humanity or Blood Potency the sheet has moved since is kept.
 * A version that is missing cannot be told from one already fixed, so it is left.
 */
export const patchV10ToV11Compatibility = (
  parsed: Record<string, unknown>,
): void => {
  const version = parsed["version"];
  if (typeof version !== "number" || version >= 11) return;
  const inMemoriam = parsed["in_memoriam"];
  if (
    parsed["age_category"] !== "ancilla" ||
    !inMemoriam ||
    typeof inMemoriam !== "object" ||
    (inMemoriam as Record<string, unknown>)["use_standard"] !== true
  ) {
    return;
  }
  const generation = typeof parsed["generation"] === "number" ? parsed["generation"] : undefined;
  const bloodPotency = parsed["bloodPotency"];
  if (typeof bloodPotency === "number") {
    parsed["bloodPotency"] = Math.max(
      0,
      bloodPotency + STANDARD_ANCILLA_BASE_BLOOD_POTENCY - generationBaseBloodPotency(generation),
    );
  }
  const humanity = parsed["humanity"];
  if (typeof humanity === "number") {
    parsed["humanity"] = Math.max(0, humanity + STANDARD_ANCILLA_HUMANITY_CHANGE);
  }
};

export const patchV2ToV3Compatibility = (
  parsed: Record<string, unknown>,
): void => {
  const knownMeritsAndFlaws = getAllKnownMeritsAndFlaws();

  const updateMeritFlawExcludes = (meritFlaw: Record<string, unknown>) => {
    const name = meritFlaw["name"];
    if (typeof name === "string") {
      const known = knownMeritsAndFlaws.get(name);
      meritFlaw["excludes"] = known?.excludes ?? [];
    }
  };

  if (Array.isArray(parsed["merits"])) {
    parsed["merits"].forEach((merit: unknown) => {
      if (merit && typeof merit === "object") {
        updateMeritFlawExcludes(merit as Record<string, unknown>);
      }
    });
  }

  if (Array.isArray(parsed["flaws"])) {
    parsed["flaws"].forEach((flaw: unknown) => {
      if (flaw && typeof flaw === "object") {
        updateMeritFlawExcludes(flaw as Record<string, unknown>);
      }
    });
  }

  if (parsed["predatorType"]) {
    const predatorType = parsed["predatorType"] as Record<string, unknown>;
    if (Array.isArray(predatorType["pickedMeritsAndFlaws"])) {
      predatorType["pickedMeritsAndFlaws"].forEach((meritFlaw: unknown) => {
        if (meritFlaw && typeof meritFlaw === "object") {
          updateMeritFlawExcludes(meritFlaw as Record<string, unknown>);
        }
      });
    }
  }
};

export const patchV3ToV4Compatibility = (
  parsed: Record<string, unknown>,
): void => {
  if (
    parsed["characterVersion"] === undefined ||
    parsed["characterVersion"] === null
  ) {
    parsed["characterVersion"] = 0;
  }
};

export const patchV5ToV6Compatibility = (
  parsed: Record<string, unknown>,
): void => {
  if (!Array.isArray(parsed["ceremonies"])) {
    parsed["ceremonies"] = [];
  }
};

export const patchV6ToV7Compatibility = (
  parsed: Record<string, unknown>,
): void => {
  // Separate backgrounds out of merits into their own top-level array.
  // Pre-v7 characters stored backgrounds mixed into merits[]; we move them here.
  if (!Array.isArray(parsed["backgrounds"])) {
    const knownBgNames = getKnownBackgroundNames()
    const merits = Array.isArray(parsed["merits"]) ? (parsed["merits"] as Record<string, unknown>[]) : []
    parsed["backgrounds"] = merits.filter((m) => typeof m["name"] === "string" && knownBgNames.has(m["name"] as string))
    parsed["merits"] = merits.filter((m) => typeof m["name"] === "string" && !knownBgNames.has(m["name"] as string))
  }
};
