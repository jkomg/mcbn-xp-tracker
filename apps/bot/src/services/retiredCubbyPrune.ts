import {
  ChannelType,
  SnowflakeUtil,
  type Attachment,
  type ForumChannel,
  type GuildMember,
  type GuildBasedChannel,
  type Message,
  type TextChannel,
} from 'discord.js';
import { errorToMessage, logEvent } from '../logger';
import {
  describeChannel,
  missingPermissions,
  missingPermissionsMessage,
  runDiscordStep,
  type PermissionName,
} from './discordPermissions';

/** Under Discord's 10 MiB default upload limit, leaving room for request overhead. */
export const ARCHIVE_FILE_LIMIT = 9 * 1024 * 1024;
export const ARCHIVE_FILE_LIMIT_LABEL = '9 MiB';
export const CUBBY_MESSAGE_LIMIT = 10_000;
export const ARCHIVE_FORUM_PERMISSIONS: PermissionName[] = [
  'ViewChannel', 'SendMessages', 'SendMessagesInThreads', 'AttachFiles',
];
// Manage Threads lets the thread check list every archived private thread,
// not only the ones the bot has joined.
const CUBBY_PERMISSIONS: PermissionName[] = ['ViewChannel', 'ReadMessageHistory', 'ManageChannels', 'ManageThreads'];
const NO_MENTIONS = { parse: [] };

export function cubbyLastActivity(channel: Pick<TextChannel, 'lastMessageId' | 'createdTimestamp'>): number {
  return channel.lastMessageId ? SnowflakeUtil.timestampFrom(channel.lastMessageId) : channel.createdTimestamp;
}

export function selectRetiredCubbies(
  channels: Iterable<GuildBasedChannel | null>,
  retiredCategoryIds: ReadonlySet<string>,
  count: number,
): TextChannel[] {
  return [...channels]
    .filter((channel): channel is TextChannel =>
      channel?.type === ChannelType.GuildText && retiredCategoryIds.has(channel.parentId ?? ''),
    )
    .sort((a, b) => cubbyLastActivity(a) - cubbyLastActivity(b) || a.id.localeCompare(b.id))
    .slice(0, count);
}

async function* cubbyMessagePages(channel: TextChannel): AsyncGenerator<Message[]> {
  let before: string | undefined;
  while (true) {
    const page = await runDiscordStep('fetch messages', describeChannel(channel), () =>
      channel.messages.fetch({ limit: 100, before, cache: false }),
    );
    const newestFirst = [...page.values()].sort((a, b) => {
      const left = BigInt(a.id);
      const right = BigInt(b.id);
      if (left === right) return 0;
      return left > right ? -1 : 1;
    });
    yield newestFirst;
    if (page.size < 100) return;
    before = newestFirst[newestFirst.length - 1].id;
  }
}

export async function fetchCubbyMessages(channel: TextChannel): Promise<Message[]> {
  const messages: Message[] = [];
  for await (const page of cubbyMessagePages(channel)) {
    if (messages.length + page.length > CUBBY_MESSAGE_LIMIT) {
      throw new Error(`Channel has more than ${CUBBY_MESSAGE_LIMIT.toLocaleString('en-US')} messages.`);
    }
    messages.push(...page);
  }
  return messages.reverse();
}

export async function previewCubbyMessages(channel: TextChannel) {
  let messages = 0;
  let attachments = 0;
  let oversized = 0;
  for await (const page of cubbyMessagePages(channel)) {
    messages += page.length;
    for (const message of page) {
      attachments += message.attachments.size;
      for (const attachment of message.attachments.values()) {
        if (attachment.size > ARCHIVE_FILE_LIMIT) oversized++;
      }
    }
  }
  return { messages, attachments, oversized };
}

type TranscriptMeta = {
  name: string;
  id: string;
  category: string;
  createdAt: Date;
  prunedAt: Date;
  prunedBy: string;
};

type TranscriptEmbed = {
  title: string | null;
  url: string | null;
  description?: string | null;
  author?: { name: string } | null;
  footer?: { text: string } | null;
  fields?: ReadonlyArray<{ name: string; value: string }>;
  image?: { url: string } | null;
  thumbnail?: { url: string } | null;
};

type TranscriptMessage = Pick<Message, 'createdAt' | 'content'> & {
  author: Pick<Message['author'], 'tag' | 'id'>;
  embeds: ReadonlyArray<TranscriptEmbed>;
  attachments: { values(): Iterable<Pick<Attachment, 'name' | 'size'>> };
};

