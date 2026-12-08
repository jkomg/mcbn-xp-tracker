import {
  ActionRowBuilder,
  AutocompleteInteraction,
  ButtonBuilder,
  ButtonInteraction,
  ButtonStyle,
  ChannelType,
  ChatInputCommandInteraction,
  GuildChannel,
  type GuildBasedChannel,
  ModalBuilder,
  PermissionFlagsBits,
  SlashCommandBuilder,
  TextInputBuilder,
  TextInputStyle,
} from 'discord.js';
import type { CommandContext } from '../discord';
import { config } from '../config';
import { liveConfig } from '../liveConfig';
import {
  buildCubbyChannelMap,
  configuredRetiredCubbyCategoryIds,
  getChannelsInCubbyCategories,
  normalizeChannelName,
  resolveRetiredCubbyCategoryIds,
} from '../services/cubbyChannels';
import { describeChannel, runDiscordStep } from '../services/discordPermissions';
import {
  ARCHIVE_FILE_LIMIT_LABEL,
  CUBBY_MESSAGE_LIMIT,
  cubbyLastActivity,
  previewCubbyMessages,
  pruneRetiredCubby,
  pruneReplyPayload,
  selectRetiredCubbies,
} from '../services/retiredCubbyPrune';
import { CubbySyncWorker } from '../services/cubbySyncWorker';
import { errorToMessage, logEvent } from '../logger';
import { startApproveWizard, findPlayerInChannel, findLatestPdf, isDefaultTicketName } from '../approveWizard';
import { runActivityBackfill, cancelActivityBackfill, isActivityBackfillRunning } from '../services/activityBackfillScanner';
import type { ActivityCategory } from '../services/discordActivityCategories';
import { startEditWizard } from '../editWizard';
import { startPermissionsAudit, startPermissionsApply, startPermissionsRollback } from '../permissionsWizard';

export const name = config.lasombraCommandName;

export const data = new SlashCommandBuilder()
  .setName(config.lasombraCommandName)
  .setDescription('Lasombra utility commands')
  .addSubcommand((s) =>
    s
      .setName('approve')
      .setDescription('Approve a character ticket: move to cubby, assign roles, create roster entry, post sheet'),
  )
  .addSubcommand((s) =>
    s
      .setName('update')
      .setDescription('Post a sheet update to #player-character-sheets. Run in the character\'s channel.'),
  )
  .addSubcommand((s) =>
    s
      .setName('retainer-update')
      .setDescription('Post a retainer sheet update to #player-retainer-sheets. Run in the character\'s channel.'),
  )
  .addSubcommand((s) =>
    s
      .setName('edit')
      .setDescription('Edit a character\'s clan, sect, or age (and move cubby if age changes). Run in their channel.'),
  )
  .addSubcommand((s) =>
    s
      .setName('delete')
      .setDescription('Hard-delete a character with no history (staff only). Use retired/deceased for real characters.')
      .addStringOption((o) =>
        o
          .setName('character')
          .setDescription('Character name to delete')
          .setRequired(true)
          .setAutocomplete(true),
      ),
  )
  .addSubcommand((s) =>
    s
      .setName('retired-prune')
      .setDescription('Archive and delete the oldest retired cubbies (staff only)')
      .addIntegerOption((o) =>
        o.setName('count').setDescription('Number of cubbies to preview (default: 5)').setMinValue(1).setMaxValue(10),
      ),
  )
  .addSubcommand((s) =>
    s
      .setName('broadcast')
      .setDescription('Send a message to announcements, cubbies, or a specific channel')
      .addStringOption((o) =>
        o
          .setName('target')
          .setDescription('Where to send — e.g. "cubbies", "announcements", a character name, or a channel')
          .setRequired(true)
          .setAutocomplete(true),
      )
      .addBooleanOption((o) =>
        o.setName('mention-kindred').setDescription('Prepend an @Kindred mention').setRequired(false),
      )
      .addBooleanOption((o) =>
        o.setName('mention-ghouls').setDescription('Prepend an @Ghouls mention').setRequired(false),
      )
      .addBooleanOption((o) =>
        o.setName('mention-mortals').setDescription('Prepend an @Mortals mention').setRequired(false),
      )
      .addStringOption((o) =>
        o
          .setName('mention-character')
          .setDescription("Ping a specific character's player at the top of the message")
          .setRequired(false)
          .setAutocomplete(true),
      ),
  )
  .addSubcommand((s) =>
    s
      .setName('sync-cubbies')
      .setDescription('Scan cubby channels, backfill channel IDs, and retire characters whose cubby is gone (staff only)'),
  )
  .addSubcommand((s) =>
    s
      .setName('scan-activity')
      .setDescription('Backfill Discord post counts for IC nights (staff only)')
      .addIntegerOption((o) =>
        o.setName('nights').setDescription('Number of recent IC nights to scan (default: 2, max: 50)').setMinValue(1).setMaxValue(50),
      )
      .addStringOption((o) =>
        o.setName('since').setDescription('Start date YYYY-MM-DD — overrides nights'),
      )
      .addStringOption((o) =>
        o.setName('until').setDescription('End date YYYY-MM-DD — defaults to today'),
      )
      .addStringOption((o) =>
        o.setName('category').setDescription('Scan only one category (default: all)')
          .addChoices(
            { name: 'IC', value: 'ic' },
            { name: 'OOC', value: 'ooc' },
            { name: 'Rolls', value: 'rolls' },
            { name: 'Cubby', value: 'cubby' },
          ),
      ),
  )
  .addSubcommand((s) =>
    s
      .setName('cancel-scan')
      .setDescription('Cancel a running scan-activity backfill (staff only)'),
  )
  .addSubcommand((s) =>
    s
      .setName('coterie-create')
      .setDescription('Create a coterie on the site and post the setup link here (staff only)')
      .addStringOption((o) =>
        o
          .setName('name')
          .setDescription('Exact coterie name as entered on the site')
          .setRequired(true),
      ),
  )
  .addSubcommand((s) =>
    s
      .setName('blank')
      .setDescription('Blank a tracked background for one night')
      .addStringOption((o) =>
        o
          .setName('background')
          .setDescription('Tracked background name')
          .setRequired(true)
          .setAutocomplete(true),
      )
      .addIntegerOption((o) =>
        o
          .setName('dots')
          .setDescription('How many dots to blank')
          .setRequired(true)
          .setMinValue(1)
          .setMaxValue(10),
      )
      .addStringOption((o) =>
        o
          .setName('character')
          .setDescription('Character name (staff may target any character)')
          .setRequired(false)
          .setAutocomplete(true),
      ),
  )
  .addSubcommandGroup((g) =>
    g
      .setName('permissions')
      .setDescription('Audit and remediate Discord role/channel permission hygiene')
      .addSubcommand((s) =>
        s.setName('audit').setDescription('Report-only scan for mention/overwrite/visibility issues (staff only)'),
      )
      .addSubcommand((s) =>
        s
          .setName('apply')
          .setDescription('Fix mention + overwrite issues, snapshotting first (Administrator-role staff only)'),
      )
      .addSubcommand((s) =>
        s
          .setName('rollback')
          .setDescription('Restore a prior permissions snapshot (Administrator-role staff only)'),
      ),
  );

const BROADCAST_MODAL_ID = 'lasombra:broadcast:modal';
const UPDATE_MODAL_ID = 'lasombra:update:modal';
const RETAINER_UPDATE_MODAL_ID = 'lasombra:retainer-update:modal';
export const DELETE_CONFIRM_ID = 'lasombra:delete:confirm';
export const DELETE_CANCEL_ID = 'lasombra:delete:cancel';

