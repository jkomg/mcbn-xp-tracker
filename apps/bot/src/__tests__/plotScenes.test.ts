import { beforeEach, describe, expect, it, vi } from 'vitest';

const mockLiveConfig = vi.hoisted(() => ({ plotRolePrefix: 'Plot:' }));
vi.mock('../liveConfig', () => ({ liveConfig: mockLiveConfig }));

import type { PlotSceneDetails } from '../services/adapter';
import {
  chunkLines,
  countParticipants,
  isPlotRoleName,
  parseUtc,
  plotDisplayName,
  plotRolesIn,
  readSceneMessages,
  renderPlotExport,
  respondWithPlotRoles,
  type SceneMessage,
} from '../services/plotScenes';

function msg(id: number, authorId: string, content = `message ${id}`, extra: Partial<SceneMessage> = {}): SceneMessage {
  return {
    id: String(id),
    content,
    createdTimestamp: id,
    author: { id: authorId, username: `user-${authorId}`, bot: false },
    member: { displayName: `Name ${authorId}` },
    ...extra,
  };
}

/** A channel that serves `after`/`limit` pages newest-first, as Discord does. */
function makeChannel(all: SceneMessage[]) {
  const fetch = vi.fn(async ({ after, limit }: { after: string; limit: number }) => {
    const page = all
      .filter((m) => BigInt(m.id) > BigInt(after))
      .sort((a, b) => Number(a.id) - Number(b.id))
      .slice(0, limit)
      .reverse();
    return { values: () => page.values() };
  });
  return { client: { user: { id: 'bot' } }, permissionsFor: () => ({ has: () => true }), messages: { fetch } };
}

function guildWith(...names: string[]) {
  const roles = names.map((name, i) => ({ id: `role-${i}`, name }));
  return { roles: { cache: { values: () => roles.values() } } };
}

function scene(overrides: Partial<PlotSceneDetails> = {}): PlotSceneDetails {
  return {
    id: 1,
    guild_id: 'g',
    channel_id: 'c',
    start_message_id: '100',
    end_message_id: '200',
    start_url: 'https://discord.com/channels/g/c/100',
    end_url: 'https://discord.com/channels/g/c/200',
    status: 'closed',
    opened_by_discord_id: 'st',
    opened_at: '2026-10-11T20:00:00',
    closed_by_discord_id: 'st',
    closed_at: '2026-10-11T23:00:00',
    participants_truncated: false,
    plots: [{ role_id: 'role-0', name: 'Plot: Drowned-Court', wiki_slug: null }],
    participants: [{ discord_id: 'a', display_name: 'Stored Alice', message_count: 2 }],
    ...overrides,
  };
}

beforeEach(() => {
  mockLiveConfig.plotRolePrefix = 'Plot:';
});

describe('plot role names', () => {
  it('matches the prefix whatever its case or trailing space', () => {
    mockLiveConfig.plotRolePrefix = 'Plot: ';
    expect(isPlotRoleName('Plot: Drowned-Court')).toBe(true);
    expect(isPlotRoleName('plot:Maelstrom')).toBe(true);
    expect(isPlotRoleName('Storyteller')).toBe(false);
    expect(isPlotRoleName('Subplot: X')).toBe(false);
  });

  it('follows a changed prefix', () => {
    mockLiveConfig.plotRolePrefix = 'Story:';
    expect(isPlotRoleName('Plot: Drowned-Court')).toBe(false);
    expect(isPlotRoleName('Story: Drowned-Court')).toBe(true);
  });

  it('falls back to the default when the prefix is blank, rather than matching every role', () => {
    mockLiveConfig.plotRolePrefix = '  ';
    expect(isPlotRoleName('Storyteller')).toBe(false);
    expect(isPlotRoleName('Plot: X')).toBe(true);
  });

  it('strips the prefix for display', () => {
    expect(plotDisplayName('Plot: Drowned-Court')).toBe('Drowned-Court');
    expect(plotDisplayName('Plot:')).toBe('Plot:');
    expect(plotDisplayName('Storyteller')).toBe('Storyteller');
  });

  it('lists only plot roles, sorted', () => {
    const roles = plotRolesIn(guildWith('Plot: Zed', 'Storyteller', 'Plot: Alpha', '@everyone'));
    expect(roles.map((r) => r.name)).toEqual(['Plot: Alpha', 'Plot: Zed']);
    expect(plotRolesIn(null)).toEqual([]);
  });
});

