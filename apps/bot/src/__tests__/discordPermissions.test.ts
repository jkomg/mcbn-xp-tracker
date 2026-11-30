import { describe, expect, it } from 'vitest';
import { PermissionFlagsBits } from 'discord.js';
import {
  discordErrorDetail,
  isCategoryFullError,
  missingPermissions,
  missingPermissionsMessage,
  runDiscordStep,
} from '../services/discordPermissions';

const channelGranting = (bits: bigint) => ({
  id: '1', name: 'retired',
  permissionsFor: () => ({ has: (bit: bigint) => (bits & bit) === bit }),
});

describe('discordPermissions', () => {
  it('lists missing permissions, or null when unknowable', () => {
    const ch = channelGranting(PermissionFlagsBits.ViewChannel);
    expect(missingPermissions(ch, {}, ['ViewChannel', 'SendMessages'])).toEqual(['SendMessages']);
    expect(missingPermissions(ch, null, ['ViewChannel'])).toBeNull();
    expect(missingPermissions({ id: '1' }, {}, ['ViewChannel'])).toBeNull();
    expect(missingPermissions({ permissionsFor: () => null }, {}, ['ViewChannel'])).toBeNull();
  });

  it('uses the forum label for Send Messages', () => {
    expect(missingPermissionsMessage('Lasombra', ['SendMessages'], { id: '9', name: 'retired' }, 'copy threads', true))
      .toContain('Lasombra is missing Send Messages (Create Posts) in #retired (9): needed to copy threads.');
  });

  it('formats Discord API errors with code, method and path', () => {
    const err = Object.assign(new Error('Missing Access'), {
      code: 50001, method: 'patch', url: 'https://discord.com/api/v10/channels/5',
    });
    expect(discordErrorDetail(err)).toBe('Missing Access (Discord 50001, PATCH /channels/5)');
    expect(discordErrorDetail(new Error('plain'))).toBe('plain');
  });

  it('detects the category-full rejection', () => {
    expect(isCategoryFullError(new Error('parent_id[CHANNEL_PARENT_MAX_CHANNELS]: Maximum'))).toBe(true);
    expect(isCategoryFullError(new Error('Missing Access'))).toBe(false);
  });

  it('wraps a failed step without a cause (errorToMessage would print it twice)', async () => {
    const original = new Error('boom');
    const wrapped = await runDiscordStep('lock_source_thread', '#t (1)', () => Promise.reject(original)).catch((e) => e);
    expect(wrapped.message).toBe('lock_source_thread on #t (1) failed: boom');
    expect(wrapped.cause).toBeUndefined();
    expect(wrapped.discordError).toBe(original);
  });
});
