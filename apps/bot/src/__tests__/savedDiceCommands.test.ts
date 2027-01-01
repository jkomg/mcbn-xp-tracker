import { describe, it, expect, vi } from 'vitest';
vi.mock('../config', () => ({ config: { diceCommandsEnabled: true } }));
import { execute as rouse } from '../commands/rouse';
import { execute as remorse } from '../commands/remorse';

it.each([['rouse', rouse], ['remorse', remorse]])('%s uses the owned character state and durable operation key', async (kind, execute) => {
  const resources = { revision: 7, hunger: 2, humanity: 6, stains: 0 };
  const adapter = {
    getResources: vi.fn().mockResolvedValue(resources),
    resourceOperation: vi.fn().mockResolvedValue({ resources, outcome: { dice: [2], passed: false } }),
  };
  const interaction = {
    id: 'operation-123', user: { id: 'owner-456' },
    options: { getString: () => 'Éva', getBoolean: () => false },
    deferReply: vi.fn(), editReply: vi.fn(),
  };
  await execute(interaction as never, { adapter } as never);
  expect(adapter.getResources).toHaveBeenCalledWith('Éva', 'owner-456');
  expect(adapter.resourceOperation).toHaveBeenCalledWith('Éva', expect.objectContaining({
    kind, revision: 7, operationId: 'operation-123', requesterDiscordId: 'owner-456',
  }));
  expect(interaction.editReply).toHaveBeenCalledWith(expect.objectContaining({ content: expect.stringContaining('resources saved') }));
});

describe('saved resource failure', () => {
  it('reports a refused operation without a local replacement roll', async () => {
    const editReply = vi.fn();
    await rouse({
      options: { getString: () => 'Other character' }, user: { id: 'owner' },
      deferReply: vi.fn(), editReply,
    } as never, { adapter: { getResources: vi.fn().mockRejectedValue(new Error('Character access denied')) } } as never);
    expect(editReply).toHaveBeenCalledWith({ content: 'Character access denied' });
  });
});

it('persists a selected Willpower reroll and displays its server dice', async () => {
  const { execute } = await import('../commands/roll');
  const resources = { revision: 2, hunger: 1, superficial: 0, aggravated: 0, willpower: 5 };
  const adapter = {
    getResources: vi.fn().mockResolvedValue(resources),
    resourceOperation: vi.fn()
      .mockResolvedValueOnce({ resources, outcome: { blackDice: [1, 10], hungerDice: [10], rerolled: null } })
      .mockResolvedValueOnce({ resources: { ...resources, superficial: 1 }, outcome: { blackDice: [8, 10], hungerDice: [10], rerolled: ['1→8'] } }),
  };
  const editReply = vi.fn();
  const press = { values: ['0'], deferUpdate: vi.fn() };
  const interaction = {
    id: 'pool123', user: { id: 'owner', username: 'Owner', displayAvatarURL: () => 'https://example.com/a.png' },
    options: {
      getString: (name: string) => name === 'character' ? 'Éva' : null,
      getInteger: (name: string) => name === 'pool' ? 3 : null,
    },
    deferReply: vi.fn(), editReply,
    fetchReply: vi.fn().mockResolvedValue({ awaitMessageComponent: vi.fn().mockResolvedValue(press) }),
  };
  await execute(interaction as never, { adapter } as never);
  expect(adapter.resourceOperation).toHaveBeenLastCalledWith('Éva', expect.objectContaining({
    operationId: 'pool123:reroll', rollId: 'pool123', kind: 'reroll', indices: [0], requesterDiscordId: 'owner',
  }));
  expect(press.deferUpdate).toHaveBeenCalled();
  const fields = editReply.mock.calls.at(-1)?.[0].embeds[0].toJSON().fields;
  expect(JSON.stringify(fields)).toContain('1 superficial Willpower damage saved');
});

it.each([
  [null, null],
  [7, null],
  [null, 2],
])('explains missing anonymous Remorse inputs (Humanity %s, Stains %s)', async (humanity, stains) => {
  const reply = vi.fn();
  const interaction = {
    options: {
      getString: () => null,
      getInteger: (name: string, required = false) => {
        const value = name === 'humanity' ? humanity : stains;
        if (required && value === null) throw new Error(`Required option ${name} is missing`);
        return value;
      },
    },
    reply,
  };
  await remorse(interaction as never, {} as never);
  expect(reply).toHaveBeenCalledWith({
    content: 'Choose a roster character to use saved resources, or provide both Humanity and Stains for an anonymous Remorse roll.',
    ephemeral: true,
  });
});