// Keyed by staffUserId → channel ID where /lasombra update was run
const pendingUpdates = new Map<string, string>();

// Keyed by staffUserId → channel ID where /lasombra retainer-update was run
const pendingRetainerUpdates = new Map<string, string>();

// Keyed by confirmation message ID → character name pending deletion
const pendingDeletes = new Map<string, string>();

type PendingBroadcast = {
  target: string;
  mentionKindred: boolean;
  mentionGhouls: boolean;
  mentionMortals: boolean;
  mentionCharDiscordId: string | null;
};

// Keyed by user ID — a user can only have one modal open at a time.
const pendingBroadcasts = new Map<string, PendingBroadcast>();

export async function execute(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  const sub = interaction.options.getSubcommand();

  if (interaction.options.getSubcommandGroup(false) === 'permissions') {
    if (sub === 'audit') {
      await startPermissionsAudit(interaction, ctx);
      return;
    }
    if (sub === 'apply') {
      await startPermissionsApply(interaction, ctx);
      return;
    }
    if (sub === 'rollback') {
      await startPermissionsRollback(interaction, ctx);
      return;
    }
  }

  if (sub === 'approve') {
    await startApproveWizard(interaction, ctx);
    return;
  }

  if (sub === 'update') {
    if (!config.testerDiscordIds.has(interaction.user.id)) {
      await interaction.reply({ content: 'This command is restricted to staff.', ephemeral: true });
      return;
    }
    if (!interaction.channel || interaction.channel.type !== ChannelType.GuildText) {
      await interaction.reply({ content: 'Run this inside the character\'s channel.', ephemeral: true });
      return;
    }
    pendingUpdates.set(interaction.user.id, interaction.channel.id);

    const modal = new ModalBuilder().setCustomId(UPDATE_MODAL_ID).setTitle('Sheet Update');
    const updateInput = new TextInputBuilder()
      .setCustomId('update_message')
      .setLabel('What is the update?')
      .setStyle(TextInputStyle.Paragraph)
      .setPlaceholder('e.g. 15 xp spent Presence 3')
      .setMaxLength(1000)
      .setRequired(true);
    modal.addComponents(new ActionRowBuilder<TextInputBuilder>().addComponents(updateInput));
    await interaction.showModal(modal);
    return;
  }

  if (sub === 'retainer-update') {
    if (!config.testerDiscordIds.has(interaction.user.id)) {
      await interaction.reply({ content: 'This command is restricted to staff.', ephemeral: true });
      return;
    }
    if (!interaction.channel || interaction.channel.type !== ChannelType.GuildText) {
      await interaction.reply({ content: 'Run this inside the character\'s channel.', ephemeral: true });
      return;
    }
    pendingRetainerUpdates.set(interaction.user.id, interaction.channel.id);

    const modal = new ModalBuilder().setCustomId(RETAINER_UPDATE_MODAL_ID).setTitle('Retainer Sheet Update');
    const updateInput = new TextInputBuilder()
      .setCustomId('update_message')
      .setLabel('What is the update?')
      .setStyle(TextInputStyle.Paragraph)
      .setPlaceholder('e.g. new retainer sheet uploaded')
      .setMaxLength(1000)
      .setRequired(true);
    modal.addComponents(new ActionRowBuilder<TextInputBuilder>().addComponents(updateInput));
    await interaction.showModal(modal);
    return;
  }

  if (sub === 'edit') {
    await startEditWizard(interaction, ctx);
    return;
  }

  if (sub === 'delete') {
    if (!config.testerDiscordIds.has(interaction.user.id)) {
      await interaction.reply({ content: 'This command is restricted to staff.', ephemeral: true });
      return;
    }
    const characterName = interaction.options.getString('character', true).trim();
    const row = new ActionRowBuilder<ButtonBuilder>().addComponents(
      new ButtonBuilder()
        .setCustomId(DELETE_CONFIRM_ID)
        .setLabel('Yes, delete')
        .setStyle(ButtonStyle.Danger),
      new ButtonBuilder()
        .setCustomId(DELETE_CANCEL_ID)
        .setLabel('Cancel')
        .setStyle(ButtonStyle.Secondary),
    );
    await interaction.reply({
      content: `⚠️ Delete **${characterName}** from the roster? This is permanent and only works if they have no XP history.`,
      components: [row],
    });
    const replyMsg = await interaction.fetchReply();
    pendingDeletes.set(replyMsg.id, characterName);
    return;
  }

  if (sub === 'retired-prune') {
    await previewRetiredPrune(interaction, ctx);
    return;
  }

  if (sub === 'sync-cubbies') {
    if (!config.testerDiscordIds.has(interaction.user.id)) {
      await interaction.reply({ content: 'This command is restricted to staff.', ephemeral: true });
      return;
    }
    await interaction.deferReply({ ephemeral: true });
    try {
      const worker = new CubbySyncWorker(ctx.adapter, ctx.client, {
        enabled: true,
        intervalMs: config.cubbySyncIntervalMs,
        guildId: config.cubbySyncGuildId,
        staffChannelId: config.cubbySyncStaffChannelId,
        retiredCategoryId: config.cubbyRetiredCategoryId,
      });
      const report = await worker.runSync();
      const lines: string[] = [
        `**Cubby Sync Complete** — scanned ${report.scannedCharacters} character(s)`,
      ];
      if (report.backfilled.length > 0) {
        lines.push(`\nChannel ID backfilled (${report.backfilled.length}): ${report.backfilled.map((b) => b.name).join(', ')}`);
      }
      if (report.retired.length > 0) {
        lines.push(`\nRetired (${report.retired.length}): ${report.retired.map((r) => `${r.name} (${r.reason})`).join(', ')}`);
      }
      if (report.errors.length > 0) {
        lines.push(`\nErrors (${report.errors.length}): ${report.errors.map((e) => `${e.name}: ${e.error}`).join(', ')}`);
      }
      if (report.backfilled.length === 0 && report.retired.length === 0 && report.errors.length === 0) {
        lines.push('\nNo changes — all cubbies are in order.');
      }
      await interaction.editReply({ content: lines.join('\n').slice(0, 2000) });
    } catch (err) {
      await interaction.editReply({ content: `Sync failed: ${errorToMessage(err)}` });
    }
    return;
  }

  if (sub === 'broadcast') {
    if (!config.testerDiscordIds.has(interaction.user.id)) {
      await interaction.reply({ content: 'This command is restricted to staff.', ephemeral: true });
      return;
    }

    const target = interaction.options.getString('target', true);
    const mentionKindred = interaction.options.getBoolean('mention-kindred') ?? false;
    const mentionGhouls = interaction.options.getBoolean('mention-ghouls') ?? false;
    const mentionMortals = interaction.options.getBoolean('mention-mortals') ?? false;
    const mentionCharDiscordId = interaction.options.getString('mention-character') ?? null;

    pendingBroadcasts.set(interaction.user.id, {
      target,
      mentionKindred,
      mentionGhouls,
      mentionMortals,
      mentionCharDiscordId,
    });

    const modal = new ModalBuilder().setCustomId(BROADCAST_MODAL_ID).setTitle('Staff Broadcast');

    const messageInput = new TextInputBuilder()
      .setCustomId('message')
      .setLabel('Message')
      .setStyle(TextInputStyle.Paragraph)
      .setPlaceholder('Your announcement...')
      .setMaxLength(2000)
      .setRequired(true);

    modal.addComponents(new ActionRowBuilder<TextInputBuilder>().addComponents(messageInput));

    await interaction.showModal(modal);
    return;
  }

  if (sub === 'blank') {
    const isStaff = config.testerDiscordIds.has(interaction.user.id);
    const requestedCharacter = interaction.options.getString('character')?.trim() ?? '';
    const backgroundName = interaction.options.getString('background', true).trim();
    const dots = interaction.options.getInteger('dots', true);

    const roster = await ctx.adapter.getActiveRosterWithIds();
    const allNames = new Set(roster.characters.map((c) => c.name.toLowerCase()));
    const owned = roster.characters.filter((c) => c.discordId === interaction.user.id).map((c) => c.name);

    let characterName = '';
    if (requestedCharacter) {
      if (!allNames.has(requestedCharacter.toLowerCase())) {
        await interaction.reply({ content: `Unknown character: ${requestedCharacter}`, ephemeral: true });
        return;
      }
      if (!isStaff && !owned.some((n) => n.toLowerCase() === requestedCharacter.toLowerCase())) {
        await interaction.reply({
          content: 'You can only blank backgrounds for your own linked character.',
          ephemeral: true,
        });
        return;
      }
      characterName = roster.characters.find((c) => c.name.toLowerCase() === requestedCharacter.toLowerCase())?.name ?? requestedCharacter;
    } else {
      if (owned.length === 1) {
        characterName = owned[0];
      } else if (owned.length > 1) {
        await interaction.reply({
          content: 'You have multiple linked characters. Please provide the `character` option.',
          ephemeral: true,
        });
        return;
      } else {
        await interaction.reply({
          content: 'No linked active character found. Use the web player page to link first.',
          ephemeral: true,
        });
        return;
      }
    }

    const requester = {
      requesterDiscordId: interaction.user.id,
      requesterDiscordName: interaction.user.username,
    };

    const result = await ctx.adapter.blankBackground(requester, {
      characterName,
      backgroundName,
      dots,
    });
    if (!result.ok || !result.result) {
      await interaction.reply({
        content: `Could not blank background: ${result.message}`,
        ephemeral: true,
      });
      return;
    }

    await interaction.reply({
      content: [
        `Blanked **${result.result.dots_blanked_now}** dot(s) of **${result.result.background_name}** for **${result.result.character_name}**.`,
        `Available now: **${result.result.dots_available}**/${result.result.dots_total}.`,
        `Release: **Night ${result.result.release_night_number}**${result.currentNight ? ` (current: ${result.currentNight})` : ''}.`,
      ].join('\n'),
      ephemeral: true,
    });
    return;
  }

  if (sub === 'scan-activity') {
    if (!config.testerDiscordIds.has(interaction.user.id)) {
      await interaction.reply({ content: 'This command is restricted to staff.', ephemeral: true });
      return;
    }
    if (!interaction.guildId || !interaction.guild) {
      await interaction.reply({ content: 'Must be run in the server.', ephemeral: true });
      return;
    }
    if (isActivityBackfillRunning()) {
      await interaction.reply({ content: 'A scan is already running. Use `/lasombra cancel-scan` to stop it first.', ephemeral: true });
      return;
    }

    await interaction.deferReply({ ephemeral: true });

    const nightsOpt = interaction.options.getInteger('nights') ?? 2;
    const sinceOpt = (interaction.options.getString('since') ?? '').trim();
    const untilOpt = (interaction.options.getString('until') ?? '').trim();

    const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
    if (sinceOpt && !ISO_DATE.test(sinceOpt)) {
      await interaction.editReply('Invalid `since` date — use YYYY-MM-DD format.');
      return;
    }
    if (untilOpt && !ISO_DATE.test(untilOpt)) {
      await interaction.editReply('Invalid `until` date — use YYYY-MM-DD format.');
      return;
    }

    let sinceDate: string;
    let untilDate: string;
    let scanLabel: string;

    if (sinceOpt) {
      sinceDate = sinceOpt;
      untilDate = untilOpt || new Date().toISOString().slice(0, 10);
      scanLabel = `${sinceDate} → ${untilDate}`;
    } else {
      let periods: Array<{ label: string; startDate: string; endDate: string }> = [];
      try {
        periods = await ctx.adapter.getRecentPeriods(nightsOpt);
      } catch (err) {
        await interaction.editReply(`Could not fetch play periods: ${errorToMessage(err)}`);
        return;
      }

      if (periods.length === 0 || !periods.some(p => p.startDate)) {
        await interaction.editReply('No play periods with dates found — cannot determine scan range.');
        return;
      }

      const startDates = periods.map(p => p.startDate).filter(Boolean);
      const endDates = periods.map(p => p.endDate).filter(Boolean);
      sinceDate = startDates.sort()[0];
      untilDate = untilOpt || endDates.sort().reverse()[0] || new Date().toISOString().slice(0, 10);
      scanLabel = periods.map(p => p.label).join(', ');
    }

    const categoryOpt = (interaction.options.getString('category') ?? '') as ActivityCategory | '';
    const categoryLabel = categoryOpt ? ` [${categoryOpt.toUpperCase()} only]` : '';

    await interaction.editReply(`Scanning channels **(${scanLabel})**${categoryLabel}…\nThis may take a few minutes.`);

    try {
      const result = await runActivityBackfill(
        interaction.guild,
        ctx.adapter,
        sinceDate,
        untilDate,
        undefined,
        categoryOpt || undefined,
      );
      if (result.cancelled) {
        await interaction.editReply(
          `Scan **cancelled** for **(${scanLabel})**${categoryLabel}.\n` +
          `Channels scanned before cancel: **${result.channelsScanned}** | Messages counted: **${result.messagesScanned}** | Unique users: **${result.usersFound}**\n` +
          `Partial data has been saved.`,
        );
      } else {
        await interaction.editReply(
          `Scan complete for **(${scanLabel})**${categoryLabel}.\n` +
          `Channels scanned: **${result.channelsScanned}** | Messages counted: **${result.messagesScanned}** | Unique users: **${result.usersFound}**\n` +
          `Results are now visible on the Reports page.`,
        );
      }
    } catch (err) {
      await interaction.editReply(`Scan failed: ${errorToMessage(err)}`);
    }
    return;
  }

  if (sub === 'coterie-create') {
    if (!config.testerDiscordIds.has(interaction.user.id)) {
      await interaction.reply({ content: 'This command is restricted to staff.', ephemeral: true });
      return;
    }
    const coterieName = interaction.options.getString('name', true).trim();
    const channelId = interaction.channelId;
    await interaction.deferReply();

    let result: Awaited<ReturnType<typeof ctx.adapter.activateCoterie>>;
    try {
      result = await ctx.adapter.activateCoterie(coterieName, channelId);
    } catch (err) {
      await interaction.editReply({
        content: `Failed to activate coterie: ${err instanceof Error ? err.message : String(err)}`,
      });
      return;
    }

    const { coterie } = result;
    const baseUrl = config.webAppBaseUrl.replace(/\/+$/, '');
    const coterieUrl = `${baseUrl}/coteries/${coterie.slug}`;
    const memberMentions = coterie.members
      .filter((m) => m.player_discord_id)
      .map((m) => `<@${m.player_discord_id}>`)
      .join(' ');
    const totalDots = coterie.free_pool_total;
    const memberCount = coterie.members.length;

    await interaction.editReply({
      embeds: [
        {
          title: `🏰 ${coterie.name}`,
          description: [
            `**${memberCount} member${memberCount !== 1 ? 's' : ''}** · **${totalDots} free dot${totalDots !== 1 ? 's' : ''}** in the pool`,
            '',
            coterie.members.map((m) => `• ${m.character_name} (${m.free_dots} free dot${m.free_dots !== 1 ? 's' : ''})`).join('\n'),
            '',
            `[View & set up your coterie](${coterieUrl})`,
          ].join('\n'),
          color: 0x8b0000,
          url: coterieUrl,
        },
      ],
      content: memberMentions ? `${memberMentions} — your coterie is ready!` : undefined,
    });
    return;
  }

  if (sub === 'cancel-scan') {
    if (!config.testerDiscordIds.has(interaction.user.id)) {
      await interaction.reply({ content: 'This command is restricted to staff.', ephemeral: true });
      return;
    }
    const wasRunning = cancelActivityBackfill();
    if (wasRunning) {
      await interaction.reply({
        content: 'Cancel signal sent. The scan will stop after the current channel finishes and flush any partial data.',
        ephemeral: true,
      });
    } else {
      await interaction.reply({
        content: 'No scan is currently running.',
        ephemeral: true,
      });
    }
    return;
  }
}

