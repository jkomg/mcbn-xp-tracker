import {
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  ChannelType,
  GuildChannel,
  OverwriteType,
  StringSelectMenuBuilder,
  type ButtonInteraction,
  type ChatInputCommandInteraction,
  type StringSelectMenuInteraction,
  type TextChannel,
} from 'discord.js';
import type { CommandContext } from './discord';
import { config } from './config';
import { errorToMessage, logEvent } from './logger';
import { isCubbyCategoryName } from './services/cubbyChannels';
import {
  CHARACTER_TYPES,
  CONSENT_LEVELS,
  CONSENT_LEVEL_2_RULE,
  KINDRED_CLANS,
  SECTS,
  approvalRoleNames,
  findCharacterType,
  findConsentLevel,
} from './characterOnboarding';

// ── Constants ──────────────────────────────────────────────────────────────

const WELCOME_CHANNEL_CHILDREN_OF_THE_NIGHT = '1168655581486252042'; // #children-of-the-night
const WELCOME_CHANNEL_STANDARD_ROLLS         = '1170108585146056744'; // #standard-rolls
const WELCOME_CHANNEL_THE_BASICS             = '1458780176476405760'; // #the-basics
const WELCOME_CHANNEL_HOUSE_RULES            = '1458869902638190663'; // #house-rules
const WELCOME_CHANNEL_LOOKING_FOR_RP         = '1225527235574759454'; // #looking-for-rp
const WELCOME_CHANNEL_RUMORS                 = '1170107198748237885'; // #rumors

function ch(id: string): string {
  return id ? `<#${id}>` : '*(channel TBD)*';
}

function welcomeMessage(playerMention: string, characterName: string): string {
  const baseUrl = config.playerWebUrl.replace(/\/+$/, '');
  const dashboardUrl = `${baseUrl}/${encodeURIComponent(characterName)}`;
  return [
    `✅ Attributes`,
    `✅ Skills`,
    `✅ Predator Type`,
    `✅ Disciplines`,
    `✅ Character Thresholds (Health, Humanity, Willpower and Blood Potency)`,
    `✅ : Merits/Flaws`,
    `✅ : Convictions & Tenets`,
    `✅ : XP Spend`,
    `✅ : Backstory`,
    ``,
    `Character Approved`,
    `Welcome to Music City, ${playerMention}!`,
    ``,
    `You can view your character on the player dashboard here:`,
    dashboardUrl,
    ``,
    `If you want you can create your character profile in:`,
    ch(WELCOME_CHANNEL_CHILDREN_OF_THE_NIGHT),
    ``,
    `And you can put your character in Realm of Darkness now:`,
    `https://realmofdarkness.app`,
    ``,
    `There is alot of helpful information about house rules and server ettiquette here`,
    ch(WELCOME_CHANNEL_THE_BASICS),
    ch(WELCOME_CHANNEL_HOUSE_RULES),
    ``,
    `After that you can look for RP scenes here:`,
    ch(WELCOME_CHANNEL_LOOKING_FOR_RP),
    ``,
    `You can also search for rumors here:`,
    ch(WELCOME_CHANNEL_RUMORS),
    ``,
    `If you need help with anything just let staff know!`,
  ].join('\n');
}

// ── Custom IDs ─────────────────────────────────────────────────────────────

/**
 * True for a channel that still has a default ticket name (anything starting
 * with "ticket": ticket-0037, ticket-alice, ticket-1234-alice). Approval waits
 * for a rename, and the retired-cubby prune never deletes such a channel.
 */
export function isDefaultTicketName(name: string): boolean {
  return /^ticket/i.test(name);
}

export const APPROVE_TYPE_SELECT_ID = 'approve:type:select';
export const APPROVE_SECT_SELECT_ID = 'approve:sect:select';
export const APPROVE_CLAN_SELECT_ID = 'approve:clan:select';
export const APPROVE_CONSENT_SELECT_ID = 'approve:consent:select';
export const APPROVE_CONFIRM_ID = 'approve:confirm';
export const APPROVE_CANCEL_ID = 'approve:cancel';

