/**
 * V5 dice scoring, ported from Saulot (dcbn `apps/bot/src/dice/v5RollResult.ts`)
 * with the owner's rulings on #528 applied:
 *   - Q15  messy critical = a pair of 10s with at least one Hunger 10.
 *   - Q16  bestial failure = a failed roll with a Hunger 1. Difficulty is
 *          optional; with none, a roll fails only on zero successes. The cap
 *          is 15.
 *   - Q17  a Willpower reroll takes up to 3 non-Hunger dice and the player
 *          picks them, so a die that already succeeded may be chosen.
 *   - Q19  successes on 6-10; a pair of 10s is 4 successes; Hunger dice
 *          replace regular dice, up to the pool.
 *
 * Nothing here touches Discord, the web app or the database.
 */
import { rollD10, rollSingle, type DieSource } from './roll';

// ── Constants ──────────────────────────────────────────────────

export const SUCCESS_THRESHOLD = 6;
export const MAX_DIFFICULTY = 15;
export const MAX_WILLPOWER_REROLL_DICE = 3;

// ── Outcome types ──────────────────────────────────────────────

export enum V5Outcome {
  TotalFailure = 'totalFailure',
  BestialFailure = 'bestialFailure',
  Failure = 'failure',
  Success = 'success',
  MessyCritical = 'messyCritical',
  Critical = 'critical',
}

export interface OutcomeInfo {
  label: string;
  color: number;
}

const OUTCOME_INFO: Record<V5Outcome, OutcomeInfo> = {
  [V5Outcome.TotalFailure]: { label: 'Total Failure', color: 0xffcc00 },
  [V5Outcome.BestialFailure]: { label: 'Bestial Failure', color: 0xcd0e0e },
  // Not 0x000000: Discord reads 0 as "no colour" and draws the embed with no side bar.
  [V5Outcome.Failure]: { label: 'Failed', color: 0x4f545c },
  [V5Outcome.Success]: { label: 'Success', color: 0x66ff33 },
  [V5Outcome.MessyCritical]: { label: 'Messy Critical', color: 0xff0066 },
  [V5Outcome.Critical]: { label: 'Critical', color: 0x66ffcc },
};

// ── Blood surge table (Blood Potency → bonus dice) ─────────────
// Matches `potencyEffects[n].surge` in apps/character-app/src/data/BloodPotency.ts
// for Blood Potency 0-10.

export function surgeBonus(bloodPotency: number): number {
  if (bloodPotency >= 9) return 6;
  if (bloodPotency >= 7) return 5;
  if (bloodPotency >= 5) return 4;
  if (bloodPotency >= 3) return 3;
  if (bloodPotency >= 1) return 2;
  return 1;
}

// ── Rouse checks ───────────────────────────────────────────────

export interface RouseResult {
  dice: number[];
  passed: boolean;
}

/** One Rouse die, or two (best of) when `reroll` is set. 6+ passes. */
export function rouseCheck(reroll: boolean, source: DieSource = rollSingle): RouseResult {
  const dice = [source(10)];
  if (reroll) dice.push(source(10));
  const passed = dice.some((d) => d >= SUCCESS_THRESHOLD);
  return { dice, passed };
}

export interface SurgeResult {
  die: number;
  passed: boolean;
}

export function surgeRouseCheck(source: DieSource = rollSingle): SurgeResult {
  const die = source(10);
  return { die, passed: die >= SUCCESS_THRESHOLD };
}

// ── Scoring ────────────────────────────────────────────────────

export interface ScoredRoll {
  total: number;
  /** Pairs of 10s counted (each is worth 4 successes in all). */
  critPairs: number;
  /** A pair of 10s in which at least one 10 is a Hunger die. */
  messyCritical: boolean;
  /** A failed roll on which a Hunger die shows 1. */
  bestialFailure: boolean;
  /** Fewer successes than the difficulty (1 when none was set). */
  failed: boolean;
  outcome: V5Outcome;
}

/**
 * Score a rolled pool. Each 6-9 is one success. Every 10 is one success and
 * each pair of 10s adds two more, so a pair is four. `difficulty` defaults to
 * 1, i.e. with none set a roll fails only on zero successes.
 */
export function scoreRoll(blackDice: number[], hungerDice: number[], difficulty = 1): ScoredRoll {
  let tens = 0;
  let hungerTens = 0;
  let total = 0;
  let hungerOne = false;

  for (const d of blackDice) {
    if (d === 10) {
      tens++;
      total++;
    } else if (d >= SUCCESS_THRESHOLD) {
      total++;
    }
  }
  for (const d of hungerDice) {
    if (d === 10) {
      tens++;
      hungerTens++;
      total++;
    } else if (d >= SUCCESS_THRESHOLD) {
      total++;
    } else if (d === 1) {
      hungerOne = true;
    }
  }

  const critPairs = Math.floor(tens / 2);
  total += critPairs * 2;

  // Hunger 10s are paired first, so a Hunger 10 is inside a pair whenever a
  // pair exists, whatever order the dice came up in.
  const messyCritical = critPairs > 0 && hungerTens > 0;
  const failed = total < difficulty;
  const bestialFailure = failed && hungerOne;

  let outcome: V5Outcome;
  if (bestialFailure) outcome = V5Outcome.BestialFailure;
  else if (total === 0) outcome = V5Outcome.TotalFailure;
  else if (failed) outcome = V5Outcome.Failure;
  else if (messyCritical) outcome = V5Outcome.MessyCritical;
  else if (critPairs > 0) outcome = V5Outcome.Critical;
  else outcome = V5Outcome.Success;

  return { total, critPairs, messyCritical, bestialFailure, failed, outcome };
}

