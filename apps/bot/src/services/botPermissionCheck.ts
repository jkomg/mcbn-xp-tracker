import { ChannelType, type Client } from 'discord.js';
import { errorToMessage, logEvent } from '../logger';
import { liveConfig } from '../liveConfig';
import {
  CATEGORY_CHANNEL_LIMIT,
  RETIRED_CATEGORY_WARN_AT,
  configuredRetiredCubbyCategoryIds,
  countCategoryChildren,
  isCubbyCategoryName,
  resolveRetiredCubbyCategoryIds,
} from './cubbyChannels';
import { missingPermissions, permissionLabel, type PermissionName } from './discordPermissions';
import { ARCHIVE_FORUM_PERMISSIONS } from './retiredCubbyPrune';

/**
 * Checks, at startup and every few hours, that the bot can do what its
 * features need on the channels they use, and logs a warning for each gap.
 * Warnings are forwarded to the dashboard log by botLogForwarder.
 *
 * Read-only: it never changes Discord. Each check below traces to a real
 * failure: retirement copies failing on forum permissions, a ticket category
 * ID that didn't exist, cubbies the bot couldn't see, a full retired category.
 */

export type PermissionCheckConfig = {
  /** Guild whose cubbies and forums retirement automation works on. */
  retirementGuildId: string;
  /** Guild the character-ticket monitor serves (DISCORD_GUILD_ID). */
  ticketGuildId: string;
  intervalMs: number;
  initialDelayMs: number;
  retirementEnabled: boolean;
  childrenForumId: string;
  retiredForumId: string;
  retiredCubbyCategoryId: string;
  retiredCubbyCategoryIds: string[];
  retirementNotifyChannelId: string;
};

export type PermissionProblem = {
  check: string;
  channelId: string;
  channelName: string | null;
  detail: string;
  missing?: string[];
};

/** A cubby the web app has on record, which the bot should therefore see. */
export type ExpectedCubby = { channelId: string; label: string };

/** Web-app reads the check uses to learn which cubbies should exist. */
export type CubbyInventorySource = {
  getActiveRosterWithChannelIds(): Promise<{ characters: Array<{ name: string; ticketChannelId: string | null }> }>;
  getPendingRetirementJobs(): Promise<{ jobs: Array<{ characterName: string; cubbyChannelId: string | null }> }>;
};

type RetirementConfig = Omit<PermissionCheckConfig, 'retirementGuildId' | 'ticketGuildId' | 'intervalMs' | 'initialDelayMs'>;
type TicketMonitorState = { enabled: boolean; categoryIds: Iterable<string> };

type ChannelLike = {
  id: string;
  name: string;
  type: ChannelType;
  parentId: string | null;
  permissionsFor?: unknown;
};

function makeNeed(channels: Map<string, ChannelLike | null>, me: unknown, problems: PermissionProblem[]) {
  return (
    check: string,
    channelId: string,
    required: PermissionName[],
    purpose: string,
    isForum = false,
  ) => {
    if (!channelId) return;
    const channel = channels.get(channelId) ?? null;
    if (!channel) {
      problems.push({
        check, channelId, channelName: null,
        detail: `Configured channel ${channelId} for ${purpose} does not exist (or the bot can't see it).`,
      });
      return;
    }
    const missing = missingPermissions(channel, me, required);
    if (missing && missing.length > 0) {
      const labels = missing.map((m) => permissionLabel(m, isForum));
      problems.push({
        check, channelId, channelName: channel.name, missing: labels,
        detail: `Missing ${labels.join(', ')} in #${channel.name}: needed to ${purpose}.`,
      });
    }
  };
}

/**
 * Pure: retirement and cubby problems in the retirement guild.
 *
 * Discord's channel listing leaves out channels the bot cannot view, so a
 * hidden cubby can't be found by walking the listing. `expectedCubbies` (from
 * the web app) closes that gap, since a recorded cubby absent from the listing is
 * reported as not visible (or deleted). The retired-category count has the
 * same blind spot and may under-count; the move itself does not depend on it,
 * because a CHANNEL_PARENT_MAX_CHANNELS refusal moves on to the next category.
 */
