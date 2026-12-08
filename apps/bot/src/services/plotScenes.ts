/**
 * Shared pieces of plot scene tracking (/scene start, /scene end, /plot).
 *
 * A plot is a Discord role whose name starts with the configured prefix. A
 * scene is a span of messages in one channel or thread. Nothing here listens
 * to messages: history is read on demand, once at /scene end for participants
 * and again at /plot export for the text.
 */
import { PermissionFlagsBits, type AutocompleteInteraction } from 'discord.js';
import { liveConfig } from '../liveConfig';
import { sanitizeDiscordMarkdown } from '../scripts/notionSync/wikiSyncHelpers';
import type { PlotSceneDetails, PlotSceneParticipantInput } from './adapter';

/** Stop reading a scene's history here; the scene still closes or exports, flagged as incomplete. */
export const SCENE_MESSAGE_CAP = 5000;
const PAGE_SIZE = 100;

export type PlotRole = { id: string; name: string };

type RoleSource = { roles: { cache: { values(): Iterable<PlotRole> } } };

/** The prefix without trailing whitespace: Settings stores values trimmed, so "Plot: " arrives as "Plot:". */
export function plotPrefix(): string {
  return liveConfig.plotRolePrefix.trim() || 'Plot:';
}

export function isPlotRoleName(name: string): boolean {
  return name.toLowerCase().startsWith(plotPrefix().toLowerCase());
}

/** "Plot: Drowned-Court" -> "Drowned-Court". Falls back to the whole name if nothing is left. */
export function plotDisplayName(roleName: string): string {
  if (!isPlotRoleName(roleName)) return roleName;
  return roleName.slice(plotPrefix().length).trim() || roleName;
}

export function plotRolesIn(guild: RoleSource | null | undefined): PlotRole[] {
  if (!guild) return [];
  return [...guild.roles.cache.values()]
    .filter((role) => isPlotRoleName(role.name))
    .map((role) => ({ id: role.id, name: role.name }))
    .sort((a, b) => a.name.localeCompare(b.name));
}

/** Autocomplete over the guild's plot roles; the value is the role ID. */
export async function respondWithPlotRoles(interaction: AutocompleteInteraction, extra: PlotRole[] = []): Promise<void> {
  const query = interaction.options.getFocused().toLowerCase();
  const roles = plotRolesIn(interaction.guild);
  const known = new Set(roles.map((role) => role.id));
  const choices = [...roles, ...extra.filter((plot) => !known.has(plot.id))]
    .filter((role) => query === '' || role.name.toLowerCase().includes(query))
    .slice(0, 25)
    .map((role) => ({ name: role.name.slice(0, 100), value: role.id }));
  await interaction.respond(choices);
}

export type SceneMessage = {
  id: string;
  content: string;
  createdTimestamp: number;
  system?: boolean;
  author: { id: string; bot?: boolean; username: string; globalName?: string | null };
  member?: { displayName: string } | null;
};

export type SceneChannel = {
  client: { user: { id: string } | null };
  permissionsFor(user: { id: string }): { has(permission: bigint): boolean } | null;
  messages: {
    fetch(options: { after: string; limit: number }): Promise<{ values(): Iterable<SceneMessage> }>;
  };
};

function displayNameOf(message: SceneMessage): string {
  return message.member?.displayName ?? message.author.globalName ?? message.author.username;
}

/**
 * Whether the bot may read this channel's history. Without Read Message History
 * Discord answers a history request with an empty success, not an error, so an
 * empty page means nothing unless this is true. Unresolvable counts as no.
 */
export function canReadHistory(channel: SceneChannel): boolean {
  const { user } = channel.client;
  return Boolean(user && channel.permissionsFor(user)?.has(PermissionFlagsBits.ReadMessageHistory));
}

function assertCanReadHistory(channel: SceneChannel): void {
  if (!canReadHistory(channel)) throw new Error('Missing the Read Message History permission');
}

/**
 * Player-written messages from `startMessageId` (inclusive) to `endMessageId`
 * (inclusive; to the latest message when null), oldest first. Bot and system
 * messages are dropped, which also drops the bot's own start and end markers.
 * Throws when the history cannot be read.
 */
