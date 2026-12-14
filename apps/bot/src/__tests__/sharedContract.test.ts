import { describe, expect, it } from 'vitest';
import { CONSENT_LEVELS, SPEND_CATEGORIES, XP_COSTS } from '../sharedContract';

describe('shared contract', () => {
  it('keeps spend categories and rule keys aligned', () => {
    expect(new Set(SPEND_CATEGORIES)).toEqual(new Set(Object.keys(XP_COSTS)));
  });

  it('loads consent levels with Discord-sized short descriptions', () => {
    expect(CONSENT_LEVELS.length).toBeGreaterThan(0);
    for (const level of CONSENT_LEVELS) {
      expect(level.value.length).toBeGreaterThan(0);
      expect(level.short.length).toBeLessThanOrEqual(100);
    }
  });
});
