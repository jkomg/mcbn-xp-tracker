import { beforeEach, describe, expect, it, vi } from 'vitest';

const mockConfig = vi.hoisted(() => ({
  webAppBaseUrl: 'https://web.example/',
  staffRoleStorytellerId: 'st-role',
  staffRoleSystemHelperId: 'helper-role',
  staffRoleModeratorId: 'mod-role',
  staffRoleAdministratorId: 'admin-role',
}));
const mockLiveConfig = vi.hoisted(() => ({ plotRolePrefix: 'Plot:' }));

vi.mock('../config', () => ({ config: mockConfig }));
vi.mock('../liveConfig', () => ({ liveConfig: mockLiveConfig }));
vi.mock('../logger', () => ({ logEvent: vi.fn(), errorToMessage: (err: unknown) => String(err) }));

import { autocomplete, execute } from '../commands/plot';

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
    roles: { cache: { get: (id: string) => ROLES.find((r) => r.id === id), values: () => ROLES.values() } },
  };
}

type Msg = { id: string; content: string; author: { id: string; username: string; bot?: boolean } };

function makeTextChannel(name: string, history: Msg[], canReadHistory = true) {
  return {
    name,
    client: { user: { id: 'bot' } },
    permissionsFor: () => ({ has: () => canReadHistory }),
    messages: {
      fetch: vi.fn(async ({ after, limit }: { after: string; limit: number }) => {
        // Without Read Message History, Discord answers with an empty success.
        const page = (canReadHistory ? history : [])
          .filter((m) => BigInt(m.id) > BigInt(after))
          .sort((a, b) => Number(a.id) - Number(b.id))
          .slice(0, limit);
        return { values: () => [...page].reverse().values() };
      }),
    },
  };
}

function makeInteraction(
  sub: string,
  options: Record<string, string> = {},
  opts: { member?: unknown; channels?: Record<string, unknown> } = {},
) {
  return {
    user: { id: 'st-1', username: 'storyteller' },
    member: 'member' in opts ? opts.member : staffMember,
    guild: makeGuild(),
    client: { channels: { fetch: vi.fn(async (id: string) => opts.channels?.[id] ?? null) } },
    options: { getSubcommand: () => sub, getString: (key: string) => options[key] ?? null },
    reply: vi.fn().mockResolvedValue(undefined),
    deferReply: vi.fn().mockResolvedValue(undefined),
    editReply: vi.fn().mockResolvedValue(undefined),
    followUp: vi.fn().mockResolvedValue(undefined),
  };
}

function scene(overrides: Record<string, unknown> = {}) {
  return {
    id: 1,
    guild_id: 'guild-1',
    channel_id: 'chan-docks',
    start_message_id: '1000',
    end_message_id: '2000',
    start_url: 'https://discord.com/channels/guild-1/chan-docks/1000',
    end_url: 'https://discord.com/channels/guild-1/chan-docks/2000',
    status: 'closed',
    opened_by_discord_id: 'st-1',
    opened_at: '2026-10-11T20:00:00',
    closed_by_discord_id: 'st-1',
    closed_at: '2026-10-11T23:00:00',
    participants_truncated: false,
    plots: [{ role_id: 'role-court', name: 'Plot: Drowned-Court', wiki_slug: null }],
    participants: [
      { discord_id: 'a', display_name: 'Alice', message_count: 4 },
      { discord_id: 'b', display_name: 'Bob', message_count: 1 },
    ],
    ...overrides,
  };
}

const courtPlot = { role_id: 'role-court', name: 'Plot: Drowned-Court', wiki_slug: null };

function makeAdapter(overrides: Record<string, unknown> = {}) {
  return {
    listPlots: vi.fn().mockResolvedValue([]),
    getPlotScenes: vi.fn().mockResolvedValue({ plot: courtPlot, scenes: [scene()] }),
    exportPlot: vi.fn().mockResolvedValue({
      ok: true,
      message: 'Exported.',
      status: 'created',
      slug: 'plot-scenes-drowned-court',
      pageStatus: 'draft',
    }),
    ...overrides,
  };
}