describe('respondWithPlotRoles', () => {
  function interaction(query: string, guild: unknown) {
    return { guild, options: { getFocused: () => query }, respond: vi.fn().mockResolvedValue(undefined) };
  }

  it('never offers a role without the prefix', async () => {
    const i = interaction('', guildWith('Plot: Alpha', 'Administrator', 'Kindred'));
    await respondWithPlotRoles(i as never);
    expect(i.respond).toHaveBeenCalledWith([{ name: 'Plot: Alpha', value: 'role-0' }]);
  });

  it('filters by what was typed and adds recorded plots whose role is gone', async () => {
    const i = interaction('court', guildWith('Plot: Drowned-Court', 'Plot: Maelstrom'));
    await respondWithPlotRoles(i as never, [
      { id: 'role-0', name: 'Plot: Drowned-Court' },
      { id: 'gone-1', name: 'Plot: Old Court' },
    ]);
    expect(i.respond).toHaveBeenCalledWith([
      { name: 'Plot: Drowned-Court', value: 'role-0' },
      { name: 'Plot: Old Court', value: 'gone-1' },
    ]);
  });
});

describe('readSceneMessages', () => {
  it('reads from the start message to the end message inclusive, oldest first', async () => {
    const channel = makeChannel([msg(90, 'x'), msg(100, 'a'), msg(150, 'b'), msg(200, 'a'), msg(210, 'x')]);
    const { messages, truncated } = await readSceneMessages(channel, '100', '200');
    expect(messages.map((m) => m.id)).toEqual(['100', '150', '200']);
    expect(truncated).toBe(false);
  });

  it('reads to the latest message when the scene is still open', async () => {
    const channel = makeChannel([msg(100, 'a'), msg(150, 'b'), msg(999, 'c')]);
    const { messages } = await readSceneMessages(channel, '100', null);
    expect(messages.map((m) => m.id)).toEqual(['100', '150', '999']);
  });

  it('drops bot and system messages', async () => {
    const channel = makeChannel([
      msg(100, 'bot', 'Scene opened', { author: { id: 'bot', username: 'lasombra', bot: true } }),
      msg(110, 'a'),
      msg(120, 'a', 'pinned a message', { system: true }),
    ]);
    const { messages } = await readSceneMessages(channel, '100', null);
    expect(messages.map((m) => m.id)).toEqual(['110']);
  });

  it('pages through a long scene', async () => {
    const all = Array.from({ length: 250 }, (_, i) => msg(1000 + i, i % 2 ? 'a' : 'b'));
    const channel = makeChannel(all);
    const { messages, truncated } = await readSceneMessages(channel, '1000', '1249');
    expect(messages).toHaveLength(250);
    expect(truncated).toBe(false);
    expect(channel.messages.fetch).toHaveBeenCalledTimes(3);
  });

  it('stops at the cap and says so', async () => {
    const all = Array.from({ length: 250 }, (_, i) => msg(1000 + i, 'a'));
    const { messages, truncated } = await readSceneMessages(makeChannel(all), '1000', null, 120);
    expect(messages).toHaveLength(120);
    expect(truncated).toBe(true);
  });
});

describe('countParticipants', () => {
  it('counts messages per author, busiest first', () => {
    const participants = countParticipants([msg(1, 'a'), msg(2, 'b'), msg(3, 'a'), msg(4, 'a')]);
    expect(participants).toEqual([
      { discordId: 'a', displayName: 'Name a', messageCount: 3 },
      { discordId: 'b', displayName: 'Name b', messageCount: 1 },
    ]);
  });

  it('falls back to the global name, then the username, when the member is not cached', () => {
    const participants = countParticipants([
      msg(1, 'a', 'hi', { member: null, author: { id: 'a', username: 'alice_u', globalName: 'Alice G' } }),
      msg(2, 'b', 'hi', { member: null }),
    ]);
    expect(participants.map((p) => p.displayName)).toEqual(['Alice G', 'user-b']);
  });
});