// ── State ──────────────────────────────────────────────────────────────────

type ApproveState = {
  channelId: string;
  /** Canonical display name used for roster and messages (may differ from channel slug). */
  characterName: string;
  playerId: string | null;
  pdfUrl: string | null;
  pdfFilename: string | null;
  /** CHARACTER_TYPES value: mortal | ghoul | fledgling | neonate | ancilla. */
  type: string | null;
  sect: string | null;
  clan: string | null;
  consentLevel: string | null;
  /** Guild roles found by name, keyed by lowercased role name. */
  guildRoles: Map<string, { id: string; name: string }>;
};

// keyed by staffUserId — one wizard per staff member at a time
const pending = new Map<string, ApproveState>();

// ── Helpers ────────────────────────────────────────────────────────────────

export async function findPlayerInChannel(
  channel: TextChannel,
  staffIds: Set<string>,
): Promise<string | null> {
  const memberOverwriteIds = channel.permissionOverwrites.cache
    .filter((o) => o.type === OverwriteType.Member && !staffIds.has(o.id))
    .map((o) => o.id);

  for (const id of memberOverwriteIds) {
    try {
      const member = await channel.guild.members.fetch(id);
      if (!member.user.bot) {
        return id;
      }
    } catch {
      // member may have left; skip
    }
  }
  return null;
}

export async function findLatestPdf(
  channel: TextChannel,
): Promise<{ url: string; name: string } | null> {
  try {
    let before: string | undefined;
    // Search up to 3 pages of 100 (300 messages) to handle active channels
    // where the PDF may have been posted well before recent review discussion.
    for (let page = 0; page < 3; page++) {
      const opts: { limit: number; before?: string } = { limit: 100 };
      if (before) opts.before = before;
      const messages = await channel.messages.fetch(opts);
      if (messages.size === 0) break;
      // Collection is newest-first; return the most recent PDF found.
      for (const msg of messages.values()) {
        for (const att of msg.attachments.values()) {
          if (att.name?.toLowerCase().endsWith('.pdf')) {
            return { url: att.url, name: att.name };
          }
        }
      }
      before = messages.last()?.id;
    }
  } catch {
    // ignore fetch errors
  }
  return null;
}

export function isApproveReady(state: Pick<ApproveState, 'type' | 'sect' | 'clan' | 'consentLevel'>): boolean {
  return Boolean(state.type && state.sect && state.clan && state.consentLevel);
}

function buildComponents(state: ApproveState) {
  const type = findCharacterType(state.type);

  const typeRow = new ActionRowBuilder<StringSelectMenuBuilder>().addComponents(
    new StringSelectMenuBuilder()
      .setCustomId(APPROVE_TYPE_SELECT_ID)
      .setPlaceholder('Mortal, Ghoul or Kindred (and age)')
      .addOptions(
        CHARACTER_TYPES.map((t) => ({
          label: t.label,
          value: t.value,
          default: state.type === t.value,
        })),
      ),
  );

  const sectRow = new ActionRowBuilder<StringSelectMenuBuilder>().addComponents(
    new StringSelectMenuBuilder()
      .setCustomId(APPROVE_SECT_SELECT_ID)
      .setPlaceholder('Sect')
      .addOptions(
        SECTS.map((s) => ({
          label: s.label,
          value: s.value,
          default: state.sect === s.value,
        })),
      ),
  );

  // Mortals and ghouls have their clan fixed by the type; the menu is shown
  // disabled so the row layout stays the same.
  const clanMenu = new StringSelectMenuBuilder().setCustomId(APPROVE_CLAN_SELECT_ID);
  if (type?.fixedClan) {
    clanMenu
      .setPlaceholder(`Clan: none (${type.label})`)
      .setDisabled(true)
      .addOptions([{ label: type.fixedClan, value: type.fixedClan }]);
  } else {
    clanMenu.setPlaceholder('Clan').addOptions(
      KINDRED_CLANS.map((c) => ({
        label: c,
        value: c,
        default: state.clan === c,
      })),
    );
  }
  const clanRow = new ActionRowBuilder<StringSelectMenuBuilder>().addComponents(clanMenu);

  const consentRow = new ActionRowBuilder<StringSelectMenuBuilder>().addComponents(
    new StringSelectMenuBuilder()
      .setCustomId(APPROVE_CONSENT_SELECT_ID)
      .setPlaceholder('PvP consent level')
      .addOptions(
        CONSENT_LEVELS.map((c) => ({
          label: c.value,
          value: c.value,
          description: c.short,
          default: state.consentLevel === c.value,
        })),
      ),
  );

  const buttonRow = new ActionRowBuilder<ButtonBuilder>().addComponents(
    new ButtonBuilder()
      .setCustomId(APPROVE_CONFIRM_ID)
      .setLabel('Confirm & Onboard')
      .setStyle(ButtonStyle.Success)
      .setDisabled(!isApproveReady(state)),
    new ButtonBuilder()
      .setCustomId(APPROVE_CANCEL_ID)
      .setLabel('Cancel')
      .setStyle(ButtonStyle.Secondary),
  );

  // Discord allows at most five action rows per message.
  return [typeRow, sectRow, clanRow, consentRow, buttonRow];
}

