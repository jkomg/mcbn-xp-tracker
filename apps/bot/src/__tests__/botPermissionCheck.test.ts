import { describe, expect, it, vi } from 'vitest';
import { ChannelType, PermissionFlagsBits } from 'discord.js';
import { BotPermissionCheck, evaluatePermissions } from '../services/botPermissionCheck';

vi.mock('../logger', () => ({ logEvent: vi.fn(), errorToMessage: String }));
vi.mock('../liveConfig', () => ({ liveConfig: { ccTicketMonitorEnabled: true, ccTicketCategoryIds: new Set(['tickets']) } }));

const ME = { id: 'me' };
type Perm = keyof typeof PermissionFlagsBits;

function ch(id: string, name: string, type: ChannelType, parentId: string | null, granted: Perm[]) {
  const bits = granted.reduce((a, p) => a | PermissionFlagsBits[p], 0n);
  return {
    id, name, type, parentId,
    permissionsFor: (m: unknown) => (m === ME ? { has: (b: bigint) => (bits & b) === b } : null),
  };
}

const FULL: Perm[] = ['ViewChannel', 'SendMessages', 'SendMessagesInThreads', 'ReadMessageHistory', 'ManageThreads', 'ManageChannels'];
const cfg = {
  retirementEnabled: true,
  childrenForumId: 'children',
  retiredForumId: 'retired-forum',
  retiredCubbyCategoryId: 'retired-cat',
  retiredCubbyCategoryIds: [],
  retirementNotifyChannelId: '',
};

function listing(overrides: Record<string, ReturnType<typeof ch>> = {}, extra: ReturnType<typeof ch>[] = []) {
  const base = [
    ch('children', 'player-characters', ChannelType.GuildForum, null, FULL),
    ch('retired-forum', 'retired', ChannelType.GuildForum, null, FULL),
    ch('retired-cat', 'retired characters', ChannelType.GuildCategory, null, FULL),
    ch('neonate', 'Neonate Character Cubbies 📁', ChannelType.GuildCategory, null, FULL),
    ch('cubby-1', 'adam-brushier', ChannelType.GuildText, 'neonate', FULL),
    ch('tickets', 'Awaiting Resolution', ChannelType.GuildCategory, null, FULL),
  ];
  const all = [...base.map((c) => overrides[c.id] ?? c), ...extra];
  return new Map(all.map((c) => [c.id, c]));
}

describe('evaluatePermissions', () => {
  it('reports nothing when everything is in order', () => {
    expect(evaluatePermissions(listing(), ME, cfg, { enabled: true, categoryIds: ['tickets'] })).toEqual([]);
  });

  it('checks the archive forum even when automatic retirement is disabled', () => {
    const archive = ch('archive', 'cubby-archive', ChannelType.GuildForum, null, FULL);
    const problems = evaluatePermissions(listing({}, [archive]), ME, { ...cfg, retirementEnabled: false },
      { enabled: false, categoryIds: [] }, [], archive.id);
    expect(problems).toEqual([
      expect.objectContaining({ check: 'retired_cubby_archive_forum', missing: ['Attach Files'] }),
    ]);
  });

  it('flags the 2026-11-29 forum gaps by name', () => {
    const problems = evaluatePermissions(listing({
      children: ch('children', 'player-characters', ChannelType.GuildForum, null, ['ViewChannel', 'ReadMessageHistory']),
      'retired-forum': ch('retired-forum', 'retired', ChannelType.GuildForum, null, ['ViewChannel', 'ReadMessageHistory', 'SendMessagesInThreads']),
    }), ME, cfg, { enabled: false, categoryIds: [] });
    expect(problems.map((p) => p.detail)).toEqual([
      expect.stringContaining('Missing Manage Threads in #player-characters'),
      expect.stringContaining('Missing Send Messages (Create Posts) in #retired'),
    ]);
  });

  it('flags a configured ticket category that does not exist', () => {
    const problems = evaluatePermissions(listing(), ME, cfg, { enabled: true, categoryIds: ['1507467382485155961'] });
    expect(problems).toEqual([
      expect.objectContaining({ check: 'ticket_category', detail: expect.stringContaining('does not exist') }),
    ]);
  });

  it('lists cubbies the bot cannot manage, together', () => {
    const problems = evaluatePermissions(listing({
      'cubby-1': ch('cubby-1', 'adam-brushier', ChannelType.GuildText, 'neonate', ['ViewChannel']),
    }), ME, cfg, { enabled: false, categoryIds: [] });
    expect(problems).toEqual([
      expect.objectContaining({ check: 'cubby_channels', detail: expect.stringContaining('#adam-brushier') }),
    ]);
  });

  it('warns when the retired category is nearly full', () => {
    const fill = Array.from({ length: 45 }, (_, i) =>
      ch(`r${i}`, `old-${i}`, ChannelType.GuildText, 'retired-cat', FULL));
    const problems = evaluatePermissions(listing({}, fill), ME, cfg, { enabled: false, categoryIds: [] });
    expect(problems).toEqual([
      expect.objectContaining({ check: 'retired_cubby_category_capacity', detail: expect.stringContaining('45 of 50') }),
    ]);
  });

  it('falls back to a category named "character tickets" when no IDs are set', () => {
    expect(evaluatePermissions(listing(), ME, cfg, { enabled: true, categoryIds: [] })).toEqual([
      expect.objectContaining({ detail: expect.stringContaining('no category is named') }),
    ]);
    const named = ch('ct', 'Character Tickets', ChannelType.GuildCategory, null, FULL);
    expect(evaluatePermissions(listing({}, [named]), ME, cfg, { enabled: true, categoryIds: [] })).toEqual([]);
  });

  it('skips retirement checks when retirement is disabled', () => {
    const problems = evaluatePermissions(listing({
      'retired-forum': ch('retired-forum', 'retired', ChannelType.GuildForum, null, []),
    }), ME, { ...cfg, retirementEnabled: false }, { enabled: false, categoryIds: [] });
    expect(problems).toEqual([]);
  });

  it('reports recorded cubbies missing from the listing as not visible', () => {
    const problems = evaluatePermissions(listing(), ME, cfg, { enabled: false, categoryIds: [] }, [
      { channelId: 'cubby-1', label: 'Adam Brushier' },
      { channelId: 'hidden-9', label: 'Mara Vell' },
      { channelId: 'hidden-9', label: 'Mara Vell (retiring)' },
    ]);
    expect(problems).toEqual([
      expect.objectContaining({ check: 'cubby_not_visible', detail: expect.stringMatching(/^1 cubby .*Mara Vell \(hidden-9\)/) }),
    ]);
  });
});