describe('parseUtc', () => {
  it('reads a naive timestamp as UTC, not local time', () => {
    expect(parseUtc('2026-10-11T20:00:00')?.toISOString()).toBe('2026-10-11T20:00:00.000Z');
    expect(parseUtc('2026-10-11T20:00:00+00:00')?.toISOString()).toBe('2026-10-11T20:00:00.000Z');
    expect(parseUtc(null)).toBeNull();
    expect(parseUtc('nonsense')).toBeNull();
  });
});

describe('chunkLines', () => {
  it('keeps every chunk within the limit without splitting lines', () => {
    const lines = Array.from({ length: 300 }, (_, i) => `line number ${i} with some padding text`);
    const chunks = chunkLines(lines, 4096);
    expect(chunks.length).toBeGreaterThan(1);
    expect(chunks.every((c) => c.length <= 4096)).toBe(true);
    expect(chunks.join('\n').split('\n')).toEqual(lines);
  });

  it('shortens a single line that is itself over the limit', () => {
    const [only] = chunkLines(['x'.repeat(50)], 20);
    expect(only).toHaveLength(20);
    expect(only.endsWith('…')).toBe(true);
  });
});

describe('renderPlotExport', () => {
  it('writes one section per scene in the order given', () => {
    const body = renderPlotExport([
      { scene: scene(), channelName: 'docks', messages: [msg(100, 'a', 'First.')], truncated: false },
      {
        scene: scene({ id: 2, opened_at: '2026-10-12T20:00:00' }),
        channelName: 'elysium',
        messages: [msg(300, 'b', 'Second.')],
        truncated: false,
      },
    ]);
    expect(body.indexOf('## Scene 1 — 11 October 2026')).toBeGreaterThanOrEqual(0);
    expect(body.indexOf('## Scene 2 — 12 October 2026')).toBeGreaterThan(body.indexOf('## Scene 1'));
    expect(body).toContain('#docks · Participants: Name a · [Jump to the scene in Discord](https://discord.com/channels/g/c/100)');
    expect(body).toContain('**Name a**\n\nFirst.');
  });

  it('names a speaker once for consecutive messages and skips empty ones', () => {
    const body = renderPlotExport([
      {
        scene: scene(),
        channelName: 'docks',
        messages: [msg(1, 'a', 'One.'), msg(2, 'a', 'Two.'), msg(3, 'a', '   '), msg(4, 'b', 'Three.'), msg(5, 'a', 'Four.')],
        truncated: false,
      },
    ]);
    expect(body).toContain('**Name a**\n\nOne.\n\nTwo.\n\n**Name b**\n\nThree.\n\n**Name a**\n\nFour.');
  });

  it('marks an open scene as ongoing', () => {
    const body = renderPlotExport([
      { scene: scene({ status: 'open', end_message_id: null }), channelName: 'docks', messages: [msg(1, 'a')], truncated: false },
    ]);
    expect(body).toContain('## Scene 1 — 11 October 2026 (ongoing)');
  });

  it('keeps a scene whose channel is gone, with its stored participants and no text', () => {
    const body = renderPlotExport([{ scene: scene(), channelName: null, messages: null, truncated: false }]);
    expect(body).toContain('## Scene 1 — 11 October 2026');
    expect(body).toContain('Participants: Stored Alice');
    expect(body).toContain('Text unavailable');
  });

  it('says when a scene was cut short', () => {
    const body = renderPlotExport([{ scene: scene(), channelName: 'docks', messages: [msg(1, 'a')], truncated: true }]);
    expect(body).toContain('Only the first 5000 messages');
  });
});

describe('readSceneMessages without readable history', () => {
  it.each([
    ['the permission is missing', { has: () => false }],
    ['permissions cannot be resolved', null],
  ])('throws rather than returning nothing when %s', async (_label, permissions) => {
    const channel = { ...makeChannel([]), permissionsFor: () => permissions };
    await expect(readSceneMessages(channel, '100', '200')).rejects.toThrow('Read Message History');
    expect(channel.messages.fetch).not.toHaveBeenCalled();
  });
});
