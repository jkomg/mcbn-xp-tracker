import { afterEach, describe, expect, it, vi } from 'vitest';
import { ChannelType, Collection, PermissionFlagsBits, SnowflakeUtil } from 'discord.js';
import type { ButtonInteraction, ChatInputCommandInteraction, GuildBasedChannel, TextChannel } from 'discord.js';
import { data, execute, handleRetiredPruneButton, isRetiredPruneButton } from '../commands/lasombra';
import type { CommandContext } from '../discord';
import { liveConfig } from '../liveConfig';
import { logEvent } from '../logger';
import {
  ARCHIVE_FILE_LIMIT,
  CUBBY_MESSAGE_LIMIT,
  batchArchiveAttachments,
  fetchCubbyMessages,
  renderCubbyTranscript,
  selectRetiredCubbies,
  splitArchiveText,
} from '../services/retiredCubbyPrune';

vi.mock('../config', () => ({
  config: {
    lasombraCommandName: 'lasombra',
    testerDiscordIds: new Set(['staff', 'other-staff']),
    cubbyRetiredCategoryId: 'retired',
    cubbyRetiredCategoryIds: [],
    retirementNotifyChannelId: 'notice',
  },
}));
vi.mock('../logger', () => ({
  errorToMessage: (error: unknown) => error instanceof Error ? error.message : String(error),
  logEvent: vi.fn(),
}));

const time = new Date('2026-10-01T12:00:00.000Z');
const fileLimit = ARCHIVE_FILE_LIMIT;
const downloadUrl = 'https://cdn.example.test/photo.png';

type File = { name: string; size: number; url: string };

