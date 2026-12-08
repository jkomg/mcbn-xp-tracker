import { beforeEach, describe, expect, it, vi } from 'vitest';

const mockConfig = vi.hoisted(() => ({
  staffRoleStorytellerId: 'st-role',
  staffRoleSystemHelperId: 'helper-role',
  staffRoleModeratorId: 'mod-role',
  staffRoleAdministratorId: 'admin-role',
}));
const mockLiveConfig = vi.hoisted(() => ({ correspondenceSceneRequestChannelId: '', plotRolePrefix: 'Plot:' }));

vi.mock('../config', () => ({ config: mockConfig }));
vi.mock('../liveConfig', () => ({ liveConfig: mockLiveConfig }));
vi.mock('../logger', () => ({ logEvent: vi.fn(), errorToMessage: (err: unknown) => String(err) }));

import { autocomplete, execute } from '../commands/scene';

const staffMember = { roles: ['st-role'] };
const playerMember = { roles: ['player-role'] };

const ROLES = [
  { id: 'role-court', name: 'Plot: Drowned-Court' },
  { id: 'role-storm', name: 'Plot: Maelstrom' },
  { id: 'role-admin', name: 'Administrator' },
];

function makeGuild() {
  return {
    id: 'guild-1',
    roles: {
      cache: {
        get: (id: string) => ROLES.find((r) => r.id === id),
        values: () => ROLES.values(),
      },
    },
  };
}

type Msg = { id: string; content: string; author: { id: string; username: string; bot?: boolean }; member?: null };

function makeChannel(opts: { thread?: boolean; history?: Msg[]; canReadHistory?: () => boolean } = {}) {
  const history = opts.history ?? [];
  const canRead = opts.canReadHistory ?? (() => true);
  return {
    id: 'channel-1',
    isThread: () => Boolean(opts.thread),
    client: { user: { id: 'bot' } },
    permissionsFor: () => ({ has: () => canRead() }),
    messages: {
      fetch: vi.fn(async ({ after, limit }: { after: string; limit: number }) => {
        // Without Read Message History, Discord answers with an empty success.
        const page = (canRead() ? history : [])
          .filter((m) => BigInt(m.id) > BigInt(after))
          .sort((a, b) => Number(a.id) - Number(b.id))
          .slice(0, limit);
        return { values: () => [...page].reverse().values(), first: () => page[0] };
      }),
    },
  };
}

function makeInteraction(
  sub: string,
  options: Record<string, string | null>,
  opts: { member?: unknown; channel?: unknown; markerId?: string } = {},
) {
  return {
    user: { id: 'st-1', username: 'storyteller' },
    member: 'member' in opts ? opts.member : staffMember,
    guild: makeGuild(),
    channel: opts.channel ?? makeChannel(),
    options: { getSubcommand: () => sub, getString: (key: string) => options[key] ?? null },
    reply: vi.fn().mockResolvedValue(undefined),
    deferReply: vi.fn().mockResolvedValue(undefined),
    fetchReply: vi.fn().mockResolvedValue({ id: opts.markerId ?? '5000' }),
    editReply: vi.fn().mockResolvedValue(undefined),
    deleteReply: vi.fn().mockResolvedValue(undefined),
    followUp: vi.fn().mockResolvedValue({ id: opts.markerId ?? '5000' }),
  };
}

/** Messages the whole channel can see: a non-ephemeral reply or follow-up. */
function publicMessages(i: ReturnType<typeof makeInteraction>) {
  return [...i.reply.mock.calls, ...i.followUp.mock.calls].filter(([options]) => !options.ephemeral);
}

function openScene(overrides: Record<string, unknown> = {}) {
  return {
    id: 3,
    channel_id: 'channel-1',
    start_message_id: '1000',
    status: 'open',
    plots: [{ role_id: 'role-court', name: 'Plot: Drowned-Court', wiki_slug: null }],
    participants: [],
    ...overrides,
  };
}

