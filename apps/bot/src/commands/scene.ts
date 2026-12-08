/**
 * /scene request — queue a player's ask for a scene with an SPC. Posts to the
 * configured ST channel with Claim/Reject buttons; Claim/Reject are role-gated
 * to Storytellers (and other staff roles) and notify the requester's cubby
 * channel with the outcome.
 *
 * /scene start, /scene end — staff only. Record the scene running in this
 * channel or thread against one or more plots (roles named "Plot: ..."). The
 * bot's own public message is the start or end marker; nothing is tracked in
 * between.
 * Discord permissions attach to the top-level command, and /scene request must
 * stay open to players, so these two are gated by the role check in code.
 */
import {
  ActionRowBuilder,
  AutocompleteInteraction,
  ButtonBuilder,
  ButtonInteraction,
  ButtonStyle,
  ChatInputCommandInteraction,
  EmbedBuilder,
  ModalBuilder,
  ModalSubmitInteraction,
  SlashCommandBuilder,
  TextInputBuilder,
  TextInputStyle,
  type TextChannel,
} from 'discord.js';
import type { BotClient, CommandContext } from '../discord';
import { config } from '../config';
import { liveConfig } from '../liveConfig';
import { errorToMessage, logEvent } from '../logger';
import { resolveOwnedCharacter } from '../services/characterOwnership';
import { memberIsStaff, type RoleCheckableMember } from '../services/roleGate';
import type { SceneRequestDetails } from '../services/adapter';
import {
  SCENE_MESSAGE_CAP,
  canReadHistory,
  countParticipants,
  isPlotRoleName,
  plotPrefix,
  readSceneMessages,
  respondWithPlotRoles,
  type SceneChannel,
} from '../services/plotScenes';

const CLAIM_PREFIX = 'SCENE_CLAIM:';
const REJECT_PREFIX = 'SCENE_REJECT:';
const REJECT_MODAL_PREFIX = 'SCENE_REJECT_MODAL:';

export const name = 'scene';

export const data = new SlashCommandBuilder()
  .setName('scene')
  .setDescription('Request a scene with an SPC, or (staff) record a plot scene.')
  .addSubcommand((s) =>
    s
      .setName('request')
      .setDescription('Ask an ST to run a scene with an SPC.')
      .addStringOption((o) =>
        o.setName('spc').setDescription('Which SPC do you want a scene with?').setRequired(true).setMaxLength(200),
      )
      .addStringOption((o) =>
        o.setName('night').setDescription('Which night is this for?').setRequired(true).setAutocomplete(true),
      )
      .addStringOption((o) =>
        o
          .setName('justification')
          .setDescription('Why does this scene need to happen?')
          .setRequired(true)
          .setMaxLength(500),
      )
      .addStringOption((o) =>
        o
          .setName('character')
          .setDescription('Your character (only needed if you have multiple)')
          .setRequired(false)
          .setAutocomplete(true),
      ),
  )
  .addSubcommand((s) =>
    s
      .setName('start')
      .setDescription('Staff: start recording a plot scene in this channel or thread.')
      .addStringOption((o) =>
        o.setName('plot').setDescription('The plot this scene belongs to').setRequired(true).setAutocomplete(true),
      )
      .addStringOption((o) =>
        o.setName('plot2').setDescription('A second plot, if the scene belongs to two').setAutocomplete(true),
      )
      .addStringOption((o) => o.setName('plot3').setDescription('A third plot').setAutocomplete(true)),
  )
  .addSubcommand((s) =>
    s.setName('end').setDescription('Staff: close the plot scene running in this channel or thread.'),
  );

const PLOT_OPTIONS = ['plot', 'plot2', 'plot3'];
const NO_MENTIONS = { parse: [] as never[] };
const NEEDS_HISTORY = 'I need the Read Message History permission here.';

function isStoryteller(interaction: { member: RoleCheckableMember }): boolean {
  return memberIsStaff(interaction.member, config);
}

