import { z } from "zod";

// Kept out of Character.ts so PredatorType.ts can use it without an import cycle
// (Character.ts reads Blood Potency, which reads PredatorType).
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
  // What this belongs to, the id others name this one by, its nickname, and whether it is a
  // coterie asset. Set by the web app once a sheet is approved (backgroundOwners.ts); listed
  // so a save keeps them.
  belongs_to: z.string().optional(),
  uid: z.string().optional(),
  nickname: z.string().optional(),
  coterie: z.string().optional(),
});

export type MeritFlaw = z.infer<typeof meritFlawSchema>;