const ctx = (adapter: unknown) => ({ client: {}, adapter }) as never;
const description = (call: unknown) => (call as { embeds: Array<{ data: { description: string; title: string } }> }).embeds[0].data;
const lastEdit = (i: ReturnType<typeof makeInteraction>) => i.editReply.mock.calls.at(-1)?.[0];

beforeEach(() => {
  mockLiveConfig.plotRolePrefix = 'Plot:';
});

describe('/plot staff gate', () => {
  it.each(['list', 'timeline', 'export'])('refuses a player on /plot %s', async (sub) => {
    const adapter = makeAdapter();
    const i = makeInteraction(sub, { plot: 'role-court' }, { member: playerMember });
    await execute(i as never, ctx(adapter));
    expect(i.reply).toHaveBeenCalledWith({ content: 'Storytellers only.', ephemeral: true });
    expect(i.deferReply).not.toHaveBeenCalled();
    expect(adapter.listPlots).not.toHaveBeenCalled();
    expect(adapter.getPlotScenes).not.toHaveBeenCalled();
    expect(adapter.exportPlot).not.toHaveBeenCalled();
  });

  it('offers a player no autocomplete choices and does not ask the web app', async () => {
    const adapter = makeAdapter();
    const i = { member: playerMember, guild: makeGuild(), options: { getFocused: () => '' }, respond: vi.fn() };
    await autocomplete(i as never, ctx(adapter));
    expect(i.respond).toHaveBeenCalledWith([]);
    expect(adapter.listPlots).not.toHaveBeenCalled();
  });

  it('offers staff the plot roles plus recorded plots whose role is gone', async () => {
    const adapter = makeAdapter({
      listPlots: vi.fn().mockResolvedValue([
        { ...courtPlot, scene_count: 1, open_scene_count: 0 },
        { role_id: 'gone-1', name: 'Plot: Old Feud', wiki_slug: null, scene_count: 2, open_scene_count: 0 },
      ]),
    });
    const i = {
      member: staffMember,
      guild: makeGuild(),
      options: { getFocused: () => '' },
      respond: vi.fn().mockResolvedValue(undefined),
    };
    await autocomplete(i as never, ctx(adapter));
    expect(i.respond).toHaveBeenCalledWith([
      { name: 'Plot: Drowned-Court', value: 'role-court' },
      { name: 'Plot: Maelstrom', value: 'role-storm' },
      { name: 'Plot: Old Feud', value: 'gone-1' },
    ]);
  });
});

describe('/plot list', () => {
  it('lists every plot role, with 0 for one that has no scenes, and deleted roles apart', async () => {
    const adapter = makeAdapter({
      listPlots: vi.fn().mockResolvedValue([
        { ...courtPlot, scene_count: 3, open_scene_count: 1 },
        { role_id: 'gone-1', name: 'Plot: Old Feud', wiki_slug: null, scene_count: 1, open_scene_count: 0 },
      ]),
    });
    const i = makeInteraction('list');
    await execute(i as never, ctx(adapter));

    expect(i.deferReply).toHaveBeenCalledWith({ ephemeral: true });
    expect(description(lastEdit(i)).description).toBe(
      [
        '<@&role-court> — 3 scenes (1 open)',
        '<@&role-storm> — 0 scenes',
        '',
        '**Role deleted**',
        'Plot: Old Feud — 1 scene',
      ].join('\n'),
    );
  });

  it('explains how to make a plot when there are none', async () => {
    const i = makeInteraction('list');
    i.guild.roles.cache.values = () => [{ id: 'role-admin', name: 'Administrator' }].values();
    await execute(i as never, ctx(makeAdapter()));
    expect(lastEdit(i)).toContain('Create a role whose name starts with "Plot:"');
  });
});

