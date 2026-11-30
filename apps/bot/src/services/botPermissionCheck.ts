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
  guildId: string;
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

type ChannelLike = {
  id: string;
  name: string;
  type: ChannelType;
  parentId: string | null;
  permissionsFor?: unknown;
};

/** Pure: compute every problem from a channel listing and the bot's member. */
export function evaluatePermissions(
  channels: Map<string, ChannelLike | null>,
  me: unknown,
  cfg: Omit<PermissionCheckConfig, 'guildId' | 'intervalMs' | 'initialDelayMs'>,
  ticketMonitor: { enabled: boolean; categoryIds: Iterable<string> },
  archiveForumId = '',
): PermissionProblem[] {
  const problems: PermissionProblem[] = [];

  const need = (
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
  const unmanageable: string[] = [];
  for (const channel of channels.values()) {
    if (!channel || channel.type !== ChannelType.GuildText || !cubbyCategoryIds.has(channel.parentId ?? '')) continue;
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

export class BotPermissionCheck {
  private timer: NodeJS.Timeout | null = null;

  constructor(
    private readonly client: Client,
    private readonly cfg: PermissionCheckConfig,
  ) {}

  start(): void {
    if (!this.cfg.guildId) {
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
    try {
      const guild = await this.client.guilds.fetch(this.cfg.guildId);
      const channels = (await guild.channels.fetch()) as unknown as Map<string, ChannelLike | null>;
      const me = guild.members.me ?? (await guild.members.fetchMe().catch(() => null));
      const problems = evaluatePermissions(channels, me, this.cfg, {
        enabled: liveConfig.ccTicketMonitorEnabled,
        categoryIds: liveConfig.ccTicketCategoryIds,
      }, liveConfig.cubbyArchiveForumId);
      for (const problem of problems) {
        logEvent('warn', 'bot_permission_check_failed', { ...problem });
      }
      logEvent('info', 'bot_permission_check_completed', { problems: problems.length, botMemberResolved: !!me });
      return problems;
    } catch (err) {
      logEvent('warn', 'bot_permission_check_error', { error: errorToMessage(err) });
      return [];
    }
  }
}
