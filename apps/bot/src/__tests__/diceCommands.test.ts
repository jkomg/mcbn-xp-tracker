import { beforeEach, describe, expect, it, vi } from 'vitest';

const mockConfig = vi.hoisted(() => ({ diceCommandsEnabled: false }));
const faces = vi.hoisted(() => ({ queue: [] as number[] }));
const logged = vi.hoisted(() => [] as Array<{ event: string; context: Record<string, unknown> }>);

vi.mock('../config', () => ({ config: mockConfig }));
vi.mock('../logger', () => ({
  logEvent: (_level: string, event: string, context: Record<string, unknown> = {}) => {
    logged.push({ event, context });
  },
  errorToMessage: (err: unknown) => (err instanceof Error ? err.message : String(err)),
}));
// Dice come from a queue the test fills, so every roll is exact.
vi.mock('../dice/roll', () => {
  const rollSingle = () => {
    const next = faces.queue.shift();
    if (next === undefined) throw new Error('die queue ran out');
    return next;
  };
  return {
    rollSingle,
    rollD10: (quantity: number, source: (sides: number) => number = rollSingle) =>
      Array.from({ length: quantity }, () => source(10)),
  };
});

import { MessageFlags } from 'discord.js';
import * as roll from '../commands/roll';
import * as rouse from '../commands/rouse';
import * as remorse from '../commands/remorse';

type Opts = Record<string, number | string | boolean | null>;

const REROLL_MENU_ID = 'v5roll:reroll';

/** A click on the reroll menu by someone who did not make the roll. */
function makeStranger() {
  return {
    user: { id: 'u2' },
    customId: REROLL_MENU_ID,
    values: ['0'],
    update: vi.fn(async () => undefined),
    reply: vi.fn(async (_options: unknown) => undefined),
  };
}

function makeInteraction(opts: Opts, press?: { values: string[] } | 'timeout', strangers: Array<ReturnType<typeof makeStranger>> = []) {
  const pressUpdate = vi.fn(async () => undefined);
  const roller = press === undefined || press === 'timeout' ? null : { ...press, user: { id: 'u1' }, customId: REROLL_MENU_ID, update: pressUpdate };
  const reply = {
    // Like discord.js: the filter sees every click, in order, and the first one it accepts wins.
    awaitMessageComponent: vi.fn(async (options: { filter: (i: unknown) => boolean }) => {
      for (const click of [...strangers, ...(roller ? [roller] : [])]) {
        if (options.filter(click)) return click;
      }
      throw new Error('time');
    }),
  };
  const read = (name: string) => (name in opts ? (opts[name] as never) : null);
  const interaction = {
    user: { id: 'u1', username: 'user', displayName: 'Display', displayAvatarURL: () => 'https://avatar' },
    member: { displayName: 'Nick' },
    options: {
      getInteger: (name: string) => read(name),
      getString: (name: string) => read(name),
      getBoolean: (name: string) => read(name),
    },
    reply: vi.fn(async () => ({ resource: { message: reply } })),
    editReply: vi.fn(async () => undefined),
  };
  return { interaction, reply, pressUpdate };
}

const ctx = {} as never;
const run = (cmd: { execute: (i: never, c: never) => Promise<void> }, interaction: unknown) =>
  cmd.execute(interaction as never, ctx);

function embedOf(call: unknown[]) {
  const arg = call[0] as { embeds: Array<{ toJSON: () => Record<string, unknown> }> };
  return arg.embeds[0].toJSON() as {
    title?: string;
    color?: number;
    fields?: Array<{ name: string; value: string }>;
    footer?: { text: string };
  };
}
const field = (e: ReturnType<typeof embedOf>, name: string) => e.fields?.find((f) => f.name.startsWith(name))?.value;

beforeEach(() => {
  faces.queue = [];
  logged.length = 0;
  mockConfig.diceCommandsEnabled = false;
});