export async function autocomplete(interaction: AutocompleteInteraction, ctx: CommandContext): Promise<void> {
  const isStaff = config.testerDiscordIds.has(interaction.user.id);
  const sub = interaction.options.getSubcommand(false) ?? '';
  const focused = interaction.options.getFocused(true);
  const query = focused.value.toLowerCase();

  if (focused.name === 'target') {
    if (!isStaff || sub !== 'broadcast') {
      await interaction.respond([]);
      return;
    }
    const choices: Array<{ name: string; value: string }> = [];

    // Static targets
    const statics = [
      { name: 'All cubbies', value: 'cubbies' },
      { name: 'Announcements channel', value: 'announcements' },
      { name: 'Cubbies + announcements', value: 'both' },
    ];
    for (const s of statics) {
      if (s.name.toLowerCase().includes(query) || s.value.includes(query)) {
        choices.push(s);
      }
    }

    // Individual character cubbies from active roster
    try {
      const roster = await ctx.adapter.getActiveRoster();
      for (const charName of roster.characters) {
        if (choices.length >= 25) break;
        if (charName.toLowerCase().includes(query) || query === '') {
          choices.push({ name: `Cubby: ${charName}`, value: `cubby:${charName}` });
        }
      }
    } catch {
      // Roster unavailable — skip dynamic cubby choices
    }

    // Channels inside the four cubby categories
    if (interaction.guild && choices.length < 25) {
      try {
        const cubbyChannels = await getChannelsInCubbyCategories(interaction.guild);
        for (const ch of cubbyChannels) {
          if (choices.length >= 25) break;
          if (ch.name.toLowerCase().includes(query) || query === '') {
            choices.push({ name: `#${ch.name}`, value: `channel:${ch.id}` });
          }
        }
      } catch {
        // Channel fetch failed — skip
      }
    }

    await interaction.respond(choices.slice(0, 25));
    return;
  }

  if (focused.name === 'mention-character') {
    if (!isStaff || sub !== 'broadcast') {
      await interaction.respond([]);
      return;
    }
    try {
      const roster = await ctx.adapter.getActiveRosterWithIds();
      const choices = roster.characters
        .filter((c) => c.discordId && c.name.toLowerCase().includes(query))
        .slice(0, 25)
        .map((c) => ({ name: c.name, value: c.discordId as string }));
      await interaction.respond(choices);
    } catch {
      await interaction.respond([]);
    }
    return;
  }

  if (sub === 'blank' && focused.name === 'character') {
    try {
      const roster = await ctx.adapter.getActiveRosterWithIds();
      const candidates = isStaff
        ? roster.characters.map((c) => c.name)
        : roster.characters.filter((c) => c.discordId === interaction.user.id).map((c) => c.name);
      const choices = candidates
        .filter((name) => name.toLowerCase().includes(query))
        .slice(0, 25)
        .map((name) => ({ name, value: name }));
      await interaction.respond(choices);
    } catch {
      await interaction.respond([]);
    }
    return;
  }

  if (sub === 'blank' && focused.name === 'background') {
    try {
      const roster = await ctx.adapter.getActiveRosterWithIds();
      const requestedCharacter = interaction.options.getString('character')?.trim();
      const owned = roster.characters.filter((c) => c.discordId === interaction.user.id).map((c) => c.name);
      let characterName = requestedCharacter || '';
      if (!characterName) {
        if (owned.length === 1) {
          characterName = owned[0];
        } else {
          await interaction.respond([]);
          return;
        }
      }
      if (!isStaff && !owned.some((name) => name.toLowerCase() === characterName.toLowerCase())) {
        await interaction.respond([]);
        return;
      }

      const requester = {
        requesterDiscordId: interaction.user.id,
        requesterDiscordName: interaction.user.username,
      };
      const status = await ctx.adapter.getBackgroundStatus(characterName, requester);
      if (!status) {
        await interaction.respond([]);
        return;
      }
      const choices = status.backgrounds
        .map((bg) => bg.background_name)
        .filter((name) => name.toLowerCase().includes(query))
        .slice(0, 25)
        .map((name) => ({ name, value: name }));
      await interaction.respond(choices);
    } catch {
      await interaction.respond([]);
    }
    return;
  }

  await interaction.respond([]);
}

