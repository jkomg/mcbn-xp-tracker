import { buildRemorseEmbed, embedAuthor, remorseRoll } from '../dice';
import { logEvent } from '../logger';
/**
 * /remorse — a Remorse roll, ported from Saulot with #528 Q19: the pool is the
 * unmarked Humanity boxes (10 - Humanity - marked Stains, minimum 1); any
 * success passes; a failure costs 1 Humanity; Stains clear either way. With no
 * Stains marked there is nothing to roll for, as on the character sheet. The
 * result is only reported: anonymous rolls save nothing; character-backed rolls save their effects.
 *
 * Registered only when DICE_COMMANDS_ENABLED=true (see config.ts).
 */
import { ChatInputCommandInteraction, SlashCommandBuilder } from 'discord.js';
import type { CommandContext } from '../discord';
import { config } from '../config';

export const name = 'remorse';

export const enabled = (): boolean => config.diceCommandsEnabled;

export const data = new SlashCommandBuilder()
  .setName('remorse')
  .setDescription('Remorse roll: dice are your unmarked Humanity boxes, one success passes')
  .addIntegerOption((o) =>
    o
      .setName('humanity')
      .setDescription('Current Humanity (filled dots)')
      .setRequired(false)
      .setMinValue(0)
      .setMaxValue(10),
  )
  .addIntegerOption((o) =>
    o
      .setName('stains')
      .setDescription('Stains currently marked on your Humanity track')
      .setRequired(false)
      .setMinValue(0)
      .setMaxValue(10),
  )
  .addStringOption((o) =>
    o.setName('character').setDescription('Roster character (uses saved resources)').setMaxLength(100),
  )
  .addStringOption((o) => o.setName('notes').setDescription('Freeform notes').setMaxLength(500));

async function executeSaved(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  const character = interaction.options.getString('character');
  if (!character) {
    await interaction.reply({ content: 'Choose your roster character to use saved resources.', ephemeral: true });
    return;
  }
  await interaction.deferReply();
  try {
    const before = await ctx.adapter.getResources(character, interaction.user.id);
    const saved = await ctx.adapter.resourceOperation(character, {
      operationId: interaction.id, revision: before.revision,
      requesterDiscordId: interaction.user.id,
      kind: 'remorse',
    });
    await interaction.editReply({ allowedMentions: { parse: [] }, content: `CHARACTER resources saved: Hunger ${saved.resources.hunger}, Humanity ${saved.resources.humanity}, Stains ${saved.resources.stains}. Dice: ${saved.outcome.dice.join(', ')} — ${saved.outcome.passed ? 'Passed' : 'Failed'}.` .replace('CHARACTER', character) });
  } catch (error) {
    await interaction.editReply({ content: error instanceof Error ? error.message : 'Resource operation failed.' });
  }
}

async function executeUnbound(interaction: ChatInputCommandInteraction, _ctx: CommandContext): Promise<void> {
  const humanity = interaction.options.getInteger('humanity');
  const stains = interaction.options.getInteger('stains');
  if (humanity == null || stains == null) {
    await interaction.reply({
      content: 'Choose a roster character to use saved resources, or provide both Humanity and Stains for an anonymous Remorse roll.',
      ephemeral: true,
    });
    return;
  }
  const character = interaction.options.getString('character') ?? undefined;
  const notes = interaction.options.getString('notes') ?? undefined;

  if (stains === 0) {
    await interaction.reply({
      content: 'No Stains are marked, so there is no Remorse roll to make.',
      ephemeral: true,
    });
    return;
  }

  const result = remorseRoll(humanity, stains);
  await interaction.reply({
    embeds: [buildRemorseEmbed(embedAuthor(interaction), { humanity, stains }, result, { character, notes })],
  });

  logEvent('info', 'remorse_roll', {
    userId: interaction.user.id,
    humanity,
    stains,
    pool: result.pool,
    successes: result.successes,
    passed: result.passed,
  });
}


/** Character-backed rolls persist; anonymous rolls remain standalone dice tools. */
export async function execute(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  if (interaction.options.getString('character')) {
    return executeSaved(interaction, ctx);
  }
  return executeUnbound(interaction, ctx);
}