function statusColor(status: string): number {
  if (status === 'claimed') return 0x2ecc71;
  if (status === 'rejected') return 0xe74c3c;
  return 0x8b1a1a;
}

function buildSceneRequestEmbed(req: SceneRequestDetails): EmbedBuilder {
  const embed = new EmbedBuilder()
    .setTitle('🎭 Scene Request')
    .setColor(statusColor(req.status))
    .addFields(
      { name: 'Character', value: req.requester_character_name, inline: true },
      { name: 'SPC', value: req.spc_name, inline: true },
      { name: 'Night', value: req.play_period || '—', inline: true },
      { name: 'Justification', value: req.justification || '—', inline: false },
    )
    .setFooter({ text: `Scene Request #${req.id}` });

  if (req.status === 'claimed') {
    embed.addFields({ name: 'Claimed by', value: req.claimed_by_name || 'an ST', inline: false });
  } else if (req.status === 'rejected') {
    embed.addFields({ name: 'Rejected by', value: req.claimed_by_name || 'an ST', inline: true });
    if (req.rejected_reason) {
      embed.addFields({ name: 'Reason', value: req.rejected_reason, inline: false });
    }
  }

  return embed;
}

function buildButtonRow(req: SceneRequestDetails): ActionRowBuilder<ButtonBuilder>[] {
  if (req.status !== 'pending') return [];
  return [
    new ActionRowBuilder<ButtonBuilder>().addComponents(
      new ButtonBuilder().setCustomId(`${CLAIM_PREFIX}${req.id}`).setLabel('Claim').setStyle(ButtonStyle.Success),
      new ButtonBuilder().setCustomId(`${REJECT_PREFIX}${req.id}`).setLabel('Reject').setStyle(ButtonStyle.Danger),
    ),
  ];
}

function describeCurrentState(req: SceneRequestDetails): string {
  if (req.status === 'claimed') return `already claimed by ${req.claimed_by_name || 'another ST'}.`;
  if (req.status === 'rejected') return `already rejected by ${req.claimed_by_name || 'another ST'}.`;
  return 'already resolved.';
}

async function updateQueueMessage(client: BotClient, req: SceneRequestDetails): Promise<void> {
  if (!req.queue_channel_id || !req.queue_message_id) return;
  try {
    const channel = await client.channels.fetch(req.queue_channel_id).catch(() => null);
    if (!channel || !channel.isTextBased() || !('messages' in channel)) return;
    const message = await channel.messages.fetch(req.queue_message_id).catch(() => null);
    if (!message) return;
    await message.edit({ embeds: [buildSceneRequestEmbed(req)], components: buildButtonRow(req) });
  } catch (err) {
    logEvent('warn', 'scene_request_queue_message_update_failed', { error: errorToMessage(err), requestId: req.id });
  }
}

async function notifyRequester(
  client: BotClient,
  ctx: CommandContext,
  req: SceneRequestDetails,
  message: string,
): Promise<void> {
  try {
    const roster = await ctx.adapter.getActiveRosterWithChannelIds();
    const match = roster.characters.find((c) => c.name.toLowerCase() === req.requester_character_name.toLowerCase());
    const channelId = match?.ticketChannelId;
    if (!channelId) return;
    const channel = await client.channels.fetch(channelId).catch(() => null);
    if (!channel || !channel.isTextBased() || !('send' in channel)) return;
    const mention = req.requester_discord_id ? `<@${req.requester_discord_id}>` : '';
    await (channel as TextChannel).send({
      content: [mention, message].filter(Boolean).join(' '),
      allowedMentions: req.requester_discord_id ? { users: [req.requester_discord_id] } : { parse: [] },
    });
  } catch (err) {
    logEvent('warn', 'scene_request_notify_failed', { error: errorToMessage(err), requestId: req.id });
  }
}