describe('dice command gate', () => {
  it.each([
    ['roll', roll],
    ['rouse', rouse],
    ['remorse', remorse],
  ])('/%s is off until DICE_COMMANDS_ENABLED is true', (name, mod) => {
    expect(mod.name).toBe(name);
    expect(mod.enabled()).toBe(false);
    mockConfig.diceCommandsEnabled = true;
    expect(mod.enabled()).toBe(true);
  });
});

describe('/roll', () => {
  it('declares the options, with difficulty optional and capped at 15', () => {
    const json = roll.data.toJSON() as { options: Array<{ name: string; required?: boolean; max_value?: number; max_length?: number }> };
    const byName = Object.fromEntries(json.options.map((o) => [o.name, o]));
    expect(byName.pool.required).toBe(true);
    expect(byName.difficulty.required).toBeFalsy();
    expect(byName.difficulty.max_value).toBe(15);
    expect(byName.hunger.max_value).toBe(5);
    expect(byName.notes.max_length).toBe(500);
  });

  it('names a messy critical and shows the difficulty margin', async () => {
    // pool 3, hunger 1: regular 10, 4; Hunger 10.
    faces.queue = [10, 4, 10];
    const { interaction } = makeInteraction({ pool: 3, hunger: 1, difficulty: 2 });
    await run(roll, interaction);
    const embed = embedOf(interaction.reply.mock.calls[0]);
    expect(embed.title).toBe('Pool 3 | Hunger 1 | Difficulty 2');
    expect(field(embed, 'Result')).toBe('4 successes vs difficulty 2\nMargin of 2\n🩸 Messy Critical');
    expect(field(embed, 'Dice')).toBe('**✦10**  4');
    expect(field(embed, 'Hunger')).toBe('**🩸10**');
  });

  it('with no difficulty, fails only on zero successes and does not print a margin', async () => {
    faces.queue = [8, 2];
    const { interaction } = makeInteraction({ pool: 2 });
    await run(roll, interaction);
    const embed = embedOf(interaction.reply.mock.calls[0]);
    expect(embed.title).toBe('Pool 2');
    expect(field(embed, 'Result')).toBe('1 success\n✔ Success');
  });

  it('calls a failed roll with a Hunger 1 a bestial failure', async () => {
    faces.queue = [3, 1];
    const { interaction } = makeInteraction({ pool: 2, hunger: 1 });
    await run(roll, interaction);
    expect(field(embedOf(interaction.reply.mock.calls[0]), 'Result')).toBe('0 successes\n🟥 Bestial Failure');
  });

  it('does not call a succeeding roll bestial because of a Hunger 1', async () => {
    faces.queue = [8, 9, 1];
    const { interaction } = makeInteraction({ pool: 3, hunger: 1 });
    await run(roll, interaction);
    expect(field(embedOf(interaction.reply.mock.calls[0]), 'Result')).toBe('2 successes\n✔ Success');
  });

  it('adds Blood Surge dice, the specialty die and a surge Rouse check', async () => {
    // pool 2 + surge(BP 3)=3 + specialty 1 = 6 dice, then the surge die.
    faces.queue = [7, 7, 7, 7, 7, 7, 3];
    const { interaction } = makeInteraction({ pool: 2, 'blood-potency': 3, specialty: 'Brawl' });
    await run(roll, interaction);
    const embed = embedOf(interaction.reply.mock.calls[0]);
    expect(embed.title).toBe('Pool 6 | Surged | Spec');
    expect(field(embed, 'Blood Surge Rouse')).toBe('⚠ Hunger increased');
    expect(field(embed, 'Specialty')).toBe('Brawl');
  });

  it('rolls the optional Rouse check, with the reroll as the player\'s choice', async () => {
    faces.queue = [8, 2, 9];
    const { interaction } = makeInteraction({ pool: 1, rouse: 'reroll' });
    await run(roll, interaction);
    const embed = embedOf(interaction.reply.mock.calls[0]);
    const name = embed.fields?.find((f) => f.name.startsWith('Rouse Check'));
    expect(name?.name).toBe('Rouse Check [2, 9]');
    expect(name?.value).toBe('Hunger unchanged');
  });

  it('lists every regular die in the reroll menu, failures first, and no Hunger dice', async () => {
    faces.queue = [9, 2, 7, 5];
    const { interaction } = makeInteraction({ pool: 4, hunger: 1 }, 'timeout');
    await run(roll, interaction);
    const row = (interaction.reply.mock.calls[0][0] as { components: Array<{ toJSON: () => unknown }> }).components[0];
    const menu = (row.toJSON() as { components: Array<{ custom_id: string; max_values: number; options: Array<{ label: string; value: string }> }> }).components[0];
    expect(menu.custom_id).toBe('v5roll:reroll');
    expect(menu.max_values).toBe(3);
    // Regular dice: 9, 2, 7 (the 5 is the Hunger die). Failure (die 2) first.
    expect(menu.options.map((o) => [o.label, o.value])).toEqual([
      ['Die 2: 2', '1'],
      ['Die 1: 9', '0'],
      ['Die 3: 7', '2'],
    ]);
  });

  it('rerolls the dice the player picked, including one that already succeeded, then removes the menu', async () => {
    // Regular dice 9, 2, 7; Hunger 5. Reroll die 1 (9) and die 2 (2): 3 then 8.
    faces.queue = [9, 2, 7, 5, 3, 8];
    const { interaction, pressUpdate } = makeInteraction({ pool: 4, hunger: 1 }, { values: ['0', '1'] });
    await run(roll, interaction);
    expect(pressUpdate).toHaveBeenCalledTimes(1);
    const updated = (pressUpdate.mock.calls[0] as unknown[])[0] as {
      embeds: Array<{ toJSON: () => unknown }>;
      components: unknown[];
    };
    const embed = updated.embeds[0].toJSON() as ReturnType<typeof embedOf>;
    expect(updated.components).toEqual([]);
    expect(field(embed, 'Dice')).toBe('3  ~~8~~  ~~7~~');
    expect(field(embed, 'Willpower reroll')).toContain('9→3, 2→8');
    expect(field(embed, 'Willpower reroll')).toContain('does not track');
    expect(field(embed, 'Result')).toBe('2 successes\n✔ Success');
    expect(logged.some((l) => l.event === 'v5_reroll')).toBe(true);
  });

  it('removes the menu when nobody uses it before it times out', async () => {
    faces.queue = [2];
    const { interaction } = makeInteraction({ pool: 1 }, 'timeout');
    await run(roll, interaction);
    expect(interaction.editReply).toHaveBeenCalledWith(expect.objectContaining({ components: [] }));
  });

  it('asks Discord for the reply with withResponse, not the deprecated fetchReply option', async () => {
    faces.queue = [2];
    const { interaction } = makeInteraction({ pool: 1 }, 'timeout');
    await run(roll, interaction);
    const sent = interaction.reply.mock.calls[0][0] as unknown as Record<string, unknown>;
    expect(sent.withResponse).toBe(true);
    expect(sent).not.toHaveProperty('fetchReply');
  });

  it('falls back to fetchReply when Discord sends no message resource, and the menu still works', async () => {
    faces.queue = [2, 9];
    const { interaction, reply, pressUpdate } = makeInteraction({ pool: 1 }, { values: ['0'] });
    interaction.reply.mockResolvedValueOnce({ resource: { message: null } } as never);
    const fetchReply = vi.fn(async () => reply);
    Object.assign(interaction, { fetchReply });
    await run(roll, interaction);
    expect(fetchReply).toHaveBeenCalledTimes(1);
    expect(pressUpdate).toHaveBeenCalledTimes(1);
    expect(logged.some((l) => l.event === 'v5_reroll')).toBe(true);
  });

  it('drops the menu and keeps the roll shown when there is no message resource and fetchReply fails', async () => {
    faces.queue = [2];
    const { interaction, reply, pressUpdate } = makeInteraction({ pool: 1 }, { values: ['0'] });
    interaction.reply.mockResolvedValueOnce({ resource: { message: null } } as never);
    const fetchReply = vi.fn(async () => {
      throw new Error('Unknown Message');
    });
    Object.assign(interaction, { fetchReply });
    await run(roll, interaction);
    expect(fetchReply).toHaveBeenCalledTimes(1);
    // Nothing was waited on and no reroll happened.
    expect(reply.awaitMessageComponent).not.toHaveBeenCalled();
    expect(pressUpdate).not.toHaveBeenCalled();
    expect(logged.some((l) => l.event === 'v5_reroll')).toBe(false);
    const ended = logged.find((l) => l.event === 'v5_reroll_ended');
    expect(ended?.context.reason).toBe('Unknown Message');
    // The roller keeps the roll as rolled, with the menu removed so it cannot be used late.
    expect(interaction.editReply).toHaveBeenCalledTimes(1);
    const resent = interaction.editReply.mock.calls[0][0] as unknown as { embeds: Array<{ toJSON: () => unknown }>; components: unknown[] };
    expect(resent.components).toEqual([]);
    const embed = resent.embeds[0].toJSON() as ReturnType<typeof embedOf>;
    expect(field(embed, 'Result')).toBe('0 successes\n💀 Total Failure');
  });

  it('does not let another player use the reroll menu, and tells them so privately', async () => {
    faces.queue = [2];
    const stranger = makeStranger();
    const { interaction, pressUpdate } = makeInteraction({ pool: 1 }, 'timeout', [stranger]);
    await run(roll, interaction);
    expect(stranger.update).not.toHaveBeenCalled();
    expect(pressUpdate).not.toHaveBeenCalled();
    expect(logged.some((l) => l.event === 'v5_reroll')).toBe(false);
    expect(stranger.reply).toHaveBeenCalledTimes(1);
    const told = stranger.reply.mock.calls[0][0] as { content: string; flags: unknown };
    expect(told.content).toBe('Only the roller can reroll this.');
    expect(told.flags).toBe(MessageFlags.Ephemeral);
  });

  it('keeps waiting for the roller after another player clicks the menu', async () => {
    faces.queue = [2, 9];
    const stranger = makeStranger();
    const { interaction, pressUpdate } = makeInteraction({ pool: 1 }, { values: ['0'] }, [stranger]);
    await run(roll, interaction);
    expect(stranger.update).not.toHaveBeenCalled();
    expect(pressUpdate).toHaveBeenCalledTimes(1);
    expect(logged.some((l) => l.event === 'v5_reroll')).toBe(true);
  });

  it('shows the rerolled result again if updating the message failed after the dice were rerolled', async () => {
    faces.queue = [2, 9];
    const { interaction, pressUpdate } = makeInteraction({ pool: 1 }, { values: ['0'] });
    pressUpdate.mockRejectedValueOnce(new Error('Unknown interaction'));
    await run(roll, interaction);
    const resent = interaction.editReply.mock.calls[0][0] as unknown as { embeds: Array<{ toJSON: () => unknown }>; components: unknown[] };
    expect(resent.components).toEqual([]);
    const embed = resent.embeds[0].toJSON() as ReturnType<typeof embedOf>;
    expect(field(embed, 'Willpower reroll')).toContain('2→9');
    expect(field(embed, 'Result')).toBe('1 success\n✔ Success');
  });

  it('gives every outcome a visible colour (Discord draws 0 as no colour)', async () => {
    const rolls: Array<[string, number[], Opts]> = [
      ['total failure', [2], { pool: 1 }],
      ['bestial failure', [1], { pool: 1, hunger: 1 }],
      ['failed (some successes, below difficulty)', [8, 2], { pool: 2, difficulty: 3 }],
      ['success', [7], { pool: 1 }],
      ['messy critical', [10, 10], { pool: 2, hunger: 1 }],
      ['critical', [10, 10], { pool: 2 }],
    ];
    for (const [label, queue, options] of rolls) {
      faces.queue = [...queue];
      const { interaction } = makeInteraction(options, 'timeout');
      await run(roll, interaction);
      expect(embedOf(interaction.reply.mock.calls[0]).color, label).toBeGreaterThan(0);
    }
  });

  it('offers no menu when every die is a Hunger die', async () => {
    faces.queue = [4, 4];
    const { interaction, reply } = makeInteraction({ pool: 2, hunger: 5 });
    await run(roll, interaction);
    expect((interaction.reply.mock.calls[0][0] as { components: unknown[] }).components).toEqual([]);
    expect(reply.awaitMessageComponent).not.toHaveBeenCalled();
  });

  it('keeps the menu to 25 options when the pool is bigger', async () => {
    faces.queue = Array.from({ length: 30 }, (_, i) => (i % 2 === 0 ? 3 : 8));
    const { interaction } = makeInteraction({ pool: 30 }, 'timeout');
    await run(roll, interaction);
    const row = (interaction.reply.mock.calls[0][0] as { components: Array<{ toJSON: () => unknown }> }).components[0];
    const menu = (row.toJSON() as { components: Array<{ options: unknown[] }> }).components[0];
    expect(menu.options).toHaveLength(25);
  });
});

