import { PermissionFlagsBits } from 'discord.js';

/**
 * Helpers for saying *which* Discord permission is missing *where*.
 *
 * A bare "Missing Access" in a retirement job's last_error took a live
 * permissions audit to decode (2026-11-29: the bot could move the cubby but
 * couldn't create posts in #retired). These helpers turn that into a message
 * staff can act on without reading code.
 */

export type PermissionName = keyof typeof PermissionFlagsBits;

const LABELS: Partial<Record<PermissionName, string>> = {
  ViewChannel: 'View Channel',
  SendMessages: 'Send Messages',
  SendMessagesInThreads: 'Send Messages in Threads',
  ReadMessageHistory: 'Read Message History',
  AttachFiles: 'Attach Files',
  ManageChannels: 'Manage Channel',
  ManageThreads: 'Manage Threads',
  ManageRoles: 'Manage Permissions',
};

/** Forum channels call Send Messages "Create Posts" in the Discord UI. */
export function permissionLabel(name: PermissionName, isForum = false): string {
  if (isForum && name === 'SendMessages') return 'Send Messages (Create Posts)';
  return LABELS[name] ?? name;
}

type PermissionsLike = { has: (bit: bigint, checkAdmin?: boolean) => boolean };
type ChannelWithPerms = {
  permissionsFor?: (member: unknown) => PermissionsLike | null;
};

/**
 * The required permissions the member lacks on the channel, or null when that
 * can't be determined (no member, or a channel object without permissionsFor).
 * Callers treat null as "unknown" and go ahead: a preflight must never block
 * work that would have succeeded.
 */
export function missingPermissions(
  channel: unknown,
  member: unknown,
  required: PermissionName[],
): PermissionName[] | null {
  if (!member || !channel) return null;
  const fn = (channel as ChannelWithPerms).permissionsFor;
  if (typeof fn !== 'function') return null;
  let perms: PermissionsLike | null;
  try {
    perms = fn.call(channel, member);
  } catch {
    return null;
  }
  if (!perms) return null;
  return required.filter((name) => !perms!.has(PermissionFlagsBits[name], true));
}

export function describeChannel(channel: unknown, fallbackId = ''): string {
  const c = channel as { name?: string; id?: string } | null;
  const id = c?.id ?? fallbackId;
  return c?.name ? `#${c.name} (${id})` : `channel ${id || '(unknown)'}`;
}

/**
 * "Lasombra is missing Send Messages (Create Posts) in #retired (123): needed to
 * copy the Children of the Night thread."
 */
export function missingPermissionsMessage(
  botName: string,
  missing: PermissionName[],
  channel: unknown,
  purpose: string,
  isForum = false,
): string {
  const labels = missing.map((name) => permissionLabel(name, isForum)).join(', ');
  return `${botName} is missing ${labels} in ${describeChannel(channel)}: needed to ${purpose}. ` +
    `Grant it to the bot's role on that channel.`;
}

type DiscordApiErrorLike = Error & { code?: number | string; status?: number; method?: string; url?: string };

/** "Missing Access (Discord 50001, POST /channels/123/threads)" or the plain message. */
export function discordErrorDetail(err: unknown): string {
  if (!(err instanceof Error)) return String(err);
  const e = err as DiscordApiErrorLike;
  if (e.code === undefined && e.status === undefined) return e.message;
  const parts: string[] = [];
  if (e.code !== undefined) parts.push(`Discord ${e.code}`);
  if (e.method || e.url) {
    let path = e.url ?? '';
    try {
      path = new URL(path).pathname.replace(/^\/api\/v\d+/, '');
    } catch {
      // keep the raw value
    }
    parts.push(`${(e.method ?? '').toUpperCase()} ${path}`.trim());
  }
  return parts.length ? `${e.message} (${parts.join(', ')})` : e.message;
}

/** Discord's "this category already holds 50 channels" rejection of a move. */
export function isCategoryFullError(err: unknown): boolean {
  if (!(err instanceof Error)) return false;
  return err.message.includes('CHANNEL_PARENT_MAX_CHANNELS');
}

/**
 * Run one Discord call; on failure, rethrow with the step and target named,
 * e.g. "create_retired_post on #retired (123) failed: Missing Access (Discord
 * 50001, POST /channels/123/threads)". The original error is kept on
 * `.discordError` rather than `.cause`, because errorToMessage appends a
 * cause and would print the message twice.
 */
export async function runDiscordStep<T>(step: string, target: string, fn: () => Promise<T>): Promise<T> {
  try {
    return await fn();
  } catch (err) {
    const wrapped = new Error(`${step} on ${target} failed: ${discordErrorDetail(err)}`) as Error & {
      discordError?: unknown;
    };
    wrapped.discordError = err;
    throw wrapped;
  }
}