async function fetchSceneRequestChannel(interaction: ChatInputCommandInteraction): Promise<TextChannel | null> {
  // liveConfig is already fully resolved (env default, DB override, or explicit
  // blank-to-disable) by index.ts's boot-time seed and ConfigSyncWorker — do not
  // re-apply the env fallback here, or a staff-set blank override (documented in
  // Settings as "leave blank to disable the command") would be silently ignored.
  const channelId = liveConfig.correspondenceSceneRequestChannelId;
  if (!channelId) return null;
  const fetched = await interaction.client.channels.fetch(channelId).catch(() => null);
  if (!fetched || !fetched.isTextBased() || !('send' in fetched)) return null;
  return fetched as TextChannel;
}

export async function autocomplete(interaction: AutocompleteInteraction, ctx: CommandContext): Promise<void> {
  const focused = interaction.options.getFocused(true);
  const query = focused.value.toLowerCase();

  if (PLOT_OPTIONS.includes(focused.name)) {
    if (!isStoryteller(interaction)) {
      await interaction.respond([]);
      return;
    }
    await respondWithPlotRoles(interaction).catch(() => interaction.respond([]));
    return;
  }

  if (focused.name === 'character') {
    try {
      const roster = await ctx.adapter.getActiveRosterWithIds();
      const names = roster.characters.filter((c) => c.discordId === interaction.user.id).map((c) => c.name);
      const choices = names
        .filter((n) => query === '' || n.toLowerCase().includes(query))
        .slice(0, 25)
        .map((n) => ({ name: n, value: n }));
      await interaction.respond(choices);
    } catch {
      await interaction.respond([]);
    }
    return;
  }

  if (focused.name === 'night') {
    try {
      const periods = await ctx.adapter.getRecentPeriods(25);
      const choices = periods
        .filter((p) => query === '' || p.label.toLowerCase().includes(query))
        .slice(0, 25)
        .map((p) => ({ name: p.label, value: p.label }));
      await interaction.respond(choices);
    } catch {
      await interaction.respond([]);
    }
    return;
  }

  await interaction.respond([]);
}

export async function execute(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  const sub = interaction.options.getSubcommand();
  if (sub === 'request') {
    await handleRequest(interaction, ctx);
  } else if (sub === 'start') {
    await handleStart(interaction, ctx);
  } else if (sub === 'end') {
    await handleEnd(interaction, ctx);
  }
}

function roleMentions(roleIds: string[]): string {
  return roleIds.map((id) => `<@&${id}>`).join(', ');
}

/** Remove the public marker and tell only the invoker, for outcomes that changed nothing. */
async function retractMarker(interaction: ChatInputCommandInteraction, message: string): Promise<void> {
  await interaction.deleteReply().catch(() => undefined);
  await interaction.followUp({ content: message, ephemeral: true });
}

