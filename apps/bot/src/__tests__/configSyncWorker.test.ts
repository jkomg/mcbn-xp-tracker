import { afterEach, describe, expect, it, vi } from 'vitest';
import type { BotConfigResponse, TrackerAdapter } from '../services/adapter';
import { ConfigSyncWorker } from '../services/configSyncWorker';
import { liveConfig } from '../liveConfig';
import { currentWikiSyncOwner, tryAcquireWikiSync } from '../services/wikiSyncLock';
import { runWikiSync } from '../scripts/discord-wiki-sync';

vi.mock('../config', () => ({
  config: {
    botToken: 'bot-token',
    discordGuildId: 'guild-1',
    webAppBaseUrl: 'https://web.example',
    webAppApiToken: 'legacy-token',
    webAppApiReadToken: 'read-token',
    webAppApiWriteToken: 'write-token',
    ccTicketMonitorEnabled: false,
    ccTicketCategoryIds: new Set<string>(),
    cubbyArchiveForumId: 'env-forum',
    activityIcCategoryIds: new Set(['default-ic']),
    activityOocCategoryIds: new Set(['default-ooc']),
    activityRollsCategoryIds: new Set(['default-rolls']),
    honeypotMaxAccountAgeDays: 30,
    honeypotChannelId: '',
    honeypotModLogChannelId: '',
    honeypotWhitelistedRoleIds: new Set<string>(),
    mentionBreakerMaxMentions: 5,
    mentionBreakerTimeoutMinutes: 10,
    mentionBreakerExemptRoleIds: new Set<string>(),
    mentionBreakerModLogChannelId: '',
    verifiedMemberRoleId: undefined,
    testerDiscordIds: new Set<string>(),
    envTesterDiscordIds: new Set<string>(),
    testRequesterDiscordId: undefined,
    plotRolePrefix: 'Plot:',
  },
}));

vi.mock('../logger', () => ({
  logEvent: vi.fn(),
  errorToMessage: (err: unknown) => String(err),
}));

vi.mock('../scripts/discord-wiki-sync', () => ({
  runWikiSync: vi.fn(),
}));

function baseBotConfig(overrides: Partial<BotConfigResponse> = {}): BotConfigResponse {
  return {
    reviewNotifierEnabled: null,
    submissionNotifierEnabled: null,
    autoPeriodCreatorEnabled: null,
    autoPeriodCloserEnabled: null,
    claimReminderEnabled: null,
    passageOfTimeEnabled: null,
    huntConsequenceEnabled: null,
    restartRequested: null,
    wikiSyncRequested: null,
    ccTicketMonitorEnabled: null,
    passageOfTimeIntervalMs: null,
    reviewNotifierIntervalMs: null,
    submissionNotifierIntervalMs: null,
    claimReminderIntervalMs: null,
    announcementsChannelId: null,
    ccTicketCategoryIds: null,
    cubbyArchiveForumId: null,
    activityIcCategoryIds: null,
    activityOocCategoryIds: null,
    activityRollsCategoryIds: null,
    honeypotEnabled: null,
    honeypotRequireYoungAccount: null,
    honeypotMaxAccountAgeDays: null,
    honeypotChannelId: null,
    honeypotModLogChannelId: null,
    honeypotWhitelistedRoleIds: null,
    mentionBreakerEnabled: null,
    mentionBreakerMaxMentions: null,
    mentionBreakerTimeoutMinutes: null,
    mentionBreakerExemptRoleIds: null,
    mentionBreakerModLogChannelId: null,
    verifiedMemberRoleId: null,
    staffDiscordIds: null,
    disabledCommands: null,
    rumorApprovalEnabled: null,
    plotRolePrefix: null,
    ...overrides,
  };
}

function makeAdapter(cfg: BotConfigResponse): TrackerAdapter {
  return {
    getBotConfig: vi.fn(async () => cfg),
    ackWikiSync: vi.fn(async () => {}),
    ackBotRestart: vi.fn(async () => {}),
  } as unknown as TrackerAdapter;
}