describe('/plot timeline', () => {
  it('lists scenes in the order the web app returns them, with status, jump link and participants', async () => {
    const adapter = makeAdapter({
      getPlotScenes: vi.fn().mockResolvedValue({
        plot: courtPlot,
        scenes: [
          scene(),
          scene({ id: 2, channel_id: 'chan-elysium', status: 'open', end_message_id: null, opened_at: '2026-10-12T20:00:00', participants: [] }),
        ],
      }),
    });
    const i = makeInteraction('timeline', { plot: 'role-court' });
    await execute(i as never, ctx(adapter));

    const embed = description(lastEdit(i));
    expect(embed.title).toBe('Plot: Drowned-Court');
    expect(embed.description).toBe(
      [
        '**1.** <t:1791748800:D> · <#chan-docks> · closed · [jump](https://discord.com/channels/guild-1/chan-docks/1000)',
        '-# Alice, Bob',
        '**2.** <t:1791835200:D> · <#chan-elysium> · 🟢 open · [jump](https://discord.com/channels/guild-1/chan-docks/1000)',
      ].join('\n'),
    );
  });

  it('says so when the plot has no scenes', async () => {
    const adapter = makeAdapter({ getPlotScenes: vi.fn().mockResolvedValue({ plot: null, scenes: [] }) });
    const i = makeInteraction('timeline', { plot: 'role-storm' });
    await execute(i as never, ctx(adapter));
    expect(lastEdit(i)).toContain('**Plot: Maelstrom** has no scenes yet');
  });

  it('splits a long timeline across embeds, none over the 4096-character limit', async () => {
    const scenes = Array.from({ length: 120 }, (_, n) => scene({ id: n + 1 }));
    const adapter = makeAdapter({ getPlotScenes: vi.fn().mockResolvedValue({ plot: courtPlot, scenes }) });
    const i = makeInteraction('timeline', { plot: 'role-court' });
    await execute(i as never, ctx(adapter));

    const embeds = [lastEdit(i), ...i.followUp.mock.calls.map((c) => c[0])].map(description);
    expect(embeds.length).toBeGreaterThan(1);
    expect(embeds.every((e) => e.description.length <= 4096)).toBe(true);
    expect(embeds[0].title).toBe(`Plot: Drowned-Court (1/${embeds.length})`);
    expect(embeds.map((e) => e.description).join('\n')).toContain('**120.**');
  });

  it('reports a web app failure instead of leaving the reply hanging', async () => {
    const adapter = makeAdapter({ getPlotScenes: vi.fn().mockRejectedValue(new Error('plots/scenes GET failed: 503')) });
    const i = makeInteraction('timeline', { plot: 'role-court' });
    await execute(i as never, ctx(adapter));
    expect(lastEdit(i)).toContain('Could not complete `/plot timeline`');
  });
});