async function handleStart(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  if (!isStoryteller(interaction)) {
    await interaction.reply({ content: 'Storytellers only.', ephemeral: true });
    return;
  }
  const { guild, channel } = interaction;
  if (!guild || !channel || !('messages' in channel)) {
    await interaction.reply({ content: 'Scenes can only be started in a server channel or thread.', ephemeral: true });
    return;
  }

  // Autocomplete values can be typed by hand, so the prefix is checked again
  // here: only a plot role may be recorded, never an arbitrary role.
  const roleIds = [...new Set(PLOT_OPTIONS.map((key) => interaction.options.getString(key)).filter(Boolean))] as string[];
  const plots: Array<{ roleId: string; name: string }> = [];
  for (const roleId of roleIds) {
    const role = guild.roles.cache.get(roleId);
    if (!role || !isPlotRoleName(role.name)) {
      await interaction.reply({
        content: `Pick a plot from the list. Plots are roles whose names start with "${plotPrefix()}".`,
        ephemeral: true,
      });
      return;
    }
    plots.push({ roleId: role.id, name: role.name });
  }

  // A thread scene starts at the thread's first message, which takes history to find.
  if (channel.isThread() && !canReadHistory(channel as unknown as SceneChannel)) {
    await interaction.reply({ content: `⚠️ ${NEEDS_HISTORY} Nothing was recorded.`, ephemeral: true });
    return;
  }

  const mentions = roleMentions(plots.map((p) => p.roleId));
  await interaction.reply({ content: `🎬 Opening a scene — ${mentions}…`, allowedMentions: NO_MENTIONS });
  const marker = await interaction.fetchReply();

  // In a thread the scene is the whole thread, wherever the command was run.
  // The start marks the boundary for every later history read, so a thread
  // whose first message cannot be read is left unrecorded rather than opened
  // at the marker: a start that omits the earlier posts would survive retries,
  // which only merge plots into the open scene.
  let startMessageId = marker.id;
  if (channel.isThread()) {
    let oldest;
    try {
      oldest = await channel.messages.fetch({ after: '0', limit: 1 });
    } catch (err) {
      logEvent('warn', 'plot_scene_thread_start_read_failed', { error: errorToMessage(err), channelId: channel.id });
      await retractMarker(interaction, "Could not read this thread's first message, so nothing was recorded. Try again.");
      return;
    }
    const first = oldest.first();
    if (!first) {
      await retractMarker(interaction, "Could not read this thread's first message, so nothing was recorded. Try again.");
      return;
    }
    startMessageId = first.id;
  }

  const result = await ctx.adapter.startPlotScene(
    { requesterDiscordId: interaction.user.id, requesterDiscordName: interaction.user.username },
    { guildId: guild.id, channelId: channel.id, startMessageId, plots },
  );
  if (!result.ok || !result.scene) {
    await interaction.editReply({
      content: `⚠️ Could not record this scene: ${result.message} Nothing was recorded.`,
      allowedMentions: NO_MENTIONS,
    });
    return;
  }

  if (result.created) {
    await interaction.editReply({ content: `🎬 **Scene opened** — ${mentions}`, allowedMentions: NO_MENTIONS });
    return;
  }
  const added = plots.filter((p) => result.addedPlots?.includes(p.name));
  if (added.length > 0) {
    await interaction.editReply({
      content: `🎬 **Added to this scene** — ${roleMentions(added.map((p) => p.roleId))}`,
      allowedMentions: NO_MENTIONS,
    });
    return;
  }
  const current = result.scene.plots.map((p) => p.name).join(', ');
  await retractMarker(interaction, `A scene is already open here under ${current}. Use \`/scene end\` when it wraps.`);
}

async function handleEnd(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  if (!isStoryteller(interaction)) {
    await interaction.reply({ content: 'Storytellers only.', ephemeral: true });
    return;
  }
  const { channel } = interaction;
  if (!interaction.guild || !channel || !('messages' in channel)) {
    await interaction.reply({ content: 'Scenes can only be ended in a server channel or thread.', ephemeral: true });
    return;
  }

  // Acknowledge privately first. A public defer would create the end marker, and
  // so fix its ID, before we know which scene it is meant to end.
  await interaction.deferReply({ ephemeral: true });
  const tellInvoker = (content: string) => interaction.editReply({ content, allowedMentions: NO_MENTIONS });

  let scene;
  try {
    scene = await ctx.adapter.getOpenPlotScene(channel.id);
  } catch (err) {
    await tellInvoker(`⚠️ Could not reach the tracker (${errorToMessage(err)}). The scene is still open.`);
    return;
  }
  if (!scene) {
    await tellInvoker('No scene is open in this channel.');
    return;
  }
  if (!canReadHistory(channel as unknown as SceneChannel)) {
    await tellInvoker(`⚠️ ${NEEDS_HISTORY} The scene is still open.`);
    return;
  }

  // Resolve the deferred reply before following up, or Discord turns the first
  // follow-up into that private reply instead of a new public message.
  await tellInvoker('Closing the scene…');
  const marker = await interaction.followUp({ content: '🎬 Wrapping the scene…', allowedMentions: NO_MENTIONS });
  const editMarker = (content: string) =>
    interaction.editReply({ message: marker.id, content, allowedMentions: NO_MENTIONS });
  const stillOpen = async (reason: string) => {
    await editMarker(`⚠️ ${reason} The scene is still open.`);
    await interaction.deleteReply().catch(() => undefined);
  };

  let read;
  try {
    read = await readSceneMessages(channel as unknown as SceneChannel, scene.start_message_id, marker.id);
  } catch (err) {
    logEvent('warn', 'plot_scene_history_read_failed', { error: errorToMessage(err), sceneId: scene.id });
    await stillOpen("Could not read this channel's history.");
    return;
  }

  const participants = countParticipants(read.messages);
  const result = await ctx.adapter.endPlotScene(
    { requesterDiscordId: interaction.user.id, requesterDiscordName: interaction.user.username },
    { sceneId: scene.id, channelId: channel.id, endMessageId: marker.id, truncated: read.truncated, participants },
  );
  if (!result.ok) {
    if (result.notOpen || result.stale) {
      await interaction.deleteReply(marker.id).catch(() => undefined);
      await tellInvoker(
        result.stale
          ? 'That scene was already closed, and a new one has started here since.'
          : 'No scene is open in this channel.',
      );
    } else {
      await stillOpen(`Could not close the scene: ${result.message}`);
    }
    return;
  }

  const count = participants.length;
  await editMarker(
    `🎬 **Scene closed** — ${roleMentions(scene.plots.map((p) => p.role_id))} · ${count} participant${count === 1 ? '' : 's'}`,
  );
  await interaction.deleteReply().catch(() => undefined);
  if (read.truncated) {
    await interaction.followUp({
      content: `This scene ran past ${SCENE_MESSAGE_CAP} messages, so the participant list may be incomplete.`,
      ephemeral: true,
    });
  }
}