/** Split the roles for the current selection into ones found in the guild and ones missing. */
export function resolveApprovalRoles(
  state: Pick<ApproveState, 'type' | 'sect' | 'clan' | 'guildRoles'>,
): { found: { id: string; name: string }[]; missing: string[] } {
  const found: { id: string; name: string }[] = [];
  const missing: string[] = [];
  for (const name of approvalRoleNames(state)) {
    const role = state.guildRoles.get(name.toLowerCase());
    if (role) found.push(role);
    else missing.push(name);
  }
  return { found, missing };
}

function buildStatusContent(state: ApproveState): string {
  const type = findCharacterType(state.type);
  const consent = findConsentLevel(state.consentLevel);
  const { found, missing } = resolveApprovalRoles(state);
  const roleList = found.length > 0 ? found.map((r) => `<@&${r.id}>`).join(' ') : '*(none yet)*';
  const missingNote = missing.length > 0 ? `  ⚠️ not found on server: ${missing.join(', ')}` : '';

  return [
    `**Approve character: ${state.characterName}**`,
    `Player: ${state.playerId ? `<@${state.playerId}>` : '⚠️ could not detect — confirm manually'}`,
    `Sheet: ${state.pdfUrl ? `✅ found (\`${state.pdfFilename}\`)` : '⚠️ no PDF found in channel'}`,
    `Type: **${type?.label ?? '—'}**  |  Sect: **${state.sect ?? '—'}**  |  Clan: **${state.clan ?? '—'}**`,
    `Consent: **${consent?.value ?? '—'}**${consent ? ` — ${consent.description}` : ''}`,
    `Roles to add: ${roleList}${missingNote}`,
    `-# ${CONSENT_LEVEL_2_RULE}`,
    '',
    canConfirmStatus(state),
  ].join('\n');
}

function canConfirmStatus(state: ApproveState): string {
  if (isApproveReady(state)) {
    return '*All required fields set — hit **Confirm & Onboard** to execute.*';
  }
  return '*Select Type, Sect, Clan and Consent level to enable confirm.*';
}

/** Apply one select-menu choice to the wizard state. */
export function applyApproveSelection(
  state: Pick<ApproveState, 'type' | 'sect' | 'clan' | 'consentLevel'>,
  customId: string,
  value: string | null,
): void {
  if (customId === APPROVE_TYPE_SELECT_ID) {
    const previous = findCharacterType(state.type);
    const next = findCharacterType(value);
    state.type = next?.value ?? null;
    if (next?.fixedClan) {
      state.clan = next.fixedClan;
    } else if (previous?.fixedClan && state.clan === previous.fixedClan) {
      // Switching from Mortal/Ghoul to Kindred: the forced clan no longer applies.
      state.clan = null;
    }
  } else if (customId === APPROVE_SECT_SELECT_ID) {
    state.sect = value;
  } else if (customId === APPROVE_CLAN_SELECT_ID) {
    if (!findCharacterType(state.type)?.fixedClan) state.clan = value;
  } else if (customId === APPROVE_CONSENT_SELECT_ID) {
    state.consentLevel = findConsentLevel(value)?.value ?? null;
  }
}