describe('/plot export', () => {
  const docks = () =>
    makeTextChannel('docks', [
      { id: '1000', content: 'Scene opened', author: { id: 'bot', username: 'lasombra', bot: true } },
      { id: '1100', content: 'The tide comes in.', author: { id: 'a', username: 'alice' } },
      { id: '1200', content: 'So it does.', author: { id: 'b', username: 'bob' } },
      { id: '3000', content: 'after the scene', author: { id: 'c', username: 'carol' } },
    ]);

  it('sends the rendered scenes under the plot name without its prefix, and links the draft page', async () => {
    const adapter = makeAdapter();
    const i = makeInteraction('export', { plot: 'role-court' }, { channels: { 'chan-docks': docks() } });
    await execute(i as never, ctx(adapter));

    const [roleId, requester, payload] = adapter.exportPlot.mock.calls[0];
    expect(roleId).toBe('role-court');
    expect(requester).toEqual({ requesterDiscordId: 'st-1', requesterDiscordName: 'storyteller' });
    expect(payload.title).toBe('Drowned-Court');
    expect(payload.bodyMarkdown).toContain('## Scene 1 — 11 October 2026');
    expect(payload.bodyMarkdown).toContain('**alice**\n\nThe tide comes in.\n\n**bob**\n\nSo it does.');
    expect(payload.bodyMarkdown).not.toContain('Scene opened');
    expect(payload.bodyMarkdown).not.toContain('after the scene');

    expect(lastEdit(i)).toBe(
      '**Plot: Drowned-Court** — 1 scene exported. Created a **draft** wiki page; publish it from the wiki when it is ready.\n' +
        'https://web.example/wiki/plot-scenes-drowned-court',
    );
  });

  it('reports the page status on a re-export', async () => {
    const adapter = makeAdapter({
      exportPlot: vi.fn().mockResolvedValue({ ok: true, message: '', status: 'updated', slug: 'plot-scenes-drowned-court', pageStatus: 'active' }),
    });
    const i = makeInteraction('export', { plot: 'role-court' }, { channels: { 'chan-docks': docks() } });
    await execute(i as never, ctx(adapter));
    expect(lastEdit(i)).toContain('Updated the wiki page (status: active).');
  });

  it('tells staff to unlock a locked page', async () => {
    const adapter = makeAdapter({
      exportPlot: vi.fn().mockResolvedValue({ ok: false, message: 'The wiki page is locked.', slug: 'plot-scenes-drowned-court', locked: true }),
    });
    const i = makeInteraction('export', { plot: 'role-court' }, { channels: { 'chan-docks': docks() } });
    await execute(i as never, ctx(adapter));
    expect(lastEdit(i)).toBe(
      'The wiki page for **Plot: Drowned-Court** is locked, so it was not changed. Unlock it to export again.\n' +
        'https://web.example/wiki/plot-scenes-drowned-court',
    );
  });

  it('reads an open scene to its latest message and marks it ongoing', async () => {
    const adapter = makeAdapter({
      getPlotScenes: vi.fn().mockResolvedValue({ plot: courtPlot, scenes: [scene({ status: 'open', end_message_id: null })] }),
    });
    const i = makeInteraction('export', { plot: 'role-court' }, { channels: { 'chan-docks': docks() } });
    await execute(i as never, ctx(adapter));
    const body = adapter.exportPlot.mock.calls[0][2].bodyMarkdown;
    expect(body).toContain('(ongoing)');
    expect(body).toContain('after the scene');
  });

  it('keeps a scene whose channel is gone, without text, and says how many', async () => {
    const adapter = makeAdapter();
    const i = makeInteraction('export', { plot: 'role-court' }, { channels: {} });
    await execute(i as never, ctx(adapter));
    const body = adapter.exportPlot.mock.calls[0][2].bodyMarkdown;
    expect(body).toContain('Text unavailable');
    expect(body).toContain('Participants: Alice, Bob');
    expect(lastEdit(i)).toContain('1 scene could not be read and is listed without text.');
  });

  it('marks a scene unavailable, not empty, without Read Message History', async () => {
    const adapter = makeAdapter();
    const channel = makeTextChannel(
      'docks',
      [{ id: '1100', content: 'The tide comes in.', author: { id: 'a', username: 'alice' } }],
      false,
    );
    const i = makeInteraction('export', { plot: 'role-court' }, { channels: { 'chan-docks': channel } });
    await execute(i as never, ctx(adapter));
    const body = adapter.exportPlot.mock.calls[0][2].bodyMarkdown;
    expect(body).toContain('Text unavailable');
    expect(body).not.toContain('No messages');
    expect(body).toContain('Participants: Alice, Bob');
    expect(lastEdit(i)).toContain('1 scene could not be read and is listed without text.');
  });

  it('exports nothing for a plot with no scenes', async () => {
    const adapter = makeAdapter({ getPlotScenes: vi.fn().mockResolvedValue({ plot: null, scenes: [] }) });
    const i = makeInteraction('export', { plot: 'role-storm' });
    await execute(i as never, ctx(adapter));
    expect(adapter.exportPlot).not.toHaveBeenCalled();
    expect(lastEdit(i)).toContain('has no scenes to export yet');
  });
});