describe('BotPermissionCheck.run', () => {
  const runCfg = { ...cfg, intervalMs: 1, initialDelayMs: 1 };

  function guildWith(channels: Map<string, ReturnType<typeof ch>>, cache = new Map<string, ReturnType<typeof ch>>()) {
    return {
      channels: { fetch: vi.fn(async () => channels), cache },
      members: { me: ME, fetchMe: vi.fn() },
    };
  }

  function clientWith(guilds: Record<string, ReturnType<typeof guildWith>>, known: Record<string, { guildId: string }> = {}) {
    return {
      guilds: { fetch: vi.fn(async (id: string) => guilds[id]) },
      channels: { cache: new Map(Object.entries(known)) },
    } as never;
  }

  const inventory = (ids: string[], jobIds: string[] = []) => ({
    getActiveRosterWithChannelIds: vi.fn(async () => ({ characters: ids.map((id) => ({ name: `pc-${id}`, ticketChannelId: id })) })),
    getPendingRetirementJobs: vi.fn(async () => ({ jobs: jobIds.map((id) => ({ characterName: `old-${id}`, cubbyChannelId: id })) })),
  });

  it('checks tickets in the ticket guild and retirement in the retirement guild', async () => {
    const retirementOnly = listing({
      'retired-forum': ch('retired-forum', 'retired', ChannelType.GuildForum, null, ['ViewChannel']),
    });
    retirementOnly.delete('tickets');
    const ticketOnly = new Map([['tickets', ch('tickets', 'Awaiting Resolution', ChannelType.GuildCategory, null, ['ViewChannel'])]]);
    const client = clientWith({ ret: guildWith(retirementOnly), tix: guildWith(ticketOnly) });
    const check = new BotPermissionCheck(client, { ...runCfg, retirementGuildId: 'ret', ticketGuildId: 'tix' }, inventory(['cubby-1']));
    expect(await check.run()).toEqual([
      expect.objectContaining({ check: 'retirement_retired_forum', detail: expect.stringContaining('#retired') }),
      expect.objectContaining({ check: 'ticket_category', detail: expect.stringContaining('Missing Send Messages in #Awaiting Resolution') }),
    ]);
  });

  it('reports a retiring cubby missing from the guild, but not one known to be in another guild', async () => {
    const client = clientWith({ g: guildWith(listing()) }, { 'elsewhere-1': { guildId: 'other' } });
    const check = new BotPermissionCheck(client, { ...runCfg, retirementGuildId: 'g', ticketGuildId: '' }, inventory(['elsewhere-1'], ['gone-7']));
    expect(await check.run()).toEqual([
      expect.objectContaining({ check: 'cubby_not_visible', detail: expect.stringMatching(/^1 cubby .*old-gone-7 \(retiring\) \(gone-7\)/) }),
    ]);
  });

  it('checks a recorded cubby by ID even outside a cubby-named category', async () => {
    const moved = ch('moved-3', 'lost-cubby', ChannelType.GuildText, 'tickets', ['ViewChannel']);
    const client = clientWith({ g: guildWith(listing({}, [moved])) });
    const check = new BotPermissionCheck(client, { ...runCfg, retirementGuildId: 'g', ticketGuildId: '' }, inventory(['moved-3']));
    expect(await check.run()).toEqual([
      expect.objectContaining({ check: 'cubby_channels', detail: expect.stringContaining('#lost-cubby') }),
    ]);
  });

  it('counts channels the gateway cache holds but the REST listing omits', async () => {
    const hidden = ch('hidden-9', 'mara-vell', ChannelType.GuildText, 'neonate', []);
    const client = clientWith({ g: guildWith(listing(), new Map([['hidden-9', hidden]])) });
    const check = new BotPermissionCheck(client, { ...runCfg, retirementGuildId: 'g', ticketGuildId: '' }, inventory(['hidden-9']));
    expect(await check.run()).toEqual([
      expect.objectContaining({ check: 'cubby_channels', detail: expect.stringContaining('#mara-vell') }),
    ]);
  });

  it('names a failed inventory source and still checks the other', async () => {
    const client = clientWith({ g: guildWith(listing()) });
    const failing = { ...inventory(['hidden-9']), getPendingRetirementJobs: vi.fn(async () => { throw new Error('web down'); }) };
    const check = new BotPermissionCheck(client, { ...runCfg, retirementGuildId: 'g', ticketGuildId: '' }, failing);
    expect(await check.run()).toEqual([
      expect.objectContaining({ check: 'cubby_inventory_unavailable', detail: expect.stringMatching(/retirement jobs: .*web down/) }),
      expect.objectContaining({ check: 'cubby_not_visible', detail: expect.stringContaining('pc-hidden-9') }),
    ]);
  });
});
