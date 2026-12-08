/**
 * /plot — staff only. Read side of plot scene tracking (see /scene start):
 *   list      plots and how many scenes each has
 *   timeline  a plot's scenes in order, with jump links and participants
 *   export    write a plot's scenes, with their text, to its wiki page
 *
 * A plot is a Discord role named with the configured prefix. Scenes live in the
 * web app; message text is read from Discord here, at export time.
 */
import {
  AutocompleteInteraction,
  ChatInputCommandInteraction,
  EmbedBuilder,
  SlashCommandBuilder,
  type SlashCommandStringOption,
} from 'discord.js';
import type { CommandContext } from '../discord';
import { config } from '../config';
import { errorToMessage, logEvent } from '../logger';
import type { PlotSceneDetails } from '../services/adapter';
import {
  chunkLines,
  parseUtc,
  plotDisplayName,
  plotPrefix,
  plotRolesIn,
  readSceneMessages,
  renderPlotExport,
  respondWithPlotRoles,
  type ExportScene,
  type PlotRole,
  type SceneChannel,
} from '../services/plotScenes';
import { memberIsStaff } from '../services/roleGate';

export const name = 'plot';

const EMBED_DESCRIPTION_LIMIT = 4096;
const EMBED_COLOR = 0x8b1a1a;
const AUTOCOMPLETE_WEB_BUDGET_MS = 1500;
const MAX_NAMES_SHOWN = 8;

const plotOption = (description: string) => (o: SlashCommandStringOption) =>
  o.setName('plot').setDescription(description).setRequired(true).setAutocomplete(true);

export const data = new SlashCommandBuilder()
  .setName('plot')
  .setDescription('Staff: plots and the scenes recorded under them.')
  .addSubcommand((s) => s.setName('list').setDescription('Every plot and how many scenes it has.'))
  .addSubcommand((s) =>
    s
      .setName('timeline')
      .setDescription("A plot's scenes in order, with jump links and participants.")
      .addStringOption(plotOption('Which plot')),
  )
  .addSubcommand((s) =>
    s
      .setName('export')
      .setDescription("Write a plot's scenes, with their text, to its wiki page.")
      .addStringOption(plotOption('Which plot')),
  );

export async function autocomplete(interaction: AutocompleteInteraction, ctx: CommandContext): Promise<void> {
  if (!memberIsStaff(interaction.member, config)) {
    await interaction.respond([]);
    return;
  }
  // Plots whose role has been deleted still have scenes worth reading, so offer
  // them too -- but never let a slow web app cost the 3 seconds Discord allows.
  const recorded = await Promise.race([
    ctx.adapter.listPlots().then((plots): PlotRole[] => plots.map((p) => ({ id: p.role_id, name: p.name }))),
    new Promise<PlotRole[]>((resolve) => setTimeout(() => resolve([]), AUTOCOMPLETE_WEB_BUDGET_MS)),
  ]).catch((): PlotRole[] => []);
  await respondWithPlotRoles(interaction, recorded).catch(() => interaction.respond([]));
}

export async function execute(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  if (!memberIsStaff(interaction.member, config)) {
    await interaction.reply({ content: 'Storytellers only.', ephemeral: true });
    return;
  }
  const sub = interaction.options.getSubcommand();
  await interaction.deferReply({ ephemeral: true });
  try {
    if (sub === 'list') await handleList(interaction, ctx);
    else if (sub === 'timeline') await handleTimeline(interaction, ctx);
    else if (sub === 'export') await handleExport(interaction, ctx);
  } catch (err) {
    logEvent('warn', 'plot_command_failed', { sub, error: errorToMessage(err) });
    await interaction.editReply(`Could not complete \`/plot ${sub}\`: ${errorToMessage(err)}`);
  }
}

function plural(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? '' : 's'}`;
}

/** Send lines as embeds, splitting across messages when they outgrow one. */
async function replyInEmbeds(interaction: ChatInputCommandInteraction, title: string, lines: string[]): Promise<void> {
  const chunks = chunkLines(lines, EMBED_DESCRIPTION_LIMIT);
  for (const [index, chunk] of chunks.entries()) {
    const embed = new EmbedBuilder()
      .setColor(EMBED_COLOR)
      .setTitle(chunks.length > 1 ? `${title} (${index + 1}/${chunks.length})` : title)
      .setDescription(chunk);
    if (index === 0) await interaction.editReply({ embeds: [embed] });
    else await interaction.followUp({ embeds: [embed], ephemeral: true });
  }
}

async function handleList(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  const roles = plotRolesIn(interaction.guild);
  const recorded = await ctx.adapter.listPlots();
  const counts = new Map(recorded.map((p) => [p.role_id, p]));
  const liveIds = new Set(roles.map((r) => r.id));

  const describe = (total: number, open: number) => `${plural(total, 'scene')}${open ? ` (${open} open)` : ''}`;
  const lines = roles.map((role) => {
    const plot = counts.get(role.id);
    return `<@&${role.id}> — ${describe(plot?.scene_count ?? 0, plot?.open_scene_count ?? 0)}`;
  });
  const orphans = recorded.filter((p) => !liveIds.has(p.role_id));
  if (orphans.length > 0) {
    lines.push('', '**Role deleted**');
    for (const plot of orphans) lines.push(`${plot.name} — ${describe(plot.scene_count, plot.open_scene_count)}`);
  }

  if (lines.length === 0) {
    await interaction.editReply(
      `No plots yet. Create a role whose name starts with "${plotPrefix()}" and start a scene under it with \`/scene start\`.`,
    );
    return;
  }
  await replyInEmbeds(interaction, 'Plots', lines);
}