export function evaluateRetirementPermissions(
  channels: Map<string, ChannelLike | null>,
  me: unknown,
  cfg: RetirementConfig,
  expectedCubbies: ExpectedCubby[] = [],
  archiveForumId = '',
): PermissionProblem[] {
  const problems: PermissionProblem[] = [];
  const need = makeNeed(channels, me, problems);

  const archiveForum = channels.get(archiveForumId);
  if (archiveForumId && archiveForum && archiveForum.type !== ChannelType.GuildForum) {
    problems.push({
      check: 'retired_cubby_archive_forum', channelId: archiveForumId, channelName: archiveForum.name,
      detail: `#${archiveForum.name} must be a Discord forum to archive retired cubbies.`,
    });
  } else {
    need('retired_cubby_archive_forum', archiveForumId, ARCHIVE_FORUM_PERMISSIONS, 'archive retired cubbies', true);
  }

  if (cfg.retirementEnabled) {
    need('retirement_children_forum', cfg.childrenForumId,
      ['ViewChannel', 'ReadMessageHistory', 'ManageThreads'],
      'lock and archive Children of the Night threads on retirement', true);
    need('retirement_retired_forum', cfg.retiredForumId,
      ['ViewChannel', 'SendMessages', 'SendMessagesInThreads'],
      'copy Children of the Night threads on retirement', true);
    need('retirement_notify_channel', cfg.retirementNotifyChannelId,
      ['ViewChannel', 'SendMessages'], 'post retirement notices');

    const retiredIds = resolveRetiredCubbyCategoryIds(
      channels.values(),
      configuredRetiredCubbyCategoryIds(cfg.retiredCubbyCategoryId, cfg.retiredCubbyCategoryIds),
    );
    for (const id of retiredIds) {
      need('retired_cubby_category', id, ['ViewChannel', 'ManageChannels'], 'move retired cubbies into it');
      const category = channels.get(id);
      if (category) {
        const count = countCategoryChildren(channels.values(), id);
        if (count >= RETIRED_CATEGORY_WARN_AT) {
          problems.push({
            check: 'retired_cubby_category_capacity', channelId: id, channelName: category.name,
            detail: `#${category.name} holds ${count} of ${CATEGORY_CHANNEL_LIMIT} channels. ` +
              `Clear out old retired cubbies or add an overflow category before it fills.`,
          });
        }
      }
    }
  }

  // Cubbies are unsynced, so a category-level check says nothing about the
  // channels themselves: check each one, and report them together.
  const cubbyCategoryIds = new Set(
    [...channels.values()]
      .filter((c): c is ChannelLike => !!c && c.type === ChannelType.GuildCategory && isCubbyCategoryName(c.name))
      .map((c) => c.id),
  );
  // Recorded cubbies are checked by ID too: retirement resolves them by ID
  // whatever their category is called.
  const expectedIds = new Set(expectedCubbies.map((c) => c.channelId));
  const unmanageable: string[] = [];
  for (const channel of channels.values()) {
    if (!channel || channel.type !== ChannelType.GuildText) continue;
    if (!cubbyCategoryIds.has(channel.parentId ?? '') && !expectedIds.has(channel.id)) continue;
    const missing = missingPermissions(channel, me, ['ViewChannel', 'ManageChannels']);
    if (missing && missing.length > 0) unmanageable.push(`#${channel.name}`);
  }
  if (unmanageable.length > 0) {
    problems.push({
      check: 'cubby_channels', channelId: '', channelName: null,
      detail: `Can't view or manage ${unmanageable.length} cubby channel(s), so retirement can't move them: ` +
        `${unmanageable.slice(0, 15).join(', ')}${unmanageable.length > 15 ? ', …' : ''}.`,
    });
  }

  const unseen = new Map<string, string>();
  for (const { channelId, label } of expectedCubbies) {
    if (channelId && !channels.get(channelId) && !unseen.has(channelId)) unseen.set(channelId, label);
  }
  if (unseen.size > 0) {
    const listed = [...unseen].map(([id, label]) => `${label} (${id})`);
    problems.push({
      check: 'cubby_not_visible', channelId: '', channelName: null,
      detail: `${unseen.size} cubby channel(s) the web app has on record are not visible to the bot ` +
        `(hidden from it, deleted, or a stale link), so retirement can't move them: ` +
        `${listed.slice(0, 15).join(', ')}${listed.length > 15 ? ', …' : ''}.`,
    });
  }

  return problems;
}

