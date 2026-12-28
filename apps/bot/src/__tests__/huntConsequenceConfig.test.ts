import { describe, expect, it } from 'vitest';
import {
  resolveHuntConsequenceConfig,
  type HuntConsequenceSettings,
} from '../services/huntConsequenceMonitor';

const live: HuntConsequenceSettings = {
  huntConsequenceEnabled: true,
  huntConsequenceEldestBotId: 'eldest',
  huntConsequenceChannelIds: ['111', '222'],
  huntConsequenceStaffChannelId: '333',
  huntConsequenceStaffRoleId: '444',
  huntConsequenceTestMode: false,
  huntConsequenceTestChannelId: '',
};

describe('resolveHuntConsequenceConfig (#394)', () => {
  it('uses the live roll channels and staff channel outside test mode', () => {
    const { cfg, problem } = resolveHuntConsequenceConfig(live);
    expect(problem).toBeNull();
    expect(cfg.enabled).toBe(true);
    expect([...cfg.monitorChannelIds]).toEqual(['111', '222']);
    expect(cfg.staffChannelId).toBe('333');
    expect(cfg.staffRoleId).toBe('444');
  });

  it('routes everything to the test channel in test mode when one is set', () => {
    const { cfg, problem } = resolveHuntConsequenceConfig({
      ...live,
      huntConsequenceTestMode: true,
      huntConsequenceTestChannelId: '999',
    });
    expect(problem).toBeNull();
    expect(cfg.enabled).toBe(true);
    expect([...cfg.monitorChannelIds]).toEqual(['999']);
    expect(cfg.staffChannelId).toBe('999');
  });

  it.each(['', '   ', '\t'])(
    'stays disabled, with a reason, in test mode with an empty test channel (%j)',
    (testChannel) => {
      const { cfg, problem } = resolveHuntConsequenceConfig({
        ...live,
        huntConsequenceTestMode: true,
        huntConsequenceTestChannelId: testChannel,
      });
      expect(problem).toMatch(/HUNT_CONSEQUENCE_TEST_CHANNEL_ID/);
      expect(cfg.enabled).toBe(false);
      // Never falls back to the live channels or the live staff channel.
      expect(cfg.monitorChannelIds.size).toBe(0);
      expect(cfg.staffChannelId).toBe('');
    },
  );

  it('does not complain about a missing test channel when test mode is off', () => {
    const { problem } = resolveHuntConsequenceConfig({
      ...live,
      huntConsequenceTestChannelId: '',
    });
    expect(problem).toBeNull();
  });

  it('trims a padded test channel id', () => {
    const { cfg, problem } = resolveHuntConsequenceConfig({
      ...live,
      huntConsequenceTestMode: true,
      huntConsequenceTestChannelId: '  999  ',
    });
    expect(problem).toBeNull();
    expect([...cfg.monitorChannelIds]).toEqual(['999']);
    expect(cfg.staffChannelId).toBe('999');
  });
});