describe('ConfigSyncWorker sync orchestration', () => {
  afterEach(() => {
    expect(currentWikiSyncOwner()).toBeNull();
    vi.restoreAllMocks();
    // resetAllMocks (not clearAllMocks) — clearAllMocks leaves queued
    // mockResolvedValueOnce values in place, so an unconsumed queued value
    // from a test that short-circuits before calling runWikiSync (e.g. the
    // lock-busy test) silently leaks into whichever test runs next.
    vi.resetAllMocks();
  });

  it('uses the live archive forum override; blank or reset falls back to the env value', async () => {
    for (const [override, expected] of [['web-forum', 'web-forum'], ['', 'env-forum'], [null, 'env-forum']] as const) {
      await new ConfigSyncWorker(makeAdapter(baseBotConfig({ cubbyArchiveForumId: override }))).sync();
      expect(liveConfig.cubbyArchiveForumId).toBe(expected);
    }
  });

  it('skips manual sync when shared wiki lock is already held', async () => {
    const lease = tryAcquireWikiSync('scheduled');
    expect(lease).not.toBeNull();
    const adapter = makeAdapter(baseBotConfig({ wikiSyncRequested: true }));
    vi.mocked(runWikiSync).mockResolvedValueOnce({ success: true });

    const worker = new ConfigSyncWorker(adapter);
    await worker.sync();

    expect(adapter.ackWikiSync).not.toHaveBeenCalled();
    expect(runWikiSync).not.toHaveBeenCalled();
    lease?.release();
  });

  it('acks running/success and executes wiki sync for manual requests', async () => {
    const adapter = makeAdapter(baseBotConfig({ wikiSyncRequested: true }));
    vi.mocked(runWikiSync).mockResolvedValueOnce({ success: true });

    const worker = new ConfigSyncWorker(adapter);
    await worker.sync();

    await vi.waitFor(() => {
      expect(runWikiSync).toHaveBeenCalledTimes(1);
      expect(adapter.ackWikiSync).toHaveBeenCalledTimes(2);
    });
    expect(runWikiSync).toHaveBeenCalledWith({
      botToken: 'bot-token',
      guildId: 'guild-1',
      webBase: 'https://web.example',
      webReadToken: 'read-token',
      webWriteToken: 'write-token',
    });
    const firstRunId = vi.mocked(adapter.ackWikiSync).mock.calls[0][3];
    const secondRunId = vi.mocked(adapter.ackWikiSync).mock.calls[1][3];
    expect(firstRunId).toEqual(expect.any(String));
    expect(secondRunId).toBe(firstRunId);
    expect(adapter.ackWikiSync).toHaveBeenNthCalledWith(1, 'running', undefined, 'manual', firstRunId);
    expect(adapter.ackWikiSync).toHaveBeenNthCalledWith(2, 'success', undefined, 'manual', firstRunId, undefined);
  });

  it('forwards non-fatal warnings from a successful run to ackWikiSync', async () => {
    const adapter = makeAdapter(baseBotConfig({ wikiSyncRequested: true }));
    vi.mocked(runWikiSync).mockResolvedValueOnce({
      success: true,
      warnings: ['No #player-characters thread matched "Big Joey Puttanesca"'],
    });

    const worker = new ConfigSyncWorker(adapter);
    await worker.sync();

    await vi.waitFor(() => {
      expect(adapter.ackWikiSync).toHaveBeenCalledTimes(2);
    });
    const runId = vi.mocked(adapter.ackWikiSync).mock.calls[1][3];
    expect(adapter.ackWikiSync).toHaveBeenNthCalledWith(
      2, 'success', undefined, 'manual', runId,
      ['No #player-characters thread matched "Big Joey Puttanesca"'],
    );
  });

  it('does not start sync when running ack fails', async () => {
    const adapter = makeAdapter(baseBotConfig({ wikiSyncRequested: true }));
    vi.mocked(adapter.ackWikiSync).mockRejectedValueOnce(new Error('ack failed'));

    const worker = new ConfigSyncWorker(adapter);
    await worker.sync();

    await vi.waitFor(() => {
      expect(adapter.ackWikiSync).toHaveBeenCalledTimes(1);
    });
    const firstRunId = vi.mocked(adapter.ackWikiSync).mock.calls[0][3];
    expect(firstRunId).toEqual(expect.any(String));
    expect(adapter.ackWikiSync).toHaveBeenCalledWith('running', undefined, 'manual', firstRunId);
    expect(runWikiSync).not.toHaveBeenCalled();
  });

  it('falls back to config.activity*CategoryIds defaults when no DB override is set', async () => {
    const adapter = makeAdapter(baseBotConfig());
    const worker = new ConfigSyncWorker(adapter);
    await worker.sync();

    expect(liveConfig.activityIcCategoryIds).toEqual(new Set(['default-ic']));
    expect(liveConfig.activityOocCategoryIds).toEqual(new Set(['default-ooc']));
    expect(liveConfig.activityRollsCategoryIds).toEqual(new Set(['default-rolls']));
  });

  it('uses the DB override for activity*CategoryIds when present, ignoring the .env-derived default', async () => {
    const adapter = makeAdapter(baseBotConfig({
      activityIcCategoryIds: 'ic-1, ic-2',
      activityOocCategoryIds: 'ooc-1',
      activityRollsCategoryIds: '',
    }));
    const worker = new ConfigSyncWorker(adapter);
    await worker.sync();

    expect(liveConfig.activityIcCategoryIds).toEqual(new Set(['ic-1', 'ic-2']));
    expect(liveConfig.activityOocCategoryIds).toEqual(new Set(['ooc-1']));
    // A blank override means "restore the default" (per that Settings field's
    // own help text), not "track nothing" — falls back to the .env default.
    expect(liveConfig.activityRollsCategoryIds).toEqual(new Set(['default-rolls']));
  });

  it('start uses provided interval and unrefs timer', () => {
    const adapter = makeAdapter(baseBotConfig());
    const worker = new ConfigSyncWorker(adapter, 123_456);
    const syncSpy = vi.spyOn(worker, 'sync').mockResolvedValue(undefined);
    const unref = vi.fn();
    const intervalSpy = vi.spyOn(global, 'setInterval').mockReturnValue({ unref } as unknown as NodeJS.Timeout);

    worker.start();

    expect(syncSpy).toHaveBeenCalledTimes(1);
    expect(intervalSpy).toHaveBeenCalledTimes(1);
    expect(intervalSpy).toHaveBeenCalledWith(expect.any(Function), 123_456);
    expect(unref).toHaveBeenCalledTimes(1);
  });
});

describe('ConfigSyncWorker plot role prefix', () => {
  it('takes the prefix from Settings when one is set', async () => {
    await new ConfigSyncWorker(makeAdapter(baseBotConfig({ plotRolePrefix: 'Story:' }))).sync();
    expect(liveConfig.plotRolePrefix).toBe('Story:');
  });

  it.each([null, '', '   '])('falls back to the default when Settings holds %j', async (value) => {
    liveConfig.plotRolePrefix = 'Story:';
    await new ConfigSyncWorker(makeAdapter(baseBotConfig({ plotRolePrefix: value }))).sync();
    expect(liveConfig.plotRolePrefix).toBe('Plot:');
  });
});
