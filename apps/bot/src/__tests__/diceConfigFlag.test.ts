import { afterEach, describe, expect, it, vi } from 'vitest';

async function loadConfig(flag: string | undefined) {
  vi.resetModules();
  vi.stubEnv('BOT_TOKEN', 'test-token');
  vi.stubEnv('DICE_COMMANDS_ENABLED', flag); // undefined removes it
  return (await import('../config')).config;
}

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

describe('DICE_COMMANDS_ENABLED', () => {
  it('is off when unset, so a deploy does not expose the dice commands', async () => {
    expect((await loadConfig(undefined)).diceCommandsEnabled).toBe(false);
  });

  it.each(['false', '', '0', 'yes'])('is off for %j', async (value) => {
    expect((await loadConfig(value)).diceCommandsEnabled).toBe(false);
  });

  it.each(['true', 'TRUE'])('is on for %j', async (value) => {
    expect((await loadConfig(value)).diceCommandsEnabled).toBe(true);
  });
});