describe('/rouse', () => {
  it('passes on a 6 and reports Hunger unchanged', async () => {
    faces.queue = [6];
    const { interaction } = makeInteraction({});
    await run(rouse, interaction);
    const embed = embedOf(interaction.reply.mock.calls[0]);
    expect(field(embed, 'Rouse Dice')).toBe('6');
    expect(field(embed, 'Result')).toBe('Hunger unchanged');
  });

  it('fails on a 5 and reports Hunger increased', async () => {
    faces.queue = [5];
    const { interaction } = makeInteraction({});
    await run(rouse, interaction);
    expect(field(embedOf(interaction.reply.mock.calls[0]), 'Result')).toBe('⚠ Hunger increased');
  });

  it('with reroll rolls two dice and keeps the better', async () => {
    faces.queue = [2, 7];
    const { interaction } = makeInteraction({ reroll: true });
    await run(rouse, interaction);
    const embed = embedOf(interaction.reply.mock.calls[0]);
    expect(field(embed, 'Rouse Dice')).toBe('2  7');
    expect(field(embed, 'Result')).toBe('Hunger unchanged');
  });
});

describe('/remorse', () => {
  it('rolls the unmarked boxes (10 - Humanity - Stains) and passes on a success', async () => {
    faces.queue = [2, 7];
    const { interaction } = makeInteraction({ humanity: 7, stains: 1 });
    await run(remorse, interaction);
    const embed = embedOf(interaction.reply.mock.calls[0]);
    expect(embed.fields?.[0].name).toBe('Dice (unmarked boxes: 10 - 7 Humanity - 1 Stains = 2)');
    expect(field(embed, 'Result')).toContain('1 success: you feel remorse. Humanity stays 7; Stains clear.');
    expect(embed.footer?.text).toMatch(/does not save/);
  });

  it('rolls one die at minimum and takes a Humanity point on a failure', async () => {
    faces.queue = [4];
    const { interaction } = makeInteraction({ humanity: 9, stains: 2 });
    await run(remorse, interaction);
    const embed = embedOf(interaction.reply.mock.calls[0]);
    expect(embed.fields?.[0].name).toContain('= 1 (minimum 1)');
    expect(field(embed, 'Result')).toBe('🟥 No success: Humanity falls to 8; Stains clear.');
  });

  it('makes no roll with no Stains marked', async () => {
    const { interaction } = makeInteraction({ humanity: 7, stains: 0 });
    await run(remorse, interaction);
    expect(interaction.reply).toHaveBeenCalledWith({
      content: 'No Stains are marked, so there is no Remorse roll to make.',
      ephemeral: true,
    });
  });
});