export function renderCubbyTranscript(meta: TranscriptMeta, messages: readonly TranscriptMessage[]): string {
  const lines = [
    `# ${meta.name}`,
    '',
    `- Channel ID: ${meta.id}`,
    `- Category: ${meta.category}`,
    `- Created: ${meta.createdAt.toISOString()}`,
    `- Pruned at: ${meta.prunedAt.toISOString()}`,
    `- Pruned by: ${meta.prunedBy}`,
  ];
  for (const message of messages) {
    lines.push('', `[${message.createdAt.toISOString()}] ${message.author.tag} (${message.author.id}): ${message.content}`);
    for (const embed of message.embeds) {
      lines.push(...renderEmbed(embed));
    }
    for (const attachment of message.attachments.values()) {
      lines.push(attachmentDescription(attachment));
    }
  }
  return lines.join('\n') + '\n';
}

/** Every text part of an embed: bot posts (XP, approvals) keep their content in descriptions and fields. */
function renderEmbed(embed: TranscriptEmbed): string[] {
  const out: string[] = [];
  const head = [embed.author?.name, embed.title, embed.url].filter(Boolean).join(' — ');
  out.push(`[embed${head ? `: ${head}` : ''}]`);
  if (embed.description) out.push(...embed.description.split('\n').map((l) => `> ${l}`));
  for (const field of embed.fields ?? []) {
    out.push(`> **${field.name}**: ${field.value.replace(/\n/g, ' / ')}`);
  }
  if (embed.footer?.text) out.push(`> _${embed.footer.text}_`);
  for (const media of [embed.image?.url, embed.thumbnail?.url]) {
    if (media) out.push(`> [image: ${media}]`);
  }
  return out.length === 1 && !head ? [] : out;
}

/** Fingerprint of the history, so any edit, delete or new post during archiving is caught. */
export function historySignature(messages: readonly Pick<Message, 'id' | 'editedTimestamp' | 'attachments'>[]): string {
  return messages.map((m) => `${m.id}:${m.editedTimestamp ?? 0}:${m.attachments.size}`).join('|');
}

/** Threads have their own history, which this archive doesn't cover; such cubbies are refused. */
async function hasThreads(channel: TextChannel, messages: readonly Pick<Message, 'hasThread'>[]): Promise<boolean> {
  if (messages.some((m) => m.hasThread)) return true;
  const active = await channel.threads.fetchActive(false);
  if (active.threads.size > 0) return true;
  const publicArchived = await channel.threads.fetchArchived({ type: 'public', limit: 1 }, false);
  if (publicArchived.threads.size > 0) return true;
  // fetchAll: without it discord.js lists only private threads the bot joined.
  const privateArchived = await channel.threads.fetchArchived({ type: 'private', fetchAll: true, limit: 1 }, false);
  return privateArchived.threads.size > 0;
}

function attachmentDescription(attachment: Pick<Attachment, 'name' | 'size'>): string {
  return `[attachment: ${attachment.name} (${attachment.size} bytes)]`;
}

export function batchArchiveAttachments<T extends { size: number }>(attachments: Iterable<T>): {
  batches: T[][];
  oversized: T[];
} {
  const batches: T[][] = [];
  const oversized: T[] = [];
  let batch: T[] = [];
  let bytes = 0;
  for (const attachment of attachments) {
    if (attachment.size > ARCHIVE_FILE_LIMIT) {
      oversized.push(attachment);
      continue;
    }
    if (batch.length === 10 || bytes + attachment.size > ARCHIVE_FILE_LIMIT) {
      batches.push(batch);
      batch = [];
      bytes = 0;
    }
    batch.push(attachment);
    bytes += attachment.size;
  }
  if (batch.length) batches.push(batch);
  return { batches, oversized };
}

export function splitArchiveText(text: string, baseName: string, extension: string): Array<{ attachment: Buffer; name: string }> {
  const bytes = Buffer.from(text, 'utf8');
  if (bytes.length <= ARCHIVE_FILE_LIMIT) return [{ attachment: bytes, name: `${baseName}.${extension}` }];

  const files: Array<{ attachment: Buffer; name: string }> = [];
  for (let start = 0; start < bytes.length;) {
    let end = Math.min(start + ARCHIVE_FILE_LIMIT, bytes.length);
    // The first byte of each part must start a UTF-8 code point.
    while (end < bytes.length && (bytes[end] & 0xc0) === 0x80) end--;
    files.push({ attachment: bytes.subarray(start, end), name: `${baseName}-part-${files.length + 1}.${extension}` });
    start = end;
  }
  return files;
}

