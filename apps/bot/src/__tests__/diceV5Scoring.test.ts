import { describe, expect, it } from 'vitest';
import {
  MAX_DIFFICULTY,
  V5Outcome,
  V5RollResult,
  rouseCheck,
  scoreRoll,
  surgeBonus,
  surgeRouseCheck,
} from '../dice';
import type { DieSource } from '../dice';

/** A die source that hands out the given faces in order, then fails loudly. */
function dice(...faces: number[]): DieSource {
  const queue = [...faces];
  return () => {
    const next = queue.shift();
    if (next === undefined) throw new Error('die source ran out');
    return next;
  };
}

describe('scoreRoll: successes (#528 Q19)', () => {
  it('counts 6-10 as successes and 1-5 as none', () => {
    expect(scoreRoll([1, 2, 3, 4, 5], []).total).toBe(0);
    expect(scoreRoll([6, 7, 8, 9], []).total).toBe(4);
  });

  it('scores a lone 10 as one success, a pair of 10s as four', () => {
    expect(scoreRoll([10, 3], []).total).toBe(1);
    expect(scoreRoll([10, 10], []).total).toBe(4);
    expect(scoreRoll([10, 10, 10], []).total).toBe(5);
    expect(scoreRoll([10, 10, 10, 10], []).total).toBe(8);
  });

  it('pairs a regular 10 with a Hunger 10', () => {
    expect(scoreRoll([10], [10]).total).toBe(4);
  });
});

describe('scoreRoll: messy critical (#528 Q15)', () => {
  it('is a pair of 10s with at least one Hunger 10', () => {
    const scored = scoreRoll([10], [10]);
    expect(scored.messyCritical).toBe(true);
    expect(scored.outcome).toBe(V5Outcome.MessyCritical);
  });

  it('is a plain critical when both 10s are regular dice', () => {
    const scored = scoreRoll([10, 10], [3]);
    expect(scored.messyCritical).toBe(false);
    expect(scored.outcome).toBe(V5Outcome.Critical);
  });

  it('is not messy for a lone Hunger 10 with no pair', () => {
    const scored = scoreRoll([7], [10]);
    expect(scored.total).toBe(2);
    expect(scored.messyCritical).toBe(false);
    expect(scored.outcome).toBe(V5Outcome.Success);
  });

  it('is messy when a Hunger 10 is the third ten alongside a regular pair', () => {
    expect(scoreRoll([10, 10], [10]).messyCritical).toBe(true);
  });

  it('a pair that still misses a high difficulty is a failure, not a critical', () => {
    // A pair is 4 successes, so it only misses a difficulty above 4.
    const scored = scoreRoll([10], [10], 5);
    expect(scored.failed).toBe(true);
    expect(scored.outcome).toBe(V5Outcome.Failure);
  });
});

describe('scoreRoll: bestial failure (#528 Q16)', () => {
  it('is a failed roll with a Hunger 1', () => {
    const scored = scoreRoll([2, 3], [1]);
    expect(scored.bestialFailure).toBe(true);
    expect(scored.outcome).toBe(V5Outcome.BestialFailure);
  });

  it('is not bestial when the roll succeeds, whatever the Hunger dice show', () => {
    const scored = scoreRoll([8, 9], [1]);
    expect(scored.total).toBe(2);
    expect(scored.failed).toBe(false);
    expect(scored.bestialFailure).toBe(false);
    expect(scored.outcome).toBe(V5Outcome.Success);
  });

  it('is not bestial for a regular 1', () => {
    const scored = scoreRoll([1, 1], [4]);
    expect(scored.bestialFailure).toBe(false);
    expect(scored.outcome).toBe(V5Outcome.TotalFailure);
  });

  it('is bestial when successes fall short of a difficulty, with a Hunger 1', () => {
    const scored = scoreRoll([8], [1], 3);
    expect(scored.total).toBe(1);
    expect(scored.bestialFailure).toBe(true);
  });
});

describe('scoreRoll: difficulty (#528 Q16)', () => {
  it('with none set fails only on zero successes', () => {
    expect(scoreRoll([6], []).failed).toBe(false);
    expect(scoreRoll([5], []).failed).toBe(true);
    expect(scoreRoll([5], []).outcome).toBe(V5Outcome.TotalFailure);
  });

  it('fails with fewer successes than the difficulty and succeeds on meeting it', () => {
    expect(scoreRoll([6, 7], [], 3).outcome).toBe(V5Outcome.Failure);
    expect(scoreRoll([6, 7, 8], [], 3).outcome).toBe(V5Outcome.Success);
    expect(scoreRoll([6, 7, 8, 9], [], 3).failed).toBe(false);
  });

  it('keeps the zero-success outcome for zero successes even under a difficulty', () => {
    expect(scoreRoll([2], [], 3).outcome).toBe(V5Outcome.TotalFailure);
  });
});