// ── Entry point ────────────────────────────────────────────────────────────

export async function startApproveWizard(
  interaction: ChatInputCommandInteraction,
  _ctx: CommandContext,
): Promise<void> {
  if (!config.testerDiscordIds.has(interaction.user.id)) {
    await interaction.reply({ content: 'This command is restricted to staff.', ephemeral: true });
    return;
  }

  const channel = interaction.channel;
  if (!channel || channel.type !== ChannelType.GuildText) {
    await interaction.reply({
      content: 'Run this inside a ticket channel.',
      ephemeral: true,
    });
    return;
  }

  // Guard: don't run if already inside a cubby category
  if (channel.parent?.name && isCubbyCategoryName(channel.parent.name)) {
    await interaction.reply({
      content: `⚠️ This channel is already in **${channel.parent?.name}**. Run \`/lasombra approve\` from a Character Tickets channel.`,
      ephemeral: true,
    });
    return;
  }

  // If the channel still has a default ticket name (starts with "ticket"),
  // the character name hasn't been set yet. Pause here rather than trying
  // to collect the name via a modal and auto-rename the channel — that path
  // was the source of a recurring "Invalid string length" crash (see PR
  // #399's diagnostics) and staff already have to rename the channel
  // manually via Discord's UI anyway when it fails, so just tell them to
  // do that up front and re-run the command.
  if (isDefaultTicketName(channel.name)) {
    await interaction.reply({
      content:
        `⚠️ **${channel.name}** still has its default ticket name. Rename the channel to the ` +
        'character\'s name first (right-click the channel → Edit Channel → Name), then run ' +
        `\`/${config.lasombraCommandName} approve\` again.`,
      ephemeral: true,
    });
    return;
  }

  await interaction.deferReply({ ephemeral: false });

  const [playerId, pdf, guildRoles] = await Promise.all([
    findPlayerInChannel(channel, config.testerDiscordIds),
    findLatestPdf(channel),
    interaction.guild!.roles.fetch(),
  ]);

  // Only the curated role names in characterOnboarding are ever looked up.
  const wanted = new Set(
    [
      ...CHARACTER_TYPES.map((t) => t.roleName),
      ...SECTS.map((s) => s.roleName),
      ...KINDRED_CLANS.flatMap((c) => approvalRoleNames({ type: null, sect: null, clan: c })),
    ]
      .filter((n): n is string => Boolean(n))
      .map((n) => n.toLowerCase()),
  );
  const roleMap = new Map<string, { id: string; name: string }>();
  for (const role of guildRoles.values()) {
    const key = role.name.toLowerCase();
    if (wanted.has(key) && !roleMap.has(key)) roleMap.set(key, { id: role.id, name: role.name });
  }

  const state: ApproveState = {
    channelId: channel.id,
    characterName: channel.name,
    playerId,
    pdfUrl: pdf?.url ?? null,
    pdfFilename: pdf?.name ?? null,
    type: null,
    sect: null,
    clan: null,
    consentLevel: null,
    guildRoles: roleMap,
  };

  pending.set(interaction.user.id, state);

  await interaction.editReply({
    content: buildStatusContent(state),
    components: buildComponents(state),
  });
}

// ── String select handler (type / sect / clan / consent) ───────────────────

export function isApproveWizardStringSelect(customId: string): boolean {
  return (
    customId === APPROVE_TYPE_SELECT_ID ||
    customId === APPROVE_SECT_SELECT_ID ||
    customId === APPROVE_CLAN_SELECT_ID ||
    customId === APPROVE_CONSENT_SELECT_ID
  );
}