function makeAdapter(overrides: Record<string, unknown> = {}) {
  return {
    startPlotScene: vi.fn().mockResolvedValue({
      ok: true,
      message: 'Scene opened.',
      created: true,
      addedPlots: ['Plot: Drowned-Court'],
      scene: openScene(),
    }),
    getOpenPlotScene: vi.fn().mockResolvedValue(openScene()),
    endPlotScene: vi.fn().mockResolvedValue({ ok: true, message: 'Scene closed.', scene: openScene({ status: 'closed' }) }),
    ...overrides,
  };
}

const ctx = (adapter: unknown) => ({ client: {}, adapter }) as never;
const lastEdit = (i: ReturnType<typeof makeInteraction>) => i.editReply.mock.calls.at(-1)?.[0] as { content: string };

beforeEach(() => {
  mockLiveConfig.plotRolePrefix = 'Plot:';
});

describe('/scene start', () => {
  it('refuses a member without a staff role and records nothing', async () => {
    const adapter = makeAdapter();
    const i = makeInteraction('start', { plot: 'role-court' }, { member: playerMember });
    await execute(i as never, ctx(adapter));
    expect(i.reply).toHaveBeenCalledWith({ content: 'Storytellers only.', ephemeral: true });
    expect(adapter.startPlotScene).not.toHaveBeenCalled();
  });

  it('refuses a role that is not a plot, even though the ID is a real role', async () => {
    const adapter = makeAdapter();
    const i = makeInteraction('start', { plot: 'role-admin' });
    await execute(i as never, ctx(adapter));
    expect(i.reply.mock.calls[0][0]).toMatchObject({ ephemeral: true });
    expect(i.reply.mock.calls[0][0].content).toContain('Plots are roles whose names start with "Plot:"');
    expect(adapter.startPlotScene).not.toHaveBeenCalled();
  });

  it('refuses an unknown role ID', async () => {
    const adapter = makeAdapter();
    const i = makeInteraction('start', { plot: 'typed-by-hand' });
    await execute(i as never, ctx(adapter));
    expect(adapter.startPlotScene).not.toHaveBeenCalled();
  });

  it('in a plain channel, starts the scene at its own public marker, without pinging the role', async () => {
    const adapter = makeAdapter();
    const i = makeInteraction('start', { plot: 'role-court' }, { markerId: '7777' });
    await execute(i as never, ctx(adapter));

    expect(i.reply).toHaveBeenCalledWith({
      content: '🎬 Opening a scene — <@&role-court>…',
      allowedMentions: { parse: [] },
    });
    expect(adapter.startPlotScene).toHaveBeenCalledWith(
      { requesterDiscordId: 'st-1', requesterDiscordName: 'storyteller' },
      {
        guildId: 'guild-1',
        channelId: 'channel-1',
        startMessageId: '7777',
        plots: [{ roleId: 'role-court', name: 'Plot: Drowned-Court' }],
      },
    );
    expect(lastEdit(i)).toEqual({ content: '🎬 **Scene opened** — <@&role-court>', allowedMentions: { parse: [] } });
  });

  it("in a thread, starts the scene at the thread's first message wherever the command ran", async () => {
    const adapter = makeAdapter();
    const channel = makeChannel({
      thread: true,
      history: [
        { id: '4200', content: 'later', author: { id: 'a', username: 'a' } },
        { id: '4100', content: 'first', author: { id: 'a', username: 'a' } },
      ],
    });
    const i = makeInteraction('start', { plot: 'role-court' }, { channel, markerId: '7777' });
    await execute(i as never, ctx(adapter));
    expect(adapter.startPlotScene.mock.calls[0][1].startMessageId).toBe('4100');
  });

  it('records nothing when a thread\'s first message cannot be read', async () => {
    const adapter = makeAdapter();
    const channel = makeChannel({ thread: true });
    channel.messages.fetch.mockRejectedValueOnce(new Error('Missing Access'));
    const i = makeInteraction('start', { plot: 'role-court' }, { channel });
    await execute(i as never, ctx(adapter));
    expect(adapter.startPlotScene).not.toHaveBeenCalled();
    expect(i.deleteReply).toHaveBeenCalled();
    expect(i.followUp).toHaveBeenCalledWith({
      content: "Could not read this thread's first message, so nothing was recorded. Try again.",
      ephemeral: true,
    });
  });

  it('records nothing when a thread reads back empty', async () => {
    const adapter = makeAdapter();
    const i = makeInteraction('start', { plot: 'role-court' }, { channel: makeChannel({ thread: true }) });
    await execute(i as never, ctx(adapter));
    expect(adapter.startPlotScene).not.toHaveBeenCalled();
    expect(i.deleteReply).toHaveBeenCalled();
  });

  it('records nothing in a thread without Read Message History', async () => {
    const adapter = makeAdapter();
    const channel = makeChannel({
      thread: true,
      history: [{ id: '4100', content: 'first', author: { id: 'a', username: 'a' } }],
      canReadHistory: () => false,
    });
    const i = makeInteraction('start', { plot: 'role-court' }, { channel });
    await execute(i as never, ctx(adapter));
    expect(adapter.startPlotScene).not.toHaveBeenCalled();
    expect(i.reply.mock.calls).toEqual([
      [{ content: '⚠️ I need the Read Message History permission here. Nothing was recorded.', ephemeral: true }],
    ]);
  });

  it('sends several plots once each', async () => {
    const adapter = makeAdapter();
    const i = makeInteraction('start', { plot: 'role-court', plot2: 'role-storm', plot3: 'role-court' });
    await execute(i as never, ctx(adapter));
    expect(adapter.startPlotScene.mock.calls[0][1].plots).toEqual([
      { roleId: 'role-court', name: 'Plot: Drowned-Court' },
      { roleId: 'role-storm', name: 'Plot: Maelstrom' },
    ]);
  });

  it('says which plot was added when a scene was already open', async () => {
    const adapter = makeAdapter({
      startPlotScene: vi.fn().mockResolvedValue({
        ok: true,
        message: 'Scene already open.',
        created: false,
        addedPlots: ['Plot: Maelstrom'],
        scene: openScene(),
      }),
    });
    const i = makeInteraction('start', { plot: 'role-court', plot2: 'role-storm' });
    await execute(i as never, ctx(adapter));
    expect(lastEdit(i).content).toBe('🎬 **Added to this scene** — <@&role-storm>');
  });

  it('removes its marker and tells only the invoker when nothing changed', async () => {
    const adapter = makeAdapter({
      startPlotScene: vi.fn().mockResolvedValue({
        ok: true,
        message: 'Scene already open.',
        created: false,
        addedPlots: [],
        scene: openScene(),
      }),
    });
    const i = makeInteraction('start', { plot: 'role-court' });
    await execute(i as never, ctx(adapter));
    expect(i.deleteReply).toHaveBeenCalled();
    expect(i.followUp.mock.calls[0][0]).toMatchObject({ ephemeral: true });
    expect(i.followUp.mock.calls[0][0].content).toContain('already open here under Plot: Drowned-Court');
  });

  it('says nothing was recorded when the web app fails', async () => {
    const adapter = makeAdapter({
      startPlotScene: vi.fn().mockResolvedValue({ ok: false, message: 'Unable to reach web app API.' }),
    });
    const i = makeInteraction('start', { plot: 'role-court' });
    await execute(i as never, ctx(adapter));
    expect(lastEdit(i).content).toBe(
      '⚠️ Could not record this scene: Unable to reach web app API. Nothing was recorded.',
    );
  });
});