function sceneLines(scene: PlotSceneDetails, index: number): string[] {
  const opened = parseUtc(scene.opened_at);
  const when = opened ? `<t:${Math.floor(opened.getTime() / 1000)}:D>` : 'date unknown';
  const status = scene.status === 'open' ? '🟢 open' : 'closed';
  const jump = scene.start_url ? ` · [jump](${scene.start_url})` : '';
  const lines = [`**${index + 1}.** ${when} · <#${scene.channel_id}> · ${status}${jump}`];

  if (scene.status === 'closed') {
    const names = scene.participants.map((p) => p.display_name || `<@${p.discord_id}>`);
    const shown = names.slice(0, MAX_NAMES_SHOWN).join(', ');
    const more = names.length > MAX_NAMES_SHOWN ? ` +${names.length - MAX_NAMES_SHOWN} more` : '';
    const partial = scene.participants_truncated ? ' (may be incomplete)' : '';
    lines.push(names.length ? `-# ${shown}${more}${partial}` : '-# No participants recorded');
  }
  return lines;
}

async function handleTimeline(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  const roleId = interaction.options.getString('plot', true);
  const { plot, scenes } = await ctx.adapter.getPlotScenes(roleId);
  const roleName = interaction.guild?.roles.cache.get(roleId)?.name ?? plot?.name;
  if (!roleName) {
    await interaction.editReply('Pick a plot from the list.');
    return;
  }
  if (scenes.length === 0) {
    await interaction.editReply(`**${roleName}** has no scenes yet. Start one with \`/scene start\`.`);
    return;
  }
  await replyInEmbeds(interaction, roleName, scenes.flatMap(sceneLines));
}

async function handleExport(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  const roleId = interaction.options.getString('plot', true);
  const { plot, scenes } = await ctx.adapter.getPlotScenes(roleId);
  const roleName = interaction.guild?.roles.cache.get(roleId)?.name ?? plot?.name;
  if (!roleName || scenes.length === 0) {
    await interaction.editReply(
      roleName ? `**${roleName}** has no scenes to export yet.` : 'Pick a plot from the list.',
    );
    return;
  }

  const exported: ExportScene[] = [];
  for (const [index, scene] of scenes.entries()) {
    await interaction.editReply(`Reading scene ${index + 1} of ${scenes.length}…`);
    const channel = await interaction.client.channels.fetch(scene.channel_id).catch(() => null);
    if (!channel || !('messages' in channel)) {
      exported.push({ scene, channelName: null, messages: null, truncated: false });
      continue;
    }
    const channelName = 'name' in channel ? channel.name : null;
    try {
      const read = await readSceneMessages(channel as unknown as SceneChannel, scene.start_message_id, scene.end_message_id);
      exported.push({ scene, channelName, messages: read.messages, truncated: read.truncated });
    } catch (err) {
      logEvent('warn', 'plot_export_scene_read_failed', { sceneId: scene.id, error: errorToMessage(err) });
      exported.push({ scene, channelName, messages: null, truncated: false });
    }
  }

  const result = await ctx.adapter.exportPlot(
    roleId,
    { requesterDiscordId: interaction.user.id, requesterDiscordName: interaction.user.username },
    { title: plotDisplayName(roleName), bodyMarkdown: renderPlotExport(exported) },
  );

  const link = result.slug ? `${config.webAppBaseUrl.replace(/\/+$/, '')}/wiki/${result.slug}` : null;
  if (result.locked) {
    await interaction.editReply(
      `The wiki page for **${roleName}** is locked, so it was not changed. Unlock it to export again.${link ? `\n${link}` : ''}`,
    );
    return;
  }
  if (!result.ok) {
    await interaction.editReply(`Could not export **${roleName}**: ${result.message}`);
    return;
  }

  const unreadable = exported.filter((e) => e.messages === null).length;
  const note = unreadable ? `\n${plural(unreadable, 'scene')} could not be read and ${unreadable === 1 ? 'is' : 'are'} listed without text.` : '';
  const outcome =
    result.status === 'created'
      ? 'Created a **draft** wiki page; publish it from the wiki when it is ready.'
      : `Updated the wiki page (status: ${result.pageStatus}).`;
  await interaction.editReply(`**${roleName}** — ${plural(scenes.length, 'scene')} exported. ${outcome}\n${link}${note}`);
}