export async function handleApproveWizardStringSelect(
  interaction: StringSelectMenuInteraction,
): Promise<boolean> {
  if (!isApproveWizardStringSelect(interaction.customId)) return false;

  const state = pending.get(interaction.user.id);
  if (!state) {
    await interaction.update({ content: 'Session expired — run `/${config.lasombraCommandName} approve` again.', components: [] });
    return true;
  }

  applyApproveSelection(state, interaction.customId, interaction.values[0] ?? null);

  await interaction.update({
    content: buildStatusContent(state),
    components: buildComponents(state),
  });
  return true;
}

// ── Button handler (confirm / cancel) ─────────────────────────────────────

export function isApproveWizardButton(customId: string): boolean {
  return customId === APPROVE_CONFIRM_ID || customId === APPROVE_CANCEL_ID;
}

export async function handleApproveWizardButton(
  interaction: ButtonInteraction,
  ctx: CommandContext,
): Promise<boolean> {
  if (!isApproveWizardButton(interaction.customId)) return false;

  if (interaction.customId === APPROVE_CANCEL_ID) {
    pending.delete(interaction.user.id);
    await interaction.update({ content: 'Approval cancelled.', components: [] });
    return true;
  }

  // Confirm
  const state = pending.get(interaction.user.id);
  pending.delete(interaction.user.id);

  if (!state) {
    await interaction.update({ content: 'Session expired — run `/${config.lasombraCommandName} approve` again.', components: [] });
    return true;
  }

  const characterType = findCharacterType(state.type);
  if (!characterType || !state.clan || !state.sect || !state.consentLevel) {
    await interaction.update({
      content: '⚠️ Type, Sect, Clan and Consent level are all required.',
      components: buildComponents(state),
    });
    return true;
  }

  await interaction.deferUpdate();

  const guild = interaction.guild;
  if (!guild) {
    await interaction.editReply({ content: '⚠️ Could not resolve server.', components: [] });
    return true;
  }

  const results: string[] = [`**Onboarding: ${state.characterName}**`, ''];

  // ── 1. Move channel to cubbie ──────────────────────────────────────────
  const targetCubbyName = characterType.cubbyCategory;
  let channelMoved = false;
  try {
    const allChannels = await guild.channels.fetch();
    const targetCategory = allChannels.find(
      (ch) =>
        ch?.type === ChannelType.GuildCategory &&
        ch.name.toLowerCase().includes(targetCubbyName),
    );
    if (!targetCategory) {
      results.push(`⚠️ Category **${targetCubbyName}** not found — channel not moved.`);
    } else {
      const ticketChannel = await guild.channels.fetch(state.channelId);
      if (ticketChannel instanceof GuildChannel) {
        await ticketChannel.setParent(targetCategory.id, {
          lockPermissions: false,
          reason: `Character approved: ${state.characterName}`,
        });
        results.push(`✅ Channel moved to **${targetCubbyName}**.`);
        channelMoved = true;
      }
    }
  } catch (err) {
    results.push(`⚠️ Channel move failed: ${errorToMessage(err)}`);
  }

  // ── 2. Assign roles ────────────────────────────────────────────────────
  let playerMember: import('discord.js').GuildMember | null = null;
  if (state.playerId) {
    try {
      playerMember = await guild.members.fetch(state.playerId);
    } catch {
      results.push(`⚠️ Could not fetch player <@${state.playerId}> — roles not assigned.`);
    }
  } else {
    results.push('⚠️ No player detected — roles not assigned.');
  }

  const { found: rolesToAdd, missing: missingRoles } = resolveApprovalRoles(state);
  if (playerMember) {
    const added: string[] = [];
    for (const role of rolesToAdd) {
      try {
        await playerMember.roles.add(role.id, `Character approved: ${state.characterName}`);
        added.push(`<@&${role.id}>`);
      } catch (err) {
        results.push(`⚠️ Could not add role **${role.name}**: ${errorToMessage(err)}`);
      }
    }
    if (added.length > 0) results.push(`✅ Added role(s) to <@${state.playerId}>: ${added.join(' ')}`);
    if (missingRoles.length > 0) {
      results.push(`⚠️ Role(s) not found on server — add manually: ${missingRoles.join(', ')}`);
    }

    // ── 3. Remove Sheet in Progress role ────────────────────────────────
    const sipRoleId = config.approveSheetInProgressRoleId;
    if (sipRoleId) {
      try {
        if (playerMember.roles.cache.has(sipRoleId)) {
          await playerMember.roles.remove(sipRoleId, `Character approved: ${state.characterName}`);
          results.push('✅ Removed Sheet in Progress role.');
        } else {
          results.push('ℹ️ Sheet in Progress role not present on player — skipped.');
        }
      } catch (err) {
        results.push(`⚠️ Could not remove Sheet in Progress role: ${errorToMessage(err)}`);
      }
    } else {
      results.push('ℹ️ `APPROVE_SHEET_IN_PROGRESS_ROLE_ID` not set — skipped.');
    }
  }

  // ── 4. Create roster entry ─────────────────────────────────────────────
  let rosterCreated = false;
  try {
    const result = await ctx.adapter.createCharacter({
      characterName: state.characterName,
      playerDiscord: state.playerId ?? '',
      playerDiscordName: playerMember?.user.username ?? '',
      clan: state.clan,
      ageCategory: characterType.ageCategory,
      sect: state.sect,
      consentLevel: state.consentLevel,
      requesterDiscordId: interaction.user.id,
      requesterDiscordName: interaction.user.username,
    });
    if (result.ok) {
      results.push(`✅ Roster entry created for **${state.characterName}**.`);
      rosterCreated = true;
    } else {
      results.push(`⚠️ Roster creation failed: ${result.message}`);
    }
  } catch (err) {
    results.push(`⚠️ Roster creation error: ${errorToMessage(err)}`);
  }

  // ── 5. Post to #player-character-sheets ───────────────────────────────
  const sheetsChannelId = config.approvePlayerSheetsChannelId;
  if (sheetsChannelId) {
    try {
      const sheetsChannel = await guild.channels.fetch(sheetsChannelId);
      if (sheetsChannel && sheetsChannel.isTextBased() && 'send' in sheetsChannel) {
        const playerTag = state.playerId ? ` <@${state.playerId}>` : '';
        const content = `${state.characterName}${playerTag} initial sub`;
        if (state.pdfUrl) {
          await (sheetsChannel as TextChannel).send({
            content,
            files: [{ attachment: state.pdfUrl, name: state.pdfFilename ?? 'character-sheet.pdf' }],
          });
        } else {
          await (sheetsChannel as TextChannel).send({ content: `${content} *(no PDF found in ticket)*` });
        }
        results.push(`✅ Posted to <#${sheetsChannelId}>.`);
      } else {
        results.push('⚠️ #player-character-sheets channel not found or not sendable.');
      }
    } catch (err) {
      results.push(`⚠️ #player-character-sheets post failed: ${errorToMessage(err)}`);
    }
  } else {
    results.push('ℹ️ `APPROVE_PLAYER_SHEETS_CHANNEL_ID` not configured — skipped.');
  }

  // ── 6. Post welcome message in cubby ──────────────────────────────────
  if (state.playerId) {
    try {
      const cubbyChannel = await guild.channels.fetch(state.channelId);
      if (cubbyChannel && cubbyChannel.isTextBased() && 'send' in cubbyChannel) {
        await (cubbyChannel as TextChannel).send({
          content: welcomeMessage(`<@${state.playerId}>`, state.characterName),
        });
        results.push('✅ Welcome message posted.');
      }
    } catch (err) {
      results.push(`⚠️ Welcome message failed: ${errorToMessage(err)}`);
    }
  }

  logEvent('info', 'character_approved', {
    characterName: state.characterName,
    playerId: state.playerId,
    type: characterType.value,
    age: characterType.ageCategory,
    clan: state.clan,
    sect: state.sect,
    consentLevel: state.consentLevel,
    roleNames: rolesToAdd.map((r) => r.name),
    missingRoleNames: missingRoles,
    staffId: interaction.user.id,
    rosterCreated,
    channelMoved,
  });

  await interaction.editReply({ content: results.join('\n'), components: [] });
  return true;
}