async function handleRequest(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  if (!liveConfig.correspondenceSceneRequestChannelId) {
    await interaction.reply({
      content:
        'The scene request channel is not configured yet — ask a staff member to set `CORRESPONDENCE_SCENE_REQUEST_CHANNEL_ID`.',
      ephemeral: true,
    });
    return;
  }

  const requestedCharacter = interaction.options.getString('character');
  const ownership = await resolveOwnedCharacter(ctx.adapter, interaction.user.id, requestedCharacter);
  if (!ownership.ok) {
    await interaction.reply({ content: ownership.errorMessage, ephemeral: true });
    return;
  }

  const spcName = interaction.options.getString('spc', true).trim();
  const night = interaction.options.getString('night', true).trim();
  const justification = interaction.options.getString('justification', true).trim();

  await interaction.deferReply({ ephemeral: true });

  const result = await ctx.adapter.createSceneRequest(
    { requesterDiscordId: interaction.user.id, requesterDiscordName: interaction.user.username },
    { characterName: ownership.characterName, spcName, playPeriod: night, justification },
  );
  if (!result.ok || !result.request) {
    await interaction.editReply(`Could not queue the scene request: ${result.message}`);
    return;
  }

  const channel = await fetchSceneRequestChannel(interaction);
  if (!channel) {
    await interaction.editReply(
      'Scene request recorded, but the queue channel could not be found — ask staff to check the configured channel ID.',
    );
    return;
  }

  const req = result.request;
  const staffRoleId = config.staffRoleStorytellerId;
  try {
    const message = await channel.send({
      content: staffRoleId ? `<@&${staffRoleId}>` : undefined,
      embeds: [buildSceneRequestEmbed(req)],
      components: buildButtonRow(req),
      allowedMentions: staffRoleId ? { roles: [staffRoleId] } : { parse: [] },
    });
    await ctx.adapter.setSceneRequestQueueMessage(req.id, channel.id, message.id);
  } catch (err) {
    await interaction.editReply(`Scene request recorded, but could not post to the channel: ${errorToMessage(err)}`);
    return;
  }

  await interaction.editReply(`Scene request #${req.id} queued — an ST will claim or respond soon.`);
}

export function isSceneRequestButton(customId: string): boolean {
  return customId.startsWith(CLAIM_PREFIX) || customId.startsWith(REJECT_PREFIX);
}

