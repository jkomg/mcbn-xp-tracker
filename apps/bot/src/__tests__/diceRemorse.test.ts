import { describe, expect, it } from 'vitest';
import { remorsePoolSize, remorseRoll } from '../dice';
import type { DieSource } from '../dice';

function dice(...faces: number[]): DieSource {
  const queue = [...faces];
  return () => {
    const next = queue.shift();
    if (next === undefined) throw new Error('die source ran out');
    return next;
  };
}

describe('remorsePoolSize (#528 Q19)', () => {
  it('is the unmarked Humanity boxes: 10 - Humanity - Stains', () => {
    expect(remorsePoolSize(7, 1)).toBe(2);
    expect(remorsePoolSize(5, 2)).toBe(3);
    expect(remorsePoolSize(1, 1)).toBe(8);
  });

  it('is at least 1 die', () => {
    expect(remorsePoolSize(9, 1)).toBe(1);
    expect(remorsePoolSize(10, 3)).toBe(1);
    expect(remorsePoolSize(7, 5)).toBe(1);
  });
});

describe('remorseRoll', () => {
  it('passes on any success and keeps Humanity', () => {
    const result = remorseRoll(7, 1, dice(3, 6));
    expect(result).toEqual({ pool: 2, dice: [3, 6], successes: 1, passed: true, newHumanity: 7 });
  });

  it('fails with no success and costs 1 Humanity', () => {
    const result = remorseRoll(7, 1, dice(3, 5));
    expect(result.passed).toBe(false);
    expect(result.successes).toBe(0);
    expect(result.newHumanity).toBe(6);
  });

  it('never takes Humanity below 0', () => {
    expect(remorseRoll(0, 2, dice(1, 1, 1, 1, 1, 1, 1, 1)).newHumanity).toBe(0);
  });

  it('counts a 10 as one success, not a critical', () => {
    expect(remorseRoll(8, 1, dice(10)).successes).toBe(1);
  });
});
