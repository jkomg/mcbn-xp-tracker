import { describe, expect, it, vi } from 'vitest';
import { ChannelType, PermissionFlagsBits } from 'discord.js';
import { evaluatePermissions } from '../services/botPermissionCheck';

vi.mock('../logger', () => ({ logEvent: vi.fn(), errorToMessage: String }));
vi.mock('../liveConfig', () => ({ liveConfig: { ccTicketCategoryIds: new Set() } }));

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
      { enabled: false, categoryIds: [] }, archive.id);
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
});