export async function handleBroadcastModal(
  interaction: import('discord.js').ModalSubmitInteraction,
  ctx: CommandContext,
): Promise<boolean> {
  if (interaction.customId !== BROADCAST_MODAL_ID) {
    return false;
  }

  await interaction.deferReply({ ephemeral: true });

  const pending = pendingBroadcasts.get(interaction.user.id);
  pendingBroadcasts.delete(interaction.user.id);

  if (!pending) {
    await interaction.editReply('Broadcast options expired. Please run the command again.');
    return true;
  }

  const messageBody = interaction.fields.getTextInputValue('message').trim();

  // Build mention prefix
  const mentionParts: string[] = [];
  if (pending.mentionKindred && config.passageOfTimeKindredRoleId) {
    mentionParts.push(`<@&${config.passageOfTimeKindredRoleId}>`);
  }
  if (pending.mentionGhouls && config.passageOfTimeGhoulRoleId) {
    mentionParts.push(`<@&${config.passageOfTimeGhoulRoleId}>`);
  }
  if (pending.mentionMortals && config.passageOfTimeMortalRoleId) {
    mentionParts.push(`<@&${config.passageOfTimeMortalRoleId}>`);
  }
  if (pending.mentionCharDiscordId) {
    mentionParts.push(`<@${pending.mentionCharDiscordId}>`);
  }

  const fullMessage = mentionParts.length > 0
    ? `${mentionParts.join(' ')}\n\n${messageBody}`
    : messageBody;

  const guild = interaction.guild;
  if (!guild) {
    await interaction.editReply('Could not resolve server. Please try again.');
    return true;
  }

  const { target } = pending;
  const results: string[] = [];

  const sendToAnnouncements = target === 'announcements' || target === 'both';
  const sendToAllCubbies = target === 'cubbies' || target === 'both';
  const singleCubbyName = target.startsWith('cubby:') ? target.slice('cubby:'.length) : null;
  const singleChannelId = target.startsWith('channel:') ? target.slice('channel:'.length) : null;

  // --- Announcements ---
  if (sendToAnnouncements) {
    const channelId = liveConfig.announcementsChannelId ?? config.announcementsChannelId;
    if (!channelId) {
      results.push('⚠️ `ANNOUNCEMENTS_CHANNEL_ID` is not configured — skipped #announcements.');
    } else {
      try {
        const channel = await guild.channels.fetch(channelId);
        if (channel && 'send' in channel && typeof channel.send === 'function') {
          await (channel as { send: (content: string) => Promise<unknown> }).send(fullMessage);
          results.push(`✅ Sent to <#${channelId}>.`);
        } else {
          results.push('⚠️ Announcements channel not found or not sendable.');
        }
      } catch (err) {
        logEvent('warn', 'broadcast_announcements_failed', { error: errorToMessage(err) });
        results.push('⚠️ Failed to post to #announcements.');
      }
    }
  }

  // --- All cubbies ---
  if (sendToAllCubbies) {
    let characters: string[] = [];
    try {
      const roster = await ctx.adapter.getActiveRoster();
      characters = roster.characters;
    } catch (err) {
      logEvent('warn', 'broadcast_roster_fetch_failed', { error: errorToMessage(err) });
      results.push('⚠️ Failed to fetch active characters — cubbies not sent.');
      await interaction.editReply(results.join('\n'));
      return true;
    }

    let channelMap: Map<string, import('../services/cubbyChannels').NotificationChannel>;
    try {
      channelMap = await buildCubbyChannelMap(guild);
    } catch (err) {
      logEvent('warn', 'broadcast_channel_map_failed', { error: errorToMessage(err) });
      results.push('⚠️ Failed to fetch channel list — cubbies not sent.');
      await interaction.editReply(results.join('\n'));
      return true;
    }

    let sent = 0;
    let missing = 0;
    for (const characterName of characters) {
      const channel = channelMap.get(normalizeChannelName(characterName));
      if (!channel) {
        missing += 1;
        logEvent('warn', 'broadcast_cubby_missing', { characterName });
        continue;
      }
      try {
        await channel.send({ content: fullMessage });
        sent += 1;
      } catch (err) {
        missing += 1;
        logEvent('warn', 'broadcast_cubby_send_failed', { characterName, error: errorToMessage(err) });
      }
    }

    const missedNote = missing > 0 ? ` (${missing} not found)` : '';
    results.push(`✅ Sent to ${sent} cubby channel${sent !== 1 ? 's' : ''}${missedNote}.`);
  }

  // --- Single cubby ---
  if (singleCubbyName) {
    let channelMap: Map<string, import('../services/cubbyChannels').NotificationChannel>;
    try {
      channelMap = await buildCubbyChannelMap(guild);
    } catch (err) {
      logEvent('warn', 'broadcast_channel_map_failed', { error: errorToMessage(err) });
      results.push('⚠️ Failed to fetch channel list.');
      await interaction.editReply(results.join('\n'));
      return true;
    }

    const channel = channelMap.get(normalizeChannelName(singleCubbyName));
    if (!channel) {
      results.push(`⚠️ Could not find cubby channel for **${singleCubbyName}**.`);
    } else {
      try {
        await channel.send({ content: fullMessage });
        results.push(`✅ Sent to ${channel.name}'s cubby.`);
      } catch (err) {
        logEvent('warn', 'broadcast_cubby_send_failed', { characterName: singleCubbyName, error: errorToMessage(err) });
        results.push(`⚠️ Failed to send to ${singleCubbyName}'s cubby.`);
      }
    }
  }

  // --- Named channel ---
  if (singleChannelId) {
    try {
      const channel = await guild.channels.fetch(singleChannelId);
      if (channel && 'send' in channel && typeof channel.send === 'function') {
        await (channel as { send: (content: string) => Promise<unknown> }).send(fullMessage);
        results.push(`✅ Sent to <#${singleChannelId}>.`);
      } else {
        results.push('⚠️ Target channel not found or not sendable.');
      }
    } catch (err) {
      logEvent('warn', 'broadcast_channel_send_failed', { channelId: singleChannelId, error: errorToMessage(err) });
      results.push('⚠️ Failed to send to target channel.');
    }
  }

  await interaction.editReply(results.join('\n'));

  logEvent('info', 'broadcast_sent', {
    userId: interaction.user.id,
    target,
    mentionKindred: pending.mentionKindred,
    mentionGhouls: pending.mentionGhouls,
    mentionMortals: pending.mentionMortals,
    mentionCharDiscordId: pending.mentionCharDiscordId,
  });

  return true;
}

