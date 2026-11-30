import { afterEach, describe, expect, it, vi } from 'vitest';
import { ChannelType, PermissionFlagsBits } from 'discord.js';
import type { TrackerAdapter } from '../services/adapter';
import { RetirementAutomationWorker } from '../services/retirementAutomationWorker';
import { logEvent } from '../logger';

vi.mock('../config', () => ({ config: { wikiSyncEnabled: false } }));
vi.mock('../logger', () => ({
  logEvent: vi.fn(),
  errorToMessage: (err: unknown) => (err instanceof Error ? err.message : String(err)),
}));

const ME = { id: 'bot-member' };

/** A channel whose permissionsFor(ME) grants exactly `granted`. */
function withPerms<T extends object>(obj: T, granted: Array<keyof typeof PermissionFlagsBits>) {
  const bits = granted.reduce((acc, name) => acc | PermissionFlagsBits[name], 0n);
  return {
    ...obj,
    permissionsFor: (member: unknown) =>
      member === ME ? { has: (bit: bigint) => (bits & bit) === bit } : null,
  };
}

const ALL_FORUM: Array<keyof typeof PermissionFlagsBits> = [
  'ViewChannel', 'SendMessages', 'SendMessagesInThreads', 'ReadMessageHistory', 'ManageThreads',
];
const MANAGE: Array<keyof typeof PermissionFlagsBits> = ['ViewChannel', 'ManageChannels'];

function category(id: string, name: string, children: number) {
  const cat = withPerms({ id, name, type: ChannelType.GuildCategory, parentId: null }, MANAGE);
  const kids = Array.from({ length: children }, (_, i) => ({
    id: `${id}-${i}`, name: `c${i}`, type: ChannelType.GuildText, parentId: id,
  }));
  return [cat, ...kids];
}

function emptyForum(extra: object = {}) {
  return withPerms({
    id: 'forum', name: 'forum', type: ChannelType.GuildForum,
    threads: {
      fetchActive: vi.fn(async () => ({ threads: new Map() })),
      fetchArchived: vi.fn(async () => ({ threads: new Map() })),
      create: vi.fn(),
    },
    ...extra,
  }, ALL_FORUM);
}

function setup(opts: {
  listing: Array<{ id: string }>;
  setParent: ReturnType<typeof vi.fn>;
  childrenForum?: unknown;
  retiredForum?: unknown;
}) {
  const cubby = withPerms({ id: 'cubby-1', name: 'alice-voss', parentId: 'active', setParent: opts.setParent }, MANAGE);
  const listing = new Map(opts.listing.map((c) => [c.id, c]));
  const guild = {
    members: { me: ME },
    channels: {
      fetch: vi.fn(async (id?: string) => {
        if (!id) return listing;
        if (id === 'cubby-1') return cubby;
        if (id === 'children-forum') return opts.childrenForum ?? emptyForum({ id: 'children-forum', name: 'player-characters' });
        if (id === 'retired-forum') return opts.retiredForum ?? emptyForum({ id: 'retired-forum', name: 'retired' });
        return null;
      }),
    },
  };
  const adapter = {
    getPendingRetirementJobs: vi.fn(async () => ({
      jobs: [{ id: 7, characterName: 'Alice Voss', cubbyChannelId: 'cubby-1' }],
    })),
    completeRetirementJobDiscordWork: vi.fn(async () => {}),
    failRetirementJobDiscordWork: vi.fn(async () => {}),
    requestRetirementWikiBatch: vi.fn(async () => ({ ok: true, requested: false, pendingCount: 0 })),
  } as unknown as TrackerAdapter;
  const client = { user: { username: 'Lasombra' }, guilds: { fetch: vi.fn(async () => guild) } };
  const worker = new RetirementAutomationWorker(adapter, client as never, {
    enabled: true,
    intervalMs: 60_000,
    guildId: 'guild-1',
    retiredCubbyCategoryId: 'retired',
    childrenForumId: 'children-forum',
    retiredForumId: 'retired-forum',
    wikiBatchEnabled: false,
    wikiBatchHourLocal: 4,
    wikiBatchMinuteLocal: 0,
    wikiBatchTimezone: 'UTC',
    notifyChannelId: '',
  });
  const tick = () => (worker as unknown as { tick: () => Promise<void> }).tick();
  return { adapter, tick };
}