function message(id: string, files: File[] = []) {
  return {
    id,
    createdAt: time,
    author: { tag: 'Storyteller', id: 'author' },
    content: 'Remember this scene.',
    embeds: [{ title: 'Scene notes', url: 'https://example.test/scene' }],
    attachments: new Collection(files.map((file, index) => [String(index), file])),
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe('retired cubby archive data', () => {
  it('renders the channel, chronology, authors, embeds and attachment size', () => {
    const transcript = renderCubbyTranscript({
      name: 'some-cubby', id: '123', category: 'Retired', createdAt: time, prunedAt: time, prunedBy: 'Archivist',
    }, [message('1', [{ name: 'photo.png', size: 42, url: downloadUrl }])]);
    expect(transcript).toBe([
      '# some-cubby',
      '',
      '- Channel ID: 123',
      '- Category: Retired',
      '- Created: 2026-10-01T12:00:00.000Z',
      '- Pruned at: 2026-10-01T12:00:00.000Z',
      '- Pruned by: Archivist',
      '',
      '[2026-10-01T12:00:00.000Z] Storyteller (author): Remember this scene.',
      '[embed: Scene notes — https://example.test/scene]',
      '[attachment: photo.png (42 bytes)]',
      '',
    ].join('\n'));
  });

  it('ranks retired text cubbies by snowflake time with creation fallback and applies count', () => {
    const createdTimestamp = time.getTime();
    const channel = (id: string, offset: number | null, options: { parentId?: string; type?: ChannelType } = {}) => ({
      id,
      type: ChannelType.GuildText,
      parentId: 'retired',
      createdTimestamp,
      lastMessageId: offset === null ? null : SnowflakeUtil.generate({ timestamp: createdTimestamp + offset }).toString(),
      ...options,
    }) as GuildBasedChannel;
    const channels = [
      channel('recent', 100),
      channel('empty', null),
      channel('oldest', -100, { parentId: 'retired-overflow' }),
      channel('active', -200, { parentId: 'active' }),
      channel('voice', -200, { type: ChannelType.GuildVoice }),
    ];
    expect(selectRetiredCubbies(channels, new Set(['retired', 'retired-overflow']), 2).map((c) => c.id))
      .toEqual(['oldest', 'empty']);
  });

  it('limits each batch by bytes and count while preserving and separating oversized files', () => {
    const attachments = [fileLimit + 1, fileLimit, ...Array.from({ length: 11 }, () => 1), fileLimit - 1, 1]
      .map((size, i) => ({ size, i }));
    const { batches, oversized } = batchArchiveAttachments(attachments);
    expect(oversized).toEqual([attachments[0]]);
    expect(batches.map((batch) => batch.length)).toEqual([1, 10, 2, 1]);
    expect(batches.flat()).toEqual(attachments.slice(1));
    for (const batch of batches) {
      expect(batch.reduce((total, file) => total + file.size, 0)).toBeLessThanOrEqual(fileLimit);
    }
  });

  it('splits transcript files by UTF-8 byte length without damaging code points', () => {
    const content = 'a'.repeat(fileLimit - 1) + '🦇last';
    const files = splitArchiveText(content, 'cubby-transcript', 'md');
    expect(files.map((part) => part.name)).toEqual(['cubby-transcript-part-1.md', 'cubby-transcript-part-2.md']);
    expect(files.map((part) => part.attachment.length)).toEqual([fileLimit - 1, 8]);
    expect(files.map((part) => part.attachment.toString()).join('')).toBe(content);
  });

  it.each([101, CUBBY_MESSAGE_LIMIT, CUBBY_MESSAGE_LIMIT + 1])('paginates %s messages and enforces the cap', async (count) => {
    const fetch = vi.fn(async ({ limit, before }: { limit: number; before?: string }) => {
      const top = before ? Number(before) - 1 : count;
      const messages = Array.from({ length: Math.min(top, limit) }, (_, index) => message(String(top - index)));
      return new Collection(messages.map((row) => [row.id, row]).reverse());
    });
    const cubby = { id: 'cubby', name: 'cubby', messages: { fetch } } as unknown as TextChannel;
    if (count > CUBBY_MESSAGE_LIMIT) {
      await expect(fetchCubbyMessages(cubby)).rejects.toThrow('more than 10,000 messages');
    } else {
      const messages = await fetchCubbyMessages(cubby);
      expect(messages.map((row) => row.id)).toEqual(Array.from({ length: count }, (_, index) => String(index + 1)));
    }
    expect(fetch.mock.calls.every(([opts]) => opts.limit === 100)).toBe(true);
  });
});

let previewNumber = 0;
const confirmId = 'lasombra:retired-prune:confirm';
const cancelId = 'lasombra:retired-prune:cancel';

function commandFixture() {
  liveConfig.cubbyArchiveForumId = 'archive';
  const replyId = `preview-${++previewNumber}`;
  const sourceMessages = new Collection([['10', message('10', [
    { name: 'photo.png', size: 3, url: downloadUrl },
    { name: 'oversized.mov', size: fileLimit + 1, url: 'https://cdn.example.test/oversized.mov' },
  ])]]);
  const everyone = { id: 'guild' };
  const permissionsFor = vi.fn((_target?: unknown) => ({ has: (_bit: bigint) => true }));
  const forumPermissionsFor = vi.fn((target: unknown) => ({ has: (_bit: bigint) => target !== everyone }));
  const roster = vi.fn(async () => ({ characters: [{ name: 'Living Vampire', ticketChannelId: 'active-cubby' }] }));
  const noThreads = vi.fn(async () => ({ threads: new Collection() }));
  const cubby = {
    id: 'cubby',
    name: 'retired-cubby',
    type: ChannelType.GuildText,
    parentId: 'retired-overflow',
    parent: { id: 'retired-overflow', name: 'Retired Cubbies 2' },
    createdTimestamp: time.getTime(),
    createdAt: time,
    lastMessageId: null,
    permissionsFor,
    messages: { fetch: vi.fn(async () => sourceMessages) },
    threads: { fetchActive: noThreads, fetchArchived: noThreads },
    delete: vi.fn(async (_reason: string) => {}),
    get guild() { return guild; },
  };
  const post = {
    id: 'post', name: cubby.name, url: 'https://discord.com/channels/guild/post',
    send: vi.fn(async (_payload: unknown) => {}),
  };
  const runLog = { id: 'run-log', name: 'run log', send: vi.fn(async (_payload: unknown) => {}) };
  const forum = {
    id: 'archive', name: 'archive', type: ChannelType.GuildForum, permissionsFor: forumPermissionsFor,
    threads: {
      create: vi.fn(async (payload: { name: string }) => (payload.name.startsWith('Prune run') ? runLog : post)),
    },
  };
  const notice = {
    id: 'notice', isSendable: () => true,
    send: vi.fn(async (_payload: unknown) => {}),
  };
  const channels = new Collection<string, unknown>([
    [cubby.id, cubby],
    [forum.id, forum],
    ['retired', { id: 'retired', name: 'Retired Cubbies', type: ChannelType.GuildCategory }],
    ['retired-overflow', { id: 'retired-overflow', name: 'Retired Cubbies 2', type: ChannelType.GuildCategory }],
  ]);
  const guild = {
    id: 'guild',
    channels: { fetch: vi.fn(async (id?: string) => id ? (id === 'notice' ? notice : channels.get(id)) : channels) },
    members: { me: { displayName: 'Lasombra' } },
    roles: { everyone },
  };
  const ctx = { adapter: { getActiveRosterWithChannelIds: roster } } as unknown as CommandContext;
  const download = vi.fn(async () => new Response(new Uint8Array([1, 2, 3])));
  vi.stubGlobal('fetch', download);
  const slash = (id = 'staff') => ({
    id: 'slash',
    user: { id, tag: 'Editor' },
    guild,
    channelId: 'staff-channel',
    options: { getSubcommand: () => 'retired-prune', getSubcommandGroup: () => null, getInteger: () => null },
    reply: vi.fn(async (_payload: unknown) => {}),
    deferReply: vi.fn(async (_payload: unknown) => {}),
    editReply: vi.fn(async (_payload: unknown) => {}),
    fetchReply: vi.fn(async () => ({ id: replyId })),
  });
  const button = (id = 'staff', customId = confirmId) => ({
    id: 'button',
    user: { id, tag: 'Editor' },
    message: { id: replyId },
    guild, customId,
    reply: vi.fn(async (_payload: unknown) => {}),
    deferUpdate: vi.fn(async () => {}),
    update: vi.fn(async (_payload: unknown) => {}),
    editReply: vi.fn(async (_payload: unknown) => {}),
  });
  return {
    cubby, forum, post, runLog, guild, download, notice, slash, button, channels, roster, forumPermissionsFor, everyone,
    preview: (interaction = slash()) => execute(interaction as unknown as ChatInputCommandInteraction, ctx),
    click: (interaction = button()) => handleRetiredPruneButton(interaction as unknown as ButtonInteraction, ctx),
  };
}

describe('/lasombra retired-prune', () => {
  it('registers the count bounds and routes both buttons', () => {
    expect(data.toJSON().options).toContainEqual(expect.objectContaining({
      name: 'retired-prune',
      options: [expect.objectContaining({ name: 'count', min_value: 1, max_value: 10 })],
    }));
    expect(isRetiredPruneButton(confirmId)).toBe(true);
    expect(isRetiredPruneButton(cancelId)).toBe(true);
  });

  it('refuses a non-staff invocation before fetching channels', async () => {
    const fixture = commandFixture();
    const slash = fixture.slash('player');
    await fixture.preview(slash);
    expect(slash.reply).toHaveBeenCalledWith(expect.objectContaining({ ephemeral: true, content: expect.stringContaining('restricted to staff') }));
    expect(fixture.guild.channels.fetch).not.toHaveBeenCalled();
  });

  it.each(['', 'retired'])('gives setup instructions for an unset or non-forum setting (%s)', async (setting) => {
    const fixture = commandFixture();
    const slash = fixture.slash();
    liveConfig.cubbyArchiveForumId = setting;
    await fixture.preview(slash);
    expect(setting ? slash.deferReply : slash.reply).toHaveBeenCalledWith(expect.objectContaining({ ephemeral: true }));
    if (setting) {
      expect(slash.editReply).toHaveBeenCalledWith(expect.stringContaining('CUBBY_ARCHIVE_FORUM_ID'));
    } else {
      expect(slash.reply).toHaveBeenCalledWith(expect.objectContaining({ content: expect.stringContaining('CUBBY_ARCHIVE_FORUM_ID') }));
    }
    expect(fixture.forum.threads.create).not.toHaveBeenCalled();
  });

  it('refuses another staff member without consuming the original session', async () => {
    const fixture = commandFixture();
    await fixture.preview();
    const other = fixture.button('other-staff');
    await fixture.click(other);
    expect(other.reply).toHaveBeenCalledWith(expect.objectContaining({ ephemeral: true }));
    expect(fixture.cubby.delete).not.toHaveBeenCalled();
    const cancel = fixture.button('staff', cancelId);
    await fixture.click(cancel);
    expect(cancel.update).toHaveBeenCalledWith(expect.objectContaining({ content: 'Prune cancelled.' }));
  });

  it('rejects a session after ten minutes', async () => {
    const fixture = commandFixture();
    const now = vi.spyOn(Date, 'now').mockReturnValue(time.getTime());
    await fixture.preview();
    now.mockReturnValue(time.getTime() + 10 * 60_000);
    const expired = fixture.button();
    await fixture.click(expired);
    expect(expired.update).toHaveBeenCalledWith(expect.objectContaining({ content: expect.stringContaining('Session expired') }));
    expect(fixture.forum.threads.create).not.toHaveBeenCalled();
  });

  it('skips permission gaps with a plain explanation before creating an archive', async () => {
    const fixture = commandFixture();
    await fixture.preview();
    fixture.cubby.permissionsFor.mockReturnValue({ has: (bit) => bit !== PermissionFlagsBits.ManageChannels });
    const button = fixture.button();
    await fixture.click(button);
    // Only the run log is created; no archive post for the cubby.
    expect(fixture.forum.threads.create).not.toHaveBeenCalledWith(expect.objectContaining({ name: 'retired-cubby' }));
    expect(fixture.cubby.delete).not.toHaveBeenCalled();
    expect(button.editReply).toHaveBeenCalledWith(expect.objectContaining({
      content: expect.stringContaining('Lasombra is missing Manage Channel in #retired-cubby'),
    }));
  });

  it.each(['post', 'upload', 'download'] as const)('keeps the cubby when %s fails', async (failedStep) => {
    const fixture = commandFixture();
    await fixture.preview();
    if (failedStep === 'post') {
      fixture.forum.threads.create.mockImplementation(async (payload: { name: string }) => {
        if (payload.name.startsWith('Prune run')) return fixture.runLog;
        throw new Error('post failed');
      });
    }
    if (failedStep === 'upload') fixture.post.send.mockRejectedValueOnce(new Error('upload failed'));
    if (failedStep === 'download') fixture.download.mockResolvedValueOnce(new Response('', { status: 404 }));

    await fixture.click();
    expect(fixture.cubby.delete).not.toHaveBeenCalled();
    expect(logEvent).toHaveBeenCalledWith('warn', 'retired_cubby_prune_failed',
      expect.objectContaining({ channelId: fixture.cubby.id, error: expect.stringContaining(failedStep) }));
    if (failedStep !== 'post') {
      expect(fixture.post.send).toHaveBeenLastCalledWith(expect.objectContaining({
        content: expect.stringContaining('Archive incomplete, cubby not deleted'),
      }));
    }
  });

  it('previews counts, saves the transcript and files, lists oversized files, then deletes and summarizes', async () => {
    const fixture = commandFixture();
    const slash = fixture.slash();
    await fixture.preview(slash);
    expect(slash.deferReply).toHaveBeenCalledWith({ ephemeral: true });
    expect(slash.editReply).toHaveBeenCalledWith(expect.objectContaining({
      content: expect.stringContaining('#retired-cubby · 2026-10-01 · 1 messages · 2 attachments (1 over 9 MiB)'),
    }));
    expect(fixture.cubby.delete).not.toHaveBeenCalled();

    const button = fixture.button();
    await fixture.click(button);
    expect(fixture.forum.threads.create).toHaveBeenCalledWith(expect.objectContaining({
      name: 'retired-cubby',
      message: expect.objectContaining({ files: [
        expect.objectContaining({ name: 'retired-cubby-transcript.md' }),
      ] }),
    }));
    expect(fixture.download).toHaveBeenCalledExactlyOnceWith(downloadUrl, expect.anything());
    expect(fixture.post.send).toHaveBeenNthCalledWith(1, { files: [{ name: 'photo.png', attachment: Buffer.from([1, 2, 3]) }] });
    expect(fixture.post.send).toHaveBeenNthCalledWith(2, expect.objectContaining({
      content: expect.stringContaining('Attachments over 9 MiB (not saved)\n[attachment: oversized.mov'),
    }));
    expect(fixture.cubby.delete).toHaveBeenCalledWith(`Retired cubby pruned by Editor; archived to ${fixture.post.url}`);
    expect(fixture.post.send.mock.invocationCallOrder.at(-1)).toBeLessThan(fixture.cubby.delete.mock.invocationCallOrder[0]);
    for (const summary of [button.editReply, fixture.notice.send]) {
      expect(summary).toHaveBeenCalledWith(expect.objectContaining({ content: expect.stringContaining('Archived and deleted') }));
    }
  });
  it('refuses when the archive forum is visible to @everyone', async () => {
    const fixture = commandFixture();
    fixture.forumPermissionsFor.mockImplementation(() => ({ has: () => true }));
    const slash = fixture.slash();
    await fixture.preview(slash);
    expect(slash.editReply).toHaveBeenCalledWith(expect.stringContaining('visible to @everyone'));
    expect(fixture.forum.threads.create).not.toHaveBeenCalled();
  });

  it('never selects an active character\'s cubby, even inside a retired category', async () => {
    const fixture = commandFixture();
    fixture.roster.mockResolvedValue({ characters: [{ name: 'Retired Cubby', ticketChannelId: null }] });
    const slash = fixture.slash();
    await fixture.preview(slash);
    expect(slash.editReply).toHaveBeenCalledWith('No retired cubbies found.');
  });

  it('prunes nothing when the roster cannot be read', async () => {
    const fixture = commandFixture();
    fixture.roster.mockRejectedValue(new Error('web down'));
    const slash = fixture.slash();
    await fixture.preview(slash);
    expect(slash.editReply).toHaveBeenCalledWith(expect.stringContaining('nothing will be pruned'));
  });

  it('keeps a cubby that has threads', async () => {
    const fixture = commandFixture();
    await fixture.preview();
    (fixture.cubby.threads.fetchActive as ReturnType<typeof vi.fn>).mockResolvedValueOnce({ threads: new Collection([['t', {}]]) });
    await fixture.click();
    expect(fixture.cubby.delete).not.toHaveBeenCalled();
    expect(fixture.forum.threads.create).not.toHaveBeenCalledWith(expect.objectContaining({ name: 'retired-cubby' }));
  });

  it('keeps the cubby when its history changes during archiving', async () => {
    const fixture = commandFixture();
    await fixture.preview();
    const original = await fixture.cubby.messages.fetch();
    const edited = new Collection([...original].map(([id, m]) => [id, { ...m, editedTimestamp: 123 }]));
    fixture.cubby.messages.fetch
      .mockResolvedValueOnce(original)
      .mockResolvedValueOnce(edited);
    await fixture.click();
    expect(fixture.cubby.delete).not.toHaveBeenCalled();
    expect(fixture.post.send).toHaveBeenLastCalledWith(expect.objectContaining({
      content: expect.stringContaining('history changed'),
    }));
  });

  it('records each result in a run log in the archive forum before finishing', async () => {
    const fixture = commandFixture();
    await fixture.preview();
    await fixture.click();
    expect(fixture.forum.threads.create).toHaveBeenNthCalledWith(1, expect.objectContaining({ name: expect.stringMatching(/^Prune run /) }));
    expect(fixture.runLog.send).toHaveBeenCalledWith(expect.objectContaining({ content: expect.stringContaining('Archived and deleted') }));
  });
});