/** Pure: ticket-monitor problems in the guild the monitor serves. */
export function evaluateTicketPermissions(
  channels: Map<string, ChannelLike | null>,
  me: unknown,
  ticketMonitor: TicketMonitorState,
): PermissionProblem[] {
  const problems: PermissionProblem[] = [];
  const need = makeNeed(channels, me, problems);

  // Mirrors the ticket monitor: explicit IDs, else categories named like
  // "character tickets". Only the category is checked; Ticket Tool writes each
  // ticket's own overwrites, so a ticket can still differ from its category.
  if (ticketMonitor.enabled) {
    const ids = [...ticketMonitor.categoryIds];
    if (ids.length > 0) {
      for (const id of ids) {
        need('ticket_category', id, ['ViewChannel', 'SendMessages'], 'welcome new character-creation tickets');
      }
    } else {
      const named = [...channels.values()].filter(
        (c): c is ChannelLike => !!c && c.type === ChannelType.GuildCategory && c.name.toLowerCase().includes('character tickets'),
      );
      if (named.length === 0) {
        problems.push({
          check: 'ticket_category', channelId: '', channelName: null,
          detail: 'Ticket welcome is on, but no ticket category ID is set and no category is named "character tickets".',
        });
      }
      for (const c of named) {
        need('ticket_category', c.id, ['ViewChannel', 'SendMessages'], 'welcome new character-creation tickets');
      }
    }
  }

  return problems;
}

/** Pure: both evaluations, for a deployment where one guild serves both. */
export function evaluatePermissions(
  channels: Map<string, ChannelLike | null>,
  me: unknown,
  cfg: RetirementConfig,
  ticketMonitor: TicketMonitorState,
  expectedCubbies: ExpectedCubby[] = [],
  archiveForumId = '',
): PermissionProblem[] {
  return [
    ...evaluateRetirementPermissions(channels, me, cfg, expectedCubbies, archiveForumId),
    ...evaluateTicketPermissions(channels, me, ticketMonitor),
  ];
}

/**
 * Recorded cubbies: active characters' channels and the cubbies of retirement
 * jobs due now. Each source is read independently; a failed one is named in
 * `failures` and the other's IDs are still returned. (The pending-jobs API
 * returns only jobs due for retry; a job in backoff is covered by the
 * retirement worker's own failure log on each attempt.)
 */
export async function loadExpectedCubbies(
  source: CubbyInventorySource,
): Promise<{ cubbies: ExpectedCubby[]; failures: string[] }> {
  const [roster, pending] = await Promise.allSettled([
    source.getActiveRosterWithChannelIds(),
    source.getPendingRetirementJobs(),
  ]);
  const cubbies: ExpectedCubby[] = [];
  const failures: string[] = [];
  if (roster.status === 'fulfilled') {
    for (const c of roster.value.characters) {
      if (c.ticketChannelId) cubbies.push({ channelId: c.ticketChannelId, label: c.name });
    }
  } else {
    failures.push(`active roster: ${errorToMessage(roster.reason)}`);
  }
  if (pending.status === 'fulfilled') {
    for (const j of pending.value.jobs) {
      if (j.cubbyChannelId) cubbies.push({ channelId: j.cubbyChannelId, label: `${j.characterName} (retiring)` });
    }
  } else {
    failures.push(`retirement jobs: ${errorToMessage(pending.reason)}`);
  }
  return { cubbies, failures };
}