// ── Update modal handlers ───────────────────────────────────────────────────

/**
 * The player who dropped the PDF in their ticket channel may be on Nitro,
 * which raises their personal client upload ceiling (currently 500MB)
 * independent of the guild's boost tier. The bot re-uploading that same
 * file is bound by the guild's own boost-tier cap instead — bots don't
 * inherit a user's Nitro allowance, and (per Discord's own API-docs tracker,
 * discord/discord-api-docs#6058) bot/webhook uploads may not even get the
 * newer default bump that Discord client uploads do. So a file a player
 * uploaded natively without issue can still bounce when the bot tries to
 * re-post it. Discord rejects it at the HTTP layer before it ever becomes a
 * coded API error, so this is a message-text match rather than a discord.js
 * error code check.
 */
export function isRequestEntityTooLarge(err: unknown): boolean {
  return err instanceof Error && /request entity too large/i.test(err.message);
}

type SheetUpdateFlavor = {
  /** e.g. 'update' — used in the "session expired" retry hint. */
  subcommandName: string;
  targetChannelId: string;
  targetChannelEnvVarName: string;
  /** e.g. '#player-character-sheets' — used in error/confirmation text. */
  targetChannelLabel: string;
  /** e.g. 'Character sheet uploaded.' */
  publicConfirmMessage: string;
  logEventName: string;
};