async function downloadAttachment(attachment: Attachment): Promise<{ attachment: Buffer; name: string }> {
  const response = await fetch(attachment.url, { signal: AbortSignal.timeout(30_000) });
  if (!response.ok || !response.body) throw new Error(`Download failed for ${attachment.name} (HTTP ${response.status}).`);

  const data = Buffer.alloc(attachment.size);
  let offset = 0;
  const reader = response.body.getReader();
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (offset + value.length > data.length) {
        await reader.cancel();
        throw new Error(`Download exceeded the reported size for ${attachment.name}.`);
      }
      data.set(value, offset);
      offset += value.length;
    }
  } finally {
    reader.releaseLock();
  }
  if (offset !== data.length) throw new Error(`Download was incomplete for ${attachment.name}.`);
  return { attachment: data, name: attachment.name };
}

const pruningChannelIds = new Set<string>();

type PruneInput = {
  channel: TextChannel;
  forum: ForumChannel;
  botMember: GuildMember;
  retiredCategoryIds: ReadonlySet<string>;
  staff: { id: string; tag: string };
  /** Reason this channel must never be pruned (an active character's cubby, a ticket), or null. */
  /**
   * Why this channel must not be pruned, or null. Called before archiving and
   * again just before deletion; the caller should re-read the roster each time
   * and throw if it can't, so nothing is deleted on stale data.
   */
  protectedReason: (channel: Pick<TextChannel, 'id' | 'name'>) => string | null | Promise<string | null>;
};

