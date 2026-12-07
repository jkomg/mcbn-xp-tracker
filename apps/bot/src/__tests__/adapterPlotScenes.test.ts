import { afterEach, describe, expect, it, vi } from 'vitest';
import { WebAppAdapter } from '../services/adapter';

function respond(status: number, body: unknown) {
  return vi.fn(async () => ({ ok: status >= 200 && status < 300, status, json: async () => body }));
}

const requester = { requesterDiscordId: '222222222222222222', requesterDiscordName: 'storyteller' };
const scene = { id: 3, status: 'open', plots: [], participants: [] };

function adapterWith(fetchMock: ReturnType<typeof respond>) {
  vi.stubGlobal('fetch', fetchMock as unknown as typeof fetch);
  return new WebAppAdapter('http://127.0.0.1:5001', 'token');
}

describe('WebAppAdapter plot scene methods', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('startPlotScene reports a created scene on 201', async () => {
    const fetchMock = respond(201, { ok: true, created: true, added_plots: ['Plot: A'], scene });
    const result = await adapterWith(fetchMock).startPlotScene(requester, {
      guildId: '1',
      channelId: '2',
      startMessageId: '3',
      plots: [{ roleId: '4', name: 'Plot: A' }],
    });

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit & { headers: Record<string, string> }];
    expect(url).toBe('http://127.0.0.1:5001/api/plot-scenes/start');
    expect(init.method).toBe('POST');
    expect(init.headers['X-Request-Nonce']).toBeTruthy();
    expect(JSON.parse(init.body as string)).toMatchObject({
      requesterDiscordId: '222222222222222222',
      channelId: '2',
      plots: [{ roleId: '4', name: 'Plot: A' }],
    });
    expect(result).toMatchObject({ ok: true, created: true, addedPlots: ['Plot: A'] });
  });

  it('startPlotScene reports a merge on 200', async () => {
    const result = await adapterWith(respond(200, { ok: true, created: false, added_plots: [], scene })).startPlotScene(
      requester,
      { guildId: '1', channelId: '2', startMessageId: '3', plots: [{ roleId: '4', name: 'Plot: A' }] },
    );
    expect(result).toMatchObject({ ok: true, created: false, addedPlots: [] });
  });

  it('startPlotScene surfaces the API error', async () => {
    const result = await adapterWith(respond(400, { error: 'plots must be a non-empty list' })).startPlotScene(requester, {
      guildId: '1',
      channelId: '2',
      startMessageId: '3',
      plots: [],
    });
    expect(result.ok).toBe(false);
    expect(result.message).toContain('non-empty list');
  });

  it('getOpenPlotScene returns the scene, or null when nothing is open', async () => {
    const fetchMock = respond(200, { scene });
    expect(await adapterWith(fetchMock).getOpenPlotScene('2')).toMatchObject({ id: 3 });
    expect((fetchMock.mock.calls[0] as unknown as [string])[0]).toBe(
      'http://127.0.0.1:5001/api/plot-scenes/open?channelId=2',
    );
    expect(await adapterWith(respond(200, { scene: null })).getOpenPlotScene('2')).toBeNull();
  });

  it('getOpenPlotScene throws when the web app errors, so the caller does not mistake it for "nothing open"', async () => {
    await expect(adapterWith(respond(503, {})).getOpenPlotScene('2')).rejects.toThrow('503');
  });

  it('endPlotScene maps 404 to notOpen', async () => {
    const result = await adapterWith(respond(404, { error: 'No scene is open in this channel' })).endPlotScene(requester, {
      sceneId: 1,
      channelId: '2',
      endMessageId: '9',
      truncated: false,
      participants: [],
    });
    expect(result).toMatchObject({ ok: false, notOpen: true });
  });

  it('endPlotScene maps 409 to stale', async () => {
    const result = await adapterWith(respond(409, { error: 'That scene has already closed' })).endPlotScene(requester, {
      sceneId: 1,
      channelId: '2',
      endMessageId: '9',
      truncated: false,
      participants: [],
    });
    expect(result).toMatchObject({ ok: false, stale: true });
  });

  it('endPlotScene returns the closed scene', async () => {
    const result = await adapterWith(respond(200, { ok: true, scene: { ...scene, status: 'closed' } })).endPlotScene(
      requester,
      { sceneId: 1, channelId: '2', endMessageId: '9', truncated: false, participants: [] },
    );
    expect(result.ok).toBe(true);
    expect(result.scene?.status).toBe('closed');
  });

  it('exportPlot maps 201 and 200 to created and updated', async () => {
    const created = await adapterWith(
      respond(201, { status: 'created', slug: 'plot-scenes-a', page_status: 'draft' }),
    ).exportPlot('4', requester, { title: 'A', bodyMarkdown: 'x' });
    expect(created).toMatchObject({ ok: true, status: 'created', slug: 'plot-scenes-a', pageStatus: 'draft' });

    const updated = await adapterWith(
      respond(200, { status: 'updated', slug: 'plot-scenes-a', page_status: 'active' }),
    ).exportPlot('4', requester, { title: 'A', bodyMarkdown: 'x' });
    expect(updated).toMatchObject({ ok: true, status: 'updated', pageStatus: 'active' });
  });

  it('exportPlot maps 423 to locked and keeps the slug', async () => {
    const result = await adapterWith(
      respond(423, { status: 'locked', slug: 'plot-scenes-a', error: 'wiki page is sync-locked' }),
    ).exportPlot('4', requester, { title: 'A', bodyMarkdown: 'x' });
    expect(result).toMatchObject({ ok: false, locked: true, slug: 'plot-scenes-a' });
  });

  it('listPlots and getPlotScenes return the payload lists', async () => {
    const plots = [{ role_id: '4', name: 'Plot: A', wiki_slug: null, scene_count: 2, open_scene_count: 1 }];
    expect(await adapterWith(respond(200, { plots })).listPlots()).toEqual(plots);
    expect(await adapterWith(respond(200, { plot: null, scenes: [] })).getPlotScenes('4')).toEqual({
      plot: null,
      scenes: [],
    });
  });
});