// ── Main roll result ───────────────────────────────────────────

export interface V5RollInit {
  pool: number;
  /** Optional. Blank means no difficulty: the roll fails only on zero successes. */
  difficulty?: number;
  /** When set, a Blood Surge adds the Blood Potency bonus dice. */
  bloodPotency?: number;
  specialty?: boolean;
}

export class V5RollResult {
  readonly totalPool: number;
  /** The difficulty the player set, if any. */
  readonly difficultyInput: number | null;
  /** The threshold used for scoring: the difficulty, or 1 when none was set. */
  readonly difficulty: number;

  blackDice: number[] = [];
  hungerDice: number[] = [];
  /** `old→new` for each die rerolled with Willpower; null before a reroll. */
  rerolled: string[] | null = null;

  total = 0;
  margin = 0;
  outcome: V5Outcome = V5Outcome.Failure;
  outcomeInfo: OutcomeInfo = OUTCOME_INFO[V5Outcome.Failure];
  messyCritical = false;
  bestialFailure = false;

  surge: SurgeResult | null = null;
  rouse: RouseResult | null = null;

  private readonly source: DieSource;

  constructor(init: V5RollInit, source: DieSource = rollSingle) {
    const surgeAdd = init.bloodPotency != null ? surgeBonus(init.bloodPotency) : 0;
    const specAdd = init.specialty ? 1 : 0;
    this.totalPool = Math.max(1, init.pool + surgeAdd + specAdd);
    this.difficultyInput = init.difficulty != null && init.difficulty >= 1
      ? Math.min(init.difficulty, MAX_DIFFICULTY)
      : null;
    this.difficulty = this.difficultyInput ?? 1;
    this.source = source;
  }

  /** Whether a Willpower reroll can be offered: there is a regular die to pick. */
  get canReroll(): boolean {
    return this.rerolled === null && this.blackDice.length > 0;
  }

  /** Roll the pool, with Hunger dice replacing regular dice up to the pool size. */
  roll(hunger = 0): this {
    const hungerCount = Math.min(Math.max(0, hunger), this.totalPool);
    this.blackDice = rollD10(this.totalPool - hungerCount, this.source);
    this.hungerDice = rollD10(hungerCount, this.source);
    this.resolveOutcome();
    return this;
  }

  /**
   * Willpower reroll of the regular dice at the given positions (0-based, in
   * `blackDice` order). Up to 3, once per roll; a die that already succeeded
   * may be chosen. Hunger dice cannot be rerolled. Throws on a bad selection.
   */
  rerollDice(indices: number[]): void {
    if (this.rerolled !== null) throw new Error('This roll has already been rerolled.');
    const unique = [...new Set(indices)];
    if (unique.length === 0) throw new Error('Pick at least one die to reroll.');
    if (unique.length > MAX_WILLPOWER_REROLL_DICE) {
      throw new Error(`A Willpower reroll takes at most ${MAX_WILLPOWER_REROLL_DICE} dice.`);
    }
    if (unique.some((i) => !Number.isInteger(i) || i < 0 || i >= this.blackDice.length)) {
      throw new Error('That die is not part of this roll.');
    }

    const rerolled: string[] = [];
    for (const i of unique.sort((a, b) => a - b)) {
      const before = this.blackDice[i];
      const after = this.source(10);
      this.blackDice[i] = after;
      rerolled.push(`${before}→${after}`);
    }
    this.rerolled = rerolled;
    this.resolveOutcome();
  }

  /** Apply a Blood Surge Rouse check (after the roll). */
  applySurge(): void {
    this.surge = surgeRouseCheck(this.source);
  }

  /** Apply a Rouse check; with `reroll`, roll two dice and keep the best. */
  applyRouse(reroll: boolean): void {
    this.rouse = rouseCheck(reroll, this.source);
  }

  private resolveOutcome(): void {
    const scored = scoreRoll(this.blackDice, this.hungerDice, this.difficulty);
    this.total = scored.total;
    this.margin = scored.total - this.difficulty;
    this.outcome = scored.outcome;
    this.outcomeInfo = OUTCOME_INFO[scored.outcome];
    this.messyCritical = scored.messyCritical;
    this.bestialFailure = scored.bestialFailure;
  }
}