export async function pruneRetiredCubby({
  channel, forum, botMember, retiredCategoryIds, staff, protectedReason,
}: PruneInput): Promise<string> {
  const target = describeChannel(channel);
  const forumTarget = describeChannel(forum);
  const logFields = { channelId: channel.id, channelName: channel.name, staffId: staff.id };
  const fail = (error: string) => {
    logEvent('warn', 'retired_cubby_prune_failed', { ...logFields, error });
    return `#${channel.name}: ${error}`;
  };
  if (pruningChannelIds.has(channel.id)) return fail('An archive is already running for this cubby.');
  pruningChannelIds.add(channel.id);

  let post: Awaited<ReturnType<ForumChannel['threads']['create']>> | undefined;
  try {
    const missingCubby = missingPermissions(channel, botMember, CUBBY_PERMISSIONS);
    if (!missingCubby) return fail(`Could not verify bot permissions in ${target}.`);
    if (missingCubby.length) {
      return fail(missingPermissionsMessage(botMember.displayName, missingCubby, channel, 'archive and delete this retired cubby'));
    }
    const missingForum = missingPermissions(forum, botMember, ARCHIVE_FORUM_PERMISSIONS);
    if (!missingForum) return fail(`Could not verify bot permissions in ${forumTarget}.`);
    if (missingForum.length) {
      return fail(missingPermissionsMessage(botMember.displayName, missingForum, forum, 'archive retired cubbies', true));
    }
    if (!retiredCategoryIds.has(channel.parentId ?? '')) return fail('Channel is no longer in a retired category.');
    const protectedNow = await protectedReason(channel);
    if (protectedNow) return fail(protectedNow);

    const messages = await fetchCubbyMessages(channel);
    const threadCheck = await runDiscordStep('check for threads', target, () => hasThreads(channel, messages));
    if (threadCheck) return fail('Cubby has threads; their history is not archived. Prune it by hand.');
    const attachments = messages.flatMap((message) => [...message.attachments.values()]);
    const { batches, oversized } = batchArchiveAttachments(attachments);
    const transcript = renderCubbyTranscript({
      name: channel.name,
      id: channel.id,
      category: channel.parent ? `${channel.parent.name} (${channel.parent.id})` : channel.parentId ?? 'Unknown',
      createdAt: channel.createdAt,
      prunedAt: new Date(),
      prunedBy: `${staff.tag} (${staff.id})`,
    }, messages);
    const [firstPart, ...otherParts] = splitArchiveText(transcript, `${channel.name}-transcript`, 'md');

    // The history scan can take a while: recheck the archive's audience and the
    // roster right before anything is posted.
    const protectedBeforePost = await protectedReason(channel);
    if (protectedBeforePost) return fail(protectedBeforePost);
    const archive = await runDiscordStep('create archive post', forumTarget, () => forum.threads.create({
      name: channel.name,
      message: {
        content: `Archive of #${channel.name} (${channel.id}) by ${staff.tag}. ${messages.length} messages, ${attachments.length} attachments.`,
        files: [firstPart],
        allowedMentions: NO_MENTIONS,
      },
    }));
    post = archive;
    const postTarget = describeChannel(archive);
    for (const part of otherParts) {
      await runDiscordStep('upload transcript part', postTarget, () => archive.send({ files: [part] }));
    }
    for (const batch of batches) {
      const files: Array<{ attachment: Buffer; name: string }> = [];
      for (const attachment of batch) {
        files.push(await runDiscordStep('download attachment', target, () => downloadAttachment(attachment)));
      }
      await runDiscordStep('upload attachments', postTarget, () => archive.send({ files }));
    }
    if (oversized.length) {
      const heading = `Attachments over ${ARCHIVE_FILE_LIMIT_LABEL} (not saved)`;
      const list = oversized.map(attachmentDescription).join('\n');
      if (heading.length + 1 + list.length <= 2000) {
        await runDiscordStep('list oversized attachments', postTarget, () =>
          archive.send({ content: `${heading}\n${list}`, allowedMentions: NO_MENTIONS }),
        );
      } else {
        for (const part of splitArchiveText(list, 'oversized-attachments', 'txt')) {
          await runDiscordStep('list oversized attachments', postTarget, () =>
            archive.send({ content: heading, files: [part], allowedMentions: NO_MENTIONS }),
          );
        }
      }
    }

    const current = await runDiscordStep('recheck retired cubby', target, () =>
      channel.guild.channels.fetch(channel.id, { force: true }),
    );
    if (current?.type !== ChannelType.GuildText || !retiredCategoryIds.has(current.parentId ?? '')) {
      throw new Error('Channel is no longer in a retired category.');
    }
    const changedPermissions = missingPermissions(current, botMember, CUBBY_PERMISSIONS);
    if (!changedPermissions) throw new Error(`Could not verify bot permissions in ${target}.`);
    if (changedPermissions.length) {
      throw new Error(missingPermissionsMessage(botMember.displayName, changedPermissions, current, 'verify and delete this retired cubby'));
    }
    // Re-read the whole history: a new post, an edit or a deletion anywhere means
    // the archive no longer matches, so the cubby is kept.
    const after = await fetchCubbyMessages(current);
    if (historySignature(after) !== historySignature(messages)) {
      throw new Error('Channel history changed during archiving. Run the command again.');
    }
    // Threads too, after the history scan: a thread started during archiving
    // doesn't change the signature.
    if (await runDiscordStep('recheck for threads', target, () => hasThreads(current, after))) {
      throw new Error('Cubby gained a thread during archiving; its history is not archived. Prune it by hand.');
    }
    // Last, right before the delete: the caller re-reads the roster (and the
    // archive's audience), so a reactivation during the checks above is seen.
    const protectedLater = await protectedReason(current);
    if (protectedLater) throw new Error(protectedLater);
    // Discord has no atomic snapshot-and-delete. One last cheap read narrows the
    // window: a message posted since the final scan changes lastMessageId.
    const latest = await runDiscordStep('final recheck', target, () =>
      channel.guild.channels.fetch(channel.id, { force: true }),
    );
    const newestArchived = after.length ? after[after.length - 1].id : null;
    if (latest?.type !== ChannelType.GuildText || (latest.lastMessageId ?? null) !== newestArchived) {
      throw new Error('Channel received a message during the final checks. Run the command again.');
    }

    const url = archive.url;
    await runDiscordStep('delete retired cubby', target, () =>
      current.delete(`Retired cubby pruned by ${staff.tag}; archived to ${url}`),
    );
    logEvent('info', 'retired_cubby_pruned', { ...logFields, archiveUrl: url });
    const omitted = oversized.length ? ` (${oversized.length} oversized attachment(s) listed)` : '';
    return `#${channel.name}: Archived and deleted — ${url}${omitted}`;
  } catch (err) {
    const error = errorToMessage(err);
    if (post) {
      const archive = post;
      try {
        await runDiscordStep('mark archive incomplete', describeChannel(archive), () => archive.send({
          content: `Archive incomplete, cubby not deleted: ${error}`.slice(0, 2000),
          allowedMentions: NO_MENTIONS,
        }));
      } catch (noticeError) {
        return fail(`${error} (${errorToMessage(noticeError)})`);
      }
    }
    return fail(error);
  } finally {
    pruningChannelIds.delete(channel.id);
  }
}

export function pruneReplyPayload(summary: string, kind: 'preview' | 'summary') {
  const safe = summary.trim();
  return safe.length <= 2000
    ? { content: safe, allowedMentions: NO_MENTIONS }
    : {
      content: `Retired cubby prune ${kind} attached.`,
      files: [{ attachment: Buffer.from(safe, 'utf8'), name: `retired-cubby-prune-${kind}.txt` }],
      allowedMentions: NO_MENTIONS,
    };
}