const capError = () =>
  new Error('Invalid Form Body\nparent_id[CHANNEL_PARENT_MAX_CHANNELS]: Maximum number of channels in category reached (50)');

describe('retirement move: category-full fallback', () => {
  afterEach(() => vi.clearAllMocks());

  it('tries the next retired category when Discord says the first is full', async () => {
    const setParent = vi.fn(async (id: string) => {
      if (id === 'retired') throw capError();
    });
    const { adapter, tick } = setup({
      listing: [...category('retired', 'Retired Characters', 40), ...category('retired2', 'Retired Characters 2', 3)],
      setParent,
    });
    await tick();
    expect(setParent.mock.calls.map((c) => c[0])).toEqual(['retired', 'retired2']);
    expect(adapter.completeRetirementJobDiscordWork).toHaveBeenCalled();
    expect(logEvent).toHaveBeenCalledWith('warn', 'retirement_cubby_category_full_at_move', expect.objectContaining({ categoryId: 'retired' }));
  });

  it('fails with the add-a-category message when every category refuses', async () => {
    const setParent = vi.fn(async () => {
      throw capError();
    });
    const { adapter, tick } = setup({
      listing: [...category('retired', 'Retired Characters', 40)],
      setParent,
    });
    await tick();
    expect(adapter.failRetirementJobDiscordWork).toHaveBeenCalledWith(7, {
      error: expect.stringContaining('Every retired cubby category is full'),
    });
  });

  it('warns when the target category is nearly full', async () => {
    const { tick } = setup({
      listing: [...category('retired', 'Retired Characters', 44)],
      setParent: vi.fn(async () => {}),
    });
    await tick();
    expect(logEvent).toHaveBeenCalledWith('warn', 'retired_cubby_category_near_capacity', expect.objectContaining({ count: 45 }));
  });
});