async function handleSheetUpdateModal(
  interaction: import('discord.js').ModalSubmitInteraction,
  pendingChannels: Map<string, string>,
  flavor: SheetUpdateFlavor,
): Promise<void> {
  await interaction.deferReply({ ephemeral: true });

  const channelId = pendingChannels.get(interaction.user.id);
  pendingChannels.delete(interaction.user.id);

  if (!channelId) {
    await interaction.editReply(`Session expired — run \`/${config.lasombraCommandName} ${flavor.subcommandName}\` again.`);
    return;
  }

  const updateMessage = interaction.fields.getTextInputValue('update_message').trim();

  const guild = interaction.guild;
  if (!guild) {
    await interaction.editReply('Could not resolve server. Please try again.');
    return;
  }

  let channel: import('discord.js').TextChannel;
  try {
    const fetched = await guild.channels.fetch(channelId);
    if (!fetched || !fetched.isTextBased() || !('messages' in fetched)) {
      await interaction.editReply('Could not find the original channel.');
      return;
    }
    channel = fetched as import('discord.js').TextChannel;
  } catch (err) {
    await interaction.editReply(`Could not fetch channel: ${errorToMessage(err)}`);
    return;
  }

  const characterName = channel.name;
  const [playerId, pdf] = await Promise.all([
    findPlayerInChannel(channel, config.testerDiscordIds),
    findLatestPdf(channel),
  ]);

  const sheetsChannelId = flavor.targetChannelId;
  if (!sheetsChannelId) {
    await interaction.editReply(`\`${flavor.targetChannelEnvVarName}\` is not configured.`);
    return;
  }

  let attachmentTooLarge = false;
  try {
    const sheetsChannel = await guild.channels.fetch(sheetsChannelId);
    if (!sheetsChannel || !sheetsChannel.isTextBased() || !('send' in sheetsChannel)) {
      await interaction.editReply(`${flavor.targetChannelLabel} channel not found or not sendable.`);
      return;
    }

    const playerMention = playerId ? `<@${playerId}>` : characterName;
    const content = `${playerMention} "${updateMessage}"`;

    // Download the PDF to a buffer before sending so the send() itself is
    // reliable. Using a CDN URL directly can trigger an AbortError mid-request
    // if the fetch is slow, leaving the message posted but the bot thinking it failed.
    let pdfBuffer: Buffer | null = null;
    if (pdf) {
      try {
        const res = await fetch(pdf.url);
        if (res.ok) pdfBuffer = Buffer.from(await res.arrayBuffer());
      } catch {
        // ignore — send without attachment below
      }
    }

    if (pdfBuffer && pdf) {
      try {
        await (sheetsChannel as import('discord.js').TextChannel).send({
          content,
          files: [{ attachment: pdfBuffer, name: pdf.name }],
        });
      } catch (err) {
        // Discord rejects the *entire* request (text + file together) if the
        // attachment exceeds this guild's upload cap (varies by boost tier,
        // and Discord doesn't expose the exact limit via the API) -- fall
        // back to posting the text confirmation alone rather than losing the
        // update entirely. attachmentTooLarge feeds the pdfNote below so the
        // requester knows the file needs sharing another way.
        if (!isRequestEntityTooLarge(err)) throw err;
        attachmentTooLarge = true;
        await (sheetsChannel as import('discord.js').TextChannel).send({ content });
      }
    } else {
      await (sheetsChannel as import('discord.js').TextChannel).send({ content });
    }
  } catch (err) {
    await interaction.editReply(`Failed to post to ${flavor.targetChannelLabel}: ${errorToMessage(err)}`);
    return;
  }

  logEvent('info', flavor.logEventName, {
    characterName,
    playerId,
    staffId: interaction.user.id,
    hasPdf: Boolean(pdf),
    attachmentTooLarge,
  });

  // Post public confirmation in the character's channel
  const publicConfirmMessage = attachmentTooLarge
    ? `${flavor.publicConfirmMessage} *(file too large to upload — shared as text only)*`
    : flavor.publicConfirmMessage;
  try {
    await channel.send({ content: publicConfirmMessage });
  } catch (err) {
    logEvent('warn', `${flavor.logEventName}_channel_confirm_failed`, { characterName, error: errorToMessage(err) });
  }

  const pdfNote = attachmentTooLarge
    ? ' *(PDF too large for this server to upload — share it manually)*'
    : pdf ? '' : ' *(no PDF found in channel)*';
  await interaction.editReply(`✅ Posted update for **${characterName}** to <#${sheetsChannelId}>${pdfNote}.`);
}

export async function handleUpdateModal(
  interaction: import('discord.js').ModalSubmitInteraction,
): Promise<boolean> {
  if (interaction.customId !== UPDATE_MODAL_ID) return false;
  await handleSheetUpdateModal(interaction, pendingUpdates, {
    subcommandName: 'update',
    targetChannelId: config.approvePlayerSheetsChannelId,
    targetChannelEnvVarName: 'APPROVE_PLAYER_SHEETS_CHANNEL_ID',
    targetChannelLabel: '#player-character-sheets',
    publicConfirmMessage: 'Character sheet uploaded.',
    logEventName: 'sheet_update_posted',
  });
  return true;
}

export async function handleRetainerUpdateModal(
  interaction: import('discord.js').ModalSubmitInteraction,
): Promise<boolean> {
  if (interaction.customId !== RETAINER_UPDATE_MODAL_ID) return false;
  await handleSheetUpdateModal(interaction, pendingRetainerUpdates, {
    subcommandName: 'retainer-update',
    targetChannelId: config.retainerSheetsChannelId,
    targetChannelEnvVarName: 'RETAINER_SHEETS_CHANNEL_ID',
    targetChannelLabel: '#player-retainer-sheets',
    publicConfirmMessage: 'Retainer sheet uploaded.',
    logEventName: 'retainer_sheet_update_posted',
  });
  return true;
}

// ── Delete confirmation button handler ─────────────────────────────────────

export function isDeleteButton(customId: string): boolean {
  return customId === DELETE_CONFIRM_ID || customId === DELETE_CANCEL_ID;
}

export async function handleDeleteButton(
  interaction: ButtonInteraction,
  ctx: CommandContext,
): Promise<boolean> {
  if (!isDeleteButton(interaction.customId)) return false;

  if (interaction.customId === DELETE_CANCEL_ID) {
    pendingDeletes.delete(interaction.message.id);
    await interaction.update({ content: 'Delete cancelled.', components: [] });
    return true;
  }

  const characterName = pendingDeletes.get(interaction.message.id);
  pendingDeletes.delete(interaction.message.id);

  if (!characterName) {
    await interaction.update({ content: `Session expired — run \`/${config.lasombraCommandName} delete\` again.`, components: [] });
    return true;
  }

  await interaction.deferUpdate();

  const result = await ctx.adapter.deleteCharacter(characterName, {
    requesterDiscordId: interaction.user.id,
    requesterDiscordName: interaction.user.username,
  });

  if (!result.ok) {
    const hint = result.hasHistory
      ? `\nUse \`/${config.lasombraCommandName} edit\` to mark them as retired or deceased instead.`
      : '';
    await interaction.editReply({ content: `⚠️ ${result.message}${hint}`, components: [] });
    return true;
  }

  logEvent('info', 'character_deleted', { characterName, staffId: interaction.user.id });

  // Delete the current channel if its name matches the character (ticket cleanup)
  const channel = interaction.channel;
  if (
    channel &&
    channel.type === ChannelType.GuildText &&
    channel.name === normalizeChannelName(characterName)
  ) {
    try {
      await (channel as GuildChannel).delete(`Character deleted: ${characterName}`);
      // Channel is gone — no editReply possible
      return true;
    } catch (err) {
      await interaction.editReply({
        content: `✅ **${characterName}** deleted from the roster.\n⚠️ Channel delete failed: ${errorToMessage(err)}`,
        components: [],
      });
      return true;
    }
  }

  await interaction.editReply({ content: `✅ **${characterName}** deleted from the roster.`, components: [] });
  return true;
}

const RETIRED_PRUNE_CONFIRM_ID = 'lasombra:retired-prune:confirm';
const RETIRED_PRUNE_CANCEL_ID = 'lasombra:retired-prune:cancel';
const RETIRED_PRUNE_SESSION_MS = 10 * 60_000;
const ARCHIVE_FORUM_SETUP = 'Set Retired cubby archive forum to a staff-only Discord forum channel ID in Settings → Bot → Channel IDs, or set CUBBY_ARCHIVE_FORUM_ID on the bot.';
const pendingRetiredPrunes = new Map<string, { staffId: string; channelIds: string[]; expiresAt: number }>();

function retiredCategoryIdsFor(channels: Iterable<GuildBasedChannel | null>): Set<string> {
  return new Set(resolveRetiredCubbyCategoryIds(
    channels,
    configuredRetiredCubbyCategoryIds(config.cubbyRetiredCategoryId, config.cubbyRetiredCategoryIds),
  ));
}

