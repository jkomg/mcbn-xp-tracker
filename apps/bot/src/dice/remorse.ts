import { rollD10, type DieSource } from './roll';
import { SUCCESS_THRESHOLD } from './v5RollResult';

export const HUMANITY_BOXES = 10;

/** Dice for a Remorse roll: the unmarked Humanity boxes, at least 1 (#528 Q19). */
export function remorsePoolSize(humanity: number, stains: number): number {
  return Math.max(1, HUMANITY_BOXES - humanity - stains);
}

export interface RemorseResult {
  pool: number;
  dice: number[];
  successes: number;
  /** Any success passes. */
  passed: boolean;
  /** Humanity after the roll: unchanged on a pass, down 1 (floor 0) on a fail. */
  newHumanity: number;
}

/**
 * Remorse passes on any success. A failure costs 1 Humanity; Stains clear
 * either way. This reports the result only; nothing is saved anywhere.
 */
export function remorseRoll(humanity: number, stains: number, source?: DieSource): RemorseResult {
  const pool = remorsePoolSize(humanity, stains);
  const dice = rollD10(pool, source);
  const successes = dice.filter((d) => d >= SUCCESS_THRESHOLD).length;
  const passed = successes > 0;
  return {
    pool,
    dice,
    successes,
    passed,
    newHumanity: passed ? humanity : Math.max(0, humanity - 1),
  };
}