export async function handleSceneRequestButton(interaction: ButtonInteraction, ctx: CommandContext): Promise<void> {
  const customId = interaction.customId;
  const isClaim = customId.startsWith(CLAIM_PREFIX);
  const idRaw = customId.slice(isClaim ? CLAIM_PREFIX.length : REJECT_PREFIX.length);
  const id = Number(idRaw);
  if (!Number.isInteger(id) || id <= 0) {
    await interaction.reply({ content: 'This scene request button has expired.', ephemeral: true });
    return;
  }

  if (!isStoryteller(interaction)) {
    await interaction.reply({ content: 'Storytellers only.', ephemeral: true });
    return;
  }

  if (isClaim) {
    await handleClaim(interaction, ctx, id);
  } else {
    await showRejectModal(interaction, id);
  }
}

async function handleClaim(interaction: ButtonInteraction, ctx: CommandContext, id: number): Promise<void> {
  await interaction.deferReply({ ephemeral: true });

  const result = await ctx.adapter.claimSceneRequest(id, {
    requesterDiscordId: interaction.user.id,
    requesterDiscordName: interaction.user.username,
  });

  if (!result.ok) {
    if (result.request) await updateQueueMessage(interaction.client as BotClient, result.request);
    const label = result.request ? describeCurrentState(result.request) : result.message;
    await interaction.editReply(`Could not claim: ${label}`);
    return;
  }

  const req = result.request!;
  await updateQueueMessage(interaction.client as BotClient, req);
  await interaction.editReply(`You claimed scene request #${req.id} (${req.spc_name}).`);
  await notifyRequester(
    interaction.client as BotClient,
    ctx,
    req,
    `Your scene request with **${req.spc_name}** was claimed by **${req.claimed_by_name}**.`,
  );
}

async function showRejectModal(interaction: ButtonInteraction, id: number): Promise<void> {
  const modal = new ModalBuilder().setCustomId(`${REJECT_MODAL_PREFIX}${id}`).setTitle('Reject Scene Request');
  const reasonInput = new TextInputBuilder()
    .setCustomId('reason')
    .setLabel('Reason (optional)')
    .setStyle(TextInputStyle.Paragraph)
    .setMaxLength(500)
    .setRequired(false);
  modal.addComponents(new ActionRowBuilder<TextInputBuilder>().addComponents(reasonInput));
  await interaction.showModal(modal);
}

export async function handleSceneRequestRejectModal(
  interaction: ModalSubmitInteraction,
  ctx: CommandContext,
): Promise<boolean> {
  if (!interaction.customId.startsWith(REJECT_MODAL_PREFIX)) {
    return false;
  }

  const id = Number(interaction.customId.slice(REJECT_MODAL_PREFIX.length));
  if (!Number.isInteger(id) || id <= 0) {
    await interaction.reply({ content: 'This scene request is no longer valid.', ephemeral: true });
    return true;
  }

  if (!isStoryteller(interaction)) {
    await interaction.reply({ content: 'Storytellers only.', ephemeral: true });
    return true;
  }

  await interaction.deferReply({ ephemeral: true });
  const reason = interaction.fields.getTextInputValue('reason').trim();

  const result = await ctx.adapter.rejectSceneRequest(
    id,
    { requesterDiscordId: interaction.user.id, requesterDiscordName: interaction.user.username },
    reason,
  );

  if (!result.ok) {
    if (result.request) await updateQueueMessage(interaction.client as BotClient, result.request);
    const label = result.request ? describeCurrentState(result.request) : result.message;
    await interaction.editReply(`Could not reject: ${label}`);
    return true;
  }

  const req = result.request!;
  await updateQueueMessage(interaction.client as BotClient, req);
  await interaction.editReply('Scene request rejected.');
  await notifyRequester(
    interaction.client as BotClient,
    ctx,
    req,
    `Your scene request with **${req.spc_name}** was declined${reason ? `: ${reason}` : '.'}`,
  );
  return true;
}