/**
 * Channels that must never be pruned, even if they sit in a retired category:
 * an active character's cubby (by recorded channel ID or by name) or a ticket.
 * Fails closed: if the roster can't be read, nothing is pruned.
 */
async function loadPruneProtection(ctx: CommandContext): Promise<(channel: { id: string; name: string }) => string | null> {
  const roster = await ctx.adapter.getActiveRosterWithChannelIds();
  const activeIds = new Set(roster.characters.map((c) => c.ticketChannelId).filter((id): id is string => !!id));
  const activeNames = new Set(roster.characters.map((c) => normalizeChannelName(c.name)));
  return (channel) => {
    if (activeIds.has(channel.id)) return 'This is an active character\'s cubby; it will not be pruned.';
    if (activeNames.has(normalizeChannelName(channel.name))) {
      return 'An active character has this cubby\'s name; it will not be pruned.';
    }
    if (isDefaultTicketName(channel.name)) return 'This looks like a ticket, not a cubby; it will not be pruned.';
    return null;
  };
}

type AudienceRole = {
  id: string; name: string; tags?: { botId?: string | null } | null;
  permissions?: { has: (b: bigint) => boolean };
};
type AudienceMember = { roles: { cache: { has: (id: string) => boolean } }; permissions: { has: (b: bigint) => boolean } };
type AudienceForum = {
  permissionsFor: (t: unknown) => { has: (b: bigint) => boolean } | null;
  permissionOverwrites?: { cache?: Iterable<[string, { id: string; type: number; allow: { has: (b: bigint) => boolean } }]> };
};
type AudienceGuild = {
  roles?: { everyone?: unknown; cache?: Iterable<[string, AudienceRole]> };
  members?: { me?: { id: string } | null; fetch?: (options: { user: string; force: boolean }) => Promise<AudienceMember> };
};

function staffRoleIds(): Set<string> {
  return new Set([
    config.staffRoleSystemHelperId, config.staffRoleStorytellerId,
    config.staffRoleModeratorId, config.staffRoleAdministratorId,
  ].filter((id): id is string => !!id));
}

/**
 * Null when only staff can view the archive forum; otherwise who else can.
 * Checks @everyone, then every role (staff roles, Administrator roles and bot
 * roles excepted; other integration roles count as players), then member
 * overwrites (the bot and staff excepted: tester IDs, or a staff role or
 * Administrator on the member; a failed lookup counts as non-staff). A member
 * with several non-staff roles can see the forum only if one of those roles
 * can, so checking each role alone is enough.
 */
export async function archiveForumAudienceProblem(forum: AudienceForum, guild: AudienceGuild): Promise<string | null> {
  const everyone = guild.roles?.everyone as { id?: string } | undefined;
  const roles = guild.roles?.cache;
  if (!everyone || !roles) return 'Could not check who can see the archive forum.';
  const everyonePerms = forum.permissionsFor(everyone);
  if (!everyonePerms || everyonePerms.has(PermissionFlagsBits.ViewChannel)) {
    return 'The archive forum is visible to @everyone. Make it staff-only before pruning: transcripts are private.';
  }
  const staff = staffRoleIds();
  const viewers: string[] = [];
  for (const [, role] of roles) {
    if (role.id === everyone.id || staff.has(role.id) || role.tags?.botId) continue;
    if (role.permissions?.has(PermissionFlagsBits.Administrator)) continue;
    const perms = forum.permissionsFor(role);
    if (!perms) return `Could not check whether @${role.name} can see the archive forum.`;
    if (perms.has(PermissionFlagsBits.ViewChannel)) viewers.push(`@${role.name}`);
  }
  const botId = guild.members?.me?.id;
  for (const [, ow] of forum.permissionOverwrites?.cache ?? []) {
    if (ow.type !== 1 || !ow.allow.has(PermissionFlagsBits.ViewChannel)) continue;
    if (ow.id === botId || config.testerDiscordIds.has(ow.id)) continue;
    // force: a cached member could still show a staff role that was revoked.
    const member = await guild.members?.fetch?.({ user: ow.id, force: true }).catch(() => null);
    const isStaff = !!member && (
      member.permissions.has(PermissionFlagsBits.Administrator) || [...staff].some((id) => member.roles.cache.has(id))
    );
    if (!isStaff) viewers.push(`<@${ow.id}>`);
  }
  if (viewers.length > 0) {
    return `The archive forum is visible to non-staff: ${viewers.slice(0, 10).join(', ')}` +
      `${viewers.length > 10 ? ', …' : ''}. Make it staff-only before pruning: transcripts are private.`;
  }
  return null;
}

async function previewRetiredPrune(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  const target = `interaction ${interaction.id}`;
  if (!config.testerDiscordIds.has(interaction.user.id)) {
    await runDiscordStep('refuse non-staff prune', target, () =>
      interaction.reply({ content: 'This command is restricted to staff.', ephemeral: true }),
    );
    return;
  }
  const guild = interaction.guild;
  if (!guild || !liveConfig.cubbyArchiveForumId) {
    await runDiscordStep('reply with archive forum setup', target, () =>
      interaction.reply({ content: guild ? ARCHIVE_FORUM_SETUP : 'Run this command in a server.', ephemeral: true }),
    );
    return;
  }

  await runDiscordStep('defer prune preview', target, () => interaction.deferReply({ ephemeral: true }));
  const channels = await runDiscordStep('fetch guild channels', guild.id, () => guild.channels.fetch());
  const forum = channels.get(liveConfig.cubbyArchiveForumId);
  if (forum?.type !== ChannelType.GuildForum) {
    await runDiscordStep('reply with archive forum setup', target, () => interaction.editReply(ARCHIVE_FORUM_SETUP));
    return;
  }

  const audience = await archiveForumAudienceProblem(forum as never, guild as never);
  if (audience) {
    await runDiscordStep('reply to prune preview', target, () => interaction.editReply(audience));
    return;
  }
  let isProtected: Awaited<ReturnType<typeof loadPruneProtection>>;
  try {
    isProtected = await loadPruneProtection(ctx);
  } catch (err) {
    await runDiscordStep('reply to prune preview', target, () =>
      interaction.editReply(`Could not read the active roster, so nothing will be pruned: ${errorToMessage(err)}`));
    return;
  }

  const count = interaction.options.getInteger('count') ?? 5;
  const candidates = selectRetiredCubbies(
    [...channels.values()].filter((c) => !c || !isProtected(c)),
    retiredCategoryIdsFor(channels.values()),
    count,
  );
  if (!candidates.length) {
    await runDiscordStep('reply to prune preview', target, () => interaction.editReply('No retired cubbies found.'));
    return;
  }
  const replyChannelId = interaction.channel?.isThread() ? interaction.channel.parentId : interaction.channelId;
  if (candidates.some((channel) => channel.id === replyChannelId)) {
    await runDiscordStep('reply to prune preview', target, () =>
      interaction.editReply('Run this command from a channel outside the prune selection so the bot can deliver the summary.'),
    );
    return;
  }

  const lines = await Promise.all(candidates.map(async (channel) => {
    const activity = new Date(cubbyLastActivity(channel)).toISOString().slice(0, 10);
    const prefix = `#${channel.name} · ${activity}`;
    try {
      const { messages, attachments, oversized } = await previewCubbyMessages(channel);
      const capped = messages > CUBBY_MESSAGE_LIMIT ? ' · exceeds message cap' : '';
      return `${prefix} · ${messages} messages · ${attachments} attachments (${oversized} over ${ARCHIVE_FILE_LIMIT_LABEL})${capped}`;
    } catch (err) {
      return `${prefix} · Preview unavailable: ${errorToMessage(err)}`.slice(0, 187);
    }
  }));

  const row = new ActionRowBuilder<ButtonBuilder>().addComponents(
    new ButtonBuilder().setCustomId(RETIRED_PRUNE_CONFIRM_ID).setLabel('Archive and delete').setStyle(ButtonStyle.Danger),
    new ButtonBuilder().setCustomId(RETIRED_PRUNE_CANCEL_ID).setLabel('Cancel').setStyle(ButtonStyle.Secondary),
  );
  const reply = await runDiscordStep('fetch prune preview reply', target, () => interaction.fetchReply());
  const now = Date.now();
  for (const [id, pending] of pendingRetiredPrunes) {
    if (pending.expiresAt <= now) pendingRetiredPrunes.delete(id);
  }
  pendingRetiredPrunes.set(reply.id, {
    staffId: interaction.user.id,
    channelIds: candidates.map((channel) => channel.id),
    expiresAt: now + RETIRED_PRUNE_SESSION_MS,
  });
  try {
    await runDiscordStep('show prune preview', target, () => interaction.editReply({
      ...pruneReplyPayload(`Archive and delete these retired cubbies?\n\n${lines.join('\n')}`, 'preview'),
      components: [row],
    }));
  } catch (err) {
    pendingRetiredPrunes.delete(reply.id);
    throw err;
  }
}