export async function readSceneMessages(
  channel: SceneChannel,
  startMessageId: string,
  endMessageId: string | null,
  cap = SCENE_MESSAGE_CAP,
): Promise<{ messages: SceneMessage[]; truncated: boolean }> {
  const end = endMessageId ? BigInt(endMessageId) : null;
  const messages: SceneMessage[] = [];
  // `after` is exclusive, so step back one to include the start message itself.
  let cursor = (BigInt(startMessageId) - 1n).toString();
  let read = 0;

  assertCanReadHistory(channel);
  for (;;) {
    const page = [...(await channel.messages.fetch({ after: cursor, limit: PAGE_SIZE })).values()].sort((a, b) =>
      BigInt(a.id) < BigInt(b.id) ? -1 : 1,
    );
    // Checked again after each page: the permission can be removed mid-read.
    assertCanReadHistory(channel);
    if (page.length === 0) return { messages, truncated: false };

    for (const message of page) {
      if (end !== null && BigInt(message.id) > end) return { messages, truncated: false };
      read += 1;
      if (!message.author.bot && !message.system) messages.push(message);
      if (read >= cap) return { messages, truncated: true };
    }
    if (page.length < PAGE_SIZE) return { messages, truncated: false };
    cursor = page[page.length - 1].id;
  }
}

export function countParticipants(messages: SceneMessage[]): PlotSceneParticipantInput[] {
  const byId = new Map<string, PlotSceneParticipantInput>();
  for (const message of messages) {
    const existing = byId.get(message.author.id);
    if (existing) {
      existing.messageCount += 1;
      // Keep the most recent display name; a nickname can change mid-scene.
      existing.displayName = displayNameOf(message);
    } else {
      byId.set(message.author.id, { discordId: message.author.id, displayName: displayNameOf(message), messageCount: 1 });
    }
  }
  return [...byId.values()].sort((a, b) => b.messageCount - a.messageCount);
}

/** Web returns naive UTC timestamps from SQLite; without a zone `Date` would read them as local time. */
export function parseUtc(iso: string | null): Date | null {
  if (!iso) return null;
  const date = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

function formatDate(iso: string | null): string {
  const date = parseUtc(iso);
  if (!date) return 'date unknown';
  return date.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
}

/** Pack lines into chunks no longer than `limit`, never splitting a line unless it alone exceeds the limit. */
export function chunkLines(lines: string[], limit: number): string[] {
  const chunks: string[] = [];
  let current = '';
  for (const raw of lines) {
    const line = raw.length > limit ? `${raw.slice(0, limit - 1)}…` : raw;
    if (current && current.length + 1 + line.length > limit) {
      chunks.push(current);
      current = line;
    } else {
      current = current ? `${current}\n${line}` : line;
    }
  }
  if (current) chunks.push(current);
  return chunks;
}

export type ExportScene = {
  scene: PlotSceneDetails;
  channelName: string | null;
  /** null when the channel or thread could not be read. */
  messages: SceneMessage[] | null;
  truncated: boolean;
};

function renderMessages(messages: SceneMessage[]): string {
  const blocks: string[] = [];
  let lastAuthor: string | null = null;
  for (const message of messages) {
    const text = sanitizeDiscordMarkdown(message.content).trim();
    if (!text) continue;
    if (message.author.id !== lastAuthor) {
      blocks.push(`**${displayNameOf(message)}**`);
      lastAuthor = message.author.id;
    }
    blocks.push(text);
  }
  return blocks.join('\n\n');
}

/** The wiki page body for a plot: one section per scene, oldest first. */
export function renderPlotExport(scenes: ExportScene[]): string {
  const sections = scenes.map(({ scene, channelName, messages, truncated }, index) => {
    const ongoing = scene.status === 'open' ? ' (ongoing)' : '';
    const heading = `## Scene ${index + 1} — ${formatDate(scene.opened_at)}${ongoing}`;

    const names = messages ? countParticipants(messages).map((p) => p.displayName) : scene.participants.map((p) => p.display_name);
    const meta = [
      channelName ? `#${channelName}` : null,
      names.length ? `Participants: ${names.join(', ')}` : null,
      scene.start_url ? `[Jump to the scene in Discord](${scene.start_url})` : null,
    ].filter(Boolean);

    const parts = [heading, `*${meta.join(' · ')}*`];
    if (messages === null) {
      parts.push('*Text unavailable: this scene\'s channel can no longer be read.*');
    } else {
      const body = renderMessages(messages);
      parts.push(body || '*No messages.*');
      if (truncated) parts.push(`*Only the first ${SCENE_MESSAGE_CAP} messages of this scene are included.*`);
    }
    return parts.join('\n\n');
  });
  return sections.join('\n\n---\n\n');
}