export class BotPermissionCheck {
  private timer: NodeJS.Timeout | null = null;

  constructor(
    private readonly client: Client,
    private readonly cfg: PermissionCheckConfig,
    private readonly inventory: CubbyInventorySource | null = null,
  ) {}

  start(): void {
    if (!this.cfg.retirementGuildId && !this.cfg.ticketGuildId) {
      logEvent('warn', 'bot_permission_check_disabled', { hint: 'No guild ID configured; permission self-check will not run.' });
      return;
    }
    // Delay the first run so configSyncWorker has loaded live settings
    // (e.g. the ticket category IDs) before they are checked.
    const first = setTimeout(() => {
      void this.run();
      this.timer = setInterval(() => void this.run(), this.cfg.intervalMs);
      this.timer.unref();
    }, this.cfg.initialDelayMs);
    first.unref();
    logEvent('info', 'bot_permission_check_started', { intervalMs: this.cfg.intervalMs });
  }

  async run(): Promise<PermissionProblem[]> {
    const problems: PermissionProblem[] = [];
    const scopes: Array<{ guildId: string; label: string; evaluate: (channels: Map<string, ChannelLike | null>, me: unknown) => Promise<PermissionProblem[]> }> = [];
    if (this.cfg.retirementGuildId) {
      scopes.push({
        guildId: this.cfg.retirementGuildId,
        label: 'retirement',
        evaluate: async (channels, me) => {
          const expected = await this.expectedCubbies(problems, this.cfg.retirementGuildId);
          return evaluateRetirementPermissions(channels, me, this.cfg, expected, liveConfig.cubbyArchiveForumId);
        },
      });
    }
    if (this.cfg.ticketGuildId) {
      scopes.push({
        guildId: this.cfg.ticketGuildId,
        label: 'ticket',
        evaluate: async (channels, me) => evaluateTicketPermissions(channels, me, {
          enabled: liveConfig.ccTicketMonitorEnabled,
          categoryIds: liveConfig.ccTicketCategoryIds,
        }),
      });
    }

    let unresolvedMembers = 0;
    for (const scope of scopes) {
      try {
        const guild = await this.client.guilds.fetch(scope.guildId);
        // The REST listing omits channels the bot cannot view; the gateway
        // cache may still hold some of them, so check the union.
        const listed = (await guild.channels.fetch()) as unknown as Map<string, ChannelLike | null>;
        const channels = new Map<string, ChannelLike | null>(
          guild.channels.cache as unknown as Map<string, ChannelLike | null>,
        );
        for (const [id, channel] of listed) if (channel) channels.set(id, channel);
        const me = guild.members.me ?? (await guild.members.fetchMe().catch(() => null));
        if (!me) unresolvedMembers += 1;
        problems.push(...(await scope.evaluate(channels, me)));
      } catch (err) {
        logEvent('warn', 'bot_permission_check_error', { guildId: scope.guildId, scope: scope.label, error: errorToMessage(err) });
      }
    }

    for (const problem of problems) {
      logEvent('warn', 'bot_permission_check_failed', { ...problem });
    }
    logEvent('info', 'bot_permission_check_completed', { problems: problems.length, unresolvedMembers });
    return problems;
  }

  private async expectedCubbies(problems: PermissionProblem[], guildId: string): Promise<ExpectedCubby[]> {
    if (!this.inventory) return [];
    const { cubbies, failures } = await loadExpectedCubbies(this.inventory);
    if (failures.length > 0) {
      problems.push({
        check: 'cubby_inventory_unavailable', channelId: '', channelName: null,
        detail: `Couldn't read recorded cubby channels from the web app (${failures.join('; ')}), ` +
          `so some hidden cubbies may not have been checked.`,
      });
    }
    // A recorded ID the bot knows to be in another guild (e.g. a separate
    // cubby-sync guild) is not this guild's concern.
    return cubbies.filter((c) => {
      const known = this.client.channels?.cache?.get(c.channelId) as { guildId?: string } | undefined;
      return !known?.guildId || known.guildId === guildId;
    });
  }
}