export function isRetiredPruneButton(customId: string): boolean {
  return customId === RETIRED_PRUNE_CONFIRM_ID || customId === RETIRED_PRUNE_CANCEL_ID;
}

export async function handleRetiredPruneButton(interaction: ButtonInteraction, ctx: CommandContext): Promise<void> {
  if (!isRetiredPruneButton(interaction.customId)) return;
  const messageId = interaction.message.id;
  const target = `interaction ${interaction.id}`;
  const session = pendingRetiredPrunes.get(messageId);
  if (!config.testerDiscordIds.has(interaction.user.id) || (session && session.staffId !== interaction.user.id)) {
    await runDiscordStep('refuse prune button', target, () =>
      interaction.reply({ content: 'Only the staff member who started this preview can use these buttons.', ephemeral: true }),
    );
    return;
  }

  pendingRetiredPrunes.delete(messageId);
  if (!session || session.expiresAt <= Date.now()) {
    await runDiscordStep('expire prune preview', target, () => interaction.update({
      content: `Session expired. Run /${config.lasombraCommandName} retired-prune again.`,
      components: [],
    }));
    return;
  }
  if (interaction.customId === RETIRED_PRUNE_CANCEL_ID) {
    await runDiscordStep('cancel prune', target, () => interaction.update({ content: 'Prune cancelled.', components: [] }));
    return;
  }

  await runDiscordStep('defer prune confirmation', target, () => interaction.deferUpdate());
  const guild = interaction.guild;
  if (!guild || !liveConfig.cubbyArchiveForumId) {
    await runDiscordStep('reply with archive forum setup', target, () =>
      interaction.editReply({ content: ARCHIVE_FORUM_SETUP, components: [] }),
    );
    return;
  }
  const channels = await runDiscordStep('fetch guild channels', guild.id, () => guild.channels.fetch());
  const forum = channels.get(liveConfig.cubbyArchiveForumId);
  if (forum?.type !== ChannelType.GuildForum) {
    await runDiscordStep('reply with archive forum setup', target, () =>
      interaction.editReply({ content: ARCHIVE_FORUM_SETUP, components: [] }),
    );
    return;
  }

  const audience = await archiveForumAudienceProblem(forum as never, guild as never);
  if (audience) {
    await runDiscordStep('reply to prune confirmation', target, () => interaction.editReply({ content: audience, components: [] }));
    return;
  }
  // Checked once up front, so a roster outage stops the run before it starts...
  try {
    await loadPruneProtection(ctx);
  } catch (err) {
    await runDiscordStep('reply to prune confirmation', target, () => interaction.editReply({
      content: `Could not read the active roster, so nothing was pruned: ${errorToMessage(err)}`, components: [],
    }));
    return;
  }

  const retiredCategoryIds = retiredCategoryIdsFor(channels.values());
  const botMember = guild.members.me ?? await runDiscordStep('fetch bot member', guild.id, () => guild.members.fetchMe());

  // A durable record before anything is deleted: the interaction reply expires
  // after 15 minutes and the notify channel is optional.
  let runLog: { send: (p: { content: string; allowedMentions: { parse: [] } }) => Promise<unknown> };
  try {
    runLog = await runDiscordStep('create prune run log', describeChannel(forum), () => forum.threads.create({
      name: `Prune run ${new Date().toISOString().slice(0, 16).replace('T', ' ')} by ${interaction.user.tag}`.slice(0, 100),
      message: { content: `Pruning ${session.channelIds.length} retired cubbies. Results follow.`, allowedMentions: { parse: [] } },
    }));
  } catch (err) {
    await runDiscordStep('reply to prune confirmation', target, () => interaction.editReply({
      content: `Could not start a run log in the archive forum, so nothing was pruned: ${errorToMessage(err)}`, components: [],
    }));
    return;
  }

  const lines: string[] = [];
  const record = async (line: string) => {
    lines.push(line);
    await runLog.send({ content: line.slice(0, 2000), allowedMentions: { parse: [] } }).catch((err: unknown) =>
      logEvent('warn', 'retired_cubby_prune_log_failed', { error: errorToMessage(err) }));
  };
  for (const channelId of session.channelIds) {
    const channel = channels.get(channelId);
    if (channel?.type !== ChannelType.GuildText) {
      const error = 'Channel is unavailable.';
      logEvent('warn', 'retired_cubby_prune_failed', { channelId, channelName: channel?.name ?? null, error });
      await record(`Channel ${channelId}: ${error}`);
      continue;
    }
    await record(await pruneRetiredCubby({
      channel, forum, staff: interaction.user, retiredCategoryIds, botMember,
      // ...and both the archive's audience and the roster are re-read before
      // each archive and again just before each delete, so a forum made public
      // or a character reactivated mid-run stops it. A failed read throws, and
      // the cubby is kept.
      protectedReason: async (target) => {
        const freshForum = await guild.channels.fetch(forum.id, { force: true });
        if (freshForum?.type !== ChannelType.GuildForum) return 'The archive forum is unavailable.';
        await guild.roles.fetch();
        const audienceNow = await archiveForumAudienceProblem(freshForum as never, guild as never);
        if (audienceNow) return audienceNow;
        return (await loadPruneProtection(ctx))(target);
      },
    }));
  }

  const summary = pruneReplyPayload(`Retired cubby prune\n\n${lines.join('\n')}`, 'summary');
  try {
    await runDiscordStep('reply with prune summary', target, () => interaction.editReply({ ...summary, components: [] }));
  } finally {
    if (config.retirementNotifyChannelId) {
      try {
        const channel = await runDiscordStep('fetch retirement notification channel', config.retirementNotifyChannelId, () =>
          guild.channels.fetch(config.retirementNotifyChannelId),
        );
        if (!channel?.isSendable()) throw new Error('Retirement notification channel is unavailable or cannot receive messages.');
        await runDiscordStep('post prune summary', channel.id, () => channel.send(summary));
      } catch (err) {
        logEvent('warn', 'retired_cubby_prune_summary_failed', { error: errorToMessage(err) });
      }
    }
  }
}
