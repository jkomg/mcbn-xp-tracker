import { afterEach, describe, expect, it, vi } from 'vitest';
import type { ChatInputCommandInteraction } from 'discord.js';
import { WebAppAdapter } from '../services/adapter';

const STAFF_ID = '900000000000000001';
const NOT_SIGNED_OFF =
  'The Dusk Compact has not been signed off: approve its formation on the site first';

function interactionFor(userId: string) {
  const reply = vi.fn();
  const deferReply = vi.fn();
  const editReply = vi.fn();
  const interaction = {
    id: 'interaction-1',
    user: { id: userId },
    guildId: '123456789012345678',
    channelId: '555',
    options: {
      getSubcommand: vi.fn(() => 'coterie-create'),
      getSubcommandGroup: vi.fn(() => null),
      getString: vi.fn(() => 'The Dusk Compact'),
    },
    reply,
    deferReply,
    editReply,
  } as unknown as ChatInputCommandInteraction;
  return { interaction, reply, deferReply, editReply };
}

async function loadCommand() {
  vi.resetModules();
  vi.stubEnv('BOT_TOKEN', 'test-token');
  vi.stubEnv('WEB_APP_BASE_URL', 'http://127.0.0.1:5001');
  vi.stubEnv('BOT_TESTER_IDS', STAFF_ID);
  return import('../commands/lasombra');
}

describe('/lasombra coterie-create sign-off', () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('shows staff the server refusal when the coterie is not signed off', async () => {
    const { execute } = await loadCommand();
    const { interaction, editReply } = interactionFor(STAFF_ID);
    const adapter = { activateCoterie: vi.fn().mockRejectedValue(new Error(NOT_SIGNED_OFF)) };

    await execute(interaction, { adapter } as never);

    expect(adapter.activateCoterie).toHaveBeenCalledWith('The Dusk Compact', '555');
    expect(editReply).toHaveBeenCalledWith({
      content: `Failed to activate coterie: ${NOT_SIGNED_OFF}`,
    });
  });

  it('refuses a non-staff user without calling the web app', async () => {
    const { execute } = await loadCommand();
    const { interaction, reply, deferReply } = interactionFor('111111111111111111');
    const adapter = { activateCoterie: vi.fn() };

    await execute(interaction, { adapter } as never);

    expect(adapter.activateCoterie).not.toHaveBeenCalled();
    expect(deferReply).not.toHaveBeenCalled();
    expect(reply).toHaveBeenCalledWith({
      content: 'This command is restricted to staff.',
      ephemeral: true,
    });
  });

  it('adapter turns the 409 body into the error message the command shows', async () => {
    const fetchMock = vi.fn(async () => ({
      ok: false,
      status: 409,
      json: async () => ({ error: NOT_SIGNED_OFF, error_code: 'not_signed_off' }),
    }));
    vi.stubGlobal('fetch', fetchMock as unknown as typeof fetch);
    const adapter = new WebAppAdapter('http://127.0.0.1:5001', 'token');

    await expect(adapter.activateCoterie('The Dusk Compact', '555')).rejects.toThrow(NOT_SIGNED_OFF);
  });
});