describe('/scene end', () => {
  const history: Msg[] = [
    { id: '900', content: 'before the scene', author: { id: 'z', username: 'zed' } },
    { id: '1000', content: 'Scene opened', author: { id: 'bot', username: 'lasombra', bot: true } },
    { id: '1100', content: 'one', author: { id: 'a', username: 'alice' } },
    { id: '1200', content: 'two', author: { id: 'b', username: 'bob' } },
    { id: '1300', content: 'three', author: { id: 'a', username: 'alice' } },
    { id: '6000', content: 'after the marker', author: { id: 'c', username: 'carol' } },
  ];

  it('refuses a member without a staff role', async () => {
    const adapter = makeAdapter();
    const i = makeInteraction('end', {}, { member: playerMember });
    await execute(i as never, ctx(adapter));
    expect(i.reply).toHaveBeenCalledWith({ content: 'Storytellers only.', ephemeral: true });
    expect(adapter.endPlotScene).not.toHaveBeenCalled();
  });

  it('closes at its marker with a per-author count that leaves out bots and anything outside the scene', async () => {
    const adapter = makeAdapter();
    const i = makeInteraction('end', {}, { channel: makeChannel({ history }), markerId: '5000' });
    await execute(i as never, ctx(adapter));

    expect(adapter.endPlotScene).toHaveBeenCalledWith(
      { requesterDiscordId: 'st-1', requesterDiscordName: 'storyteller' },
      {
        sceneId: openScene().id,
        channelId: 'channel-1',
        endMessageId: '5000',
        truncated: false,
        participants: [
          { discordId: 'a', displayName: 'alice', messageCount: 2 },
          { discordId: 'b', displayName: 'bob', messageCount: 1 },
        ],
      },
    );
    expect(lastEdit(i)).toEqual({
      message: '5000',
      content: '🎬 **Scene closed** — <@&role-court> · 2 participants',
      allowedMentions: { parse: [] },
    });
    expect(i.followUp.mock.calls).toEqual([[{ content: '🎬 Wrapping the scene…', allowedMentions: { parse: [] } }]]);
    expect(i.deleteReply.mock.calls).toEqual([[]]);
  });

  it('acknowledges privately, then binds the scene, then posts its public marker', async () => {
    const adapter = makeAdapter();
    const i = makeInteraction('end', {}, { channel: makeChannel({ history }) });
    await execute(i as never, ctx(adapter));

    expect(i.deferReply).toHaveBeenCalledWith({ ephemeral: true });
    const order = [
      i.deferReply.mock.invocationCallOrder[0],
      adapter.getOpenPlotScene.mock.invocationCallOrder[0],
      // Resolving the deferred reply first is what makes the follow-up a new message.
      i.editReply.mock.invocationCallOrder[0],
      i.followUp.mock.invocationCallOrder[0],
    ];
    expect(order).toEqual([...order].sort((a, b) => a - b));
    expect(i.reply).not.toHaveBeenCalled();
  });

  it('never closes a successor that opened after this command marked its own scene', async () => {
    let open = openScene({ id: 3, start_message_id: '1000' });
    const closed: number[] = [];
    const adapter = makeAdapter({
      getOpenPlotScene: vi.fn(async () => open),
      endPlotScene: vi.fn(async (_requester: unknown, payload: { sceneId: number }) => {
        if (payload.sceneId !== open.id) return { ok: false, message: 'That scene has already closed.', stale: true };
        closed.push(open.id);
        return { ok: true, message: 'Scene closed.', scene: open };
      }),
    });
    const i = makeInteraction('end', {}, { channel: makeChannel({ history }) });
    // Our marker is message 5000. As soon as it is posted, someone else closes
    // scene 3 and opens scene 4 at message 6000.
    const postMarker = async (options: { ephemeral?: boolean }) => {
      if (!options.ephemeral) open = openScene({ id: 4, start_message_id: '6000' });
      return { id: '5000' };
    };
    i.reply.mockImplementation(postMarker);
    i.followUp.mockImplementation(postMarker);

    await execute(i as never, ctx(adapter));

    expect(closed).toEqual([]);
    expect(adapter.endPlotScene.mock.calls[0][1]).toMatchObject({ sceneId: 3, endMessageId: '5000' });
    expect(i.deleteReply).toHaveBeenCalledWith('5000');
    expect(lastEdit(i).content).toBe('That scene was already closed, and a new one has started here since.');
  });

  it('leaves the scene open, and posts nothing, without Read Message History', async () => {
    const adapter = makeAdapter();
    const channel = makeChannel({ history, canReadHistory: () => false });
    const i = makeInteraction('end', {}, { channel });
    await execute(i as never, ctx(adapter));

    expect(adapter.endPlotScene).not.toHaveBeenCalled();
    expect(publicMessages(i)).toEqual([]);
    expect(lastEdit(i).content).toBe('⚠️ I need the Read Message History permission here. The scene is still open.');
  });

  it('leaves the scene open when the permission is removed during the read', async () => {
    const adapter = makeAdapter();
    let allowed = true;
    const channel = makeChannel({ history, canReadHistory: () => allowed });
    const read = channel.messages.fetch.getMockImplementation()!;
    channel.messages.fetch.mockImplementation(async (options) => {
      allowed = false;
      return read(options);
    });
    const i = makeInteraction('end', {}, { channel });
    await execute(i as never, ctx(adapter));

    expect(adapter.endPlotScene).not.toHaveBeenCalled();
    expect(lastEdit(i)).toMatchObject({
      message: '5000',
      content: "⚠️ Could not read this channel's history. The scene is still open.",
    });
  });

  it('tells only the invoker, with no marker, when no scene is open here', async () => {
    const adapter = makeAdapter({ getOpenPlotScene: vi.fn().mockResolvedValue(null) });
    const i = makeInteraction('end', {});
    await execute(i as never, ctx(adapter));
    expect(publicMessages(i)).toEqual([]);
    expect(lastEdit(i).content).toBe('No scene is open in this channel.');
    expect(adapter.endPlotScene).not.toHaveBeenCalled();
  });

  it('leaves the scene open when the tracker cannot be reached', async () => {
    const adapter = makeAdapter({ getOpenPlotScene: vi.fn().mockRejectedValue(new Error('503')) });
    const i = makeInteraction('end', {});
    await execute(i as never, ctx(adapter));
    expect(lastEdit(i).content).toContain('The scene is still open.');
    expect(publicMessages(i)).toEqual([]);
    expect(adapter.endPlotScene).not.toHaveBeenCalled();
  });

  it('removes its marker when the scene it read closed under it and another is open', async () => {
    const adapter = makeAdapter({
      endPlotScene: vi.fn().mockResolvedValue({ ok: false, message: 'That scene has already closed.', stale: true }),
    });
    const i = makeInteraction('end', {}, { channel: makeChannel({ history }) });
    await execute(i as never, ctx(adapter));
    expect(i.deleteReply).toHaveBeenCalledWith('5000');
    expect(lastEdit(i).content).toBe('That scene was already closed, and a new one has started here since.');
  });

  it('leaves the scene open when closing fails', async () => {
    const adapter = makeAdapter({ endPlotScene: vi.fn().mockResolvedValue({ ok: false, message: 'Request failed (500).' }) });
    const i = makeInteraction('end', {}, { channel: makeChannel({ history }) });
    await execute(i as never, ctx(adapter));
    expect(lastEdit(i).content).toBe('⚠️ Could not close the scene: Request failed (500). The scene is still open.');
  });

  it('still closes a scene longer than the read cap, flags it, and warns the invoker', async () => {
    const long: Msg[] = Array.from({ length: 5001 }, (_, n) => ({
      id: String(1001 + n),
      content: 'x',
      author: { id: 'a', username: 'alice' },
    }));
    const adapter = makeAdapter();
    const i = makeInteraction('end', {}, { channel: makeChannel({ history: long }), markerId: '999999' });
    await execute(i as never, ctx(adapter));

    expect(adapter.endPlotScene.mock.calls[0][1]).toMatchObject({
      truncated: true,
      participants: [{ discordId: 'a', displayName: 'alice', messageCount: 5000 }],
    });
    expect(lastEdit(i).content).toContain('**Scene closed**');
    expect(i.followUp.mock.calls[1][0]).toMatchObject({ ephemeral: true });
    expect(i.followUp.mock.calls[1][0].content).toContain('participant list may be incomplete');
  });
});

describe('/scene plot autocomplete', () => {
  function makeAutocomplete(member: unknown, value = '') {
    return {
      member,
      guild: makeGuild(),
      user: { id: 'st-1' },
      options: { getFocused: (full?: boolean) => (full ? { name: 'plot', value } : value) },
      respond: vi.fn().mockResolvedValue(undefined),
    };
  }

  it('offers staff only the plot roles', async () => {
    const i = makeAutocomplete(staffMember);
    await autocomplete(i as never, ctx(makeAdapter()));
    expect(i.respond).toHaveBeenCalledWith([
      { name: 'Plot: Drowned-Court', value: 'role-court' },
      { name: 'Plot: Maelstrom', value: 'role-storm' },
    ]);
  });

  it('offers a player nothing', async () => {
    const i = makeAutocomplete(playerMember);
    await autocomplete(i as never, ctx(makeAdapter()));
    expect(i.respond).toHaveBeenCalledWith([]);
  });
});