describe('retirement clone: permission preflight and named steps', () => {
  afterEach(() => vi.clearAllMocks());

  function sourceThread() {
    return {
      id: 'thread-1', name: 'Alice Voss', url: 'https://discord.test/t',
      messages: { fetch: vi.fn(async () => new Map()) },
      setArchived: vi.fn(async () => {}),
      setLocked: vi.fn(async () => {}),
    };
  }

  function childrenWith(thread: object) {
    return withPerms({
      id: 'children-forum', name: 'player-characters', type: ChannelType.GuildForum,
      threads: {
        fetchActive: vi.fn(async () => ({ threads: new Map([['thread-1', thread]]) })),
        fetchArchived: vi.fn(async () => ({ threads: new Map() })),
      },
    }, ALL_FORUM);
  }

  it('names the missing Create Posts permission instead of a bare Missing Access', async () => {
    const create = vi.fn();
    const retiredForum = withPerms({
      id: 'retired-forum', name: 'retired', type: ChannelType.GuildForum,
      threads: {
        fetchActive: vi.fn(async () => ({ threads: new Map() })),
        fetchArchived: vi.fn(async () => ({ threads: new Map() })),
        create,
      },
    }, ['ViewChannel', 'SendMessagesInThreads', 'ReadMessageHistory', 'ManageThreads']);
    const setParent = vi.fn(async () => {});
    const { adapter, tick } = setup({
      listing: [...category('retired', 'Retired Characters', 1)],
      setParent,
      childrenForum: childrenWith(sourceThread()),
      retiredForum,
    });
    await tick();
    expect(create).not.toHaveBeenCalled();
    expect(adapter.failRetirementJobDiscordWork).toHaveBeenCalledWith(7, {
      error: expect.stringContaining('Lasombra is missing Send Messages (Create Posts) in #retired (retired-forum)'),
    });
    // The cubby move is rolled back.
    expect(setParent).toHaveBeenLastCalledWith('active', expect.any(Object));
  });

  it('names the failing step and Discord code when a call is refused anyway', async () => {
    const apiError = Object.assign(new Error('Missing Access'), {
      code: 50001, status: 403, method: 'post', url: 'https://discord.com/api/v10/channels/retired-forum/threads',
    });
    const retiredForum = emptyForum({ id: 'retired-forum', name: 'retired' });
    (retiredForum.threads.create as ReturnType<typeof vi.fn>).mockRejectedValue(apiError);
    const { adapter, tick } = setup({
      listing: [...category('retired', 'Retired Characters', 1)],
      setParent: vi.fn(async () => {}),
      childrenForum: childrenWith(sourceThread()),
      retiredForum,
    });
    await tick();
    expect(adapter.failRetirementJobDiscordWork).toHaveBeenCalledWith(7, {
      error: 'create_retired_post on #retired (retired-forum) failed: Missing Access (Discord 50001, POST /channels/retired-forum/threads)',
    });
  });

  it('does not check forum permissions for jobs with no Children of the Night thread', async () => {
    const noPermsForum = { ...emptyForum({ id: 'retired-forum', name: 'retired' }), permissionsFor: () => ({ has: () => false }) };
    const { adapter, tick } = setup({
      listing: [...category('retired', 'Retired Characters', 1)],
      setParent: vi.fn(async () => {}),
      retiredForum: noPermsForum,
    });
    await tick();
    expect(adapter.completeRetirementJobDiscordWork).toHaveBeenCalled();
  });
  it('copies a short thread with Create Posts alone (no Send in Threads needed)', async () => {
    const created = { id: 'new-1', name: 'Alice Voss', send: vi.fn(), delete: vi.fn() };
    const retiredForum = withPerms({
      id: 'retired-forum', name: 'retired', type: ChannelType.GuildForum,
      threads: {
        fetchActive: vi.fn(async () => ({ threads: new Map() })),
        fetchArchived: vi.fn(async () => ({ threads: new Map() })),
        create: vi.fn(async () => created),
      },
    }, ['ViewChannel', 'SendMessages']);
    const { adapter, tick } = setup({
      listing: [...category('retired', 'Retired Characters', 1)],
      setParent: vi.fn(async () => {}),
      childrenForum: childrenWith(sourceThread()),
      retiredForum,
    });
    await tick();
    expect(adapter.completeRetirementJobDiscordWork).toHaveBeenCalledWith(7, expect.objectContaining({ childrenRetiredThreadId: 'new-1' }));
  });

  it('locks the source without Read Message History when a retired copy already exists', async () => {
    const existing = { id: 'old-copy', name: 'Alice Voss' };
    const retiredForum = withPerms({
      id: 'retired-forum', name: 'retired', type: ChannelType.GuildForum,
      threads: {
        fetchActive: vi.fn(async () => ({ threads: new Map([['old-copy', existing]]) })),
        fetchArchived: vi.fn(async () => ({ threads: new Map() })),
        create: vi.fn(),
      },
    }, []);
    const thread = sourceThread();
    const children = withPerms({
      id: 'children-forum', name: 'player-characters', type: ChannelType.GuildForum,
      threads: {
        fetchActive: vi.fn(async () => ({ threads: new Map([['thread-1', thread]]) })),
        fetchArchived: vi.fn(async () => ({ threads: new Map() })),
      },
    }, ['ViewChannel', 'ManageThreads']);
    const { adapter, tick } = setup({
      listing: [...category('retired', 'Retired Characters', 1)],
      setParent: vi.fn(async () => {}),
      childrenForum: children,
      retiredForum,
    });
    await tick();
    expect(thread.setLocked).toHaveBeenCalledWith(true, expect.any(String));
    expect(adapter.completeRetirementJobDiscordWork).toHaveBeenCalledWith(7, expect.objectContaining({ childrenRetiredThreadId: 'old-copy' }));
  });

  it('names an earlier unarchive failure when the lock then fails', async () => {
    const thread = sourceThread();
    thread.setArchived = vi.fn(async (archived: boolean) => {
      if (!archived) throw Object.assign(new Error('Missing Permissions'), { code: 50013 });
    });
    thread.setLocked = vi.fn(async (locked: boolean) => {
      if (locked) throw new Error('Thread is archived');
    });
    const created = { id: 'new-1', name: 'Alice Voss', send: vi.fn(), delete: vi.fn(async () => {}) };
    const retiredForum = emptyForum({ id: 'retired-forum', name: 'retired' });
    (retiredForum.threads.create as ReturnType<typeof vi.fn>).mockResolvedValue(created);
    const { adapter, tick } = setup({
      listing: [...category('retired', 'Retired Characters', 1)],
      setParent: vi.fn(async () => {}),
      childrenForum: childrenWith(thread),
      retiredForum,
    });
    await tick();
    expect(adapter.failRetirementJobDiscordWork).toHaveBeenCalledWith(7, {
      error: expect.stringContaining('lock_source_thread (after unarchive_source_thread failed: Missing Permissions (Discord 50013))'),
    });
  });
});

