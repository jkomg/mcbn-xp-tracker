import { randomInt } from 'node:crypto';

/** Returns a whole number from 1 to `sides` inclusive. Injected in tests. */
export type DieSource = (sides: number) => number;

/** Roll a single die with the given number of sides (1–sides inclusive). */
export function rollSingle(sides: number): number {
  return randomInt(1, sides + 1);
}

/** Roll `quantity` d10s and return the individual results. */
export function rollD10(quantity: number, source: DieSource = rollSingle): number[] {
  const results: number[] = [];
  for (let i = 0; i < quantity; i++) {
    results.push(source(10));
  }
  return results;
}