describe('V5RollResult', () => {
  it('splits Hunger dice out of the pool', () => {
    const result = new V5RollResult({ pool: 5 }, dice(7, 7, 7, 2, 1)).roll(2);
    expect(result.blackDice).toEqual([7, 7, 7]);
    expect(result.hungerDice).toEqual([2, 1]);
    expect(result.total).toBe(3);
  });

  it('lets Hunger replace regular dice up to the pool and no further', () => {
    const result = new V5RollResult({ pool: 2 }, dice(3, 4)).roll(5);
    expect(result.blackDice).toEqual([]);
    expect(result.hungerDice).toEqual([3, 4]);
  });

  it('treats a missing or blank difficulty as none, and caps it at 15', () => {
    expect(new V5RollResult({ pool: 3 }).difficultyInput).toBeNull();
    expect(new V5RollResult({ pool: 3 }).difficulty).toBe(1);
    expect(new V5RollResult({ pool: 3, difficulty: 0 }).difficultyInput).toBeNull();
    expect(new V5RollResult({ pool: 3, difficulty: 4 }).difficultyInput).toBe(4);
    expect(MAX_DIFFICULTY).toBe(15);
    expect(new V5RollResult({ pool: 3, difficulty: 99 }).difficultyInput).toBe(15);
  });

  it('reports the margin against the difficulty', () => {
    const result = new V5RollResult({ pool: 2, difficulty: 3 }, dice(8, 9)).roll(0);
    expect(result.total).toBe(2);
    expect(result.margin).toBe(-1);
    expect(result.outcome).toBe(V5Outcome.Failure);
  });

  it('adds the specialty die and the Blood Surge dice to the pool', () => {
    expect(new V5RollResult({ pool: 4, specialty: true }).totalPool).toBe(5);
    expect(new V5RollResult({ pool: 4, bloodPotency: 3 }).totalPool).toBe(7);
    expect(new V5RollResult({ pool: 4, bloodPotency: 3, specialty: true }).totalPool).toBe(8);
  });

  it('never rolls an empty pool', () => {
    expect(new V5RollResult({ pool: 0 }).totalPool).toBe(1);
  });
});

describe('Blood Surge table', () => {
  // Same numbers as potencyEffects[n].surge in the character app's BloodPotency.ts.
  it.each([
    [0, 1], [1, 2], [2, 2], [3, 3], [4, 3], [5, 4], [6, 4], [7, 5], [8, 5], [9, 6], [10, 6],
  ])('Blood Potency %i adds %i dice', (bp, bonus) => {
    expect(surgeBonus(bp)).toBe(bonus);
  });

  it('rolls a surge Rouse die only when asked, and 6+ passes', () => {
    expect(surgeRouseCheck(dice(6))).toEqual({ die: 6, passed: true });
    expect(surgeRouseCheck(dice(5))).toEqual({ die: 5, passed: false });
    const result = new V5RollResult({ pool: 1, bloodPotency: 0 }, dice(7, 7, 2)); // 1 + 1 surge die, then the surge Rouse die
    result.roll(0);
    expect(result.surge).toBeNull();
    result.applySurge();
    expect(result.surge).toEqual({ die: 2, passed: false });
  });
});

describe('Rouse check', () => {
  it('rolls one die: 6+ passes, 5 and under fails', () => {
    expect(rouseCheck(false, dice(6))).toEqual({ dice: [6], passed: true });
    expect(rouseCheck(false, dice(5))).toEqual({ dice: [5], passed: false });
  });

  it('with the reroll rolls two dice and passes if either is 6+', () => {
    expect(rouseCheck(true, dice(2, 8))).toEqual({ dice: [2, 8], passed: true });
    expect(rouseCheck(true, dice(2, 3))).toEqual({ dice: [2, 3], passed: false });
  });
});

describe('Willpower reroll (#528 Q17)', () => {
  function rolled(black: number[], hunger: number[], reroll: number[]) {
    const result = new V5RollResult({ pool: black.length + hunger.length }, dice(...black, ...hunger, ...reroll));
    return result.roll(hunger.length);
  }

  it('rerolls only the chosen dice', () => {
    const result = rolled([2, 3, 8, 9], [4], [10, 6]);
    result.rerollDice([0, 3]);
    expect(result.blackDice).toEqual([10, 3, 8, 6]);
    expect(result.hungerDice).toEqual([4]);
    expect(result.rerolled).toEqual(['2→10', '9→6']);
  });

  it('may include a die that already succeeded', () => {
    const result = rolled([9, 2], [], [1]);
    result.rerollDice([0]);
    expect(result.blackDice).toEqual([1, 2]);
    expect(result.total).toBe(0);
  });

  it('allows three dice and refuses a fourth', () => {
    const result = rolled([1, 1, 1, 1], [], [6, 6, 6]);
    expect(() => result.rerollDice([0, 1, 2, 3])).toThrow(/at most 3/);
    expect(result.rerolled).toBeNull();
    result.rerollDice([0, 1, 2]);
    expect(result.blackDice).toEqual([6, 6, 6, 1]);
  });

  it('refuses a die that is not in the roll, an empty pick, and a second reroll', () => {
    const result = rolled([1, 2], [3], [7, 7]);
    expect(() => result.rerollDice([2])).toThrow(/not part of this roll/);
    expect(() => result.rerollDice([-1])).toThrow(/not part of this roll/);
    expect(() => result.rerollDice([])).toThrow(/at least one/);
    result.rerollDice([0]);
    expect(() => result.rerollDice([1])).toThrow(/already been rerolled/);
  });

  it('counts a repeated pick once', () => {
    const result = rolled([1, 2], [], [9]);
    result.rerollDice([1, 1]);
    expect(result.rerolled).toEqual(['2→9']);
  });

  it('rescores after a reroll: a Hunger 1 stops being bestial once the roll succeeds', () => {
    const result = rolled([2, 3], [1], [7]);
    expect(result.outcome).toBe(V5Outcome.BestialFailure);
    result.rerollDice([0]);
    expect(result.total).toBe(1);
    expect(result.outcome).toBe(V5Outcome.Success);
    expect(result.bestialFailure).toBe(false);
  });

  it('is offered only when there is a regular die and no reroll yet', () => {
    expect(rolled([2], [], [6]).canReroll).toBe(true);
    const allHunger = new V5RollResult({ pool: 2 }, dice(3, 4)).roll(5);
    expect(allHunger.canReroll).toBe(false);
    const done = rolled([2], [], [6]);
    done.rerollDice([0]);
    expect(done.canReroll).toBe(false);
  });
});
